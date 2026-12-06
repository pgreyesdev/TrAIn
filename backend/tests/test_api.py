"""Real backend (T13) against PostgreSQL: users, program, sessions, history and layer 3."""

from __future__ import annotations

import json
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import mock
from app.main import create_app

OPENAPI_PATH = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"
NEW_USER = {
    "sex": "M",
    "birth_date": "1998-02-01",
    "height_cm": 165,
    "weight_kg": 60,
    "level": "intermedio",
    "goal": "hipertrofia",
    "days_per_week": 4,
}


def _routes(openapi: dict) -> dict[str, list[str]]:
    return {
        f"{m.upper()} {p}": sorted(x["name"] for x in op.get("parameters", []))
        for p, ops in openapi["paths"].items()
        for m, op in ops.items()
    }


def _models(openapi: dict) -> dict[str, list[str]]:
    return {
        name: sorted(schema.get("properties", {}))
        for name, schema in openapi["components"]["schemas"].items()
        if not name.startswith(("HTTPValidationError", "ValidationError"))
    }


def test_same_routes_and_models_as_contract() -> None:
    """The real backend exposes the routes, parameters and models of the mock (T03)."""
    real = create_app().openapi()
    contract = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))
    assert _routes(real) == _routes(contract) == _routes(mock.app.openapi())
    assert _models(real) == _models(contract)


def test_health_without_database() -> None:
    app = create_app()
    from app.db import create_pool

    app.state.pool = create_pool("postgresql://nobody:x@127.0.0.1:1/none_test")
    with TestClient(app) as client:
        body = client.get("/health").json()
        assert body["status"] == "ok" and body["database"] is False
        response = client.get("/catalog/exercises")
        assert response.status_code == 503
        assert response.json() == {"detail": "Base de datos no disponible"}
    app.state.pool.close()


# --- With a database ---------------------------------------------------------


def create_user(client: TestClient, **overrides) -> dict:
    response = client.post("/users", json=NEW_USER | overrides)
    assert response.status_code == 201, response.text
    return response.json()


def first_day(client: TestClient, user_id: int) -> tuple[dict, dict]:
    program = client.get(f"/users/{user_id}/program").json()
    return program, program["days"][0]


def session_body(user: dict, program: dict, day: dict, date: str, load: float = 50.0, **overrides) -> dict:
    """Two working sets of every external-load exercise of the day."""
    sets = []
    for pe in day["exercises"]:
        if pe["load_type"] != "externa":
            continue
        for n in (1, 2):
            sets.append(
                {
                    "exercise_id": pe["exercise_id"],
                    "exercise_order": pe["order"],
                    "set_number": n,
                    "target_reps": 8,
                    "reps": 8 if n == 1 else 7,
                    "load_kg": load,
                    "rpe": 8.0 if n == 1 else 9.0,
                }
            )
    body = {
        "user_id": user["id"],
        "program_id": program["id"],
        "program_day": day["day"],
        "date": date,
        "start_time": "18:30:00",
        "duration_min": 60,
        "questionnaire": {"sleep": 3, "body": 1, "energy": 2, "extra_activity": 1, "pain": False},
        "session_hardness": 3,
        "notes": None,
        "sets": sets,
    }
    return body | overrides


def test_catalog(db_client: TestClient) -> None:
    exercises = db_client.get("/catalog/exercises").json()
    assert len(exercises) == 42
    bench = next(e for e in exercises if e["id"] == 1)
    assert bench["name"] == "Press banca con barra"
    assert bench["muscle_group"] == {"id": 1, "name": "Pecho"}
    assert bench["increment_kg"] == 2.5 and bench["lower_body"] is False
    assert next(e for e in exercises if e["id"] == 13)["lower_body"] is True  # back squat
    # Same catalog as the mock server, except the lower-body flag for calves (catalogo.py rule).
    by_id = {e.id: e.model_dump(mode="json") for e in mock.load_catalog()}
    for e in exercises:
        assert {k: v for k, v in e.items() if k != "lower_body"} == {
            k: v for k, v in by_id[e["id"]].items() if k != "lower_body"
        }
    assert db_client.get("/catalog/muscle-groups").json()[0] == {"id": 1, "name": "Pecho"}


