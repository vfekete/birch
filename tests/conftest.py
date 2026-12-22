import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings

from birch.settings import Settings


@pytest.fixture(scope="session", autouse=True)
def bundled_fonts(qapp):
    """The book font, as the app registers it at startup."""
    from birch.fonts import load_bundled_fonts

    return load_bundled_fonts()


@pytest.fixture
def settings(tmp_path):
    store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return Settings(store)


@pytest.fixture(autouse=True)
def private_data_directory(tmp_path, monkeypatch):
    """Dictionaries and the personal word list go to a temporary folder, never the real one."""
    monkeypatch.setenv("BIRCH_DATA_DIR", str(tmp_path / "data"))


@pytest.fixture(autouse=True)
def no_unexpected_dialogs(monkeypatch):
    """Modal dialogs would hang the run; tests that expect one patch it themselves."""
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    def unexpected(*args, **kwargs):
        raise AssertionError(f"unexpected dialog: {args[1:3]}")

    from birch.ui.boards.picture_frame import PictureFrameDialog

    monkeypatch.setattr(PictureFrameDialog, "exec", unexpected)
    for name in ("question", "critical", "warning", "information"):
        monkeypatch.setattr(QMessageBox, name, unexpected)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", unexpected)
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", unexpected)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", unexpected)
