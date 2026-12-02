import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QFont, QPageSize, QTextCursor
from PySide6.QtWidgets import QApplication

from birch.export.prepare import export_document
from birch.ui.editor.chapters_view import ChaptersView
from birch.ui.editor.manuscript_editor import ManuscriptEditor
from birch.ui.editor.ornaments import DIAMONDS
from birch.ui.editor.pages import page_count, page_geometry
from birch.ui.main_window import MainWindow
from birch.ui.settings_dialog import SettingsDialog

PARAGRAPH = "The river ran under the ice and Anna listened for a long time. " * 6
A4 = QPageSize(QPageSize.PageSizeId.A4)


def long_html(chapters=3, paragraphs=10):
    parts = []
    for chapter in range(chapters):
        parts.append(f"<h1>Chapter {chapter + 1}</h1>")
        parts.extend(f"<p>{chapter}.{index} {PARAGRAPH}</p>" for index in range(paragraphs))
    return "".join(parts)


@pytest.fixture
def editor(qtbot):
    editor = ManuscriptEditor()
    qtbot.addWidget(editor)
    editor.set_base_font(QFont("Serif", 12))
    editor.resize(1000, 700)
    editor.show()
    editor.setHtml(long_html())
    return editor


@pytest.fixture
def view(qtbot):
    view = ChaptersView()
    qtbot.addWidget(view)
    view.editor.set_base_font(QFont("Serif", 12))
    view.resize(1400, 800)
    view.show()
    view.editor.setHtml(long_html())
    view.set_page_options(page_view=True, scroll_by_page=False, side_by_side=True)
    return view


def show_grid(view, qtbot):
    view.editor.set_zoom(25)
    qtbot.waitUntil(lambda: view.grid_shown)
    view.grid.update_scroll_range()


# --- geometry ---------------------------------------------------------------

def test_a4_page_at_96_dpi():
    geometry = page_geometry(96, 100, A4)
    assert (geometry.width, geometry.height) == (794, 1123)
    assert geometry.margin == pytest.approx(94.49, abs=0.01)


def test_page_scales_with_zoom():
    half = page_geometry(96, 50, A4)
    assert (half.width, half.height) == (397, 561)
    assert half.gap == 10


# --- the editor in page view ---------------------------------------------------

def test_page_view_paginates_the_document(editor):
    editor.set_page_view(True)
    geometry = editor.page_geometry
    document = editor.document()
    assert document.pageSize().width() == geometry.width
    assert document.pageSize().height() == geometry.height
    assert page_count(document, geometry) >= 3
    layout, block = document.documentLayout(), document.begin()
    while block.isValid():  # no line crosses a page edge or sits in a margin
        top = layout.blockBoundingRect(block).top()
        for index in range(block.layout().lineCount()):
            line = block.layout().lineAt(index)
            line_top, line_bottom = top + line.y(), top + line.y() + line.height()
            assert geometry.page_at(line_top) == geometry.page_at(line_bottom - 0.01)
            assert line_top % geometry.height >= geometry.margin - 0.5
            assert line_bottom % geometry.height <= geometry.height - geometry.margin + 0.5
        block = block.next()


def test_page_view_survives_resizing_and_zoom(editor, qtbot):
    editor.set_page_view(True)
    editor.resize(600, 500)
    editor.set_zoom(150)
    assert editor.document().pageSize().width() == editor.page_geometry.width
    assert editor.page_geometry.width == page_geometry(editor.logicalDpiY(), 150).width
    assert editor.document().pageSize().height() == editor.page_geometry.height


def test_page_is_centred(editor):
    editor.set_page_view(True)
    margins = editor.viewportMargins()
    assert margins.left() == margins.right() > 0
    assert editor.viewport().width() == editor.page_geometry.width


def test_back_to_draft(editor):
    editor.set_page_view(True)
    editor.set_page_view(False)
    assert editor.page_geometry is None
    assert editor.document().pageSize().height() < 0
    assert editor.document().documentMargin() == 4
    assert editor.viewportMargins().left() == 0