def test_create_user_builds_program(db_client: TestClient, conn: psycopg.Connection) -> None:
    user = create_user(db_client)
    assert user["weight_kg"] == 60 and user["synthetic"] is False and user["days_per_week"] == 4
    assert db_client.get(f"/users/{user['id']}").json() == user

    program, _ = first_day(db_client, user["id"])
    assert program["split"] == "torso_pierna" and program["next_day"] == 1
    assert [d["day"] for d in program["days"]] == [1, 2, 3, 4]
    assert all(d["exercises"] for d in program["days"])
    weights = conn.execute("SELECT count(*) AS n FROM medida_corporal").fetchone()
    assert weights["n"] == 1


def test_beginners_get_no_weighted_pullups(db_client: TestClient) -> None:
    for days in range(2, 7):
        user = create_user(db_client, level="principiante", days_per_week=days)
        program, _ = first_day(db_client, user["id"])
        assert len(program["days"]) == days
        types = {x["load_type"] for d in program["days"] for x in d["exercises"]}
        assert "corporal_lastre" not in types


def test_unknown_user(db_client: TestClient) -> None:
    for url in ("/users/999", "/users/999/program", "/users/999/sessions"):
        response = db_client.get(url)
        assert response.status_code == 404
        assert response.json() == {"detail": "Usuario 999 no encontrado"}
    assert db_client.get("/users/999/progress", params={"exercise_id": 1}).status_code == 404
    assert db_client.post("/chat", json={"user_id": 999, "message": "hola"}).status_code == 404


def test_invalid_user_is_422(db_client: TestClient) -> None:
    assert db_client.post("/users", json=NEW_USER | {"level": "experto"}).status_code == 422
    assert db_client.post("/users", json=NEW_USER | {"days_per_week": 7}).status_code == 422


def test_session_roundtrip_and_history(db_client: TestClient) -> None:
    user = create_user(db_client)
    program, day = first_day(db_client, user["id"])
    body = session_body(user, program, day, "2026-11-30")
    response = db_client.post("/sessions", json=body)
    assert response.status_code == 201, response.text
    session = response.json()
    assert session["id"] > 0 and all(st["id"] > 0 for st in session["sets"])
    sent = {k: v for k, v in body.items() if k != "sets"}
    assert {k: session[k] for k in sent} == sent | {
        "questionnaire": body["questionnaire"] | {"pain_zone_id": None}
    }
    assert [{k: st[k] for k in body["sets"][0]} for st in session["sets"]] == body["sets"]

    later = session_body(user, program, program["days"][1], "2026-12-01", questionnaire=None)
    db_client.post("/sessions", json=later)
    sessions = db_client.get(f"/users/{user['id']}/sessions").json()
    assert [x["date"] for x in sessions] == ["2026-12-01", "2026-11-30"]
    assert sessions[1] == session
    assert sessions[0]["questionnaire"] is None
    assert db_client.get(f"/users/{user['id']}/program").json()["next_day"] == 3

    url = f"/users/{user['id']}/sessions"
    assert [x["date"] for x in db_client.get(url, params={"from": "2026-12-01"}).json()] == ["2026-12-01"]
    assert [x["date"] for x in db_client.get(url, params={"to": "2026-11-30"}).json()] == ["2026-11-30"]
    assert len(db_client.get(url, params={"limit": 1}).json()) == 1
    assert db_client.get(url, params={"limit": 0}).status_code == 422


def test_next_day_is_cyclic(db_client: TestClient) -> None:
    user = create_user(db_client, days_per_week=2)
    program, _ = first_day(db_client, user["id"])
    for i, day in enumerate([1, 2, 1, 2], start=1):
        body = session_body(user, program, program["days"][day - 1], f"2026-11-{i:02d}")
        assert db_client.post("/sessions", json=body).status_code == 201
        assert db_client.get(f"/users/{user['id']}/program").json()["next_day"] == day % 2 + 1


