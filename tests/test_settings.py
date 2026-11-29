import pytest
from PySide6.QtGui import QFont

from birch.settings import THEME_DARK, THEME_LIGHT, THEME_SYSTEM


def test_defaults(settings):
    assert settings.theme == THEME_SYSTEM
    assert settings.editor_font.pointSize() > 0


def test_values_persist_and_signal(settings, qtbot):
    with qtbot.waitSignal(settings.changed):
        settings.theme = THEME_DARK
    settings.editor_font = QFont("Monospace", 15)
    settings.sync()
    assert settings.theme == THEME_DARK
    assert settings.editor_font.family() == "Monospace"
    assert settings.editor_font.pointSize() == 15


def test_unchanged_value_does_not_signal(settings, qtbot):
    settings.theme = THEME_LIGHT
    with qtbot.assertNotEmitted(settings.changed):
        settings.theme = THEME_LIGHT


def test_unknown_theme_rejected(settings):
    with pytest.raises(ValueError):
        settings.theme = "purple"
