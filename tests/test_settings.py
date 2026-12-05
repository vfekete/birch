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


def test_recent_files_most_recent_first_without_duplicates(settings):
    for name in ("a", "b", "a", "c"):
        settings.add_recent_file(name)
    assert settings.recent_files == ["c", "a", "b"]
    settings.remove_recent_file("a")
    assert settings.recent_files == ["c", "b"]
    settings.clear_recent_files()
    assert settings.recent_files == []


def test_recent_files_limited(settings):
    for index in range(15):
        settings.add_recent_file(str(index))
    assert len(settings.recent_files) == 10 and settings.recent_files[0] == "14"


def test_autosave_defaults(settings):
    assert settings.autosave_enabled is True
    assert settings.autosave_minutes == 2
    settings.autosave_minutes = 0
    assert settings.autosave_minutes == 1
