"""AI engine in the backend (T14): ``GET /users/{id}/recommendations``.

A small dataset is generated with ``generar.py`` and the three models are trained on
it with ``ml/`` (Random Forest only, to keep the run short). One of its users is
loaded through the API, as the app would, and:

* the model inputs the backend builds from PostgreSQL must be the same as the ones
  ``ml.features`` builds from the Parquet files for that user (no training/serving skew);
* the endpoint answers the contract, saves ``recomendacion`` and answers in < 1 s.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg
import pytest
from fastapi.testclient import TestClient

from app import REPO_ROOT
from app.agent.tools import ToolBox
from app.config import get_settings
from app.main import create_app
from app.ml import predictor
from ml.day_models import (
    save_fatigue_regressor,
    save_status_classifier,
    train_fatigue_regressor,
    train_status_classifier,
)
from ml.features import LOAD_FEATURE_COLUMNS, day_dataset, load_dataset
from ml.train import save_load_regressor, train_load_regressor
from tests.conftest import insert_df
from tests.test_api import create_user, first_day, session_body
from tests.test_derived import session_bodies
from train_datos.simulador.motor import COLUMNAS
from train_datos.simulador.salida import leer

N_USERS = 12
FAST = ("random_forest",)
QUESTIONNAIRE = {"sueno": "sleep", "cuerpo": "body", "energia": "energy", "actividad_extra": "extra_activity",
                 "dolor": "pain"}  # fmt: skip


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("datos")
    subprocess.run(
        [sys.executable, "generar.py", "--usuarios", str(N_USERS), "--meses", "4", "--procesos", "1",
         "--salida", str(out)],
        cwd=REPO_ROOT / "train_datos", check=True, capture_output=True,
    )  # fmt: skip
    return out


@pytest.fixture(scope="session")
def artifacts(data_dir: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    artifacts = tmp_path_factory.mktemp("artifacts")
    save_load_regressor(
        train_load_regressor(load_dataset(data_dir), candidates=FAST), artifacts / "load_regressor.joblib"
    )
    days = day_dataset(data_dir)
    save_status_classifier(
        train_status_classifier(days, candidates=FAST), artifacts / "status_classifier.joblib"
    )
    save_fatigue_regressor(
        train_fatigue_regressor(days, candidates=FAST), artifacts / "fatigue_regressor.joblib"
    )
    return artifacts


@pytest.fixture(scope="session")
def engine(artifacts: Path) -> predictor.Engine:
    return predictor.load_engine(artifacts)


@pytest.fixture(scope="session")
def tables(data_dir: Path) -> dict[str, pd.DataFrame]:
    names = ["usuario", "medida_corporal", "programa", "programa_ejercicio", "sesion", "serie"]
    return {name: leer(data_dir, name) for name in names}


@pytest.fixture(scope="session")
def user_id(tables: dict[str, pd.DataFrame]) -> int:
    """A user with weighted pull-ups (body weight) and enough history."""
    programs = tables["programa"].merge(tables["programa_ejercicio"], left_on="id", right_on="programa_id")
    with_pullups = set(programs.loc[programs["ejercicio_id"] == 9, "usuario_id"])
    counts = tables["sesion"].groupby("usuario_id").size()
    candidates = [u for u in counts.index if u in with_pullups and counts[u] >= 20]
    assert candidates, "the generated sample has no user with weighted pull-ups"
    return int(candidates[0])


@pytest.fixture()
def loaded(
    db_client: TestClient, conn: psycopg.Connection, tables: dict, user_id: int, engine: predictor.Engine
) -> TestClient:
    """The user's profile and programs inserted, and every session sent through the API."""
    for table in ("usuario", "medida_corporal", "programa", "programa_ejercicio"):
        df = tables[table]
        key = "id" if table == "usuario" else "usuario_id"
        if table == "programa_ejercicio":
            df = df[df["programa_id"].isin(tables["programa"].query("usuario_id == @user_id")["id"])]
        else:
            df = df[df[key] == user_id]
        insert_df(conn, table, df[COLUMNAS[table]])
    conn.commit()
    for body in session_bodies(tables, user_id):
        response = db_client.post("/sessions", json=body)
        assert response.status_code == 201, response.text
    db_client.app.state.engine = engine
    return db_client


def _questionnaire(session: pd.Series | None) -> dict[str, float | None]:
    if session is None:
        return {c: None for c in QUESTIONNAIRE}
    return {c: None if pd.isna(session[c]) else float(session[c]) for c in QUESTIONNAIRE}


