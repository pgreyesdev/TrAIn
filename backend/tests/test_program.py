"""Routine choice and editor (T26): split at signup, POST/PUT /users/{id}/program and versions."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import schemas
from tests.test_api import create_user, first_day, session_body
from tests.test_auth import bearer, register

# --- Without a database ---------------------------------------------------------


def test_split_options_match_the_generator() -> None:
    options = {x.split: x for x in schemas.split_options()}
    assert set(options) == {"full_body", "torso_pierna", "ppl", "weider"}
    assert options["full_body"].days_per_week == [2, 3, 4, 5, 6]
    assert options["full_body"].default_for == [2, 3]
    assert options["torso_pierna"].default_for == [4]
    assert options["weider"].default_for == [5] and options["ppl"].default_for == [6]
    # Every number of days has exactly one default split.
    assert sorted(d for x in options.values() for d in x.default_for) == [2, 3, 4, 5, 6]


def test_split_must_fit_the_days() -> None:
    base = {"weight_kg": 70, "level": "intermedio", "goal": "fuerza", "days_per_week": 3}
    assert schemas.UserCreate(**base, split="ppl").split == "ppl"
    for split in ("weider", "torso_pierna", "otro"):
        with pytest.raises(ValidationError):
            schemas.UserCreate(**base, split=split)
    with pytest.raises(ValidationError):
        schemas.ProgramGenerate(days_per_week=4, split="ppl")


def _day(*ids: int, sets: int = 3, reps: int | None = 10, rpe: float | None = 8.0) -> dict:
    return {
        "exercises": [
            {"exercise_id": i, "target_sets": sets, "target_reps": reps, "target_rpe": rpe} for i in ids
        ]
    }


@pytest.mark.parametrize(
    "days",
    [
        [_day(1)],  # one day
        [_day(1)] * 7,  # seven days
        [_day(1, 1), _day(2)],  # repeated exercise in a day
        [{"exercises": []}, _day(2)],  # empty day
        [_day(1, rpe=5.5), _day(2)],
        [_day(1, rpe=8.25), _day(2)],
        [_day(1, sets=0), _day(2)],
        [_day(1, sets=11), _day(2)],
        [_day(1, reps=0), _day(2)],
        [_day(*range(1, 14)), _day(2)],  # 13 exercises
    ],
)
def test_program_update_validation(days: list[dict]) -> None:
    with pytest.raises(ValidationError):
        schemas.ProgramUpdate(days=days)


# --- With a database -------------------------------------------------------------


def test_catalog_splits(db_client: TestClient) -> None:
    body = db_client.get("/catalog/splits").json()
    assert {x["split"] for x in body} == {"full_body", "torso_pierna", "ppl", "weider"}


@pytest.mark.parametrize(
    ("split", "days"), [("full_body", 4), ("torso_pierna", 2), ("ppl", 3), ("ppl", 6), ("full_body", 6)]
)
def test_create_user_with_split(db_client: TestClient, split: str, days: int) -> None:
    user = create_user(db_client, days_per_week=days, split=split)
    program = db_client.get(f"/users/{user['id']}/program").json()
    assert program["split"] == split and len(program["days"]) == days and program["version"] == 1
    assert all(d["exercises"] for d in program["days"])


def test_create_user_default_split_unchanged(db_client: TestClient) -> None:
    """Without a split the routine is the same one as before T26 (seeded by user id)."""
    a = create_user(db_client)
    program = db_client.get(f"/users/{a['id']}/program").json()
    assert program["split"] == "torso_pierna"
    assert db_client.post("/users", json={**_profile(), "split": "weider"}).status_code == 422


def _profile() -> dict:
    return {"weight_kg": 70, "level": "intermedio", "goal": "fuerza", "days_per_week": 4}


def test_edit_program_saves_a_new_version(db_client: TestClient, conn: psycopg.Connection) -> None:
    user = create_user(db_client)  # 4 days, upper/lower
    old, day = first_day(db_client, user["id"])
    assert db_client.post("/sessions", json=session_body(user, old, day, "2026-12-01")).status_code == 201

    first_ids = [x["exercise_id"] for x in day["exercises"]]
    kept = first_ids[0]
    new_exercise = next(i for i in range(1, 43) if i not in first_ids)
    edited = [
        {
            "exercises": [
                {"exercise_id": new_exercise, "target_sets": 4, "target_reps": 6, "target_rpe": 8.5},
                {"exercise_id": kept, "target_sets": 2, "target_reps": 12, "target_rpe": None},
            ]
        },
        *[
            {
                "exercises": [
                    {k: x[k] for k in ("exercise_id", "target_sets", "target_reps", "target_rpe")}
                    for x in d["exercises"]
                ]
            }
            for d in old["days"][1:]
        ],
    ]
    response = db_client.put(f"/users/{user['id']}/program", json={"days": edited})
    assert response.status_code == 200, response.text
    new = response.json()
    assert new["id"] != old["id"] and new["version"] == 2
    assert new["split"] == "torso_pierna"  # same number of days: the split is kept
    assert new["next_day"] == 2  # continues after the session of day 1 of the old version
    d1 = new["days"][0]["exercises"]
    assert [(x["order"], x["exercise_id"]) for x in d1] == [(1, new_exercise), (2, kept)]
    assert (d1[0]["target_sets"], d1[0]["target_reps"], d1[0]["target_rpe"]) == (4, 6, 8.5)
    assert d1[1]["target_rpe"] is None and d1[1]["exercise_name"]
    assert new["days"][1:] == old["days"][1:]
    assert db_client.get(f"/users/{user['id']}/program").json() == new

    rows = conn.execute(
        "SELECT id, activo, fecha_fin FROM programa WHERE usuario_id = %s ORDER BY id", (user["id"],)
    ).fetchall()
    assert [(r["id"], r["activo"]) for r in rows] == [(old["id"], False), (new["id"], True)]
    assert rows[0]["fecha_fin"] is not None
    # The old session still points to the old version.
    sessions = db_client.get(f"/users/{user['id']}/sessions").json()
    assert sessions[0]["program_id"] == old["id"]

    # A session of the new version is accepted and moves next_day.
    later = session_body(user, new, new["days"][1], "2026-12-03")
    assert db_client.post("/sessions", json=later).status_code == 201
    assert db_client.get(f"/users/{user['id']}/program").json()["next_day"] == 3


def test_edit_program_changes_days(db_client: TestClient, conn: psycopg.Connection) -> None:
    user = create_user(db_client)  # 4 days
    response = db_client.put(f"/users/{user['id']}/program", json={"days": [_day(1, 13), _day(7, 20, 25)]})
    assert response.status_code == 200, response.text
    program = response.json()
    assert program["split"] == "otro" and [d["day"] for d in program["days"]] == [1, 2]
    assert db_client.get(f"/users/{user['id']}").json()["days_per_week"] == 2

    named = db_client.put(
        f"/users/{user['id']}/program", json={"split": "ppl", "days": [_day(1), _day(7), _day(13)]}
    ).json()
    assert named["split"] == "ppl" and named["version"] == 3
    assert (
        conn.execute(
            "SELECT count(*) AS n FROM programa WHERE usuario_id = %s AND activo", (user["id"],)
        ).fetchone()["n"]
        == 1
    )


def test_edit_program_errors(db_client: TestClient) -> None:
    user = create_user(db_client)
    url = f"/users/{user['id']}/program"
    assert db_client.put(url, json={"days": [_day(1), _day(999)]}).status_code == 404
    assert db_client.put("/users/999/program", json={"days": [_day(1), _day(2)]}).status_code == 404
    assert db_client.put(url, json={"days": [_day(1, 1), _day(2)]}).status_code == 422
    assert db_client.put(url, json={"days": [_day(1)]}).status_code == 422
    assert db_client.get(url).json()["version"] == 1  # nothing saved


def test_generate_program(db_client: TestClient) -> None:
    user = create_user(db_client)  # 4 days, upper/lower
    old = db_client.get(f"/users/{user['id']}/program").json()
    response = db_client.post(f"/users/{user['id']}/program", json={"days_per_week": 3, "split": "ppl"})
    assert response.status_code == 201, response.text
    new = response.json()
    assert new["split"] == "ppl" and len(new["days"]) == 3 and new["version"] == 2
    assert db_client.get(f"/users/{user['id']}").json()["days_per_week"] == 3

    default = db_client.post(f"/users/{user['id']}/program", json={"days_per_week": 5}).json()
    assert default["split"] == "weider" and default["version"] == 3
    # Asking again for the same split gives a new draw of exercises (new seed per version).
    again = db_client.post(f"/users/{user['id']}/program", json={"days_per_week": 4}).json()
    assert again["split"] == old["split"] and again["version"] == 4
    assert (
        db_client.post(
            f"/users/{user['id']}/program", json={"days_per_week": 3, "split": "weider"}
        ).status_code
        == 422
    )
    assert db_client.post("/users/999/program", json={"days_per_week": 3}).status_code == 404


def test_program_changes_need_the_token(db_client: TestClient) -> None:
    ana = register(db_client)
    url = f"/users/{ana['user_id']}/program"
    body = {"days": [_day(1), _day(2)]}
    assert db_client.put(url, json=body).status_code == 401
    assert db_client.post(url, json={"days_per_week": 3}).status_code == 401
    assert db_client.put(url, json=body, headers=bearer(ana["token"])).status_code == 200
    assert db_client.post(url, json={"days_per_week": 3}, headers=bearer(ana["token"])).status_code == 201
