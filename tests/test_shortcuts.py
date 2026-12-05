from PySide6.QtGui import QAction

from birch.ui.main_window import MainWindow
from birch.ui.shortcuts_dialog import GESTURES, conflicts, menu_shortcuts


def make_window(qtbot, settings):
    window = MainWindow(settings)
    qtbot.addWidget(window)
    window.show()
    return window


def test_no_two_actions_share_a_shortcut(qtbot, settings):
    window = make_window(qtbot, settings)
    actions = window.findChildren(QAction)
    assert conflicts(actions) == {}


def test_overview_lists_menu_shortcuts_and_gestures(qtbot, settings):
    window = make_window(qtbot, settings)
    rows = menu_shortcuts(window.menuBar())
    texts = {(path, text): keys for path, text, keys in rows}
    assert texts[("File", "Save")] == "Ctrl+S"
    assert texts[("View", "Story check")] == "Ctrl+Shift+K"
    assert texts[("Help", "Keyboard shortcuts")] == "F1"
    assert texts[("View", "Reset zoom")] == "Ctrl+0"  # not its live text “100 %”
    window.shortcuts_action.trigger()
    dialog = window.shortcuts_dialog
    assert dialog.isVisible() and not dialog.isModal()
    assert len(dialog.visible_rows()) == len(rows) + len(GESTURES)
    dialog.filter_edit.setText("shift+drag")
    assert {keys for _text, keys in dialog.visible_rows()} == {
        "Shift+drag from one to the other", "Shift+drag from one box to another", "Shift+drag between them"}
    dialog.filter_edit.setText("ctrl+s")
    assert ("Save", "Ctrl+S") in dialog.visible_rows()
    window.shortcuts_action.trigger()
    assert window.shortcuts_dialog is dialog  # one window, brought to the front