def _assert_same(
    got: pd.Series, want: pd.Series, columns, context: str, rtol: float = 1e-5, atol: float = 1e-4
) -> None:
    for column in columns:
        a, b = got[column], want[column]
        if isinstance(b, str) or isinstance(a, str):
            assert a == b, f"{context}: {column}"
            continue
        a = np.nan if a is None or a is pd.NA else float(a)
        b = np.nan if b is None or b is pd.NA else float(b)
        np.testing.assert_allclose(a, b, rtol=rtol, atol=atol, equal_nan=True, err_msg=f"{context}: {column}")


def test_model_inputs_match_training(
    loaded: TestClient, conn: psycopg.Connection, tables: dict, user_id: int, engine: predictor.Engine,
    data_dir: Path,
) -> None:  # fmt: skip
    sessions = tables["sesion"].query("usuario_id == @user_id").sort_values("fecha")
    by_date = {d.date(): row for d, row in zip(sessions["fecha"], sessions.to_dict("records"), strict=True)}
    active = tables["programa"].query("usuario_id == @user_id and activo")["id"].iloc[0]

    # Status and fatigue: days with and without a session (questionnaire), all of the history.
    days = day_dataset(data_dir, [user_id]).sort_values("fecha").reset_index(drop=True)
    columns = list(dict.fromkeys((*engine.status.feature_columns, *engine.fatigue.feature_columns)))
    picked = days.iloc[np.linspace(0, len(days) - 1, 25).astype(int)]
    picked = pd.concat([picked, days[days["fecha"].dt.date.isin(list(by_date)[-5:])]]).drop_duplicates(
        "fecha"
    )
    assert picked["sueno"].notna().any() and picked["sueno"].isna().any()
    for want in picked.to_dict("records"):
        date = want["fecha"].date()
        session = by_date.get(date)
        program = int(session["programa_id"]) if session else int(active)
        data = predictor.read_user_data(
            conn,
            user_id,
            date,
            program,
            int(session["dia_programa"]) if session else 1,
            _questionnaire(session),
        )
        got = predictor.day_features(data, tuple(columns)).iloc[0]
        _assert_same(got, pd.Series(want), columns, f"día {date}")

    # Loads: every exercise session with a label (the previous session of that exercise exists).
    loads = load_dataset(data_dir, [user_id])
    assert len(loads) > 30 and (loads["tipo_carga"] == "corporal_lastre").any()
    for (date, program_day), group in loads.groupby([loads["fecha"].dt.date, "dia_programa"]):
        session = by_date[date]
        data = predictor.read_user_data(
            conn, user_id, date, int(session["programa_id"]), int(program_day), _questionnaire(session)
        )
        got = predictor.load_features(data, group["ejercicio_id"].tolist())
        assert sorted(got.index) == sorted(group["ejercicio_id"]), date
        for want in group.to_dict("records"):
            row = got.loc[want["ejercicio_id"]]
            context = f"carga {date} ejercicio {want['ejercicio_id']}"
            columns = [*LOAD_FEATURE_COLUMNS, "carga_efectiva_anterior"]
            if want["tipo_carga"] != "corporal_lastre":
                _assert_same(row, pd.Series(want), columns, context)
                continue
            # Weighted pull-ups include the body weight. The simulator's label uses the latent
            # weight of that day; the app only knows the last measurement (medida_corporal,
            # one decimal), as rendimiento_ejercicio does. Up to a couple of kg apart.
            by_weight = ["carga_efectiva_anterior", "sugerencia_formula"]
            rest = [c for c in columns if c not in by_weight]
            _assert_same(row, pd.Series(want), rest, context, rtol=1e-3, atol=0.1)
            _assert_same(row, pd.Series(want), by_weight, context, rtol=0, atol=2.5)