def test_session_errors(db_client: TestClient, conn: psycopg.Connection) -> None:
    user = create_user(db_client)
    other = create_user(db_client)
    program, day = first_day(db_client, user["id"])
    body = session_body(user, program, day, "2026-11-30")

    bad_rpe = session_body(user, program, day, "2026-11-30")
    bad_rpe["sets"][0]["rpe"] = 7.3
    assert db_client.post("/sessions", json=bad_rpe).status_code == 422

    unknown = session_body(user, program, day, "2026-11-30")
    unknown["sets"][0]["exercise_id"] = 99
    response = db_client.post("/sessions", json=unknown)
    assert response.status_code == 404 and response.json()["detail"] == "Ejercicio 99 no encontrado"

    other_program = db_client.get(f"/users/{other['id']}/program").json()["id"]
    assert db_client.post("/sessions", json=body | {"program_id": other_program}).status_code == 404
    pain = {"pain": True, "pain_zone_id": 42}
    assert db_client.post("/sessions", json=body | {"questionnaire": pain}).status_code == 404
    assert db_client.post("/sessions", json=body | {"user_id": 999}).status_code == 404

    assert db_client.post("/sessions", json=body).status_code == 201
    duplicate = db_client.post("/sessions", json=body)
    assert duplicate.status_code == 409
    assert db_client.post("/sessions", json=body | {"start_time": "07:00:00"}).status_code == 201

    # Failed requests leave nothing behind.
    counts = conn.execute(
        "SELECT (SELECT count(*) FROM sesion) AS s, (SELECT count(*) FROM serie) AS x"
    ).fetchone()
    assert counts == {"s": 2, "x": 2 * len(body["sets"])}


def test_layer3_after_session(db_client: TestClient, conn: psycopg.Connection) -> None:
    user = create_user(db_client)
    program, day = first_day(db_client, user["id"])
    first = db_client.post("/sessions", json=session_body(user, program, day, "2026-11-28", load=50)).json()
    second = db_client.post(
        "/sessions", json=session_body(user, program, day, "2026-11-30", load=52.5)
    ).json()
    exercise_id = first["sets"][0]["exercise_id"]

    perf = conn.execute(
        "SELECT * FROM rendimiento_ejercicio WHERE ejercicio_id = %s ORDER BY fecha", (exercise_id,)
    ).fetchall()
    assert [r["sesion_id"] for r in perf] == [first["id"], second["id"]]
    top = perf[1]
    # Top set: 8 reps at RPE 8 with 52.5 kg -> e1RM = 52.5 * (1 + (8 + 10 - 8) / 30) = 70
    assert top["carga_efectiva_top"] == 52.5 and top["reps_top"] == 8 and top["rpe_top"] == 8.0
    assert top["e1rm"] == pytest.approx(70.0)
    assert top["volumen_kg"] == pytest.approx(52.5 * 15) and top["series_efectivas"] == 2
    assert top["reps_fallidas"] == 1

    progress = db_client.get(f"/users/{user['id']}/progress", params={"exercise_id": exercise_id}).json()
    assert [p["session_id"] for p in progress["points"]] == [first["id"], second["id"]]
    assert progress["points"][1]["e1rm"] == 70.0 and progress["points"][1]["working_sets"] == 2
    assert (
        db_client.get(
            f"/users/{user['id']}/progress", params={"exercise_id": exercise_id, "from": "2026-11-29"}
        ).json()["points"][0]["session_id"]
        == second["id"]
    )

    states = conn.execute(
        "SELECT * FROM estado_diario WHERE usuario_id = %s ORDER BY fecha", (user["id"],)
    ).fetchall()
    by_date = {r["fecha"].isoformat(): r for r in states}
    # Signup is today, but the grid starts at the first session and ends the day after the last.
    assert min(by_date) == "2026-11-28" and "2026-12-01" in by_date
    # Session load: sRPE(hardness 3 = 7) x 60 min + other sport "suave" (150 UA).
    assert by_date["2026-11-28"]["carga_sesion"] == pytest.approx(7 * 60 + 150)
    assert by_date["2026-11-29"]["carga_aguda_7d"] == pytest.approx(570)  # state at the start of the day
    assert by_date["2026-11-28"]["carga_aguda_7d"] == 0
    assert by_date["2026-12-01"]["carga_aguda_7d"] == pytest.approx(1140)
    assert by_date["2026-12-01"]["dias_desde_ultima"] == 1
    assert by_date["2026-11-30"]["dias_desde_ultima"] == 2
    assert by_date["2026-12-01"]["sesiones_consecutivas"] == 1
    assert by_date["2026-12-01"]["volumen_por_musculo"]  # weighted sets per muscle (JSONB)


