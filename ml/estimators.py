"""Shared model builders, user-level splits, and candidate selection.

Each task (load change, daily status, fatigue) compares the same two
candidates: a size-capped Random Forest and ``HistGradientBoosting`` (the
reference model in ``train_datos/validar.py``). The candidate is chosen on
validation users carved out of the training users, so the held-out test users
are only used to report the final metrics.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from typing import Literal

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder

Algorithm = Literal["random_forest", "hist_gradient_boosting"]
Task = Literal["regression", "classification"]

CANDIDATES: tuple[Algorithm, ...] = ("random_forest", "hist_gradient_boosting")
ALGORITHM_LABELS: dict[str, str] = {
    "random_forest": "Random Forest",
    "hist_gradient_boosting": "HistGradientBoosting",
}

# Each tree sees at most this many rows. Without a cap, the forest grows with
# the dataset: 1,000 users already produced a 530 MB artifact.
RF_MAX_SAMPLES_PER_TREE = 200_000
MISSING_CATEGORY = "__missing__"


def model_matrix(
    dataset: pd.DataFrame,
    feature_columns: Sequence[str],
    categorical_columns: Collection[str],
) -> pd.DataFrame:
    """Select model inputs: categories as strings, everything else as floats."""
    missing = sorted(set(feature_columns).difference(dataset.columns))
    if missing:
        raise ValueError(f"Entrada del modelo: faltan variables: {', '.join(missing)}")

    features = dataset.loc[:, list(feature_columns)].copy()
    for column in feature_columns:
        if column in categorical_columns:
            values = features[column].astype("object")
            features[column] = values.where(values.notna(), MISSING_CATEGORY).astype(
                str
            )
        else:
            features[column] = pd.to_numeric(features[column], errors="coerce").astype(
                "float64"
            )
    return features


def build_estimator(
    algorithm: Algorithm,
    task: Task,
    feature_columns: Sequence[str],
    categorical_columns: Collection[str],
    *,
    n_rows: int,
    random_state: int = 0,
) -> Pipeline:
    """Build one candidate pipeline; ``n_rows`` sizes the forest's bootstrap."""
    categorical = [c for c in feature_columns if c in categorical_columns]
    numeric = [c for c in feature_columns if c not in categorical_columns]

    if algorithm == "random_forest":
        transformers = []
        if numeric:
            transformers.append(
                (
                    "numeric",
                    SimpleImputer(strategy="median", add_indicator=True),
                    numeric,
                )
            )
        if categorical:
            transformers.append(
                ("categorical", OneHotEncoder(handle_unknown="ignore"), categorical)
            )
        max_samples = (
            RF_MAX_SAMPLES_PER_TREE if n_rows > RF_MAX_SAMPLES_PER_TREE else None
        )
        forest_params = {
            "n_estimators": 100,
            "max_depth": 16,
            "min_samples_leaf": 50,
            "max_features": 0.8,
            "max_samples": max_samples,
            "n_jobs": -1,
            "random_state": random_state,
        }
        model = (
            RandomForestRegressor(**forest_params)
            if task == "regression"
            else RandomForestClassifier(class_weight="balanced", **forest_params)
        )
        return Pipeline(
            [
                ("preprocessing", ColumnTransformer(transformers, remainder="drop")),
                ("model", model),
            ]
        )

    if algorithm == "hist_gradient_boosting":
        transformers = []
        if categorical:
            transformers.append(
                (
                    "categorical",
                    OrdinalEncoder(
                        handle_unknown="use_encoded_value",
                        unknown_value=np.nan,
                        encoded_missing_value=np.nan,
                    ),
                    categorical,
                )
            )
        if numeric:
            transformers.append(("numeric", "passthrough", numeric))
        categorical_mask = [True] * len(categorical) + [False] * len(numeric)
        boosting_params = {
            "max_iter": 300,
            "learning_rate": 0.08,
            "categorical_features": categorical_mask,
            "random_state": random_state,
        }
        model = (
            HistGradientBoostingRegressor(**boosting_params)
            if task == "regression"
            else HistGradientBoostingClassifier(
                class_weight="balanced", **boosting_params
            )
        )
        return Pipeline(
            [
                ("preprocessing", ColumnTransformer(transformers, remainder="drop")),
                ("model", model),
            ]
        )

    raise ValueError(f"Algoritmo desconocido: {algorithm}")


def split_by_users(
    dataset: pd.DataFrame, *, test_size: float, random_state: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split rows so that no user appears on both sides."""
    if not 0 < test_size < 1:
        raise ValueError("test_size debe estar entre 0 y 1.")
    if dataset["usuario_id"].nunique() < 2:
        raise ValueError("El entrenamiento requiere al menos dos usuarios.")
    split = GroupShuffleSplit(
        n_splits=1, test_size=test_size, random_state=random_state
    )
    first, second = next(split.split(dataset, groups=dataset["usuario_id"]))
    train, test = dataset.iloc[first], dataset.iloc[second]
    if set(train["usuario_id"]).intersection(test["usuario_id"]):
        raise RuntimeError(
            "La partición de evaluación comparte usuarios entre train y test."
        )
    return train, test


def select_candidate(
    train: pd.DataFrame,
    *,
    task: Task,
    target: str,
    feature_columns: Sequence[str],
    categorical_columns: Collection[str],
    score: Callable[[Pipeline, pd.DataFrame], float],
    higher_is_better: bool,
    random_state: int,
    candidates: Sequence[Algorithm] = CANDIDATES,
) -> tuple[Algorithm, dict[str, float]]:
    """Fit each candidate on part of the training users and score it on the rest."""
    if len(candidates) == 1 or train["usuario_id"].nunique() < 4:
        return candidates[0], {}
    fit, validation = split_by_users(train, test_size=0.2, random_state=random_state)
    scores: dict[str, float] = {}
    for algorithm in candidates:
        model = fit_estimator(
            algorithm,
            task,
            fit,
            target=target,
            feature_columns=feature_columns,
            categorical_columns=categorical_columns,
            random_state=random_state,
        )
        scores[algorithm] = float(score(model, validation))
    pick = max if higher_is_better else min
    return pick(candidates, key=lambda name: scores[name]), scores


def fit_estimator(
    algorithm: Algorithm,
    task: Task,
    dataset: pd.DataFrame,
    *,
    target: str,
    feature_columns: Sequence[str],
    categorical_columns: Collection[str],
    random_state: int,
) -> Pipeline:
    """Build and fit one candidate on ``dataset``."""
    model = build_estimator(
        algorithm,
        task,
        feature_columns,
        categorical_columns,
        n_rows=len(dataset),
        random_state=random_state,
    )
    target_values = dataset[target]
    if task == "regression":
        target_values = target_values.astype("float64")
    else:
        target_values = target_values.astype(str)
    model.fit(
        model_matrix(dataset, feature_columns, categorical_columns), target_values
    )
    return model