def test_recommendation_after_history(loaded: TestClient, conn: psycopg.Connection, user_id: int) -> None:
    last = conn.execute("SELECT max(fecha) AS d FROM sesion WHERE usuario_id = %s", (user_id,)).fetchone()[
        "d"
    ]
    program = loaded.get(f"/users/{user_id}/program").json()
    date = (last + pd.Timedelta(days=1)).isoformat()
    params = {"date": date, "sleep": 3, "body": 1, "energy": 3, "extra_activity": 0, "pain": "false"}

    started = time.perf_counter()
    response = loaded.get(f"/users/{user_id}/recommendations", params=params)
    elapsed = time.perf_counter() - started
    assert response.status_code == 200, response.text
    assert elapsed < 1.0, f"{elapsed:.2f} s"
    r = response.json()

    assert r["date"] == date and r["program_day"] == program["next_day"]
    assert r["status"] in {"entrenar", "suave", "descansar"} and 0 <= r["fatigue"] <= 100
    assert sum(r["status_probabilities"].values()) == pytest.approx(1.0, abs=0.01)
    assert r["status"] == max(r["status_probabilities"], key=r["status_probabilities"].get)
    assert r["questionnaire_used"] is True and 0 < len(r["explanation"]) <= 500
    assert r["model_version"] == loaded.app.state.engine.version

    day = next(d for d in program["days"] if d["day"] == r["program_day"])
    assert [x["exercise_id"] for x in r["loads"]] == [x["exercise_id"] for x in day["exercises"]]
    catalog = {e["id"]: e for e in loaded.get("/catalog/exercises").json()}
    suggested = 0
    for x in r["loads"]:
        exercise = catalog[x["exercise_id"]]
        if not exercise["in_load_model"]:
            assert x["last_load_kg"] is None and x["suggested_load_kg"] is None and x["change_kg"] is None
            continue
        if x["suggested_load_kg"] is None:
            continue
        suggested += 1
        increment = exercise["increment_kg"]
        assert x["suggested_load_kg"] / increment == pytest.approx(round(x["suggested_load_kg"] / increment))
        assert x["last_date"] < date
        if exercise["load_type"] == "externa":
            assert x["suggested_load_kg"] == pytest.approx(x["last_load_kg"] + x["change_kg"])
        # Safety cap (tope_seguridad): never more than +5 % (at least one increment).
        cap = max(increment, min(0.05 * x["last_load_kg"], 5.0 if exercise["lower_body"] else 2.5))
        if exercise["load_type"] == "externa":
            assert x["change_kg"] <= cap + 1e-6
    assert suggested > 0

    rows = conn.execute(
        "SELECT tipo, ejercicio_id, valor_num, clase, modelo_version FROM recomendacion "
        "WHERE usuario_id = %s AND fecha = %s ORDER BY tipo, ejercicio_id",
        (user_id, date),
    ).fetchall()
    assert [x for x in rows if x["tipo"] == "estado"][0]["clase"] == r["status"]
    assert [x for x in rows if x["tipo"] == "fatiga"][0]["valor_num"] == pytest.approx(r["fatigue"])
    assert len([x for x in rows if x["tipo"] == "carga"]) == suggested

    # Asking again for the same day recomputes and overwrites (same inputs, same answer).
    again = loaded.get(f"/users/{user_id}/recommendations", params=params).json()
    assert {k: v for k, v in again.items() if k != "generated_at"} == {
        k: v for k, v in r.items() if k != "generated_at"
    }
    count = conn.execute(
        "SELECT count(*) AS n FROM recomendacion WHERE usuario_id = %s AND fecha = %s", (user_id, date)
    ).fetchone()["n"]
    assert count == len(rows)

    health = loaded.get("/health").json()
    assert health["models_loaded"] is True and health["model_version"] == r["model_version"]


def test_new_user_without_history(db_client: TestClient, engine: predictor.Engine) -> None:
    db_client.app.state.engine = engine
    user = create_user(db_client)
    response = db_client.get(f"/users/{user['id']}/recommendations")
    assert response.status_code == 200, response.text
    r = response.json()
    assert r["program_day"] == 1 and r["questionnaire_used"] is False
    assert all(x["suggested_load_kg"] is None and x["last_date"] is None for x in r["loads"])
    assert "questionnaire" in r["explanation"] and "No history" in r["explanation"]

    with_pain = db_client.get(
        f"/users/{user['id']}/recommendations", params={"program_day": 2, "pain": "true", "pain_zone_id": 2}
    ).json()
    assert with_pain["program_day"] == 2 and "professional" in with_pain["explanation"]

    # The first session shows up in the next day's recommendation.
    program, day = first_day(db_client, user["id"])
    assert db_client.post("/sessions", json=session_body(user, program, day, "2026-11-30")).status_code == 201
    r = db_client.get(f"/users/{user['id']}/recommendations", params={"date": "2026-12-02", "program_day": 1})
    loads = [x for x in r.json()["loads"] if x["load_type"] == "externa"]
    assert loads and all(x["last_date"] == "2026-11-30" and x["last_load_kg"] == 50.0 for x in loads)
    assert all(x["suggested_load_kg"] is not None for x in loads)


