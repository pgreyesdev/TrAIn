"""Train the three AI-engine models and use the load-change regressor.

The load regressor predicts ``cambio_kg`` (effective-load change) from the
engineered dataset in :mod:`ml.features`. For each model, a Random Forest and
``HistGradientBoosting`` are compared on validation users, the chosen one is
measured on held-out test users, and the saved estimator is refit on all rows.
The daily-status and fatigue models live in :mod:`ml.day_models`.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error
from sklearn.pipeline import Pipeline

from ml.day_models import (
    print_fatigue_report,
    print_status_report,
    save_fatigue_regressor,
    save_status_classifier,
    train_fatigue_regressor,
    train_status_classifier,
)
from ml.estimators import (
    ALGORITHM_LABELS,
    Algorithm,
    fit_estimator,
    model_matrix,
    select_candidate,
    split_by_users,
)
from ml.features import LOAD_FEATURE_COLUMNS, LOAD_TARGET, day_dataset, load_dataset
from ml.models import (
    LoadRecommendation,
    LoadRegressor,
    Metrics,
    load_model,
    save_model,
)
from ml.report import print_candidates, print_footer, print_target
from train_datos.simulador.formulas import redondear, tope_seguridad
from train_datos.simulador.salida import leer

__all__ = [
    "LoadRecommendation",
    "LoadRegressor",
    "load_load_regressor",
    "print_training_report",
    "recommend_load",
    "save_load_regressor",
    "train_load_regressor",
]

CATEGORICAL_FEATURE_COLUMNS = ("sexo", "nivel", "objetivo", "mecanica")
SUPPORTED_LOAD_TYPES = ("externa", "corporal_lastre")
MODEL_NAMES = ("carga", "estado", "fatiga")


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


def _round_predictions(predictions: np.ndarray, increments: np.ndarray) -> np.ndarray:
    return np.asarray(
        [
            redondear(float(change), float(increment))
            for change, increment in zip(predictions, increments)
        ],
        dtype="float64",
    )


def _rounded_mae(model: Pipeline, dataset: pd.DataFrame) -> float:
    predictions = model.predict(
        model_matrix(dataset, LOAD_FEATURE_COLUMNS, CATEGORICAL_FEATURE_COLUMNS)
    )
    rounded = _round_predictions(
        predictions, dataset["incremento_kg"].to_numpy(dtype="float64")
    )
    return float(
        mean_absolute_error(dataset[LOAD_TARGET].to_numpy(dtype="float64"), rounded)
    )


def _evaluate(model: Pipeline, train: pd.DataFrame, test: pd.DataFrame) -> Metrics:
    target = test[LOAD_TARGET].to_numpy(dtype="float64")
    increments = test["incremento_kg"].to_numpy(dtype="float64")
    repeat_mae = float(mean_absolute_error(target, np.zeros(len(target))))
    model_mae = _rounded_mae(model, test)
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
    candidates: tuple[Algorithm, ...] | None = None,
    refit: bool = True,
) -> LoadRegressor:
    """Pick a candidate on validation users, evaluate it on unseen users, refit.

    With ``refit=False`` the returned estimator is the one fitted on the
    training users only (used by :mod:`ml.evaluate`).
    """
    usable = _validate_dataset(dataset)
    train, test = split_by_users(usable, test_size=test_size, random_state=random_state)
    options = {"candidates": candidates} if candidates else {}
    algorithm, validation_mae = select_candidate(
        train,
        task="regression",
        target=LOAD_TARGET,
        feature_columns=LOAD_FEATURE_COLUMNS,
        categorical_columns=CATEGORICAL_FEATURE_COLUMNS,
        score=_rounded_mae,
        higher_is_better=False,
        random_state=random_state,
        **options,
    )

    def fit(rows: pd.DataFrame) -> Pipeline:
        return fit_estimator(
            algorithm,
            "regression",
            rows,
            target=LOAD_TARGET,
            feature_columns=LOAD_FEATURE_COLUMNS,
            categorical_columns=CATEGORICAL_FEATURE_COLUMNS,
            random_state=random_state,
        )

    model = fit(train)
    metrics = _evaluate(model, train, test)
    return LoadRegressor(
        estimator=fit(usable) if refit else model,
        feature_columns=tuple(LOAD_FEATURE_COLUMNS),
        categorical_columns=CATEGORICAL_FEATURE_COLUMNS,
        metrics={
            **metrics,
            "algorithm": algorithm,
            **{
                f"validation_mae_{name}_kg": mae for name, mae in validation_mae.items()
            },
            "training_rows": len(usable),
            "training_users": int(usable["usuario_id"].nunique()),
        },
        random_state=random_state,
        algorithm=algorithm,
    )


def save_load_regressor(model: LoadRegressor, path: str | Path) -> None:
    save_model(model, path)


def load_load_regressor(path: str | Path) -> LoadRegressor:
    return load_model(path, LoadRegressor)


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
        model.estimator.predict(
            model_matrix(row, model.feature_columns, model.categorical_columns)
        )[0]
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


def print_training_report(metrics: Metrics, artifact_path: str | Path) -> None:
    """Print a concise summary of held-out metrics and the saved artifact."""
    training_rows = int(metrics["training_rows"])
    training_users = int(metrics["training_users"])
    test_rows = int(metrics["test_rows"])
    test_users = int(metrics["test_users"])
    repeat_mae = float(metrics["mae_repeat_kg"])
    model_mae = float(metrics["mae_model_kg"])
    formula_mae = metrics["mae_formula_kg"]
    improvement = metrics["improvement_vs_repeat"]
    label = ALGORITHM_LABELS.get(str(metrics.get("algorithm")), "Modelo")

    print(f"\n=== Regresión de cambio de carga ({label}) ===")
    print(f"Datos: {training_rows:,} ejemplos · {training_users:,} usuarios.")
    print_candidates(metrics, "validation_mae_", "_kg", "MAE", "kg")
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
    print(f"  {label}: {model_mae:.2f} kg (predicciones redondeadas al incremento).")

    reduction_kg = repeat_mae - model_mae
    improvement_text = (
        "no calculable" if improvement is None else f"{float(improvement):.1%}"
    )
    print(f"Mejora vs. repetir: {reduction_kg:+.2f} kg de MAE ({improvement_text}).")
    print_target(
        "Objetivo (MAE <= 1 kg y mejora >= 40 %)", bool(metrics["meets_load_target"])
    )
    print_footer(test_users, artifact_path)


def _sample_users(data_dir: Path, max_users: int | None, seed: int) -> list[int] | None:
    if max_users is None:
        return None
    users = leer(data_dir, "usuario")["id"]
    return users.sample(min(len(users), max_users), random_state=seed).tolist()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Train and evaluate the TrAIn AI-engine models."
    )
    parser.add_argument("--datos", type=Path, default=Path("train_datos") / "datos")
    parser.add_argument(
        "--salida",
        type=Path,
        default=Path("ml") / "artifacts",
        help="carpeta donde se guardan los artefactos",
    )
    parser.add_argument(
        "--modelos",
        nargs="+",
        choices=MODEL_NAMES,
        default=list(MODEL_NAMES),
        help="modelos que se entrenan (por defecto, los tres)",
    )
    parser.add_argument("--max-usuarios", type=int, default=None)
    parser.add_argument("--semilla", type=int, default=0)
    parser.add_argument("--test-size", type=float, default=0.2)
    args = parser.parse_args()
    if args.max_usuarios is not None and args.max_usuarios < 2:
        parser.error("--max-usuarios debe ser al menos 2.")

    user_ids = _sample_users(args.datos, args.max_usuarios, args.semilla)
    options = {"test_size": args.test_size, "random_state": args.semilla}

    if "carga" in args.modelos:
        load_model_ = train_load_regressor(
            load_dataset(args.datos, user_ids), **options
        )
        path = args.salida / "load_regressor.joblib"
        save_load_regressor(load_model_, path)
        print_training_report(load_model_.metrics, path)

    if {"estado", "fatiga"}.intersection(args.modelos):
        days = day_dataset(args.datos, user_ids)
        if "estado" in args.modelos:
            status = train_status_classifier(days, **options)
            path = args.salida / "status_classifier.joblib"
            save_status_classifier(status, path)
            print_status_report(status.metrics, path)
        if "fatiga" in args.modelos:
            fatigue = train_fatigue_regressor(days, **options)
            path = args.salida / "fatigue_regressor.joblib"
            save_fatigue_regressor(fatigue, path)
            print_fatigue_report(fatigue.metrics, path)


if __name__ == "__main__":
    main()
