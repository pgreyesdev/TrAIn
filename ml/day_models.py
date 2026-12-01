"""Daily-status classifier and fatigue regressor (T11).

Both models describe the state at the *start* of a day: ``estado_diario``
holds data up to the previous day (its same-day ``carga_sesion`` is dropped in
:func:`ml.features.build_day_features`) plus that morning's questionnaire.

The questionnaire only exists on days when the user opened the app to train,
so most rows have it missing. In the simulated data the class mix is the same
with and without a questionnaire, so its absence does not reveal the label;
the report still gives F1 on questionnaire days separately because the app
always asks it before recommending.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score, mean_absolute_error
from sklearn.pipeline import Pipeline

from ml.estimators import (
    ALGORITHM_LABELS,
    Algorithm,
    fit_estimator,
    model_matrix,
    select_candidate,
    split_by_users,
)
from ml.features import (
    DAY_TARGET,
    FATIGUE_TARGET,
    QUESTIONNAIRE_COLUMNS,
    day_dataset,
    day_feature_columns,
)
from ml.models import (
    DayPrediction,
    DayStatusClassifier,
    FatigueRegressor,
    Metrics,
    load_model,
    save_model,
)
from ml.report import print_candidates, print_footer, print_target

__all__ = [
    "STATUS_CLASSES",
    "day_dataset",
    "load_fatigue_regressor",
    "load_status_classifier",
    "predict_day",
    "print_fatigue_report",
    "print_status_report",
    "save_fatigue_regressor",
    "save_status_classifier",
    "train_fatigue_regressor",
    "train_status_classifier",
]

STATUS_CLASSES = ("entrenar", "suave", "descansar")
DAY_CATEGORICAL_COLUMNS = ("sexo", "nivel", "objetivo")
FATIGUE_RANGE = (0.0, 100.0)

# Success criteria from CLAUDE.md.
STATUS_F1_TARGET = 0.65
STATUS_F1_QUESTIONNAIRE_TARGET = 0.70
FATIGUE_MAE_TARGET = 6.0


def _validate_day_dataset(
    dataset: pd.DataFrame, target: str, feature_columns: Sequence[str]
) -> pd.DataFrame:
    required = {*feature_columns, target, "usuario_id"}
    missing = sorted(required.difference(dataset.columns))
    if missing:
        raise ValueError(f"Dataset diario: faltan columnas: {', '.join(missing)}")
    usable = dataset.dropna(subset=[target, "usuario_id"]).copy()
    if usable.empty:
        raise ValueError("Dataset diario: no hay filas utilizables.")
    if target == DAY_TARGET:
        unknown = set(usable[target].astype(str)).difference(STATUS_CLASSES)
        if unknown:
            raise ValueError(
                f"Dataset diario: clases desconocidas: {', '.join(sorted(unknown))}"
            )
    if usable["usuario_id"].nunique() < 2:
        raise ValueError("El entrenamiento requiere al menos dos usuarios.")
    return usable


def _has_questionnaire(dataset: pd.DataFrame) -> np.ndarray:
    return dataset[list(QUESTIONNAIRE_COLUMNS)].notna().all(axis=1).to_numpy()


# ---------------------------------------------------------------------------
# Daily status
# ---------------------------------------------------------------------------


def _status_f1(
    model: Pipeline, dataset: pd.DataFrame, feature_columns: list[str]
) -> float:
    predictions = model.predict(
        model_matrix(dataset, feature_columns, DAY_CATEGORICAL_COLUMNS)
    )
    return float(
        f1_score(dataset[DAY_TARGET].astype(str), predictions, average="macro")
    )


def train_status_classifier(
    dataset: pd.DataFrame,
    *,
    test_size: float = 0.2,
    random_state: int = 0,
    candidates: tuple[Algorithm, ...] | None = None,
    feature_columns: Sequence[str] | None = None,
    refit: bool = True,
) -> DayStatusClassifier:
    """Classify ``entrenar`` / ``suave`` / ``descansar`` with balanced weights.

    ``feature_columns`` defaults to :func:`ml.features.day_feature_columns`. With
    ``refit=False`` the returned estimator is the one fitted on the training
    users only (used by :mod:`ml.evaluate`); otherwise it is refit on all rows.
    """
    feature_columns = list(feature_columns or day_feature_columns(dataset))
    usable = _validate_day_dataset(dataset, DAY_TARGET, feature_columns)
    train, test = split_by_users(usable, test_size=test_size, random_state=random_state)

    def score(model: Pipeline, rows: pd.DataFrame) -> float:
        return _status_f1(model, rows, feature_columns)

    options = {"candidates": candidates} if candidates else {}
    algorithm, validation_f1 = select_candidate(
        train,
        task="classification",
        target=DAY_TARGET,
        feature_columns=feature_columns,
        categorical_columns=DAY_CATEGORICAL_COLUMNS,
        score=score,
        higher_is_better=True,
        random_state=random_state,
        **options,
    )

    def fit(rows: pd.DataFrame) -> Pipeline:
        return fit_estimator(
            algorithm,
            "classification",
            rows,
            target=DAY_TARGET,
            feature_columns=feature_columns,
            categorical_columns=DAY_CATEGORICAL_COLUMNS,
            random_state=random_state,
        )

    model = fit(train)
    target = test[DAY_TARGET].astype(str).to_numpy()
    predictions = model.predict(
        model_matrix(test, feature_columns, DAY_CATEGORICAL_COLUMNS)
    )
    majority = train[DAY_TARGET].astype(str).mode()[0]
    f1_model = float(f1_score(target, predictions, average="macro"))
    f1_majority = float(
        f1_score(target, np.full(len(target), majority), average="macro")
    )
    with_questionnaire = _has_questionnaire(test)
    f1_questionnaire = (
        float(
            f1_score(
                target[with_questionnaire],
                predictions[with_questionnaire],
                average="macro",
            )
        )
        if with_questionnaire.any()
        else None
    )
    class_share = test[DAY_TARGET].astype(str).value_counts(normalize=True)
    per_class = f1_score(
        target, predictions, labels=list(STATUS_CLASSES), average=None, zero_division=0
    )

    metrics: Metrics = {
        "fit_rows": len(train),
        "fit_users": int(train["usuario_id"].nunique()),
        "test_rows": len(test),
        "test_users": int(test["usuario_id"].nunique()),
        "questionnaire_test_rows": int(with_questionnaire.sum()),
        "majority_class": majority,
        "f1_macro_majority": f1_majority,
        "f1_macro_model": f1_model,
        "f1_macro_questionnaire": f1_questionnaire,
        **{
            f"f1_{name}": float(value)
            for name, value in zip(STATUS_CLASSES, per_class, strict=True)
        },
        **{
            f"share_{name}": float(class_share.get(name, 0.0))
            for name in STATUS_CLASSES
        },
        "meets_status_target": bool(
            f1_model >= STATUS_F1_TARGET
            and f1_questionnaire is not None
            and f1_questionnaire >= STATUS_F1_QUESTIONNAIRE_TARGET
        ),
        "algorithm": algorithm,
        **{f"validation_f1_{name}": value for name, value in validation_f1.items()},
        "training_rows": len(usable),
        "training_users": int(usable["usuario_id"].nunique()),
    }
    return DayStatusClassifier(
        estimator=fit(usable) if refit else model,
        feature_columns=tuple(feature_columns),
        categorical_columns=DAY_CATEGORICAL_COLUMNS,
        metrics=metrics,
        random_state=random_state,
        algorithm=algorithm,
    )


# ---------------------------------------------------------------------------
# Fatigue
# ---------------------------------------------------------------------------


def _fatigue_predictions(
    model: Pipeline, dataset: pd.DataFrame, feature_columns: list[str]
) -> np.ndarray:
    raw = model.predict(model_matrix(dataset, feature_columns, DAY_CATEGORICAL_COLUMNS))
    return np.clip(raw, *FATIGUE_RANGE)


def train_fatigue_regressor(
    dataset: pd.DataFrame,
    *,
    test_size: float = 0.2,
    random_state: int = 0,
    candidates: tuple[Algorithm, ...] | None = None,
    feature_columns: Sequence[str] | None = None,
    refit: bool = True,
) -> FatigueRegressor:
    """Regress fatigue (0-100); predictions are clipped to that range.

    ``feature_columns`` and ``refit`` work as in :func:`train_status_classifier`.
    """
    feature_columns = list(feature_columns or day_feature_columns(dataset))
    usable = _validate_day_dataset(dataset, FATIGUE_TARGET, feature_columns)
    train, test = split_by_users(usable, test_size=test_size, random_state=random_state)

    def score(model: Pipeline, rows: pd.DataFrame) -> float:
        return float(
            mean_absolute_error(
                rows[FATIGUE_TARGET].astype("float64"),
                _fatigue_predictions(model, rows, feature_columns),
            )
        )

    options = {"candidates": candidates} if candidates else {}
    algorithm, validation_mae = select_candidate(
        train,
        task="regression",
        target=FATIGUE_TARGET,
        feature_columns=feature_columns,
        categorical_columns=DAY_CATEGORICAL_COLUMNS,
        score=score,
        higher_is_better=False,
        random_state=random_state,
        **options,
    )

    def fit(rows: pd.DataFrame) -> Pipeline:
        return fit_estimator(
            algorithm,
            "regression",
            rows,
            target=FATIGUE_TARGET,
            feature_columns=feature_columns,
            categorical_columns=DAY_CATEGORICAL_COLUMNS,
            random_state=random_state,
        )

    model = fit(train)
    target = test[FATIGUE_TARGET].to_numpy(dtype="float64")
    mae_model = score(model, test)
    mae_mean = float(
        mean_absolute_error(
            target, np.full(len(target), train[FATIGUE_TARGET].astype(float).mean())
        )
    )
    metrics: Metrics = {
        "fit_rows": len(train),
        "fit_users": int(train["usuario_id"].nunique()),
        "test_rows": len(test),
        "test_users": int(test["usuario_id"].nunique()),
        "mae_mean": mae_mean,
        "mae_model": mae_model,
        "meets_fatigue_target": bool(mae_model <= FATIGUE_MAE_TARGET),
        "algorithm": algorithm,
        **{f"validation_mae_{name}": value for name, value in validation_mae.items()},
        "training_rows": len(usable),
        "training_users": int(usable["usuario_id"].nunique()),
    }
    return FatigueRegressor(
        estimator=fit(usable) if refit else model,
        feature_columns=tuple(feature_columns),
        categorical_columns=DAY_CATEGORICAL_COLUMNS,
        metrics=metrics,
        random_state=random_state,
        algorithm=algorithm,
    )


# ---------------------------------------------------------------------------
# Inference and persistence
# ---------------------------------------------------------------------------


def predict_day(
    status_model: DayStatusClassifier,
    fatigue_model: FatigueRegressor,
    features: pd.DataFrame | dict[str, object],
) -> DayPrediction:
    """Predict one day's status (with probabilities) and fatigue."""
    row = pd.DataFrame([features]) if isinstance(features, dict) else features
    if len(row) != 1:
        raise ValueError("predict_day requiere exactamente una fila de variables.")

    status_inputs = model_matrix(
        row, status_model.feature_columns, status_model.categorical_columns
    )
    estimator = status_model.estimator
    probabilities = estimator.predict_proba(status_inputs)[0]
    by_class = {
        str(name): float(p) for name, p in zip(estimator.classes_, probabilities)
    }
    status = max(by_class, key=by_class.__getitem__)

    fatigue_inputs = model_matrix(
        row, fatigue_model.feature_columns, fatigue_model.categorical_columns
    )
    fatigue = float(
        np.clip(fatigue_model.estimator.predict(fatigue_inputs)[0], *FATIGUE_RANGE)
    )
    return DayPrediction(status=status, probabilities=by_class, fatigue=fatigue)


