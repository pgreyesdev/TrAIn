from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.features import (
    build_day_features,
    build_load_features,
    day_feature_columns,
    prepare_features,
    validate_columns,
)


def test_load_features_use_only_previous_performance() -> None:
    # The label belongs to session 102; its high performance must not become its own feature.
    labels = pd.DataFrame(
        [
            {
                "usuario_id": 1,
                "sesion_id": 102,
                "ejercicio_id": 1,
                "fecha": pd.Timestamp("2026-01-08"),
                "cambio_kg": 2.5,
                "carga_efectiva_anterior": 80.0,
            }
        ]
    )
    performance = pd.DataFrame(
        [
            {
                "usuario_id": 1,
                "sesion_id": 101,
                "ejercicio_id": 1,
                "fecha": pd.Timestamp("2026-01-01"),
                "carga_efectiva_top": 80.0,
                "reps_top": 8,
                "rpe_top": 8.0,
                "e1rm": 88.0,
                "reps_fallidas": 0,
            },
            {
                "usuario_id": 1,
                "sesion_id": 102,
                "ejercicio_id": 1,
                "fecha": pd.Timestamp("2026-01-08"),
                "carga_efectiva_top": 200.0,
                "reps_top": 10,
                "rpe_top": 10.0,
                "e1rm": 266.7,
                "reps_fallidas": 0,
            },
        ]
    )
    sessions = pd.DataFrame(
        [
            {
                "id": 102,
                "usuario_id": 1,
                "fecha": pd.Timestamp("2026-01-08"),
                "programa_id": 10,
                "dia_programa": 1,
                "sueno": 3,
                "cuerpo": 1,
                "energia": 2,
                "actividad_extra": 0,
                "dolor": False,
            }
        ]
    )
    daily_state = pd.DataFrame(
        [
            {
                "usuario_id": 1,
                "fecha": pd.Timestamp("2026-01-08"),
                "carga_aguda_7d": 400.0,
                "carga_cronica_28d": 300.0,
                "acwr": 1.33,
                "dias_desde_ultima": 1,
                "sesiones_consecutivas": 0,
            }
        ]
    )
    users = pd.DataFrame(
        [{"id": 1, "sexo": "H", "nivel": "intermedio", "objetivo": "fuerza"}]
    )
    exercises = pd.DataFrame(
        [
            {
                "id": 1,
                "patron_id": 1,
                "mecanica": "compuesto",
                "incremento_kg": 2.5,
                "tipo_carga": "externa",
            }
        ]
    )
    program_exercises = pd.DataFrame(
        [
            {
                "programa_id": 10,
                "dia": 1,
                "ejercicio_id": 1,
                "reps_obj": 8,
                "rpe_obj": 8.0,
                "series_obj": 3,
            }
        ]
    )

    # Assemble the feature row from tables shaped like the generated dataset.
    dataset = build_load_features(
        labels, performance, sessions, daily_state, users, exercises, program_exercises
    )

    # The previous session (101), rather than the target session (102), supplies the history.
    assert len(dataset) == 1
    assert dataset.loc[0, "e1rm_ant"] == 88.0
    assert dataset.loc[0, "carga_efectiva_top_ant"] == 80.0
    assert dataset.loc[0, "dias_mismo_ej"] == 7
    assert dataset.loc[0, "cambio_kg"] == 2.5


def test_day_features_exclude_same_day_session_load() -> None:
    # The daily label shares a date with a session whose load is only known afterward.
    labels = pd.DataFrame(
        [
            {
                "usuario_id": 1,
                "fecha": pd.Timestamp("2026-01-08"),
                "clase_estado": "entrenar",
                "fatiga": 20.0,
            }
        ]
    )
    daily_state = pd.DataFrame(
        [
            {
                "usuario_id": 1,
                "fecha": pd.Timestamp("2026-01-08"),
                "carga_sesion": 500.0,
                "carga_aguda_7d": 400.0,
                "carga_cronica_28d": 300.0,
                "acwr": 1.33,
                "dias_desde_ultima": 1,
                "sesiones_consecutivas": 0,
                "vol_pectoral": 2.0,
            }
        ]
    )
    sessions = pd.DataFrame(
        [
            {
                "id": 10,
                "usuario_id": 1,
                "fecha": pd.Timestamp("2026-01-08"),
                "sueno": 3,
                "cuerpo": 1,
                "energia": 2,
                "actividad_extra": 0,
                "dolor": False,
            }
        ]
    )
    users = pd.DataFrame(
        [
            {
                "id": 1,
                "sexo": "H",
                "nivel": "intermedio",
                "objetivo": "fuerza",
                "dias_semana": 4,
            }
        ]
    )

    # Assemble the day-level features from the state, questionnaire and user tables.
    dataset = build_day_features(labels, daily_state, sessions, users)

    # Keep pre-day indicators and the questionnaire, but never expose same-day load.
    assert "carga_sesion" not in dataset.columns
    assert dataset.loc[0, "carga_aguda_7d"] == 400.0
    assert dataset.loc[0, "sueno"] == 3
    assert day_feature_columns(dataset)[-1] == "vol_pectoral"


def test_validate_columns_reports_missing_columns() -> None:
    dataset = pd.DataFrame({"usuario_id": [1]})

    with pytest.raises(ValueError, match="faltan columnas necesarias: fecha, sueno"):
        validate_columns(dataset, ["sueno", "fecha"], context="sesion")


def test_prepare_features_uses_numeric_and_category_dtypes() -> None:
    dataset = pd.DataFrame(
        {
            "fatiga": [20.0, 40.0],
            "dolor": [False, True],
            "sexo": ["H", "M"],
        }
    )

    features = prepare_features(dataset, ["fatiga", "dolor", "sexo"])

    assert features["fatiga"].dtype == "float64"
    assert features["dolor"].dtype == "float64"
    assert isinstance(features["sexo"].dtype, pd.CategoricalDtype)


if __name__ == "__main__":
    raise SystemExit(pytest.main([str(Path(__file__))]))
