"""TrAIn backend (FastAPI).

The repository root is put on ``sys.path`` so the backend imports the simulator
(``train_datos.simulador``) and the AI engine (``ml``) the same way ``ml`` does:
layer 3 is computed with the very same functions used for training.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
