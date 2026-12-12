"""English labels for the user interface (the course requires the UI in English).

The database keeps its Spanish names (layer 1 is shared with ``train_datos``);
exercises have ``nombre_en`` in the catalog, and the seven muscle groups are
translated here.
"""

from __future__ import annotations

MUSCLE_GROUPS_EN = {
    "Pecho": "Chest",
    "Espalda": "Back",
    "Cuádriceps": "Quads",
    "Cadena posterior": "Posterior chain",
    "Hombro": "Shoulders",
    "Brazos": "Arms",
    "Core y gemelos": "Core and calves",
}


def muscle_group_en(name: str) -> str:
    return MUSCLE_GROUPS_EN.get(name, name)
