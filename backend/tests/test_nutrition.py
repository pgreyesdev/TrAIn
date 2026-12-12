"""Rules module (T22): hydration and macronutrients."""

from __future__ import annotations

import datetime as dt

import pytest

from app.rules import nutrition as n

TODAY = dt.date(2026, 12, 12)


def test_water_uses_weight_and_efsa_floor() -> None:
    assert n.water(80, "H", 60) == (2.8, 3.4)  # 35 ml/kg, + 0.6 l per hour of training
    assert n.water(50, "M", 90) == (2.0, 2.9)  # 1.75 l raised to the EFSA 2.0 l for women
    assert n.water(60, "H", None)[0] == 2.5  # EFSA 2.5 l for men
    assert n.water(60, None, None) == (2.2, 2.8)  # unknown sex: midpoint, 60 min by default


def test_full_plan_with_mifflin_st_jeor() -> None:
    data = n.NutritionInput(
        weight_kg=80,
        goal="hipertrofia",
        days_per_week=4,
        sex="H",
        height_cm=180,
        birth_date=dt.date(1996, 6, 1),
    )
    r = n.plan(data, TODAY)
    # BMR = 800 + 1125 - 150 + 5 = 1780; x 1.55 x 1.10 = 3034.9
    assert r.method == "mifflin_st_jeor" and r.energy_kcal == 3030
    assert (r.protein_g, r.protein_per_meal_g) == (144, 36)
    assert r.fat_g == 72  # 0.9 g/kg is above 20 % of energy (67 g)
    assert r.carbs_g == round((3034.9 - 144 * 4 - 72 * 9) / 4)
    assert r.water_pre_workout_ml == (400, 550)
    assert abs(r.protein_g * 4 + r.fat_g * 9 + r.carbs_g * 4 - r.energy_kcal) < 15


@pytest.mark.parametrize(
    ("goal", "g_per_kg"), [("perdida_grasa", 2.0), ("fuerza", 1.7), ("mantenimiento", 1.4)]
)
def test_protein_by_goal(goal: str, g_per_kg: float) -> None:
    assert n.plan(n.NutritionInput(weight_kg=70, goal=goal), TODAY).protein_g == round(70 * g_per_kg)


def test_fat_loss_deficit_is_moderate() -> None:
    base = dict(weight_kg=70, days_per_week=3, sex="M", height_cm=165, birth_date=dt.date(1990, 1, 1))
    keep = n.plan(n.NutritionInput(goal="mantenimiento", **base), TODAY).energy_kcal
    lose = n.plan(n.NutritionInput(goal="perdida_grasa", **base), TODAY).energy_kcal
    assert lose == pytest.approx(keep * 0.85, abs=10)


def test_without_height_only_weight_targets() -> None:
    r = n.plan(n.NutritionInput(weight_kg=70, goal="fuerza"), TODAY)
    assert r.method == "solo_peso" and r.energy_kcal is r.fat_g is r.carbs_g is None
    assert any("altura" in x for x in r.notes)


def test_age_and_unknown_sex() -> None:
    assert n.age_on(dt.date(2000, 12, 13), TODAY) == 25
    assert n.age_on(dt.date(2000, 12, 12), TODAY) == 26
    assert n.resting_energy(70, 170, 30, "otro") == pytest.approx(
        (n.resting_energy(70, 170, 30, "H") + n.resting_energy(70, 170, 30, "M")) / 2
    )


def test_endpoint(db_client) -> None:
    from tests.test_api import NEW_USER, create_user, first_day, session_body

    user = create_user(db_client)
    response = db_client.get(f"/users/{user['id']}/nutrition")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["weight_kg"] == 60 and body["goal"] == NEW_USER["goal"]
    assert body["method"] == "mifflin_st_jeor" and body["energy_kcal"] > 1500
    assert body["water_training_l"] == round(body["water_rest_l"] + 0.6, 1)
    assert body["disclaimer"].startswith("Pautas orientativas")

    program, day = first_day(db_client, user["id"])
    db_client.post("/sessions", json=session_body(user, program, day, "2026-11-30", duration_min=120))
    body = db_client.get(f"/users/{user['id']}/nutrition").json()
    assert body["water_training_l"] == round(body["water_rest_l"] + 1.2, 1)

    assert db_client.get("/users/999/nutrition").status_code == 404
