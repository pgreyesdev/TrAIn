"""Evaluate the three AI-engine models against baselines on unseen users (T12).

For every seed the users are split again (``GroupShuffleSplit``), each model is
trained on the training users exactly as ``ml.train`` does (candidate selection
on validation users included), and it is measured on the held-out users against
its baselines:

- load change: repeat the last load (change 0) and the e1RM formula;
- daily status: the majority class (and, with ``--ablacion``, the T11 model
  without the fatigue-history variables);
- fatigue: the training mean and the ``fatiga_estimada`` formula on its own.

It also times one prediction of each model. The report gives the mean and
standard deviation across seeds and is written as Markdown and JSON.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, mean_absolute_error

from ml.day_models import (
    FATIGUE_MAE_TARGET,
    STATUS_CLASSES,
    STATUS_F1_QUESTIONNAIRE_TARGET,
    STATUS_F1_TARGET,
    predict_day,
    train_fatigue_regressor,
    train_status_classifier,
)
from ml.estimators import ALGORITHM_LABELS, model_matrix, split_by_users
from ml.features import (
    DAY_TARGET,
    FATIGUE_TARGET,
    HISTORY_FEATURE_COLUMNS,
    day_dataset,
    day_feature_columns,
    load_dataset,
)
from ml.train import _sample_users, recommend_load, train_load_regressor

LOAD_MAE_TARGET_KG = 1.0
LOAD_IMPROVEMENT_TARGET = 0.40
LATENCY_TARGET_MS = 1000.0
LATENCY_REPEATS = 20

Row = dict[str, float | int | str | None]


def _latency_ms(predict: Callable[[], object]) -> float:
    """Median wall time of one prediction, in milliseconds."""
    predict()  # warm-up
    times = []
    for _ in range(LATENCY_REPEATS):
        start = time.perf_counter()
        predict()
        times.append((time.perf_counter() - start) * 1000.0)
    return float(np.median(times))


def evaluate_load(dataset: pd.DataFrame, seed: int, test_size: float) -> Row:
    model = train_load_regressor(
        dataset, test_size=test_size, random_state=seed, refit=False
    )
    metrics = model.metrics
    row = dataset.query("tipo_carga == 'externa'").iloc[[0]]
    latency = _latency_ms(
        lambda: recommend_load(
            model,
            row,
            previous_effective_load_kg=float(row["carga_efectiva_anterior"].iloc[0]),
            increment_kg=float(row["incremento_kg"].iloc[0]),
            lower_body=False,
        )
    )
    return {
        "algorithm": str(metrics["algorithm"]),
        "test_users": int(metrics["test_users"]),
        "test_rows": int(metrics["test_rows"]),
        "mae_repeat_kg": float(metrics["mae_repeat_kg"]),
        "mae_formula_kg": metrics["mae_formula_kg"],
        "mae_model_kg": float(metrics["mae_model_kg"]),
        "improvement_vs_repeat": metrics["improvement_vs_repeat"],
        "latency_ms": latency,
    }


def _status_confusion(
    model_estimator: object,
    dataset: pd.DataFrame,
    feature_columns: Sequence[str],
    categorical_columns: Sequence[str],
    seed: int,
    test_size: float,
) -> list[list[int]]:
    usable = dataset.dropna(subset=[DAY_TARGET, "usuario_id"])
    _, test = split_by_users(usable, test_size=test_size, random_state=seed)
    predictions = model_estimator.predict(  # type: ignore[attr-defined]
        model_matrix(test, feature_columns, categorical_columns)
    )
    matrix = confusion_matrix(
        test[DAY_TARGET].astype(str), predictions, labels=list(STATUS_CLASSES)
    )
    return matrix.tolist()


def evaluate_day(
    dataset: pd.DataFrame, seed: int, test_size: float, ablation: bool
) -> tuple[Row, Row, list[list[int]]]:
    options = {"test_size": test_size, "random_state": seed, "refit": False}
    status = train_status_classifier(dataset, **options)
    fatigue = train_fatigue_regressor(dataset, **options)
    sm, fm = status.metrics, fatigue.metrics

    status_row: Row = {
        "algorithm": str(sm["algorithm"]),
        "test_users": int(sm["test_users"]),
        "test_rows": int(sm["test_rows"]),
        "questionnaire_test_rows": int(sm["questionnaire_test_rows"]),
        "f1_macro_majority": float(sm["f1_macro_majority"]),
        "f1_macro_model": float(sm["f1_macro_model"]),
        "f1_macro_questionnaire": sm["f1_macro_questionnaire"],
        **{f"f1_{name}": float(sm[f"f1_{name}"]) for name in STATUS_CLASSES},
    }

    usable = dataset.dropna(subset=[FATIGUE_TARGET, "usuario_id"])
    _, test = split_by_users(usable, test_size=test_size, random_state=seed)
    formula_mae = float(
        mean_absolute_error(
            test[FATIGUE_TARGET].astype("float64"),
            test["fatiga_estimada"].astype("float64").clip(0, 100),
        )
    )
    fatigue_row: Row = {
        "algorithm": str(fm["algorithm"]),
        "test_users": int(fm["test_users"]),
        "test_rows": int(fm["test_rows"]),
        "mae_mean": float(fm["mae_mean"]),
        "mae_formula": formula_mae,
        "mae_model": float(fm["mae_model"]),
    }

    if ablation:
        t11_columns = [
            c for c in day_feature_columns(dataset) if c not in HISTORY_FEATURE_COLUMNS
        ]
        old_status = train_status_classifier(
            dataset, feature_columns=t11_columns, **options
        )
        old_fatigue = train_fatigue_regressor(
            dataset, feature_columns=t11_columns, **options
        )
        status_row["f1_macro_t11"] = float(old_status.metrics["f1_macro_model"])
        status_row["f1_macro_questionnaire_t11"] = old_status.metrics[
            "f1_macro_questionnaire"
        ]
        fatigue_row["mae_t11"] = float(old_fatigue.metrics["mae_model"])

    row = dataset.iloc[[0]]
    latency = _latency_ms(lambda: predict_day(status, fatigue, row))
    status_row["latency_ms"] = latency
    fatigue_row["latency_ms"] = latency
    confusion = _status_confusion(
        status.estimator,
        dataset,
        status.feature_columns,
        status.categorical_columns,
        seed,
        test_size,
    )
    return status_row, fatigue_row, confusion


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def _stats(rows: list[Row], key: str) -> tuple[float, float] | None:
    values = [float(r[key]) for r in rows if r.get(key) is not None]  # type: ignore[arg-type]
    if not values:
        return None
    return float(np.mean(values)), float(np.std(values))


def _es(number: float, digits: int = 0) -> str:
    """Spanish number format: 1.000 and 0,65."""
    text = f"{number:,.{digits}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def _fmt(rows: list[Row], key: str, digits: int = 2, unit: str = "") -> str:
    stats = _stats(rows, key)
    if stats is None:
        return "—"
    mean, std = stats
    text = _es(mean, digits)
    if len(rows) > 1:
        text += f" ± {_es(std, digits)}"
    return f"{text}{unit}"


def _mean(rows: list[Row], key: str) -> float | None:
    stats = _stats(rows, key)
    return None if stats is None else stats[0]


def _algorithms(rows: list[Row]) -> str:
    names = sorted({str(r["algorithm"]) for r in rows})
    return ", ".join(ALGORITHM_LABELS.get(name, name) for name in names)


def _verdict(met: bool) -> str:
    return "**cumplido**" if met else "**no cumplido**"


def build_report(results: dict[str, object]) -> str:
    seeds = results["seeds"]
    users = results["users"]
    load: list[Row] = results.get("load", [])  # type: ignore[assignment]
    status: list[Row] = results.get("status", [])  # type: ignore[assignment]
    fatigue: list[Row] = results.get("fatigue", [])  # type: ignore[assignment]
    lines = [
        "# Evaluación del Motor de IA (T12)",
        "",
        (
            f"Datos: {_es(users)} usuarios sintéticos. Semillas de partición: "
            f"{', '.join(str(s) for s in seeds)} (20 % de usuarios no vistos en cada una)."
        ),
        "Valores: media ± desviación típica entre semillas.",
        "",
    ]
    if load:
        mae = _mean(load, "mae_model_kg") or 0.0
        improvement = _mean(load, "improvement_vs_repeat") or 0.0
        lines += [
            "## Cambio de carga (MAE, kg)",
            "",
            (
                f"Modelo elegido: {_algorithms(load)}. Usuarios de prueba por semilla: "
                f"{int(_mean(load, 'test_users') or 0)}."
            ),
            "",
            "| Método | MAE (kg) |",
            "| --- | --- |",
            f"| Repetir la carga (línea base) | {_fmt(load, 'mae_repeat_kg')} |",
            f"| Fórmula e1RM | {_fmt(load, 'mae_formula_kg')} |",
            f"| Modelo | {_fmt(load, 'mae_model_kg')} |",
            "",
            f"Mejora frente a repetir: {_fmt(load, 'improvement_vs_repeat', 3)}. "
            f"Objetivo (≤ {LOAD_MAE_TARGET_KG:.0f} kg y ≥ 40 % mejor): "
            + _verdict(
                mae <= LOAD_MAE_TARGET_KG and improvement >= LOAD_IMPROVEMENT_TARGET
            )
            + ".",
            "",
        ]
    if status:
        f1 = _mean(status, "f1_macro_model") or 0.0
        f1_q = _mean(status, "f1_macro_questionnaire") or 0.0
        lines += [
            "## Estado del día (F1 macro)",
            "",
            (
                f"Modelo elegido: {_algorithms(status)}. Días de prueba por semilla: "
                f"{_es(_mean(status, 'test_rows') or 0)}, de ellos "
                f"{_es(_mean(status, 'questionnaire_test_rows') or 0)} con cuestionario."
            ),
            "",
            "| Método | Todos los días | Días con cuestionario |",
            "| --- | --- | --- |",
            f"| Clase mayoritaria (línea base) | {_fmt(status, 'f1_macro_majority')} | — |",
        ]
        if any("f1_macro_t11" in r for r in status):
            lines.append(
                f"| Modelo T11 (sin historial de fatiga) | {_fmt(status, 'f1_macro_t11')}"
                f" | {_fmt(status, 'f1_macro_questionnaire_t11')} |"
            )
        lines += [
            (
                f"| Modelo T12 | {_fmt(status, 'f1_macro_model')} | "
                f"{_fmt(status, 'f1_macro_questionnaire')} |"
            ),
            "",
            "F1 por clase (todos los días): "
            + ", ".join(
                f"{name} {_fmt(status, f'f1_{name}')}" for name in STATUS_CLASSES
            )
            + ".",
            "",
            f"Objetivo (≥ {_es(STATUS_F1_TARGET, 2)} y ≥ "
            f"{_es(STATUS_F1_QUESTIONNAIRE_TARGET, 2)} con cuestionario): "
            + _verdict(
                f1 >= STATUS_F1_TARGET and f1_q >= STATUS_F1_QUESTIONNAIRE_TARGET
            )
            + ".",
            "",
        ]
        confusion = results.get("status_confusion")
        if confusion:
            lines += [
                (
                    f"Matriz de confusión (semilla {seeds[0]}; filas = real, "
                    "columnas = predicho):"
                ),
                "",
                "| | " + " | ".join(STATUS_CLASSES) + " |",
                "| --- | " + " | ".join("---" for _ in STATUS_CLASSES) + " |",
            ]
            for name, counts in zip(STATUS_CLASSES, confusion, strict=True):  # type: ignore[arg-type]
                lines.append(f"| {name} | " + " | ".join(_es(c) for c in counts) + " |")
            lines.append("")
    if fatigue:
        mae = _mean(fatigue, "mae_model") or 0.0
        lines += [
            "## Fatiga 0-100 (MAE, puntos)",
            "",
            f"Modelo elegido: {_algorithms(fatigue)}.",
            "",
            "| Método | MAE |",
            "| --- | --- |",
            f"| Predecir la media (línea base) | {_fmt(fatigue, 'mae_mean', 1)} |",
            f"| Fórmula `fatiga_estimada` sola | {_fmt(fatigue, 'mae_formula', 1)} |",
        ]
        if any("mae_t11" in r for r in fatigue):
            lines.append(
                f"| Modelo T11 (sin historial de fatiga) | {_fmt(fatigue, 'mae_t11', 1)} |"
            )
        lines += [
            f"| Modelo T12 | {_fmt(fatigue, 'mae_model', 1)} |",
            "",
            f"Objetivo (MAE ≤ {FATIGUE_MAE_TARGET:.0f}): "
            + _verdict(mae <= FATIGUE_MAE_TARGET)
            + ".",
            "",
        ]
    latencies = [
        (name, _mean(rows, "latency_ms"))
        for name, rows in (("Carga (un ejercicio)", load), ("Estado y fatiga", status))
        if rows
    ]
    if latencies:
        lines += [
            "## Tiempo de predicción",
            "",
            "| Consulta | Mediana |",
            "| --- | --- |",
        ]
        lines += [f"| {name} | {_es(value or 0)} ms |" for name, value in latencies]
        slowest = max(value or 0.0 for _, value in latencies)
        lines += [
            "",
            "Objetivo (< 1 s por consulta): "
            + _verdict(slowest < LATENCY_TARGET_MS)
            + ".",
            "",
        ]
    lines += [
        "## Advertencia",
        "",
        (
            "Son datos sintéticos: las métricas miden cuánto aprende el modelo las reglas "
            "del simulador, no su eficacia con usuarios reales. Las variables de historial "
            "de fatiga (`ml/features.py`) siguen la misma estructura que el simulador "
            "(fatiga sistémica y muscular con decaimiento exponencial), así que en datos "
            "reales la mejora sería menor."
        ),
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate the TrAIn AI-engine models against baselines."
    )
    parser.add_argument("--datos", type=Path, default=Path("train_datos") / "datos")
    parser.add_argument(
        "--salida",
        type=Path,
        default=Path("ml") / "artifacts" / "evaluacion",
        help="carpeta del informe (evaluacion.md y evaluacion.json)",
    )
    parser.add_argument(
        "--modelos",
        nargs="+",
        choices=("carga", "estado", "fatiga"),
        default=["carga", "estado", "fatiga"],
    )
    parser.add_argument("--semillas", nargs="+", type=int, default=[0, 1, 2])
    parser.add_argument("--max-usuarios", type=int, default=None)
    parser.add_argument("--test-size", type=float, default=0.2)
    parser.add_argument(
        "--ablacion",
        action="store_true",
        help="compara también con el modelo de estado/fatiga sin historial (T11)",
    )
    args = parser.parse_args()
    if args.max_usuarios is not None and args.max_usuarios < 2:
        parser.error("--max-usuarios debe ser al menos 2.")

    user_ids = _sample_users(args.datos, args.max_usuarios, args.semillas[0])
    results: dict[str, object] = {"seeds": args.semillas}

    if "carga" in args.modelos:
        loads = load_dataset(args.datos, user_ids)
        results["users"] = int(loads["usuario_id"].nunique())
        rows = []
        for seed in args.semillas:
            rows.append(evaluate_load(loads, seed, args.test_size))
            print(f"[carga, semilla {seed}] {rows[-1]}", flush=True)
        results["load"] = rows
        del loads

    if {"estado", "fatiga"}.intersection(args.modelos):
        days = day_dataset(args.datos, user_ids)
        results["users"] = int(days["usuario_id"].nunique())
        status_rows, fatigue_rows = [], []
        for seed in args.semillas:
            status_row, fatigue_row, confusion = evaluate_day(
                days, seed, args.test_size, args.ablacion
            )
            status_rows.append(status_row)
            fatigue_rows.append(fatigue_row)
            results.setdefault("status_confusion", confusion)
            print(f"[estado, semilla {seed}] {status_row}", flush=True)
            print(f"[fatiga, semilla {seed}] {fatigue_row}", flush=True)
        if "estado" in args.modelos:
            results["status"] = status_rows
        if "fatiga" in args.modelos:
            results["fatigue"] = fatigue_rows

    report = build_report(results)
    args.salida.mkdir(parents=True, exist_ok=True)
    (args.salida / "evaluacion.md").write_text(report, encoding="utf-8")
    (args.salida / "evaluacion.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print()
    print(report)
    print(f"Informe guardado en {args.salida / 'evaluacion.md'}")


if __name__ == "__main__":
    main()