def test_recommendation_after_editing_the_routine(db_client: TestClient, engine: predictor.Engine) -> None:
    """T26: the AI engine works per exercise, so an edited routine keeps the history of the
    exercises it keeps and starts from scratch with the new ones."""
    db_client.app.state.engine = engine
    user = create_user(db_client)
    program, day = first_day(db_client, user["id"])
    assert db_client.post("/sessions", json=session_body(user, program, day, "2026-11-30")).status_code == 201
    kept = next(x for x in day["exercises"] if x["load_type"] == "externa")
    used = {x["exercise_id"] for d in program["days"] for x in d["exercises"]}
    catalog = db_client.get("/catalog/exercises").json()
    added = next(
        e for e in catalog if e["load_type"] == "externa" and e["in_load_model"] and e["id"] not in used
    )
    days = [
        {"exercises": [{"exercise_id": added["id"], "target_sets": 3, "target_reps": 10, "target_rpe": 8}]}
        for _ in program["days"]
    ]
    days[0] = {
        "exercises": [
            {"exercise_id": kept["exercise_id"], "target_sets": 5, "target_reps": 5, "target_rpe": 8.5},
            {"exercise_id": added["id"], "target_sets": 3, "target_reps": 10, "target_rpe": None},
        ]
    }
    response = db_client.put(f"/users/{user['id']}/program", json={"days": days})
    assert response.status_code == 200, response.text
    r = db_client.get(f"/users/{user['id']}/recommendations", params={"date": "2026-12-02", "program_day": 1})
    assert r.status_code == 200, r.text
    loads = {x["exercise_id"]: x for x in r.json()["loads"]}
    assert list(loads) == [kept["exercise_id"], added["id"]]
    assert loads[kept["exercise_id"]]["target_sets"] == 5
    assert loads[kept["exercise_id"]]["last_load_kg"] == 50.0
    assert loads[kept["exercise_id"]]["suggested_load_kg"] is not None
    assert loads[added["id"]]["last_date"] is None and loads[added["id"]]["suggested_load_kg"] is None


def test_recommendation_errors(db_client: TestClient, engine: predictor.Engine) -> None:
    user = create_user(db_client)
    url = f"/users/{user['id']}/recommendations"
    # Without models: 503 with a hint (the API still starts).
    response = db_client.get(url)
    assert response.status_code == 503 and "ml.train" in response.json()["detail"]
    assert db_client.get("/health").json()["models_loaded"] is False

    db_client.app.state.engine = engine
    assert db_client.get("/users/999/recommendations").status_code == 404
    assert db_client.get(url, params={"program_day": 7}).status_code == 404
    assert db_client.get(url, params={"pain_zone_id": 2}).status_code == 422  # needs pain=true
    assert db_client.get(url, params={"pain": "true", "pain_zone_id": 42}).status_code == 404
    assert db_client.get(url, params={"sleep": 4}).status_code == 422


def test_engine_without_artifacts(tmp_path: Path) -> None:
    with pytest.raises(predictor.EngineNotLoaded, match="Faltan artefactos"):
        predictor.load_engine(tmp_path)


# --- T15: start-up with artifacts, broken artifacts and edge cases -----------------


