"""End-to-end: generate a tiny dataset, train from the CLI, load elsewhere.

Training with ``python -m ml.train`` used to pickle the artifact classes as
``__main__.*``, so nothing but the training script itself could load them.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.day_models import load_fatigue_regressor, load_status_classifier, predict_day
from ml.features import day_dataset, load_dataset
from ml.models import DayStatusClassifier, FatigueRegressor, LoadRegressor
from ml.train import load_load_regressor, recommend_load


def test_artifact_classes_live_in_an_importable_module() -> None:
    for cls in (LoadRegressor, DayStatusClassifier, FatigueRegressor):
        assert cls.__module__ == "ml.models"


def test_cli_artifacts_load_in_another_process(tmp_path: Path) -> None:
    data = tmp_path / "datos"
    artifacts = tmp_path / "artifacts"
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    subprocess.run(
        [
            sys.executable,
            "generar.py",
            "--usuarios",
            "8",
            "--meses",
            "3",
            "--procesos",
            "1",
            "--salida",
            str(data),
        ],
        cwd=ROOT / "train_datos",
        env=env,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "ml.train",
            "--datos",
            str(data),
            "--salida",
            str(artifacts),
        ],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
    )

    load_model = load_load_regressor(artifacts / "load_regressor.joblib")
    status = load_status_classifier(artifacts / "status_classifier.joblib")
    fatigue = load_fatigue_regressor(artifacts / "fatigue_regressor.joblib")

    load_row = load_dataset(data).query("tipo_carga == 'externa'").iloc[[0]]
    recommendation = recommend_load(
        load_model,
        load_row,
        previous_effective_load_kg=float(load_row["carga_efectiva_anterior"].iloc[0]),
        increment_kg=float(load_row["incremento_kg"].iloc[0]),
        lower_body=False,
    )
    assert pd.notna(recommendation.suggested_load_kg)

    day = predict_day(status, fatigue, day_dataset(data).iloc[[0]])
    assert day.status in {"entrenar", "suave", "descansar"}

    report = tmp_path / "evaluacion"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "ml.evaluate",
            "--datos",
            str(data),
            "--salida",
            str(report),
            "--semillas",
            "0",
            "--ablacion",
        ],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
    )
    text = (report / "evaluacion.md").read_text(encoding="utf-8")
    for section in (
        "Cambio de carga",
        "Estado del día",
        "Fatiga",
        "Tiempo de predicción",
    ):
        assert section in text
    assert "Modelo T11" in text
