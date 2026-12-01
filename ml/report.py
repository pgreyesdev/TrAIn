"""Console report helpers shared by the AI-engine training scripts."""

from __future__ import annotations

from pathlib import Path

from ml.estimators import ALGORITHM_LABELS
from ml.models import Metrics


def print_candidates(
    metrics: Metrics, prefix: str, suffix: str, name: str, unit: str
) -> None:
    scores = {
        key.removeprefix(prefix).removesuffix(suffix): value
        for key, value in metrics.items()
        if key.startswith(prefix) and key.endswith(suffix) and value is not None
    }
    if not scores:
        return
    parts = [
        f"{ALGORITHM_LABELS.get(algorithm, algorithm)} {float(value):.2f}"
        f"{(' ' + unit) if unit else ''}"
        for algorithm, value in scores.items()
    ]
    chosen = ALGORITHM_LABELS.get(str(metrics.get("algorithm")), "?")
    print(f"Selección en usuarios de validación ({name}): {', '.join(parts)}.")
    print(f"  Elegido: {chosen}.")


def print_target(text: str, met: bool) -> None:
    print(f"{text}: {'CUMPLIDO' if met else 'NO CUMPLIDO'}.")


def print_footer(test_users: int, artifact_path: str | Path) -> None:
    if test_users < 20:
        print(f"Nota: solo {test_users} usuarios evaluados; resultado preliminar.")
    print("Nota: datos sintéticos; miden cuánto aprende el modelo las reglas del")
    print("simulador y no demuestran eficacia en usuarios reales.")
    print("Modelo final reentrenado con todos los datos disponibles.")
    print(f"Artefacto: {artifact_path}")