def test_engine_loads_at_startup_from_models_dir(
    artifacts: Path, pool, conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MODELS_DIR", str(artifacts))
    get_settings.cache_clear()
    try:
        app = create_app()
        app.state.pool = pool
        with TestClient(app) as client:
            health = client.get("/health").json()
            user = create_user(client)
            response = client.get(f"/users/{user['id']}/recommendations")
    finally:
        get_settings.cache_clear()
    assert health["models_loaded"] is True and health["database"] is True
    # Version: date of the artifacts and algorithm of each model (load+status+fatigue).
    assert re.fullmatch(r"\d{4}\.\d{2}\.\d{2}-rf\+rf\+rf", health["model_version"])
    assert response.status_code == 200 and response.json()["model_version"] == health["model_version"]


def test_swapped_or_partial_artifacts_are_not_loaded(artifacts: Path, tmp_path: Path) -> None:
    for name in predictor.ARTIFACTS.values():
        shutil.copy(artifacts / name, tmp_path / name)
    shutil.copy(artifacts / predictor.ARTIFACTS["status"], tmp_path / predictor.ARTIFACTS["load"])
    with pytest.raises(predictor.EngineNotLoaded, match="No se pudieron cargar"):
        predictor.load_engine(tmp_path)
    (tmp_path / predictor.ARTIFACTS["fatigue"]).unlink()
    with pytest.raises(predictor.EngineNotLoaded, match="fatigue_regressor.joblib"):
        predictor.load_engine(tmp_path)


def test_past_date_sees_only_earlier_days(loaded: TestClient, conn: psycopg.Connection, user_id: int) -> None:
    """No information leak: on the day of the first session there is no load history yet."""
    first = conn.execute("SELECT min(fecha) AS d FROM sesion WHERE usuario_id = %s", (user_id,)).fetchone()[
        "d"
    ]
    r = loaded.get(f"/users/{user_id}/recommendations", params={"date": first.isoformat(), "program_day": 1})
    assert r.status_code == 200, r.text
    assert all(x["last_date"] is None and x["suggested_load_kg"] is None for x in r.json()["loads"])

    second = conn.execute(
        "SELECT min(fecha) AS d FROM sesion WHERE usuario_id = %s AND fecha > %s", (user_id, first)
    ).fetchone()["d"]
    r = loaded.get(f"/users/{user_id}/recommendations", params={"date": second.isoformat()}).json()
    assert all(x["last_date"] in (None, first.isoformat()) for x in r["loads"])


def test_weighted_pullups_need_body_weight(
    db_client: TestClient, conn: psycopg.Connection, engine: predictor.Engine
) -> None:
    """The model works on effective load; the suggestion is the added weight with the last measured
    body weight. Without a measurement: last load shown, no suggestion (and no error)."""
    db_client.app.state.engine = engine
    for days in range(3, 7):
        user = create_user(db_client, level="avanzado", days_per_week=days)
        program = db_client.get(f"/users/{user['id']}/program").json()
        day = next((d for d in program["days"] if any(x["exercise_id"] == 9 for x in d["exercises"])), None)
        if day is not None:
            break
    assert day is not None, "no advanced program with weighted pull-ups"
    pullups = next(x for x in day["exercises"] if x["exercise_id"] == 9)
    body = session_body(user, program, day, "2026-11-30")
    body["sets"].append(
        {"exercise_id": 9, "exercise_order": pullups["order"], "set_number": 1, "reps": 6, "added_kg": 10.0,
         "rpe": 8.0}
    )  # fmt: skip
    assert db_client.post("/sessions", json=body).status_code == 201
    url = f"/users/{user['id']}/recommendations"
    params = {"date": "2026-12-02", "program_day": day["day"]}

    r = next(x for x in db_client.get(url, params=params).json()["loads"] if x["exercise_id"] == 9)
    assert r["last_date"] == "2026-11-30" and r["last_load_kg"] == 10.0
    assert r["suggested_load_kg"] is not None and r["suggested_load_kg"] >= 0
    # Effective load 60 + 10 = 70 kg: at most +2.5 kg (upper body) -> at most 12.5 kg added.
    assert r["suggested_load_kg"] <= 12.5

    conn.execute("DELETE FROM medida_corporal WHERE usuario_id = %s", (user["id"],))
    conn.commit()
    response = db_client.get(url, params=params)
    assert response.status_code == 200, response.text
    r = next(x for x in response.json()["loads"] if x["exercise_id"] == 9)
    assert r["last_date"] == "2026-11-30" and r["last_load_kg"] == 10.0
    assert r["change_kg"] is None and r["suggested_load_kg"] is None


def test_agent_tool_computes_or_reads_the_recommendation(
    loaded: TestClient, conn: psycopg.Connection, user_id: int
) -> None:
    """``get_recommendation`` (T20): without a saved one it computes it (no questionnaire,
    nothing saved); after the Hoy screen asked for it, it returns that one."""
    last = conn.execute("SELECT max(fecha) AS d FROM sesion WHERE usuario_id = %s", (user_id,)).fetchone()[
        "d"
    ]
    date = last + pd.Timedelta(days=1)
    tools = ToolBox(conn, user_id, loaded.app.state.engine, date)
    computed = tools.get_recommendation()
    assert computed["origen"].startswith("calculada") and computed["fecha"] == date
    assert computed["estado"] in {"entrenar", "suave", "descansar"} and 0 <= computed["fatiga"] <= 100
    assert any(x["carga_sugerida_kg"] is not None for x in computed["cargas"])
    count = "SELECT count(*) AS n FROM recomendacion WHERE usuario_id = %s"
    assert conn.execute(count, (user_id,)).fetchone()["n"] == 0

    shown = loaded.get(
        f"/users/{user_id}/recommendations", params={"date": date.isoformat(), "sleep": 1}
    ).json()
    conn.commit()  # see the rows the API saved
    stored = tools.get_recommendation(date.isoformat())
    assert stored["origen"].startswith("la que vio") and stored["estado"] == shown["status"]
    assert stored["fatiga"] == shown["fatigue"]
    assert [x["carga_sugerida_kg"] for x in stored["cargas"]] == [
        x["suggested_load_kg"] for x in shown["loads"] if x["suggested_load_kg"] is not None
    ]
