"""Layer 3 computed by the backend == layer 3 computed by generar.py for the same user.

A synthetic user is simulated in memory; its profile and program are inserted in the
test database and every session is sent through ``POST /sessions``, as the app would.
The rows the backend stores must match ``calcular_rendimiento`` and
``calcular_estado_diario`` run on the simulator output, as ``generar.py`` does: same
functions, so the AI engine sees the same variables in training and in production.
"""

from __future__ import annotations

import json
import random

import numpy as np
import pandas as pd
import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.conftest import insert_df, plain
from train_datos.simulador import catalogo
from train_datos.simulador.derivados import calcular_estado_diario, calcular_rendimiento
from train_datos.simulador.motor import COLUMNAS, nueva_salida, simular_usuario
from train_datos.simulador.salida import a_dataframes

N_DAYS = 90
# Has weighted pull-ups (body weight from medida_corporal), bodyweight and timed exercises.
USER_ID = 1

QUESTIONNAIRE = {
    "sleep": "sueno", "body": "cuerpo", "energy": "energia", "extra_activity": "actividad_extra",
    "pain": "dolor", "pain_zone_id": "zona_dolor_id",
}  # fmt: skip
SET_FIELDS = {
    "exercise_id": "ejercicio_id", "exercise_order": "orden_ejercicio", "set_number": "num_serie",
    "type": "tipo", "target_reps": "reps_obj", "reps": "reps", "load_kg": "carga_kg",
    "added_kg": "lastre_kg", "assistance_kg": "asistencia_kg", "duration_s": "duracion_s",
    "distance_m": "distancia_m", "rpe": "rpe", "completed": "completada",
}  # fmt: skip


@pytest.fixture(scope="module")
def simulated() -> dict[str, pd.DataFrame]:
    out = nueva_salida()
    start = pd.Timestamp("2025-01-06").toordinal()
    simular_usuario(USER_ID, random.Random(f"42-{USER_ID}"), catalogo.cargar(), start, start, N_DAYS, out)
    return a_dataframes(out)


def _json(value):
    value = plain(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def session_bodies(dfs: dict[str, pd.DataFrame], user_id: int = USER_ID) -> list[dict]:
    """``POST /sessions`` bodies of one simulated user, oldest first."""
    sets = dfs["serie"].groupby("sesion_id")
    bodies = []
    sessions = dfs["sesion"][dfs["sesion"]["usuario_id"] == user_id]
    for row in sessions.sort_values(["fecha", "id"]).itertuples(index=False):
        r = row._asdict()
        answers = {k: _json(r[c]) for k, c in QUESTIONNAIRE.items()}
        bodies.append(
            {
                "user_id": user_id,
                "program_id": _json(r["programa_id"]),
                "program_day": _json(r["dia_programa"]),
                "date": _json(r["fecha"]),
                "start_time": _json(r["hora_inicio"]),
                "duration_min": _json(r["duracion_min"]),
                "questionnaire": answers if any(v is not None for v in answers.values()) else None,
                "session_hardness": _json(r["dureza_sesion"]),
                "notes": _json(r["notas"]),
                "sets": [
                    {k: _json(x[c]) for k, c in SET_FIELDS.items()}
                    for x in sets.get_group(r["id"]).to_dict("records")
                ],
            }
        )
    return bodies


@pytest.fixture()
def loaded(db_client: TestClient, conn: psycopg.Connection, simulated: dict[str, pd.DataFrame]) -> dict:
    for table in ("usuario", "medida_corporal", "programa", "programa_ejercicio"):
        insert_df(conn, table, simulated[table][COLUMNAS[table]])
    conn.commit()
    bodies = session_bodies(simulated)
    assert len(bodies) > 20
    for body in bodies:
        response = db_client.post("/sessions", json=body)
        assert response.status_code == 201, response.text
    return {"bodies": bodies}


def test_performance_matches_generar(loaded: dict, conn: psycopg.Connection, simulated: dict) -> None:
    cat = catalogo.tablas_capa1()
    expected = calcular_rendimiento(
        simulated["serie"], simulated["sesion"], simulated["medida_corporal"], cat["ejercicio"]
    )
    got = pd.DataFrame(conn.execute("SELECT * FROM rendimiento_ejercicio").fetchall())
    # Session ids differ (the database assigns them); there is one session per day.
    key = ["fecha", "ejercicio_id"]
    expected = expected.assign(fecha=expected["fecha"].dt.date).sort_values(key).reset_index(drop=True)
    got = got.sort_values(key).reset_index(drop=True)
    assert len(got) == len(expected) > 50
    types = set(got["ejercicio_id"].map(cat["ejercicio"].set_index("id")["tipo_carga"]))
    assert {"externa", "corporal_lastre"} <= types
    assert (got[key].to_numpy() == expected[key].to_numpy()).all()
    for column in ["carga_efectiva_top", "reps_top", "rpe_top", "e1rm", "volumen_kg", "series_efectivas",
                   "reps_fallidas"]:  # fmt: skip
        np.testing.assert_allclose(
            got[column].astype("float64"), expected[column].astype("float64"), rtol=1e-6, err_msg=column
        )


def test_daily_state_matches_generar(loaded: dict, conn: psycopg.Connection, simulated: dict) -> None:
    cat = catalogo.tablas_capa1()
    users = simulated["usuario"].set_index("id")
    since = users["fecha_alta"]
    expected = calcular_estado_diario(
        simulated["sesion"], simulated["serie"], cat["ejercicio_musculo"], cat["musculo"],
        since, since + pd.to_timedelta(N_DAYS - 1, unit="D"),
    )  # fmt: skip
    expected = expected.assign(fecha=expected["fecha"].dt.date).set_index("fecha")
    got = pd.DataFrame(conn.execute("SELECT * FROM estado_diario ORDER BY fecha").fetchall()).set_index(
        "fecha"
    )

    # The backend grid ends the day after the last session; the simulator's at N_DAYS.
    dates = got.index.intersection(expected.index)
    assert len(dates) >= len(got) - 1 and len(dates) > 60
    assert got.index[0] == expected.index[0]
    for column in ["carga_sesion", "carga_aguda_7d", "carga_cronica_28d", "acwr", "dias_desde_ultima",
                   "sesiones_consecutivas"]:  # fmt: skip
        np.testing.assert_allclose(
            got.loc[dates, column].astype("float64"),
            expected.loc[dates, column].astype("float64"),
            rtol=1e-6,
            err_msg=column,
        )
    vol = [c for c in expected.columns if c.startswith("vol_")]
    for date in dates:
        stored = got.loc[date, "volumen_por_musculo"]
        stored = json.loads(stored) if isinstance(stored, str) else stored
        want = {
            c[4:]: round(float(v), 2) for c, v in expected.loc[date, vol].items() if round(float(v), 2) > 0
        }
        assert stored == pytest.approx(want), date


def test_recompute_is_idempotent(loaded: dict, conn: psycopg.Connection) -> None:
    from app import derived

    before = conn.execute("SELECT * FROM estado_diario ORDER BY fecha").fetchall()
    derived.update_daily_state(conn, USER_ID)
    assert conn.execute("SELECT * FROM estado_diario ORDER BY fecha").fetchall() == before
