"""Real backend against PostgreSQL (T15): errors of the contract (docs/api.md §2) and edge cases.

Needs ``TRAIN_TEST_DSN`` like the other database tests (see conftest.py).
"""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from app.main import create_app
from app.routers import sessions as sessions_router
from tests.test_api import NEW_USER, create_user, first_day, session_body

PULLUPS, LEG_RAISES, PLANK = 9, 40, 42


@pytest.fixture()
def user(db_client: TestClient) -> dict:
    return create_user(db_client)


# --- 422: requests outside the contract -----------------------------------------


def test_validation_errors_use_the_fastapi_format(db_client: TestClient) -> None:
    response = db_client.post("/users", json=NEW_USER | {"nivel": "intermedio"})  # typo: field in Spanish
    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", "nivel"] and error["type"] == "extra_forbidden" and error["msg"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"weight_kg": None},
        {"weight_kg": 20},
        {"height_cm": 300},
        {"days_per_week": 1},
        {"sex": "X"},
        {"goal": "volumen"},
        {"birth_date": "12/04/1999"},
    ],
)
def test_invalid_users_are_422(db_client: TestClient, overrides: dict) -> None:
    assert db_client.post("/users", json=NEW_USER | overrides).status_code == 422


def test_invalid_sessions_are_422_and_save_nothing(
    db_client: TestClient, conn: psycopg.Connection, user: dict
) -> None:
    program, day = first_day(db_client, user["id"])
    body = session_body(user, program, day, "2026-11-30")
    bad_sets = [
        {"rpe": 5.5},
        {"rpe": 10.5},
        {"reps": -1},
        {"load_kg": -2.5},
        {"type": "superserie"},
        {"set_number": 0},
        {"peso": 50},  # unknown field
    ]
    for change in bad_sets:
        sets = [body["sets"][0] | change, *body["sets"][1:]]
        assert db_client.post("/sessions", json=body | {"sets": sets}).status_code == 422, change
    duplicated = body["sets"][:1] * 2
    for overrides in (
        {"sets": []},
        {"sets": duplicated},
        {"session_hardness": 5},
        {"program_day": 8},
        {"duration_min": -1},
        {"notes": "x" * 1001},
        {"questionnaire": {"sleep": 0}},
        {"questionnaire": {"extra_activity": 3}},
        {"questionnaire": {"pain": False, "pain_zone_id": 1}},
    ):
        assert db_client.post("/sessions", json=body | overrides).status_code == 422, overrides
    assert conn.execute("SELECT count(*) AS n FROM sesion").fetchone()["n"] == 0


# --- 404 ------------------------------------------------------------------------


def test_user_without_active_program(db_client: TestClient, conn: psycopg.Connection, user: dict) -> None:
    conn.execute("UPDATE programa SET activo = false WHERE usuario_id = %s", (user["id"],))
    conn.commit()
    detail = {"detail": f"El usuario {user['id']} no tiene un programa activo"}
    response = db_client.get(f"/users/{user['id']}/program")
    assert response.status_code == 404 and response.json() == detail
    assert db_client.get(f"/users/{user['id']}/recommendations").json() == detail
    assert db_client.get(f"/users/{user['id']}").status_code == 200  # the user still exists


def test_progress_errors_and_empty_history(db_client: TestClient, user: dict) -> None:
    url = f"/users/{user['id']}/progress"
    response = db_client.get(url, params={"exercise_id": 99})
    assert response.status_code == 404 and response.json() == {"detail": "Ejercicio 99 no encontrado"}
    assert db_client.get(url).status_code == 422  # exercise_id is required
    assert db_client.get(url, params={"exercise_id": 1, "from": "ayer"}).status_code == 422
    empty = db_client.get(url, params={"exercise_id": 1})
    assert empty.status_code == 200 and empty.json()["points"] == []


# --- Sessions -------------------------------------------------------------------


def test_session_list_filters(db_client: TestClient, user: dict) -> None:
    url = f"/users/{user['id']}/sessions"
    assert db_client.get(url).json() == []
    program, day = first_day(db_client, user["id"])
    for date in ("2026-11-10", "2026-11-20", "2026-11-30"):
        assert db_client.post("/sessions", json=session_body(user, program, day, date)).status_code == 201

    def dates(**params) -> list[str]:
        return [x["date"] for x in db_client.get(url, params=params).json()]

    assert dates() == ["2026-11-30", "2026-11-20", "2026-11-10"]
    assert dates(**{"from": "2026-11-15", "to": "2026-11-25"}) == ["2026-11-20"]
    assert dates(**{"from": "2026-11-30", "to": "2026-11-10"}) == []  # empty range, not an error
    assert dates(limit=2) == ["2026-11-30", "2026-11-20"]
    assert db_client.get(url, params={"limit": 201}).status_code == 422
    # Other users' sessions are not listed.
    assert db_client.get(f"/users/{create_user(db_client)['id']}/sessions").json() == []


