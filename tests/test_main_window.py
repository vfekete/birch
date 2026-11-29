from PySide6.QtGui import QFont, QPalette
from PySide6.QtWidgets import QApplication

from birch.ui.main_window import SECTIONS, MainWindow, PlaceholderView
from birch.ui.settings_dialog import SettingsDialog
from birch.ui.theme import NIGHT_COLORS


def make_window(qtbot, settings):
    window = MainWindow(settings)
    qtbot.addWidget(window)
    window.show()
    return window


def test_every_section_has_a_view(qtbot, settings):
    window = make_window(qtbot, settings)
    assert window.section_list.count() == len(SECTIONS)
    for row in range(len(SECTIONS)):
        window.section_list.setCurrentRow(row)
        assert window.section_stack.currentIndex() == row
    assert window.section_stack.widget(0) is window.manuscript_editor
    assert isinstance(window.section_stack.widget(1), PlaceholderView)


def test_night_mode_toggle_changes_palette(qtbot, settings):
    window = make_window(qtbot, settings)
    window.night_mode_action.trigger()
    assert settings.night_mode is True
    window_color = QApplication.instance().palette().color(QPalette.ColorRole.Window)
    assert window_color.name() == NIGHT_COLORS[QPalette.ColorRole.Window]
    window.night_mode_action.trigger()
    assert settings.night_mode is False


def test_settings_dialog_applies_font(qtbot, settings):
    window = make_window(qtbot, settings)
    dialog = SettingsDialog(settings, window)
    qtbot.addWidget(dialog)
    dialog.font_family_combo.setCurrentFont(QFont("Monospace"))
    dialog.font_size_spin.setValue(19)
    dialog.night_mode_checkbox.setChecked(True)
    dialog.accept()
    assert window.manuscript_editor.font().pointSize() == 19
    assert window.night_mode_action.isChecked()


def test_window_geometry_saved_on_close(qtbot, settings):
    window = make_window(qtbot, settings)
    window.close()
    assert settings.window_geometry()