def test_export_ignores_page_view(editor):
    draft = export_document(editor.document(), QFont("Serif", 12), DIAMONDS).toHtml()
    editor.set_page_view(True)
    paged = export_document(editor.document(), QFont("Serif", 12), DIAMONDS)
    assert paged.pageSize().height() < 0
    assert paged.toHtml() == draft


# --- page-by-page scrolling ---------------------------------------------------------

def test_scroll_pages_snaps_to_page_tops(editor):
    editor.set_page_view(True)
    height = editor.page_geometry.height
    bar = editor.verticalScrollBar()
    bar.setValue(int(height * 0.3))
    editor.scroll_pages(1)
    assert bar.value() == height
    editor.scroll_pages(1)
    assert bar.value() == 2 * height
    editor.scroll_pages(-1)
    assert bar.value() == height


def test_draft_scroll_pages_moves_a_screenful(editor):
    bar = editor.verticalScrollBar()
    editor.scroll_pages(1)
    assert bar.value() == editor.viewport().height() - editor.fontMetrics().lineSpacing()


def wheel(qtbot, widget, delta, modifiers=Qt.KeyboardModifier.NoModifier):
    from PySide6.QtGui import QWheelEvent

    position = QPointF(widget.width() / 2, widget.height() / 2)
    event = QWheelEvent(position, QPointF(widget.mapToGlobal(position.toPoint())), QPoint(), QPoint(0, delta),
                        Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)


def test_wheel_jumps_a_page_per_notch(editor, qtbot):
    editor.set_page_view(True)
    editor.scroll_by_page = True
    height = editor.page_geometry.height
    wheel(qtbot, editor.viewport(), -120)
    assert editor.verticalScrollBar().value() == height
    for _ in range(3):  # touchpad: small deltas add up to one notch
        wheel(qtbot, editor.viewport(), -40)
    assert editor.verticalScrollBar().value() == 2 * height


def test_smooth_wheel_is_unchanged(editor, qtbot):
    editor.set_page_view(True)
    wheel(qtbot, editor.viewport(), -120)
    assert 0 < editor.verticalScrollBar().value() < editor.page_geometry.height


def test_page_down_moves_cursor_a_page(editor, qtbot):
    editor.set_page_view(True)
    editor.scroll_by_page = True
    editor.setFocus()
    qtbot.keyClick(editor, Qt.Key.Key_PageDown)
    assert editor.verticalScrollBar().value() == editor.page_geometry.height
    assert editor.textCursor().position() > 0
    rect = editor.cursorRect()
    assert 0 <= rect.top() < editor.viewport().height()
    qtbot.keyClick(editor, Qt.Key.Key_PageUp, Qt.KeyboardModifier.ShiftModifier)
    assert editor.textCursor().hasSelection()


# --- pages side by side -----------------------------------------------------------------

def test_grid_appears_when_zoomed_out(view, qtbot):
    assert not view.grid_shown
    show_grid(view, qtbot)
    assert view.grid.columns() >= 2
    assert not view.minimap.isVisible()
    view.editor.set_zoom(100)
    qtbot.waitUntil(lambda: not view.grid_shown)
    assert view.minimap.isVisible()


def test_no_grid_when_side_by_side_is_off(view, qtbot):
    view.set_page_options(page_view=True, scroll_by_page=False, side_by_side=False)
    view.editor.set_zoom(25)
    qtbot.wait(50)
    assert not view.grid_shown


def test_no_grid_in_draft_view(view, qtbot):
    view.set_page_options(page_view=False, scroll_by_page=False, side_by_side=True)
    view.editor.set_zoom(25)
    qtbot.wait(50)
    assert not view.grid_shown