def test_session_with_every_load_type(db_client: TestClient, conn: psycopg.Connection, user: dict) -> None:
    """Weighted pull-ups (added_kg), bodyweight (reps only), time (duration_s), warm-up and failure sets."""
    program, day = first_day(db_client, user["id"])
    body = session_body(user, program, day, "2026-11-30")
    order = max(x["exercise_order"] for x in body["sets"])
    extra = [
        {"exercise_id": PULLUPS, "exercise_order": order + 1, "set_number": 1, "type": "calentamiento",
         "reps": 5, "added_kg": 0.0, "rpe": 6.0},
        {"exercise_id": PULLUPS, "exercise_order": order + 1, "set_number": 2, "reps": 6, "added_kg": 10.0,
         "rpe": 8.0},
        {"exercise_id": PULLUPS, "exercise_order": order + 1, "set_number": 3, "type": "fallo", "reps": 4,
         "added_kg": 10.0, "rpe": 10.0, "completed": False},
        {"exercise_id": LEG_RAISES, "exercise_order": order + 2, "set_number": 1, "reps": 12, "rpe": 7.5},
        {"exercise_id": PLANK, "exercise_order": order + 3, "set_number": 1, "duration_s": 60},
    ]  # fmt: skip
    body["sets"] += extra
    body["questionnaire"] = {"sleep": 1, "body": 3, "energy": 1, "extra_activity": 2, "pain": True,
                             "pain_zone_id": 2}  # fmt: skip
    response = db_client.post("/sessions", json=body)
    assert response.status_code == 201, response.text
    session = response.json()
    assert session["questionnaire"] == body["questionnaire"]
    saved = {(x["exercise_order"], x["set_number"]): x for x in session["sets"]}
    for sent in extra:
        got = saved[(sent["exercise_order"], sent["set_number"])]
        assert {k: got[k] for k in sent} == sent
        assert got["type"] == sent.get("type", "efectiva") and got["load_kg"] is None
    assert saved[(order + 3, 1)]["reps"] is None and saved[(order + 3, 1)]["rpe"] is None

    pullups = conn.execute(
        "SELECT * FROM rendimiento_ejercicio WHERE sesion_id = %s AND ejercicio_id = %s",
        (session["id"], PULLUPS),
    ).fetchone()
    # Effective load = body weight (60 kg) + added weight; warm-up sets do not count.
    assert pullups["carga_efectiva_top"] == pytest.approx(70.0)
    assert pullups["series_efectivas"] == 2
    progress = db_client.get(f"/users/{user['id']}/progress", params={"exercise_id": PULLUPS}).json()
    assert progress["points"][0]["top_load_kg"] == pytest.approx(70.0)


def test_session_outside_the_program(db_client: TestClient, user: dict) -> None:
    """A free session (no program or day) is saved and does not move next_day."""
    program, day = first_day(db_client, user["id"])
    body = session_body(user, program, day, "2026-11-30", program_id=None, program_day=None, start_time=None)
    first = db_client.post("/sessions", json=body)
    assert first.status_code == 201, first.text
    assert first.json()["program_id"] is None and first.json()["start_time"] is None
    assert db_client.get(f"/users/{user['id']}/program").json()["next_day"] == 1
    # Without day or time the duplicate check still works (NULL compares as equal).
    duplicate = db_client.post("/sessions", json=body)
    assert duplicate.status_code == 409 and "Ya hay una sesión" in duplicate.json()["detail"]


def test_failure_after_saving_rolls_back_everything(
    pool: ConnectionPool, conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If layer 3 fails, neither the session nor its sets are saved (one transaction), and the
    app gets a 500 with a Spanish detail."""
    app = create_app()
    app.state.pool = pool
    app.state.engine = None
    with TestClient(app, raise_server_exceptions=False) as client:
        user = create_user(client)
        program, day = first_day(client, user["id"])

        def broken(*args, **kwargs):
            raise RuntimeError("layer 3 failed")

        monkeypatch.setattr(sessions_router.derived, "update_after_session", broken)
        response = client.post("/sessions", json=session_body(user, program, day, "2026-11-30"))
        assert response.status_code == 500 and response.json() == {"detail": "Error interno"}
        assert client.get(f"/users/{user['id']}/sessions").json() == []
    counts = conn.execute(
        "SELECT (SELECT count(*) FROM sesion) AS s, (SELECT count(*) FROM serie) AS x, "
        "(SELECT count(*) FROM rendimiento_ejercicio) AS r"
    ).fetchone()
    assert counts == {"s": 0, "x": 0, "r": 0}


# --- Health and chat --------------------------------------------------------------


def test_health_with_database(db_client: TestClient) -> None:
    body = db_client.get("/health").json()
    assert body["database"] is True and body["models_loaded"] is False and body["model_version"] is None


def test_chat_validation_and_no_api_key(db_client: TestClient, user: dict) -> None:
    ok = db_client.post(
        "/chat",
        json={
            "user_id": user["id"],
            "message": "¿Subo peso?",
            "history": [{"role": "user", "content": "hola"}],
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "no_api_key" and "clave" in body["reply"] and body["tools_used"] == []
    assert body["messages_left_today"] == 30
    turn = {"role": "assistant", "content": "hola"}
    for bad in (
        {"message": ""},
        {"message": "x" * 2001},
        {"history": [turn] * 21},
        {"history": [{"role": "system", "content": "hola"}]},
    ):
        assert (
            db_client.post("/chat", json={"user_id": user["id"], "message": "hola"} | bad).status_code == 422
        )
