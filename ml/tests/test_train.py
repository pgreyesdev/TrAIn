from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.features import LOAD_FEATURE_COLUMNS
from ml.train import (
    CATEGORICAL_FEATURE_COLUMNS,
    LoadRegressor,
    load_load_regressor,
    print_training_report,
    recommend_load,
    save_load_regressor,
    train_load_regressor,
)


def load_training_data() -> pd.DataFrame:
    rows = []
    for user_id in range(1, 9):
        for session in range(5):
            row: dict[str, object] = {
                column: float(session + 1)
                for column in LOAD_FEATURE_COLUMNS
                if column not in {"sexo", "nivel", "objetivo", "mecanica"}
            }
            row.update(
                {
                    "sexo": "H" if user_id % 2 else "M",
                    "nivel": ("principiante", "intermedio", "avanzado")[user_id % 3],
                    "objetivo": ("fuerza", "hipertrofia")[user_id % 2],
                    "mecanica": "compuesto" if session % 2 else "aislamiento",
                    "incremento_kg": 2.5,
                    "usuario_id": user_id,
                    "cambio_kg": 2.5 if session == 0 else 0.0,
                }
            )
            rows.append(row)
    return pd.DataFrame(rows)


class ConstantEstimator:
    def __init__(self, value: float) -> None:
        self.value = value

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        return np.full(len(features), self.value)


def test_training_evaluates_unseen_users_and_saves_artifact(tmp_path: Path) -> None:
    model = train_load_regressor(load_training_data(), random_state=7)

    assert model.metrics["fit_users"] + model.metrics["test_users"] == 8
    assert model.metrics["test_rows"] > 0
    assert isinstance(model.metrics["mae_model_kg"], float)
    assert model.metrics["formula_rows"] > 0

    artifact = tmp_path / "load-regressor.joblib"
    save_load_regressor(model, artifact)
    restored = load_load_regressor(artifact)
    assert restored.metrics == model.metrics
    assert restored.estimator.predict(
        pd.DataFrame(
            [
                {
                    column: (
                        "H"
                        if column == "sexo"
                        else "principiante"
                        if column == "nivel"
                        else "fuerza"
                        if column == "objetivo"
                        else "compuesto"
                        if column == "mecanica"
                        else 1.0
                    )
                    for column in LOAD_FEATURE_COLUMNS
                }
            ]
        )
    ).shape == (1,)


def test_training_report_explains_metrics_and_small_sample(capsys) -> None:
    metrics = {
        "training_rows": 7_646,
        "training_users": 10,
        "fit_rows": 6_000,
        "fit_users": 8,
        "test_rows": 1_646,
        "test_users": 2,
        "mae_repeat_kg": 1.52,
        "mae_formula_kg": 0.90,
        "formula_rows": 1_600,
        "mae_model_kg": 0.54,
        "improvement_vs_repeat": 1 - 0.54 / 1.52,
        "meets_load_target": True,
        "algorithm": "random_forest",
        "validation_mae_random_forest_kg": 0.60,
        "validation_mae_hist_gradient_boosting_kg": 0.62,
    }

    print_training_report(metrics, "ml/artifacts/load_regressor.joblib")

    output = capsys.readouterr().out
    assert "Evaluación en usuarios no vistos: 1,646 ejemplos · 2 usuarios" in output
    assert "MAE = error medio del cambio predicho (kg); menor es mejor." in output
    assert "Repetir carga (cambio 0): 1.52 kg" in output
    assert "Fórmula e1RM (n=1,600): 0.90 kg" in output
    assert "Random Forest: 0.54 kg" in output
    assert "Random Forest 0.60 kg, HistGradientBoosting 0.62 kg" in output
    assert "Elegido: Random Forest" in output
    assert "Mejora vs. repetir: +0.98 kg de MAE (64.5%)" in output
    assert "Objetivo (MAE <= 1 kg y mejora >= 40 %)" in output
    assert "CUMPLIDO" in output
    assert "solo 2 usuarios evaluados; resultado preliminar" in output
    assert "datos sintéticos" in output
    assert "Artefacto: ml/artifacts/load_regressor.joblib" in output


def test_recommendation_rounds_and_applies_safety_cap() -> None:
    model = LoadRegressor(
        estimator=ConstantEstimator(10.0),  # type: ignore[arg-type]
        feature_columns=tuple(LOAD_FEATURE_COLUMNS),
        categorical_columns=CATEGORICAL_FEATURE_COLUMNS,
        metrics={},
        random_state=0,
    )
    features = {
        column: (
            "H"
            if column == "sexo"
            else "principiante"
            if column == "nivel"
            else "fuerza"
            if column == "objetivo"
            else "compuesto"
            if column == "mecanica"
            else 1.0
        )
        for column in LOAD_FEATURE_COLUMNS
    }

    result = recommend_load(
        model,
        features,
        previous_effective_load_kg=80.0,
        increment_kg=2.5,
        lower_body=False,
    )

    assert result.suggested_load_kg == 82.5
    assert result.change_kg == 2.5
    assert result.capped is True


def test_weighted_bodyweight_rounding_does_not_exceed_safety_cap() -> None:
    model = LoadRegressor(
        estimator=ConstantEstimator(2.5),  # type: ignore[arg-type]
        feature_columns=tuple(LOAD_FEATURE_COLUMNS),
        categorical_columns=CATEGORICAL_FEATURE_COLUMNS,
        metrics={},
        random_state=0,
    )
    features = {
        column: (
            "H"
            if column == "sexo"
            else "principiante"
            if column == "nivel"
            else "fuerza"
            if column == "objetivo"
            else "compuesto"
            if column == "mecanica"
            else 1.0
        )
        for column in LOAD_FEATURE_COLUMNS
    }

    result = recommend_load(
        model,
        features,
        previous_effective_load_kg=80.0,
        increment_kg=2.5,
        lower_body=False,
        load_type="corporal_lastre",
        current_body_weight_kg=71.0,
    )

    assert result.suggested_load_kg == 10.0
    assert result.suggested_effective_load_kg == 81.0
    assert result.suggested_effective_load_kg <= 82.5
    assert result.capped is True
