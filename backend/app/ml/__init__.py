"""HeatShed ML pipeline: dataset ingestion, physics-surrogate and data-driven models, model
registry with validation gates, and predictions. See docs/ml/README.md.

Honesty rules enforced in code:
* Models trained on physics-model output are labelled SURROGATE and never called measurements.
* Models trained on SAMPLE files can never be promoted.
* No model is marked as validated for Kerala factories: none of the datasets come from them.
"""
import os
from pathlib import Path

from app.config import BACKEND_DIR


def ml_dir() -> Path:
    d = Path(os.getenv("HEATSHED_ML_DIR", str(BACKEND_DIR.parent / "data" / "ml")))
    for sub in ("raw", "processed", "models"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d