def save_status_classifier(model: DayStatusClassifier, path: str | Path) -> None:
    save_model(model, path)


def load_status_classifier(path: str | Path) -> DayStatusClassifier:
    return load_model(path, DayStatusClassifier)


def save_fatigue_regressor(model: FatigueRegressor, path: str | Path) -> None:
    save_model(model, path)


def load_fatigue_regressor(path: str | Path) -> FatigueRegressor:
    return load_model(path, FatigueRegressor)


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


def print_status_report(metrics: Metrics, artifact_path: str | Path) -> None:
    label = ALGORITHM_LABELS.get(str(metrics.get("algorithm")), "Modelo")
    test_users = int(metrics["test_users"])
    print(f"\n=== Clasificación del estado del día ({label}) ===")
    print(
        f"Datos: {int(metrics['training_rows']):,} días · "
        f"{int(metrics['training_users']):,} usuarios."
    )
    print_candidates(metrics, "validation_f1_", "", "F1 macro", "")
    print(
        f"Evaluación en usuarios no vistos: {int(metrics['test_rows']):,} días · "
        f"{test_users:,} usuarios."
    )
    shares = ", ".join(
        f"{name} {float(metrics[f'share_{name}']):.0%}" for name in STATUS_CLASSES
    )
    print(f"Clases: {shares}.")
    print("F1 macro = media del F1 de las tres clases; mayor es mejor.")
    print(
        f"  Clase mayoritaria ({metrics['majority_class']}): "
        f"{float(metrics['f1_macro_majority']):.2f}."
    )
    print(f"  {label}, todos los días: {float(metrics['f1_macro_model']):.2f}.")
    if "f1_suave" in metrics:
        per_class = ", ".join(
            f"{name} {float(metrics[f'f1_{name}']):.2f}" for name in STATUS_CLASSES
        )
        print(f"  F1 por clase: {per_class}.")
    f1_questionnaire = metrics["f1_macro_questionnaire"]
    if f1_questionnaire is None:
        print(f"  {label}, días con cuestionario: sin datos.")
    else:
        print(
            f"  {label}, días con cuestionario "
            f"(n={int(metrics['questionnaire_test_rows']):,}): "
            f"{float(f1_questionnaire):.2f}."
        )
    print_target(
        f"Objetivo (F1 >= {STATUS_F1_TARGET:.2f} y >= "
        f"{STATUS_F1_QUESTIONNAIRE_TARGET:.2f} con cuestionario)",
        bool(metrics["meets_status_target"]),
    )
    print_footer(test_users, artifact_path)


def print_fatigue_report(metrics: Metrics, artifact_path: str | Path) -> None:
    label = ALGORITHM_LABELS.get(str(metrics.get("algorithm")), "Modelo")
    test_users = int(metrics["test_users"])
    print(f"\n=== Regresión de fatiga 0-100 ({label}) ===")
    print(
        f"Datos: {int(metrics['training_rows']):,} días · "
        f"{int(metrics['training_users']):,} usuarios."
    )
    print_candidates(metrics, "validation_mae_", "", "MAE", "")
    print(
        f"Evaluación en usuarios no vistos: {int(metrics['test_rows']):,} días · "
        f"{test_users:,} usuarios."
    )
    print("MAE = error medio en puntos de fatiga; menor es mejor.")
    print(f"  Predecir la media: {float(metrics['mae_mean']):.1f}.")
    print(f"  {label}: {float(metrics['mae_model']):.1f}.")
    print_target(
        f"Objetivo (MAE <= {FATIGUE_MAE_TARGET:.0f})",
        bool(metrics["meets_fatigue_target"]),
    )
    print_footer(test_users, artifact_path)
