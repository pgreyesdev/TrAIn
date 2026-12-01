from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.features import (
    HISTORY_FEATURE_COLUMNS,
    build_day_features,
    build_history_features,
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
    dataset = build_day_features(
        labels, daily_state, sessions, users, *_history_tables()[1:]
    )

    # Keep pre-day indicators and the questionnaire, but never expose same-day load.
    assert "carga_sesion" not in dataset.columns
    assert dataset.loc[0, "carga_aguda_7d"] == 400.0
    assert dataset.loc[0, "sueno"] == 3
    columns = day_feature_columns(dataset)
    assert "vol_pectoral" in columns
    assert columns[-len(HISTORY_FEATURE_COLUMNS) :] == HISTORY_FEATURE_COLUMNS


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


def _history_tables() -> tuple[pd.DataFrame, ...]:
    """Two sessions of one user (days 1 and 4) and a catalog of one exercise."""
    sessions = pd.DataFrame(
        {
            "id": [1, 2],
            "usuario_id": [1, 1],
            "fecha": pd.to_datetime(["2026-01-01", "2026-01-04"]),
            "sueno": pd.array([3, 1], dtype="Int16"),
            "energia": pd.array([3, pd.NA], dtype="Int16"),
            "actividad_extra": pd.array([0, 2], dtype="Int16"),
        }
    )
    series = pd.DataFrame(
        {
            "sesion_id": [1, 1, 1, 2],
            "ejercicio_id": [1, 1, 1, 1],
            "tipo": ["calentamiento", "efectiva", "efectiva", "efectiva"],
            "rpe": [None, 10.0, 5.0, 10.0],
        }
    )
    exercises = pd.DataFrame({"id": [1], "factor_fatiga": [1.0]})
    exercise_muscles = pd.DataFrame(
        {"ejercicio_id": [1, 1], "musculo_id": [1, 2], "factor": [1.0, 0.5]}
    )
    return sessions, series, exercises, exercise_muscles


def test_history_features_decay_and_use_only_earlier_days() -> None:
    sessions, series, exercises, exercise_muscles = _history_tables()
    days = pd.DataFrame(
        {"usuario_id": 1, "fecha": pd.date_range("2026-01-01", periods=5)}
    )

    history = build_history_features(
        days, sessions, series, exercises, exercise_muscles
    )

    decay = np.exp(-1 / 4.5)
    # Day 1 sees nothing yet; session 1 (efforts 1.0 + 0.4) counts from day 2.
    assert history["fatiga_series_ewm"].iloc[0] == 0.0
    assert history["fatiga_series_ewm"].iloc[1] == pytest.approx(1.4 * decay)
    assert history["fatiga_series_ewm"].iloc[3] == pytest.approx(1.4 * decay**3)
    # Session 2 (day 4) only counts from day 5.
    assert history["fatiga_series_ewm"].iloc[4] == pytest.approx(
        1.4 * decay**4 + 1.0 * decay
    )
    # Hard sport declared on day 4 is placed on day 3, so it is known on day 4.
    assert history["deporte_ewm"].iloc[2] == 0.0
    assert history["deporte_ewm"].iloc[3] == pytest.approx(7.0 * decay)
    # Questionnaire habits use earlier days only.
    assert np.isnan(history["sueno_medio_previo"].iloc[0])
    assert history["sueno_medio_previo"].iloc[3] == 3.0
    assert history["sueno_medio_previo"].iloc[4] == 2.0
    assert history["energia_media_previa"].iloc[4] == 3.0
    assert history["tasa_deporte_previa"].iloc[4] == 0.5
    assert history["fatiga_estimada"].between(0, 100).all()


def test_history_features_for_one_day_match_the_full_grid() -> None:
    # The backend asks for today only; the result must match the training grid.
    sessions, series, exercises, exercise_muscles = _history_tables()
    days = pd.DataFrame(
        {"usuario_id": 1, "fecha": pd.date_range("2026-01-01", periods=8)}
    )
    full = build_history_features(days, sessions, series, exercises, exercise_muscles)

    today = build_history_features(
        days.iloc[[6]], sessions, series, exercises, exercise_muscles
    )

    pd.testing.assert_frame_equal(
        today[HISTORY_FEATURE_COLUMNS].reset_index(drop=True),
        full[HISTORY_FEATURE_COLUMNS].iloc[[6]].reset_index(drop=True),
    )
