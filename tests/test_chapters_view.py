import pytest
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from birch.ui.editor.chapters_view import ChaptersView, count_words


@pytest.fixture
def view(qtbot):
    view = ChaptersView()
    qtbot.addWidget(view)
    view.editor.set_base_font(QFont("Serif", 12))
    view.resize(900, 600)
    view.show()
    view.editor.setHtml("<h1>One</h1><p>alpha beta</p><h1>Two</h1><p>gamma</p><h1>Three</h1><p>delta</p>")
    view.refresh_chapters()
    return view


def panel_titles(view):
    return [view.chapter_panel.list.item(i).text() for i in range(view.chapter_panel.list.count())]


def test_count_words():
    assert count_words("Don't stop — it's well-known, 3 times.") == 6


def test_list_shows_chapters_and_word_count(view, qtbot):
    assert panel_titles(view) == ["One", "Two", "Three"]
    with qtbot.waitSignal(view.word_count_changed) as signal:
        view.refresh_chapters()
    assert signal.args == [7]
    assert view.chapter_panel.list.item(0).toolTip() == "3 words"


def test_go_to_chapter_moves_cursor(view):
    view.go_to_chapter(2)
    assert view.editor.textCursor().block().text() == "Three"
    view.refresh_chapters()
    assert view.chapter_panel.selected() == 2


def test_panel_operations(view):
    view.move_chapter(0, 2)
    assert panel_titles(view) == ["Two", "Three", "One"]
    view.duplicate_chapter(0)
    assert panel_titles(view) == ["Two", "Two", "Three", "One"]
    view.delete_chapter(1)
    assert panel_titles(view) == ["Two", "Three", "One"]


def test_cut_and_paste_chapter(view):
    view.cut_chapter(0)
    assert panel_titles(view) == ["Two", "Three"]
    view.paste_chapters(1)
    assert panel_titles(view) == ["Two", "Three", "One"]


def test_paste_without_chapters_on_clipboard(view, qtbot):
    QApplication.clipboard().setText("plain")
    with qtbot.waitSignal(view.message) as signal:
        view.paste_chapters(0)
    assert "no chapters" in signal.args[0]


def test_new_chapter_numbering(view):
    view.go_to_chapter(2)
    view.new_chapter()
    view.refresh_chapters()
    assert panel_titles(view)[-1] == "Chapter 4"


def test_search_selects_hit_in_editor(view):
    view.open_search()
    view.search_panel.find_edit.setText("gamma")
    view.search_panel.refresh()
    view.search_panel.activate(0)
    assert view.editor.textCursor().selectedText() == "gamma"


def test_minimap_click_scrolls(view, qtbot):
    view.editor.setPlainText("\n".join(f"line {i}" for i in range(2000)))
    QApplication.processEvents()
    bar = view.editor.verticalScrollBar()
    assert bar.maximum() > 0
    view.minimap.scroll_to(view.minimap.height() - 1)
    assert bar.value() > 0
    track = view.minimap.height() - view.minimap.viewport_rect().height()
    view.minimap.drag_to(0, track)
    assert bar.value() == bar.maximum()
    view.minimap.drag_to(bar.maximum(), -track / 2)
    assert abs(bar.value() - bar.maximum() / 2) < bar.maximum() * 0.02
    view.minimap.repaint()
