from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.day_models import (
    STATUS_CLASSES,
    load_fatigue_regressor,
    load_status_classifier,
    predict_day,
    save_fatigue_regressor,
    save_status_classifier,
    train_fatigue_regressor,
    train_status_classifier,
)
from ml.features import QUESTIONNAIRE_COLUMNS


def day_training_data(users: int = 10, days: int = 30) -> pd.DataFrame:
    """Days whose label follows the questionnaire, so the model can learn it."""
    rng = np.random.default_rng(0)
    rows = []
    for user_id in range(1, users + 1):
        for day in range(days):
            sleep = int(rng.integers(1, 4))
            rows.append(
                {
                    "usuario_id": user_id,
                    "fecha": pd.Timestamp("2026-01-01") + pd.Timedelta(days=day),
                    "clase_estado": STATUS_CLASSES[3 - sleep],
                    "fatiga": float(100 - 30 * sleep),
                    "carga_aguda_7d": float(rng.normal(500, 50)),
                    "carga_cronica_28d": 500.0,
                    "acwr": 1.0,
                    "dias_desde_ultima": float(day % 3),
                    "sesiones_consecutivas": float(day % 4),
                    "vol_pectoral": float(rng.integers(0, 10)),
                    "sueno": sleep,
                    "cuerpo": 2,
                    "energia": 2,
                    "actividad_extra": 0,
                    "dolor": 1,
                    "sexo": "H" if user_id % 2 else "M",
                    "nivel": "intermedio",
                    "objetivo": "fuerza",
                    "dias_semana": 4,
                    "fatiga_series_ewm": float(rng.normal(10, 2)),
                    "fatiga_muscular_max_ewm": float(rng.normal(6, 2)),
                    "deporte_ewm": 0.0,
                    "fatiga_estimada": float(rng.normal(30, 5)),
                    "sueno_medio_previo": 2.0,
                    "energia_media_previa": 2.5,
                    "tasa_deporte_previa": 0.0,
                }
            )
    return pd.DataFrame(rows)


def test_status_and_fatigue_learn_and_round_trip(tmp_path: Path) -> None:
    data = day_training_data()
    status = train_status_classifier(data, random_state=1)
    fatigue = train_fatigue_regressor(data, random_state=1)

    assert status.metrics["fit_users"] + status.metrics["test_users"] == 10
    assert status.metrics["algorithm"] in {"random_forest", "hist_gradient_boosting"}
    assert set(status.metrics) >= {
        "validation_f1_random_forest",
        "validation_f1_hist_gradient_boosting",
    }
    assert status.metrics["f1_macro_model"] > status.metrics["f1_macro_majority"]
    assert fatigue.metrics["mae_model"] < fatigue.metrics["mae_mean"]
    assert "vol_pectoral" in status.feature_columns
    assert "fatiga_estimada" in status.feature_columns
    assert set(status.metrics) >= {"f1_entrenar", "f1_suave", "f1_descansar"}

    save_status_classifier(status, tmp_path / "status.joblib")
    save_fatigue_regressor(fatigue, tmp_path / "fatigue.joblib")
    status = load_status_classifier(tmp_path / "status.joblib")
    fatigue = load_fatigue_regressor(tmp_path / "fatigue.joblib")

    day = data.iloc[[0]].drop(columns=["clase_estado", "fatiga"])
    result = predict_day(status, fatigue, day)
    assert result.status in STATUS_CLASSES
    assert set(result.probabilities) == set(STATUS_CLASSES)
    assert sum(result.probabilities.values()) == pytest.approx(1.0)
    assert 0.0 <= result.fatigue <= 100.0


def test_report_separates_questionnaire_days() -> None:
    data = day_training_data()
    without = data["fecha"].dt.day % 2 == 0
    data.loc[without, list(QUESTIONNAIRE_COLUMNS)] = np.nan

    status = train_status_classifier(data, random_state=1)

    assert 0 < status.metrics["questionnaire_test_rows"] < status.metrics["test_rows"]
    assert status.metrics["f1_macro_questionnaire"] is not None


def test_status_rejects_unknown_classes() -> None:
    data = day_training_data()
    data.loc[0, "clase_estado"] = "entrenar_fuerte"

    with pytest.raises(ValueError, match="clases desconocidas"):
        train_status_classifier(data)


def test_custom_feature_columns_and_no_refit() -> None:
    data = day_training_data()
    columns = ["sueno", "cuerpo", "energia", "sexo"]

    status = train_status_classifier(
        data, random_state=1, feature_columns=columns, refit=False
    )

    assert status.feature_columns == tuple(columns)
    # Without refit the estimator is the one fitted on the training users only.
    assert status.estimator.n_features_in_ == len(columns)
