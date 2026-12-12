"""Hydration and macronutrients from weight, goal and activity (T22, optional module).

Pure functions with the same guidelines as the agent's knowledge base
(``app/agent/knowledge/hidratacion_nutricion.md``):

- Water: ~35 ml per kg and day, never below the EFSA adequate intake (2.0 l women,
  2.5 l men, total water including food), plus the sweat of the session on training
  days (ACSM: about 0.4-0.8 l per hour; 0.6 l/h is used). Before training, 5-7 ml/kg.
- Energy: Mifflin-St Jeor resting energy x an activity factor from the days per week,
  adjusted by goal (-15 % fat loss, +10 % hypertrophy, +5 % strength). Needs height,
  age and weight; without height or birth date only weight-based targets are given.
- Protein 1.4-2.0 g/kg (ISSN) by goal, in 4 meals; fat 0.9 g/kg (at least 20 % of
  energy); carbohydrates, the remaining energy.

They are general guidelines for healthy adults, never a diet: the API always returns a
disclaimer that sends special cases to a dietitian-nutritionist or a doctor.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

WATER_ML_PER_KG = 35
EFSA_WATER_L = {"H": 2.5, "M": 2.0}
SWEAT_L_PER_HOUR = 0.6
PRE_WORKOUT_ML_PER_KG = (5, 7)
MEALS_PER_DAY = 4
FAT_G_PER_KG = 0.9
PROTEIN_G_PER_KG = {"perdida_grasa": 2.0, "hipertrofia": 1.8, "fuerza": 1.7, "mantenimiento": 1.4}
GOAL_ENERGY_FACTOR = {"perdida_grasa": 0.85, "hipertrofia": 1.10, "fuerza": 1.05, "mantenimiento": 1.0}
ACTIVITY_FACTOR = {2: 1.375, 3: 1.45, 4: 1.55, 5: 1.65, 6: 1.725}

DISCLAIMER = (
    "Pautas orientativas para adultos sanos, no una dieta. Si tienes alguna enfermedad, alergias, "
    "estás embarazada o quieres un cambio de peso importante, consulta a un dietista-nutricionista "
    "o a tu médico."
)


@dataclass(frozen=True)
class NutritionInput:
    weight_kg: float
    goal: str
    days_per_week: int | None = None
    sex: str | None = None
    height_cm: float | None = None
    birth_date: dt.date | None = None
    session_minutes: float | None = None


@dataclass(frozen=True)
class NutritionResult:
    water_rest_l: float
    water_training_l: float
    water_pre_workout_ml: tuple[int, int]
    protein_g: int
    protein_per_meal_g: int
    energy_kcal: int | None
    fat_g: int | None
    carbs_g: int | None
    method: str
    notes: list[str] = field(default_factory=list)


def age_on(birth: dt.date, today: dt.date) -> int:
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def resting_energy(weight_kg: float, height_cm: float, age: int, sex: str | None) -> float:
    """Mifflin-St Jeor. Sex 'otro' or unknown: midpoint of the male (+5) and female (-161) terms."""
    offset = {"H": 5.0, "M": -161.0}.get(sex or "", -78.0)
    return 10 * weight_kg + 6.25 * height_cm - 5 * age + offset


def water(weight_kg: float, sex: str | None, session_minutes: float | None) -> tuple[float, float]:
    floor = EFSA_WATER_L.get(sex or "", sum(EFSA_WATER_L.values()) / 2)
    rest = round(max(weight_kg * WATER_ML_PER_KG / 1000, floor), 1)
    minutes = session_minutes if session_minutes and session_minutes > 0 else 60
    return rest, round(rest + SWEAT_L_PER_HOUR * minutes / 60, 1)


def plan(data: NutritionInput, today: dt.date | None = None) -> NutritionResult:
    today = today or dt.date.today()
    w = data.weight_kg
    rest_l, training_l = water(w, data.sex, data.session_minutes)
    protein = PROTEIN_G_PER_KG.get(data.goal, 1.6) * w
    notes = [
        "Bebe a lo largo del día y a sorbos durante el entrenamiento; "
        "la orina amarillo pálido indica buena hidratación.",
        f"Reparte la proteína en {MEALS_PER_DAY} comidas "
        "(huevos, lácteos, carne, pescado, legumbres o tofu).",
    ]
    energy = fat = carbs = None
    method = "solo_peso"
    if data.height_cm and data.birth_date:
        age = age_on(data.birth_date, today)
        factor = ACTIVITY_FACTOR.get(min(max(data.days_per_week or 3, 2), 6), 1.45)
        bmr = resting_energy(w, data.height_cm, age, data.sex)
        energy = bmr * factor * GOAL_ENERGY_FACTOR.get(data.goal, 1.0)
        energy = max(energy, bmr * 1.1)  # never a very aggressive deficit
        fat = max(FAT_G_PER_KG * w, 0.20 * energy / 9)
        carbs = max((energy - protein * 4 - fat * 9) / 4, 0)
        method = "mifflin_st_jeor"
    else:
        notes.append(
            "Añade tu altura y fecha de nacimiento al perfil para estimar calorías, grasas e hidratos."
        )
    if data.goal == "perdida_grasa":
        notes.append("Para perder grasa, un déficit moderado con proteína alta ayuda a conservar el músculo.")
    elif data.goal in ("hipertrofia", "fuerza"):
        notes.append(
            "Una comida con hidratos y algo de proteína 1-3 horas antes de entrenar ayuda a rendir mejor."
        )
    lo, hi = PRE_WORKOUT_ML_PER_KG
    return NutritionResult(
        water_rest_l=rest_l,
        water_training_l=training_l,
        water_pre_workout_ml=(round(lo * w / 50) * 50, round(hi * w / 50) * 50),
        protein_g=round(protein),
        protein_per_meal_g=round(protein / MEALS_PER_DAY),
        energy_kcal=None if energy is None else int(round(energy / 10) * 10),
        fat_g=None if fat is None else round(fat),
        carbs_g=None if carbs is None else round(carbs),
        method=method,
        notes=notes,
    )