def test_recommendations_without_models_and_chat_without_key(db_client: TestClient) -> None:
    user = create_user(db_client)
    response = db_client.get(f"/users/{user['id']}/recommendations", params={"sleep": 3})
    assert response.status_code == 503 and "ml.train" in response.json()["detail"]
    reply = db_client.post("/chat", json={"user_id": user["id"], "message": "hola"})
    assert reply.status_code == 200 and reply.json()["status"] == "no_api_key"


def test_missing_schema_is_503(pool, conn: psycopg.Connection) -> None:
    """A database without the TrAIn tables answers 503 with a hint, not 500."""
    app = create_app()
    app.state.pool = pool
    conn.execute("ALTER TABLE grupo_muscular RENAME TO grupo_muscular_tmp")
    conn.commit()
    try:
        with TestClient(app) as client:
            response = client.get("/catalog/muscle-groups")
        assert response.status_code == 503
        assert "crear_bd_demo.sh" in response.json()["detail"]
    finally:
        conn.execute("ALTER TABLE grupo_muscular_tmp RENAME TO grupo_muscular")
        conn.commit()


def test_list_users_for_the_picker(db_client: TestClient) -> None:
    first = create_user(db_client)
    second = create_user(db_client, level="principiante", goal="fuerza", days_per_week=3)
    program, day = first_day(db_client, second["id"])
    db_client.post("/sessions", json=session_body(second, program, day, "2026-11-30"))

    users = db_client.get("/users").json()
    assert [u["id"] for u in users] == [first["id"], second["id"]]
    assert users[0]["session_count"] == 0 and users[0]["last_session_date"] is None
    assert users[1] == {
        "id": second["id"],
        "level": "principiante",
        "goal": "fuerza",
        "days_per_week": 3,
        "signup_date": second["signup_date"],
        "synthetic": False,
        "session_count": 1,
        "last_session_date": "2026-11-30",
    }
    assert [u["id"] for u in db_client.get("/users", params={"limit": 1, "offset": 1}).json()] == [
        second["id"]
    ]
    assert db_client.get("/users", params={"limit": 0}).status_code == 422


def test_delete_session_recomputes_layer_3(db_client: TestClient, conn: psycopg.Connection) -> None:
    user = create_user(db_client)
    other = create_user(db_client)
    program, day = first_day(db_client, user["id"])
    keep = db_client.post("/sessions", json=session_body(user, program, day, "2026-11-30")).json()
    wrong = db_client.post(
        "/sessions", json=session_body(user, program, program["days"][1], "2026-12-01", load=90.0)
    ).json()

    def perf_sessions() -> set[int]:
        rows = conn.execute(
            "SELECT DISTINCT sesion_id FROM rendimiento_ejercicio WHERE usuario_id = %s", (user["id"],)
        ).fetchall()
        return {r["sesion_id"] for r in rows}

    def load_on(date: str) -> float:
        row = conn.execute(
            "SELECT carga_aguda_7d FROM estado_diario WHERE usuario_id = %s AND fecha = %s",
            (user["id"], date),
        ).fetchone()
        return row["carga_aguda_7d"]

    assert perf_sessions() == {keep["id"], wrong["id"]}
    before = load_on("2026-12-02")
    assert before > load_on("2026-12-01") > 0

    # Another user's session is not found, and nothing changes.
    url = f"/sessions/{wrong['id']}"
    assert db_client.delete(url, params={"user_id": other["id"]}).status_code == 404
    assert db_client.delete(url).status_code == 422

    response = db_client.delete(url, params={"user_id": user["id"]})
    assert response.status_code == 204 and response.content == b""
    assert [x["id"] for x in db_client.get(f"/users/{user['id']}/sessions").json()] == [keep["id"]]
    assert perf_sessions() == {keep["id"]}
    assert load_on("2026-12-02") < before
    assert db_client.get(f"/users/{user['id']}/program").json()["next_day"] == 2
    assert db_client.delete(url, params={"user_id": user["id"]}).status_code == 404
