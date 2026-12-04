"""Local GGUF path helpers — no built-in model catalog.

The app does not ship or advertise model weights. Users place a GGUF file in
``$SPARK_HOME/models`` (or ``SPARK_MODEL_DIR``) and type its filename in the
provider ``model`` field. Keeping this module tiny avoids a catalog, download
state and model-specific metadata drifting from the provider abstraction.
"""

from __future__ import annotations

import os
from pathlib import Path

from spark.config import default_home


def models_dir() -> Path:
    override = os.environ.get("SPARK_MODEL_DIR", "").strip()
    root = Path(override).expanduser() if override else default_home() / "models"
    root.mkdir(parents=True, exist_ok=True)
    return root


__all__ = ["models_dir"]