def test_grid_click_places_cursor_on_the_right_page(view, qtbot):
    show_grid(view, qtbot)
    grid, geometry = view.grid, view.editor.page_geometry
    origin = grid.page_origin(1)  # second page, first line of text
    point = QPointF(origin.x() + geometry.margin + 2, origin.y() + geometry.margin + 2)
    qtbot.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=point.toPoint())
    position = view.editor.textCursor().position()
    block_top = view.document.documentLayout().blockBoundingRect(view.document.findBlock(position)).bottom()
    assert geometry.page_at(block_top) >= 1
    assert grid.hasFocus()
    caret = grid.cursor_rect()
    assert abs(caret.left() - point.x()) < 10 and abs(caret.top() - point.y()) < geometry.margin


def test_typing_in_the_grid_edits_the_document(view, qtbot):
    show_grid(view, qtbot)
    grid = view.grid
    view.editor.moveCursor(QTextCursor.MoveOperation.Start)
    grid.setFocus()
    qtbot.keyClicks(grid, "Hi ")
    assert view.document.toPlainText().startswith("Hi Chapter 1")
    view.editor.undo()
    assert view.document.toPlainText().startswith("Chapter 1")


def test_shift_click_and_double_click_select(view, qtbot):
    show_grid(view, qtbot)
    grid, geometry = view.grid, view.editor.page_geometry
    view.editor.moveCursor(QTextCursor.MoveOperation.Start)
    origin = grid.page_origin(0)
    inside = QPoint(int(origin.x() + geometry.width / 2), int(origin.y() + geometry.height / 2))
    qtbot.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, inside)
    cursor = view.editor.textCursor()
    assert cursor.anchor() == 0 and cursor.position() > 0
    qtbot.mouseDClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=inside)
    selected = view.editor.textCursor().selectedText()
    assert selected and " " not in selected


def test_ctrl_wheel_in_grid_zooms(view, qtbot):
    show_grid(view, qtbot)
    wheel(qtbot, view.grid.viewport(), 120, Qt.KeyboardModifier.ControlModifier)
    assert view.editor.zoom_percent == 35


def test_switching_keeps_the_place(view, qtbot):
    geometry = view.editor.page_geometry
    view.editor.verticalScrollBar().setValue(geometry.page_top(3))
    position = view.first_visible_position()
    show_grid(view, qtbot)
    page = view.editor.page_geometry.page_at(
        view.document.documentLayout().blockBoundingRect(view.document.findBlock(position)).top())
    first = view.grid.first_visible_page()
    assert first <= page < first + view.grid.columns() * 2


def test_go_to_chapter_scrolls_the_grid(view, qtbot):
    show_grid(view, qtbot)
    view.editor.set_zoom(40)  # some pages below the window
    qtbot.waitUntil(lambda: view.grid.verticalScrollBar().maximum() > 0)
    view.go_to_chapter(2)
    assert view.editor.textCursor().block().text() == "Chapter 3"
    assert view.grid.verticalScrollBar().value() > 0
    caret = view.grid.cursor_rect()
    assert 0 <= caret.top() and caret.bottom() <= view.grid.viewport().height()


# --- menu and settings ---------------------------------------------------------------------

@pytest.fixture
def window(qtbot, settings):
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


def test_view_menu_toggles_page_view(window, settings):
    action = window.chapters_view.actions["page_view"]
    assert not action.isChecked() and not window.manuscript_editor.page_view
    action.trigger()
    assert settings.page_view and window.manuscript_editor.page_view
    action.trigger()
    assert not settings.page_view and not window.manuscript_editor.page_view


def test_settings_dialog_stores_page_options(settings, qtbot, window):
    dialog = SettingsDialog(settings)
    qtbot.addWidget(dialog)
    dialog.scrolling_combo.setCurrentIndex(dialog.scrolling_combo.findData(True))
    dialog.zoomed_out_combo.setCurrentIndex(dialog.zoomed_out_combo.findData(False))
    dialog.accept()
    assert settings.scroll_by_page and not settings.pages_side_by_side
    assert window.manuscript_editor.scroll_by_page
    assert not window.chapters_view.pages_side_by_side
