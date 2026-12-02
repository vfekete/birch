"""Where Birch keeps its own files (dictionaries, personal word list)."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QStandardPaths

DATA_DIRECTORY_ENV = "BIRCH_DATA_DIR"  # tests point this at a temporary folder


def data_directory() -> Path:
    override = os.environ.get(DATA_DIRECTORY_ENV)
    if override:
        path = Path(override)
    else:
        location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        path = Path(location or Path.home() / ".local" / "share" / "birch")
    path.mkdir(parents=True, exist_ok=True)
    return path
