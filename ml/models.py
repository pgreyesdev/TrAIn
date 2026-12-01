"""Persistable model artifacts of the TrAIn AI engine.

These classes live in their own importable module on purpose: ``joblib``
stores the class's module path. Defining them in ``ml/train.py`` and running
``python -m ml.train`` saved them as ``__main__.LoadRegressor``, and the
backend could not load the artifact.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

import joblib
import sklearn

MODEL_FORMAT_VERSION = 2

Metrics = dict[str, float | int | bool | str | None]


@dataclass
class TrainedModel:
    """A fitted pipeline plus the schema and metrics needed to use it."""

    estimator: Any
    feature_columns: tuple[str, ...]
    categorical_columns: tuple[str, ...]
    metrics: Metrics
    random_state: int
    algorithm: str = "random_forest"
    format_version: int = MODEL_FORMAT_VERSION
    sklearn_version: str = field(default_factory=lambda: sklearn.__version__)


@dataclass
class LoadRegressor(TrainedModel):
    """Predicts ``cambio_kg`` (change of effective load) for one exercise."""


@dataclass
class DayStatusClassifier(TrainedModel):
    """Predicts ``entrenar`` / ``suave`` / ``descansar`` at the start of a day."""


@dataclass
class FatigueRegressor(TrainedModel):
    """Predicts fatigue on a 0-100 scale at the start of a day."""


@dataclass(frozen=True)
class LoadRecommendation:
    """A model prediction after rounding and applying the shared safety cap."""

    change_kg: float
    suggested_load_kg: float
    suggested_effective_load_kg: float
    capped: bool


@dataclass(frozen=True)
class DayPrediction:
    """Daily status with class probabilities, and fatigue clipped to 0-100."""

    status: str
    probabilities: dict[str, float]
    fatigue: float


ModelT = TypeVar("ModelT", bound=TrainedModel)


def save_model(model: TrainedModel, path: str | Path) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, output, compress=3)


def load_model(path: str | Path, expected: type[ModelT]) -> ModelT:
    model = joblib.load(path)
    if not isinstance(model, expected):
        raise TypeError(f"Artefacto incompatible: {path}")
    if model.format_version != MODEL_FORMAT_VERSION:
        raise ValueError(f"Versión de artefacto no compatible: {model.format_version}")
    return model
