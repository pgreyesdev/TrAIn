"""Model artifacts and the prediction helpers the backend relies on (T15).

Fast unit tests with stub estimators: no dataset is generated and nothing is trained.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import joblib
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
)
from ml.evaluate import _es, _fmt, build_report
from ml.features import LOAD_FEATURE_COLUMNS
from ml.models import (
    MODEL_FORMAT_VERSION,
    DayStatusClassifier,
    FatigueRegressor,
    LoadRegressor,
)
from ml.train import (
    CATEGORICAL_FEATURE_COLUMNS,
    load_load_regressor,
    recommend_load,
    save_load_regressor,
)


class ConstantRegressor:
    def __init__(self, value: float) -> None:
        self.value = value

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        return np.full(len(features), self.value)


class FixedClassifier:
    classes_ = np.array(["descansar", "entrenar", "suave"])

    def __init__(self, probabilities: list[float]) -> None:
        self.probabilities = probabilities

    def predict_proba(self, features: pd.DataFrame) -> np.ndarray:
        return np.tile(self.probabilities, (len(features), 1))


def load_model(change_kg: float) -> LoadRegressor:
    return LoadRegressor(
        estimator=ConstantRegressor(change_kg),
        feature_columns=tuple(LOAD_FEATURE_COLUMNS),
        categorical_columns=CATEGORICAL_FEATURE_COLUMNS,
        metrics={},
        random_state=0,
    )


def load_features() -> dict[str, object]:
    categories = {
        "sexo": "H",
        "nivel": "intermedio",
        "objetivo": "fuerza",
        "mecanica": "compuesto",
    }
    return {c: categories.get(c, 1.0) for c in LOAD_FEATURE_COLUMNS}


def day_models(
    fatigue: float, probabilities: list[float]
) -> tuple[DayStatusClassifier, FatigueRegressor]:
    common = {"feature_columns": ("acwr", "nivel"), "categorical_columns": ("nivel",), "metrics": {},
              "random_state": 0}  # fmt: skip
    return (
        DayStatusClassifier(estimator=FixedClassifier(probabilities), **common),
        FatigueRegressor(estimator=ConstantRegressor(fatigue), **common),
    )


# --- Artifacts -----------------------------------------------------------------


def test_artifacts_round_trip_with_version_info(tmp_path: Path) -> None:
    model = load_model(2.5)
    save_load_regressor(model, tmp_path / "sub" / "load.joblib")  # creates the folder
    loaded = load_load_regressor(tmp_path / "sub" / "load.joblib")
    assert loaded.feature_columns == model.feature_columns
    assert loaded.format_version == MODEL_FORMAT_VERSION and loaded.sklearn_version

    status, fatigue = day_models(40.0, [0.1, 0.7, 0.2])
    save_status_classifier(status, tmp_path / "status.joblib")
    save_fatigue_regressor(fatigue, tmp_path / "fatigue.joblib")
    assert load_status_classifier(tmp_path / "status.joblib").categorical_columns == (
        "nivel",
    )
    assert load_fatigue_regressor(tmp_path / "fatigue.joblib").feature_columns == (
        "acwr",
        "nivel",
    )


def test_loading_the_wrong_artifact_fails(tmp_path: Path) -> None:
    """Swapped files (e.g. the status model where the load model goes) are rejected."""
    status, _ = day_models(40.0, [0.1, 0.7, 0.2])
    save_status_classifier(status, tmp_path / "status.joblib")
    with pytest.raises(TypeError, match="Artefacto incompatible"):
        load_load_regressor(tmp_path / "status.joblib")
    with pytest.raises(TypeError, match="Artefacto incompatible"):
        load_fatigue_regressor(tmp_path / "status.joblib")
    joblib.dump({"not": "a model"}, tmp_path / "dict.joblib")
    with pytest.raises(TypeError):
        load_status_classifier(tmp_path / "dict.joblib")


def test_old_artifact_format_is_rejected(tmp_path: Path) -> None:
    old = replace(load_model(0.0), format_version=MODEL_FORMAT_VERSION - 1)
    joblib.dump(old, tmp_path / "old.joblib")
    with pytest.raises(ValueError, match="Versión de artefacto no compatible"):
        load_load_regressor(tmp_path / "old.joblib")


# --- recommend_load --------------------------------------------------------------


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"load_type": "asistida"}, "Tipo de carga no soportado"),
        ({"previous_effective_load_kg": -1.0}, "previous_effective_load_kg"),
        ({"previous_effective_load_kg": float("nan")}, "previous_effective_load_kg"),
        ({"increment_kg": 0.0}, "increment_kg"),
        ({"increment_kg": float("inf")}, "increment_kg"),
        ({"load_type": "corporal_lastre"}, "current_body_weight_kg"),
        (
            {"load_type": "corporal_lastre", "current_body_weight_kg": 0.0},
            "peso corporal",
        ),
    ],
)
def test_recommend_load_rejects_bad_inputs(options: dict, message: str) -> None:
    kwargs = {
        "previous_effective_load_kg": 80.0,
        "increment_kg": 2.5,
        "lower_body": False,
    } | options
    with pytest.raises(ValueError, match=message):
        recommend_load(load_model(2.5), load_features(), **kwargs)


def test_recommend_load_needs_exactly_one_row() -> None:
    rows = pd.DataFrame([load_features(), load_features()])
    with pytest.raises(ValueError, match="exactamente una fila"):
        recommend_load(
            load_model(2.5),
            rows,
            previous_effective_load_kg=80,
            increment_kg=2.5,
            lower_body=False,
        )


def test_missing_feature_column_is_reported() -> None:
    features = load_features()
    missing = LOAD_FEATURE_COLUMNS[0]
    del features[missing]
    with pytest.raises(ValueError, match=f"faltan variables: {missing}"):
        recommend_load(
            load_model(0),
            features,
            previous_effective_load_kg=80,
            increment_kg=2.5,
            lower_body=False,
        )


@pytest.mark.parametrize(
    ("change", "previous", "increment", "lower_body", "expected_change", "capped"),
    [
        (0.0, 80.0, 2.5, False, 0.0, False),  # repeat
        (1.1, 80.0, 2.5, False, 0.0, False),  # rounds to the nearest increment
        (1.3, 80.0, 2.5, False, 2.5, False),
        (-4.0, 80.0, 2.5, False, -5.0, False),  # decreases are never capped
        (20.0, 100.0, 2.5, False, 2.5, True),  # upper body: at most +2.5 kg
        (20.0, 100.0, 2.5, True, 5.0, True),  # lower body: at most +5 kg (= 5 %)
        (20.0, 200.0, 2.5, True, 5.0, True),  # lower body: +5 kg although 5 % is 10 kg
        (20.0, 20.0, 1.0, False, 1.0, True),  # 5 % of 20 kg, at least one increment
    ],
)
def test_recommend_load_rounding_and_safety_cap(
    change: float,
    previous: float,
    increment: float,
    lower_body: bool,
    expected_change: float,
    capped: bool,
) -> None:
    result = recommend_load(
        load_model(change),
        load_features(),
        previous_effective_load_kg=previous,
        increment_kg=increment,
        lower_body=lower_body,
    )
    assert result.change_kg == pytest.approx(expected_change)
    assert result.suggested_load_kg == pytest.approx(previous + expected_change)
    assert result.capped is capped
    assert result.suggested_load_kg / increment == pytest.approx(
        round(result.suggested_load_kg / increment)
    )


def test_recommend_load_never_suggests_less_than_the_minimum() -> None:
    external = recommend_load(
        load_model(-50.0),
        load_features(),
        previous_effective_load_kg=10.0,
        increment_kg=2.5,
        lower_body=False,
    )
    assert external.suggested_load_kg == 2.5  # one increment, never 0 kg or negative
    weighted = recommend_load(
        load_model(-50.0),
        load_features(),
        previous_effective_load_kg=80.0,
        increment_kg=2.5,
        lower_body=False,
        load_type="corporal_lastre",
        current_body_weight_kg=75.0,
    )
    assert weighted.suggested_load_kg == 0.0  # no added weight, never negative
    assert weighted.suggested_effective_load_kg == 75.0


# --- predict_day -----------------------------------------------------------------


def test_predict_day_returns_argmax_and_probabilities() -> None:
    status, fatigue = day_models(42.0, [0.1, 0.3, 0.6])
    prediction = predict_day(status, fatigue, {"acwr": 1.1, "nivel": "intermedio"})
    assert prediction.status == "suave"
    assert prediction.probabilities == {"descansar": 0.1, "entrenar": 0.3, "suave": 0.6}
    assert set(prediction.probabilities) == set(STATUS_CLASSES)
    assert prediction.fatigue == 42.0


@pytest.mark.parametrize(
    ("raw", "clipped"), [(-12.0, 0.0), (140.0, 100.0), (55.5, 55.5)]
)
def test_predict_day_clips_fatigue_to_0_100(raw: float, clipped: float) -> None:
    status, fatigue = day_models(raw, [0.2, 0.5, 0.3])
    assert predict_day(status, fatigue, {"acwr": 1.0, "nivel": None}).fatigue == clipped


def test_predict_day_needs_exactly_one_row() -> None:
    status, fatigue = day_models(40.0, [0.2, 0.5, 0.3])
    with pytest.raises(ValueError, match="exactamente una fila"):
        predict_day(
            status,
            fatigue,
            pd.DataFrame({"acwr": [1.0, 1.2], "nivel": ["intermedio"] * 2}),
        )


# --- Evaluation report -------------------------------------------------------------


def test_spanish_number_format() -> None:
    assert _es(1234.5, 1) == "1.234,5"
    assert _es(0.654, 2) == "0,65"
    assert _es(10000) == "10.000"
    assert _fmt([{"x": 1.0}, {"x": 3.0}], "x") == "2,00 ± 1,00"
    assert _fmt([{"x": 0.5}], "x", unit=" kg") == "0,50 kg"
    assert _fmt([{"x": None}], "x") == "—"


def test_report_verdicts_follow_the_targets() -> None:
    good = {
        "seeds": [0],
        "users": 1000,
        "load": [{"algorithm": "random_forest", "test_users": 200, "mae_repeat_kg": 1.8,
                  "mae_formula_kg": 1.2, "mae_model_kg": 0.7, "improvement_vs_repeat": 0.6,
                  "latency_ms": 5.0}],
        "fatigue": [{"algorithm": "hist_gradient_boosting", "test_users": 200, "test_rows": 9000,
                     "mae_mean": 10.0, "mae_formula": 8.0, "mae_model": 5.0, "latency_ms": 5.0}],
    }  # fmt: skip
    text = build_report(good)
    assert "1.000 usuarios" in text
    # Load, fatigue and latency targets met.
    assert "**cumplido**" in text and "no cumplido" not in text

    bad = good | {
        "load": [good["load"][0] | {"mae_model_kg": 1.5, "improvement_vs_repeat": 0.17}]
    }
    assert "**no cumplido**" in build_report(bad)
