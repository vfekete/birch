from PySide6.QtGui import QFont


def test_defaults(settings):
    assert settings.night_mode is False
    assert settings.editor_font.pointSize() > 0


def test_values_persist_and_signal(settings, qtbot):
    with qtbot.waitSignal(settings.changed):
        settings.night_mode = True
    settings.editor_font = QFont("Monospace", 15)
    settings.sync()
    assert settings.night_mode is True
    assert settings.editor_font.family() == "Monospace"
    assert settings.editor_font.pointSize() == 15


def test_unchanged_value_does_not_signal(settings, qtbot):
    settings.night_mode = False
    with qtbot.assertNotEmitted(settings.changed):
        settings.night_mode = False
