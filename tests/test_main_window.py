from PySide6.QtGui import QFont, QPalette
from PySide6.QtWidgets import QApplication

from birch.settings import THEME_DARK, THEME_LIGHT, THEME_SYSTEM
from birch.ui.main_window import SECTIONS, MainWindow
from birch.ui.settings_dialog import SettingsDialog
from birch.ui.theme import LIGHT_COLORS, NIGHT_COLORS


def make_window(qtbot, settings):
    window = MainWindow(settings)
    qtbot.addWidget(window)
    window.show()
    return window


def window_color():
    return QApplication.instance().palette().color(QPalette.ColorRole.Window).name()


def test_every_section_has_a_view(qtbot, settings):
    window = make_window(qtbot, settings)
    assert window.section_list.count() == len(SECTIONS)
    for row in range(len(SECTIONS)):
        window.section_list.setCurrentRow(row)
        assert window.section_stack.currentIndex() == row
    assert window.section_stack.widget(0) is window.chapters_view
    assert window.chapters_view.editor is window.manuscript_editor
    assert window.section_stack.widget(1) is window.characters_view
    assert window.section_stack.widget(3) is window.boards["technologies"]
    assert window.section_stack.widget(4) is window.boards["objects"]
    assert window.section_stack.widget(len(SECTIONS) - 1) is window.timeline_view
    assert SECTIONS[-1].title == "Timeline" and SECTIONS[-2].title == "Inspirations"
    assert [section.title for section in SECTIONS][2:5] == ["Places", "Technology", "Objects"]


def test_section_list_fits_longest_title(qtbot, settings):
    window = make_window(qtbot, settings)
    metrics = window.section_list.fontMetrics()
    longest = max(metrics.horizontalAdvance(section.title) for section in SECTIONS)
    assert window.section_list_width() >= longest + 20
    assert window.splitter.sizes()[0] == window.section_list_width()


def test_theme_menu_switches_palette(qtbot, settings):
    window = make_window(qtbot, settings)
    assert window.theme_actions[THEME_SYSTEM].isChecked()

    window.theme_actions[THEME_DARK].trigger()
    assert settings.theme == THEME_DARK
    assert window_color() == NIGHT_COLORS[QPalette.ColorRole.Window]

    window.theme_actions[THEME_LIGHT].trigger()
    assert window_color() == LIGHT_COLORS[QPalette.ColorRole.Window]

    window.theme_actions[THEME_SYSTEM].trigger()
    assert settings.theme == THEME_SYSTEM


def test_toggle_night_mode_flips_between_light_and_dark(qtbot, settings):
    window = make_window(qtbot, settings)
    settings.theme = THEME_LIGHT
    window.toggle_night_action.trigger()
    assert settings.theme == THEME_DARK
    window.toggle_night_action.trigger()
    assert settings.theme == THEME_LIGHT


def test_settings_dialog_applies_font(qtbot, settings):
    window = make_window(qtbot, settings)
    dialog = SettingsDialog(settings, window)
    qtbot.addWidget(dialog)
    dialog.font_family_combo.setCurrentFont(QFont("Monospace"))
    dialog.font_size_spin.setValue(19)
    dialog.accept()
    assert window.manuscript_editor.font().pointSize() == 19
    assert not hasattr(dialog, "theme_combo")


def test_about_mentions_author_and_version(qtbot, settings, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from birch import APP_AUTHOR, __version__

    shown = {}
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.setdefault("text", box.text()))
    window = make_window(qtbot, settings)
    window.show_about()
    assert APP_AUTHOR in shown["text"] and __version__ in shown["text"] and "Claude" in shown["text"]


def test_window_geometry_saved_on_close(qtbot, settings):
    window = make_window(qtbot, settings)
    window.close()
    assert settings.window_geometry()


def test_zen_mode_keeps_only_menus_editor_and_status_bar(qtbot, settings):
    window = make_window(qtbot, settings)
    window.show_section("characters")
    window.zen_action.trigger()
    view = window.chapters_view
    assert window.section_stack.currentWidget() is view
    assert not window.section_list.isVisible()
    assert not view.left_column.isVisible() and not view.minimap.isVisible()
    assert view.toolbar.isVisible() and view.editor.isVisible()
    assert window.menuBar().isVisible() and window.statusBar().isVisible()

    window.zen_action.trigger()
    assert window.section_list.isVisible() and view.left_column.isVisible() and view.minimap.isVisible()


def test_zen_mode_steps_aside_for_search_story_check_and_boards(qtbot, settings):
    window = make_window(qtbot, settings)
    view = window.chapters_view
    for leave in (lambda: view.actions["find"].trigger(),
                  lambda: view.actions["story_check"].trigger(),
                  lambda: window.show_section("places")):
        window.zen_action.setChecked(True)
        assert not view.left_column.isVisible()
        leave()
        assert not window.zen_action.isChecked()
        assert window.section_list.isVisible()
    assert not view.left_column.isHidden() and not view.minimap.isHidden()  # back once Chapters shows


def test_translations_are_saved_and_restored(qtbot, settings, tmp_path):
    window = make_window(qtbot, settings)
    view = window.chapters_view
    view.primary_language = "sk"
    view.add_translation("en")
    view.panes[0].editor.setPlainText("Hello")
    assert window.document.modified
    window.document.save(tmp_path / "book.birch")
    other = make_window(qtbot, settings)
    other.document.open(tmp_path / "book.birch")
    qtbot.waitUntil(lambda: not other._loading_story, timeout=5000)
    assert other.chapters_view.primary_language == "sk"
    assert [pane.code for pane in other.chapters_view.panes] == ["en"]
    assert other.chapters_view.panes[0].editor.toPlainText() == "Hello"
    assert not other.document.modified


def test_reopened_translation_with_text_asks_before_removal(qtbot, settings, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    window = make_window(qtbot, settings)
    view = window.chapters_view
    view.primary_language = "sk"
    view.editor.setHtml("<h1>Kapitola 1</h1><p>Text</p>")
    view.add_translation("en")
    cursor = view.panes[0].editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    cursor.insertBlock()
    cursor.insertText("Hello")
    window.document.save(tmp_path / "book.birch")
    other = make_window(qtbot, settings)
    other.document.open(tmp_path / "book.birch")
    qtbot.waitUntil(lambda: not other._loading_story, timeout=5000)
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(1) or QMessageBox.StandardButton.No)
    pane = other.chapters_view.panes[0]
    assert pane.has_content()
    pane.header.remove_button.click()
    assert asked and other.chapters_view.panes
