"""Train and use the load-change regressor.

The regressor predicts ``cambio_kg`` (effective-load change) from the
engineered dataset in :mod:`ml.features`. Training metrics are measured on
users held out from fitting; the saved estimator is then refit on all rows.
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from ml.features import LOAD_FEATURE_COLUMNS, LOAD_TARGET, load_dataset
from train_datos.simulador.formulas import redondear, tope_seguridad
from train_datos.simulador.salida import leer

MODEL_FORMAT_VERSION = 1
CATEGORICAL_FEATURE_COLUMNS = ("sexo", "nivel", "objetivo", "mecanica")
SUPPORTED_LOAD_TYPES = ("externa", "corporal_lastre")


@dataclass
class LoadRegressor:
    """Persistable model and the feature schema required to use it."""

    estimator: Pipeline
    feature_columns: tuple[str, ...]
    metrics: dict[str, float | int | bool | None]
    random_state: int
    format_version: int = MODEL_FORMAT_VERSION
    sklearn_version: str = sklearn.__version__


@dataclass(frozen=True)
class LoadRecommendation:
    """A model prediction after rounding and applying the shared safety cap."""

    change_kg: float
    suggested_load_kg: float
    suggested_effective_load_kg: float
    capped: bool


def _validate_dataset(dataset: pd.DataFrame) -> pd.DataFrame:
    required = {*LOAD_FEATURE_COLUMNS, LOAD_TARGET, "usuario_id", "incremento_kg"}
    missing = sorted(required.difference(dataset.columns))
    if missing:
        raise ValueError(f"Dataset de cargas: faltan columnas: {', '.join(missing)}")

    usable = dataset.dropna(subset=[LOAD_TARGET, "usuario_id", "incremento_kg"]).copy()
    if usable.empty:
        raise ValueError("Dataset de cargas: no hay filas utilizables.")
    if not np.isfinite(pd.to_numeric(usable[LOAD_TARGET], errors="coerce")).all():
        raise ValueError(
            "Dataset de cargas: cambio_kg debe contener solo valores finitos."
        )
    increments = pd.to_numeric(usable["incremento_kg"], errors="coerce")
    if (
        increments.isna().any()
        or not np.isfinite(increments).all()
        or (increments <= 0).any()
    ):
        raise ValueError("Dataset de cargas: incremento_kg debe ser positivo y finito.")
    if usable["usuario_id"].nunique() < 2:
        raise ValueError("El entrenamiento requiere al menos dos usuarios.")
    return usable


def _model_matrix(
    dataset: pd.DataFrame, feature_columns: tuple[str, ...]
) -> pd.DataFrame:
    missing = sorted(set(feature_columns).difference(dataset.columns))
    if missing:
        raise ValueError(f"Entrada del modelo: faltan variables: {', '.join(missing)}")

    features = dataset.loc[:, feature_columns].copy()
    for column in feature_columns:
        if column in CATEGORICAL_FEATURE_COLUMNS:
            features[column] = features[column].astype("object")
        else:
            features[column] = pd.to_numeric(features[column], errors="coerce")
    return features


def build_estimator(
    feature_columns: tuple[str, ...] = tuple(LOAD_FEATURE_COLUMNS),
    *,
    random_state: int = 0,
) -> Pipeline:
    """Build the Random Forest candidate with train-fitted missing-value handling."""
    categorical = [
        column for column in feature_columns if column in CATEGORICAL_FEATURE_COLUMNS
    ]
    numeric = [
        column
        for column in feature_columns
        if column not in CATEGORICAL_FEATURE_COLUMNS
    ]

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
            (
                "categorical",
                Pipeline(
                    [
                        (
                            "imputer",
                            SimpleImputer(
                                strategy="constant", fill_value="__missing__"
                            ),
                        ),
                        ("onehot", OneHotEncoder(handle_unknown="ignore")),
                    ]
                ),
                categorical,
            )
        )

    preprocessing = ColumnTransformer(transformers, remainder="drop")
    regressor = RandomForestRegressor(
        n_estimators=160,
        max_depth=18,
        min_samples_leaf=5,
        max_features=0.8,
        n_jobs=-1,
        random_state=random_state,
    )
    return Pipeline([("preprocessing", preprocessing), ("regressor", regressor)])


def _round_predictions(predictions: np.ndarray, increments: np.ndarray) -> np.ndarray:
    return np.asarray(
        [
            redondear(float(change), float(increment))
            for change, increment in zip(predictions, increments)
        ],
        dtype="float64",
    )


def _evaluate(
    model: Pipeline,
    train: pd.DataFrame,
    test: pd.DataFrame,
    feature_columns: tuple[str, ...],
) -> dict[str, float | int | bool | None]:
    if set(train["usuario_id"]).intersection(test["usuario_id"]):
        raise RuntimeError(
            "La partición de evaluación comparte usuarios entre train y test."
        )
    model.fit(
        _model_matrix(train, feature_columns),
        train[LOAD_TARGET].astype("float64"),
    )
    predictions = model.predict(_model_matrix(test, feature_columns))
    increments = test["incremento_kg"].to_numpy(dtype="float64")
    rounded = _round_predictions(predictions, increments)
    target = test[LOAD_TARGET].to_numpy(dtype="float64")
    repeat_mae = float(mean_absolute_error(target, np.zeros(len(target))))
    model_mae = float(mean_absolute_error(target, rounded))
    improvement = None if repeat_mae == 0 else 1.0 - model_mae / repeat_mae

    formula_mae: float | None = None
    formula_rows = 0
    if "sugerencia_formula" in test:
        formula = pd.to_numeric(test["sugerencia_formula"], errors="coerce").to_numpy(
            dtype="float64"
        )
        valid_formula = np.isfinite(formula)
        if valid_formula.any():
            formula_rows = int(valid_formula.sum())
            formula_rounded = _round_predictions(
                formula[valid_formula], increments[valid_formula]
            )
            formula_mae = float(
                mean_absolute_error(target[valid_formula], formula_rounded)
            )

    return {
        "fit_rows": len(train),
        "fit_users": int(train["usuario_id"].nunique()),
        "test_rows": len(test),
        "test_users": int(test["usuario_id"].nunique()),
        "mae_repeat_kg": repeat_mae,
        "mae_formula_kg": formula_mae,
        "formula_rows": formula_rows,
        "mae_model_kg": model_mae,
        "improvement_vs_repeat": improvement,
        "meets_load_target": bool(
            model_mae <= 1.0 and improvement is not None and improvement >= 0.40
        ),
    }


def train_load_regressor(
    dataset: pd.DataFrame,
    *,
    test_size: float = 0.2,
    random_state: int = 0,
) -> LoadRegressor:
    """Evaluate on unseen users, then fit a final estimator on all usable rows."""
    if not 0 < test_size < 1:
        raise ValueError("test_size debe estar entre 0 y 1.")
    usable = _validate_dataset(dataset)
    feature_columns = tuple(LOAD_FEATURE_COLUMNS)
    split = GroupShuffleSplit(
        n_splits=1, test_size=test_size, random_state=random_state
    )
    train_indices, test_indices = next(split.split(usable, groups=usable["usuario_id"]))
    train = usable.iloc[train_indices]
    test = usable.iloc[test_indices]

    metrics = _evaluate(
        build_estimator(feature_columns, random_state=random_state),
        train,
        test,
        feature_columns,
    )

    final_estimator = build_estimator(feature_columns, random_state=random_state)
    final_estimator.fit(
        _model_matrix(usable, feature_columns),
        usable[LOAD_TARGET].astype("float64"),
    )
    return LoadRegressor(
        estimator=final_estimator,
        feature_columns=feature_columns,
        metrics={
            **metrics,
            "training_rows": len(usable),
            "training_users": int(usable["usuario_id"].nunique()),
        },
        random_state=random_state,
    )


def save_load_regressor(model: LoadRegressor, path: str | Path) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, output)


def load_load_regressor(path: str | Path) -> LoadRegressor:
    model = joblib.load(path)
    if not isinstance(model, LoadRegressor):
        raise TypeError(f"Artefacto incompatible: {path}")
    if model.format_version != MODEL_FORMAT_VERSION:
        raise ValueError(f"Versión de artefacto no compatible: {model.format_version}")
    return model


def recommend_load(
    model: LoadRegressor,
    features: pd.DataFrame | dict[str, object],
    *,
    previous_effective_load_kg: float,
    increment_kg: float,
    lower_body: bool,
    load_type: Literal["externa", "corporal_lastre"] = "externa",
    current_body_weight_kg: float | None = None,
) -> LoadRecommendation:
    """Predict and safely round one exercise's next load.

    For weighted-bodyweight movements, the model's target is effective load;
    the returned ``suggested_load_kg`` is the added weight to log.
    """
    if load_type not in SUPPORTED_LOAD_TYPES:
        raise ValueError(f"Tipo de carga no soportado por el modelo: {load_type}")
    if not math.isfinite(previous_effective_load_kg) or previous_effective_load_kg < 0:
        raise ValueError("previous_effective_load_kg debe ser finito y no negativo.")
    if not math.isfinite(increment_kg) or increment_kg <= 0:
        raise ValueError("increment_kg debe ser finito y positivo.")

    if isinstance(features, dict):
        row = pd.DataFrame([features])
    else:
        row = features
    if len(row) != 1:
        raise ValueError("recommend_load requiere exactamente una fila de variables.")
    raw_change = float(
        model.estimator.predict(_model_matrix(row, model.feature_columns))[0]
    )
    rounded_change = redondear(raw_change, increment_kg)
    proposed_effective = previous_effective_load_kg + rounded_change
    safe_effective = tope_seguridad(
        previous_effective_load_kg,
        proposed_effective,
        increment_kg,
        lower_body,
    )
    capped = safe_effective < proposed_effective - 1e-9

    if load_type == "externa":
        if capped:
            suggested = math.floor(safe_effective / increment_kg + 1e-9) * increment_kg
        else:
            suggested = redondear(safe_effective, increment_kg)
            if suggested > safe_effective + 1e-9:
                suggested = (
                    math.floor(safe_effective / increment_kg + 1e-9) * increment_kg
                )
                capped = True
        suggested = max(increment_kg, suggested)
        suggested_effective = suggested
    else:
        if current_body_weight_kg is None:
            raise ValueError("Dominadas con lastre requieren current_body_weight_kg.")
        if not math.isfinite(current_body_weight_kg) or current_body_weight_kg <= 0:
            raise ValueError("El peso corporal debe ser finito y positivo.")
        if capped:
            suggested = (
                math.floor(
                    (safe_effective - current_body_weight_kg) / increment_kg + 1e-9
                )
                * increment_kg
            )
        else:
            suggested = redondear(
                safe_effective - current_body_weight_kg,
                increment_kg,
            )
            if current_body_weight_kg + suggested > safe_effective + 1e-9:
                suggested = (
                    math.floor(
                        (safe_effective - current_body_weight_kg) / increment_kg + 1e-9
                    )
                    * increment_kg
                )
                capped = True
        suggested = max(0.0, suggested)
        suggested_effective = current_body_weight_kg + suggested

    return LoadRecommendation(
        change_kg=suggested_effective - previous_effective_load_kg,
        suggested_load_kg=suggested,
        suggested_effective_load_kg=suggested_effective,
        capped=capped,
    )


def print_training_report(
    metrics: dict[str, float | int | bool | None],
    artifact_path: str | Path,
) -> None:
    """Print a concise summary of held-out metrics and the saved artifact."""
    training_rows = int(metrics["training_rows"])
    training_users = int(metrics["training_users"])
    test_rows = int(metrics["test_rows"])
    test_users = int(metrics["test_users"])
    repeat_mae = float(metrics["mae_repeat_kg"])
    model_mae = float(metrics["mae_model_kg"])
    formula_mae = metrics["mae_formula_kg"]
    improvement = metrics["improvement_vs_repeat"]

    print("\n=== Regresión de cambio de carga (Random Forest) ===")
    print(f"Datos: {training_rows:,} ejemplos · {training_users:,} usuarios.")
    print(
        f"Evaluación en usuarios no vistos: {test_rows:,} ejemplos · "
        f"{test_users:,} usuarios."
    )
    print("MAE = error medio del cambio predicho (kg); menor es mejor.")
    print(f"  Repetir carga (cambio 0): {repeat_mae:.2f} kg.")
    if formula_mae is None:
        print("  Fórmula e1RM: no disponible.")
    else:
        print(
            f"  Fórmula e1RM (n={int(metrics['formula_rows']):,}): "
            f"{float(formula_mae):.2f} kg."
        )
    print(
        f"  Random Forest: {model_mae:.2f} kg (predicciones redondeadas al incremento)."
    )

    reduction_kg = repeat_mae - model_mae
    improvement_text = (
        "no calculable" if improvement is None else f"{float(improvement):.1%}"
    )
    print(f"Mejora vs. repetir: {reduction_kg:+.2f} kg de MAE ({improvement_text}).")
    status = "CUMPLIDO" if metrics["meets_load_target"] else "NO CUMPLIDO"
    print(f"Objetivo (MAE <= 1 kg y mejora >= 40 %): {status}.")
    if test_users < 20:
        print(f"Nota: solo {test_users} usuarios evaluados; resultado preliminar.")
    print("Nota: datos sintéticos; no demuestran eficacia en usuarios reales.")
    print("Modelo final reentrenado con todos los datos disponibles.")
    print(f"Artefacto: {artifact_path}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Train and evaluate the TrAIn load-change regressor."
    )
    parser.add_argument("--datos", type=Path, default=Path("datos"))
    parser.add_argument(
        "--salida",
        type=Path,
        default=Path("ml") / "artifacts" / "load_regressor.joblib",
    )
    parser.add_argument("--max-usuarios", type=int, default=None)
    parser.add_argument("--semilla", type=int, default=0)
    parser.add_argument("--test-size", type=float, default=0.2)
    args = parser.parse_args()
    if args.max_usuarios is not None and args.max_usuarios < 2:
        parser.error("--max-usuarios debe ser al menos 2.")

    user_ids = None
    if args.max_usuarios is not None:
        users = leer(args.datos, "usuario")["id"]
        user_ids = users.sample(
            min(len(users), args.max_usuarios),
            random_state=args.semilla,
        ).tolist()

    dataset = load_dataset(args.datos, user_ids)
    model = train_load_regressor(
        dataset,
        test_size=args.test_size,
        random_state=args.semilla,
    )
    save_load_regressor(model, args.salida)
    print_training_report(model.metrics, args.salida)


if __name__ == "__main__":
    main()
