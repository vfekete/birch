import random

import pytest
from PySide6.QtCore import QLocale, QPoint, QPointF, Qt
from PySide6.QtGui import QFont, QTextCursor, QTextDocument, QWheelEvent
from PySide6.QtWidgets import QApplication

from birch.export.prepare import export_document
from birch.ui.editor.chapters_view import ChaptersView
from birch.ui.editor.manuscript_editor import DEFAULT_STYLE_SHEET, ManuscriptEditor
from birch.ui.editor.pages import Paginator, page_format, page_geometry
from birch.ui.main_window import MainWindow
from birch.ui.settings_dialog import SettingsDialog

PARAGRAPH = "The river ran under the ice and Anna listened for a long time. " * 6
A4 = page_format("a4")


def long_html(chapters=3, paragraphs=10):
    parts = []
    for chapter in range(chapters):
        parts.append(f"<h1>Chapter {chapter + 1}</h1>")
        parts.extend(f"<p>{chapter}.{index} {PARAGRAPH}</p>" for index in range(paragraphs))
    return "".join(parts)


def laid_out_document(html, width=600.0):
    document = QTextDocument()
    document.setDefaultStyleSheet(DEFAULT_STYLE_SHEET)
    document.setDefaultFont(QFont("Serif", 12))
    document.setDocumentMargin(0)
    document.setTextWidth(width)
    document.setHtml(html)
    return document


def assert_valid_breaks(document, paginator):
    """Every page starts at a line top, and no line crosses a page's bottom."""
    layout, block = document.documentLayout(), document.begin()
    starts = paginator.starts
    line_tops = set()
    while block.isValid():
        top = layout.blockBoundingRect(block).top()
        for index in range(block.layout().lineCount()):
            line = block.layout().lineAt(index)
            line_top, line_bottom = top + line.y(), top + line.y() + line.height()
            line_tops.add(line_top)
            page = paginator.page_of_y(line_top)
            assert line_bottom <= starts[page] + paginator.text_height + 0.01
        block = block.next()
    assert set(starts[1:]) <= line_tops


@pytest.fixture
def view(qtbot):
    view = ChaptersView()
    qtbot.addWidget(view)
    view.editor.set_base_font(QFont("Serif", 12))
    view.resize(1400, 800)
    view.show()
    view.editor.setHtml(long_html())
    view.set_page_options(page_view=True, scroll_by_page=False, side_by_side=True)
    view.run_pending_layout()
    return view


# --- geometry and page breaks -------------------------------------------------

def test_a4_page_at_96_dpi():
    geometry = page_geometry(96, A4)
    assert (geometry.width, geometry.height) == (794, 1123)
    assert geometry.margin == pytest.approx(94.49, abs=0.01)
    assert geometry.text_width == pytest.approx(794 - 2 * 94.49, abs=0.02)


def test_paginator_breaks_at_lines(qapp):
    document = laid_out_document(long_html(4, 12))
    paginator = Paginator(document, 700)
    paginator.extend_all()
    assert paginator.complete and paginator.page_count() >= 4
    assert_valid_breaks(document, paginator)


def test_every_chapter_starts_a_page(qapp):
    document = laid_out_document("<p>A preface.</p>" + long_html(4, 3))
    paginator = Paginator(document, 5000)  # pages tall enough for a whole chapter
    paginator.extend_all()
    layout, block, heading_tops = document.documentLayout(), document.begin(), []
    while block.isValid():
        if block.blockFormat().headingLevel() == 1:
            heading_tops.append(layout.blockBoundingRect(block).top())
        block = block.next()
    assert paginator.starts == [0.0] + heading_tops  # the preface has a page of its own
    assert_valid_breaks(document, paginator)


def test_paginator_is_lazy(qapp):
    document = laid_out_document(long_html(6, 12))
    paginator = Paginator(document, 500)
    paginator.extend_to_page(1)  # page 1 and where it ends
    assert not paginator.complete and paginator.page_count() == 3
    assert paginator.estimated_page_count() > 3


@pytest.mark.parametrize("seed", range(6))
def test_paginator_after_edits_matches_a_fresh_one(qapp, seed):
    rng = random.Random(seed)
    document = laid_out_document(long_html(3, 10))
    paginator = Paginator(document, 500)
    paginator.set_enabled(True)
    paginator.extend_all()
    for _ in range(25):
        cursor = QTextCursor(document)
        cursor.setPosition(rng.randint(0, document.characterCount() - 1))
        action = rng.choice(["type", "enter", "delete", "paste"])
        if action == "type":
            cursor.insertText("several more words " * rng.randint(1, 8))
        elif action == "enter":
            cursor.insertBlock()
        elif action == "delete":
            cursor.movePosition(QTextCursor.MoveOperation.NextWord, QTextCursor.MoveMode.KeepAnchor,
                                rng.randint(1, 40))
            cursor.removeSelectedText()
        else:
            cursor.insertHtml(f"<p>{PARAGRAPH}</p><h1>Inserted</h1>")
        paginator.extend_all()
        fresh = Paginator(document, 500)
        fresh.extend_all()
        assert paginator.starts == fresh.starts, action


# --- the editor's two layouts ----------------------------------------------------

@pytest.fixture
def editor(qtbot):
    editor = ManuscriptEditor()
    qtbot.addWidget(editor)
    editor.set_base_font(QFont("Serif", 12))
    editor.resize(1000, 700)
    editor.show()
    editor.setHtml(long_html())
    return editor


def test_reference_layout_ignores_zoom(editor):
    editor.set_reference_width(600)
    editor.set_zoom(200)
    document = editor.document()
    assert document.textWidth() == 600
    assert document.documentMargin() == 4  # never changed: Qt counts that as an edit
    assert document.defaultFont().pointSizeF() == 12
    editor.set_reference_width(None)
    assert document.defaultFont().pointSizeF() == 24
    assert document.documentMargin() == 4
    assert editor.lineWrapMode() == editor.LineWrapMode.WidgetWidth


def test_export_ignores_page_view(editor):
    draft = export_document(editor.document(), QFont("Serif", 12)).toHtml()
    editor.set_reference_width(600)
    paged = export_document(editor.document(), QFont("Serif", 12))
    assert paged.pageSize().height() < 0
    assert paged.toHtml() == draft


def test_draft_scroll_pages_moves_a_screenful(editor):
    editor.scroll_pages(1)
    assert editor.verticalScrollBar().value() == editor.viewport().height() - editor.fontMetrics().lineSpacing()


def wheel(widget, delta, modifiers=Qt.KeyboardModifier.NoModifier):
    position = QPointF(widget.width() / 2, widget.height() / 2)
    event = QWheelEvent(position, QPointF(widget.mapToGlobal(position.toPoint())), QPoint(), QPoint(0, delta),
                        Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)


def test_draft_wheel_by_page_with_touchpad_deltas(editor):
    editor.scroll_by_page = True
    step = editor.viewport().height() - editor.fontMetrics().lineSpacing()
    wheel(editor.viewport(), -120)
    assert editor.verticalScrollBar().value() == step
    for _ in range(3):
        wheel(editor.viewport(), -40)
    assert editor.verticalScrollBar().value() == 2 * step


# --- the page view ---------------------------------------------------------------

def test_page_view_shows_pages(view):
    assert view.page_view_shown
    assert view.editor.reference_layout
    inset = view.page_view.inset
    assert inset > 0
    assert view.document.textWidth() == pytest.approx(view.page_view.page_geometry.text_width + 2 * inset, abs=1)
    assert len(view.page_view.visible_pages()) >= 1


def test_zoom_keeps_page_breaks(view, qtbot):
    paginator = view.page_view.paginator
    paginator.extend_all()
    before = list(paginator.starts)
    for zoom in (40, 175, 300):
        view.editor.set_zoom(zoom)
        paginator.extend_all()
        assert paginator.starts == before
    assert view.document.defaultFont().pointSizeF() == 12


def test_side_by_side_when_zoomed_out(view):
    pages = view.page_view
    assert pages.columns() == 1
    view.editor.set_zoom(30)
    assert pages.columns() >= 2
    view.set_page_options(page_view=True, scroll_by_page=False, side_by_side=False)
    assert pages.columns() == 1


def test_a_short_story_is_centred_side_by_side(view):
    """A wide window has room for two pages, but an empty story has one: it sits in the middle."""
    pages = view.page_view
    view.editor.set_zoom(30)
    view.editor.setHtml("<p>Short.</p>")
    view.run_pending_layout()
    assert pages.paginator.estimated_page_count() == 1
    assert pages.columns() == 1
    width, _ = pages.page_size_on_screen()
    left = pages.page_origin(0).x()
    right = pages.viewport().width() - (left + width)
    assert abs(left - right) <= 1


def test_click_places_cursor_on_the_right_page(view, qtbot):
    pages = view.page_view
    view.editor.set_zoom(30)
    geometry, zoom = pages.page_geometry, pages.zoom
    origin = pages.page_origin(1)
    point = QPointF(origin.x() + (geometry.margin + 2) * zoom, origin.y() + (geometry.margin + 2) * zoom)
    qtbot.mouseClick(pages.viewport(), Qt.MouseButton.LeftButton, pos=point.toPoint())
    position = view.editor.textCursor().position()
    block = view.document.findBlock(position)
    line = block.layout().lineForTextPosition(position - block.position())
    line_top = view.document.documentLayout().blockBoundingRect(block).top() + line.y()
    assert pages.paginator.page_of_y(line_top) == 1
    assert pages.hasFocus()
    caret = pages.cursor_rect()
    assert abs(caret.left() - point.x()) < 6 and abs(caret.top() - point.y()) < 6


def test_typing_in_the_page_view_edits_the_document(view, qtbot):
    pages = view.page_view
    view.editor.moveCursor(QTextCursor.MoveOperation.Start)
    pages.setFocus()
    qtbot.keyClicks(pages, "Hi ")
    assert view.document.toPlainText().startswith("Hi Chapter 1")
    view.editor.undo()
    assert view.document.toPlainText().startswith("Chapter 1")


def test_shift_click_and_double_click_select(view, qtbot):
    pages = view.page_view
    view.editor.moveCursor(QTextCursor.MoveOperation.Start)
    origin, geometry, zoom = pages.page_origin(0), pages.page_geometry, pages.zoom
    inside = QPoint(int(origin.x() + geometry.width * zoom / 2), int(origin.y() + geometry.height * zoom / 2))
    qtbot.mouseClick(pages.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, inside)
    cursor = view.editor.textCursor()
    assert cursor.anchor() == 0 and cursor.position() > 0
    qtbot.mouseDClick(pages.viewport(), Qt.MouseButton.LeftButton, pos=inside)
    selected = view.editor.textCursor().selectedText()
    assert selected and " " not in selected


def test_ctrl_wheel_zooms_without_relayout(view):
    width = view.document.textWidth()
    wheel(view.page_view.viewport(), 120, Qt.KeyboardModifier.ControlModifier)
    assert view.editor.zoom_percent == 110
    assert view.document.textWidth() == width


def test_wheel_by_page_jumps_a_row(view):
    view.editor.scroll_by_page = True
    pages = view.page_view
    wheel(pages.viewport(), -120)
    assert pages.verticalScrollBar().value() == int(pages.row_height())


def test_go_to_chapter_scrolls_the_page_view(view):
    view.go_to_chapter(2)
    assert view.editor.textCursor().block().text() == "Chapter 3"
    assert view.page_view.verticalScrollBar().value() > 0
    caret = view.page_view.cursor_rect()
    assert 0 <= caret.top() and caret.bottom() <= view.page_view.viewport().height()


def cursor_on_screen(view):
    if view.page_view_shown:
        rect, height = view.page_view.cursor_rect(), view.page_view.viewport().height()
    else:
        rect, height = view.editor.cursorRect(), view.editor.viewport().height()
    return 0 <= rect.top() and rect.bottom() <= height


def test_switching_views_and_zooming_keep_the_cursor_on_screen(view):
    view.go_to_chapter(2)
    for page_view, zoom in ((False, 100), (False, 170), (True, 170), (True, 60), (False, 60)):
        view.set_page_options(page_view=page_view, scroll_by_page=False, side_by_side=True)
        view.editor.set_zoom(zoom)
        view.run_pending_layout()
        assert cursor_on_screen(view), (page_view, zoom)
        assert view.editor.textCursor().block().text() == "Chapter 3"


def test_page_count_is_reported(qtbot):
    view = ChaptersView()
    qtbot.addWidget(view)
    view.resize(1000, 700)
    view.show()
    view.editor.setHtml(long_html())
    reports = []
    view.page_count_changed.connect(lambda pages, final: reports.append((pages, final)))
    view.set_page_options(page_view=True, scroll_by_page=False, side_by_side=True)
    qtbot.waitUntil(lambda: reports and reports[-1][1], timeout=3000)
    assert reports[-1][0] == view.page_view.paginator.page_count() >= 2


# --- loading, waiter, status bar ----------------------------------------------------

def test_quick_tasks_never_show_the_waiter(view, qtbot):
    from PySide6.QtWidgets import QProgressDialog

    from birch.ui.tasks import run_with_waiter

    def steps():
        yield (1, 2)
        yield (2, 2)

    run_with_waiter(view, "Quick", steps())
    qtbot.wait(600)  # longer than the waiter's delay
    assert not [dialog for dialog in view.findChildren(QProgressDialog) if dialog.isVisible()]


def test_chunked_loading_matches_set_html(view, monkeypatch, qtbot):
    from birch.ui.editor import loading

    reference = QTextDocument()
    reference.setDefaultStyleSheet(DEFAULT_STYLE_SHEET)
    reference.setHtml(long_html(5, 20))
    html = reference.toHtml()
    monkeypatch.setattr(loading, "SMALL_HTML", 0)
    monkeypatch.setattr(loading, "CHUNK_CHARACTERS", 3000)
    monkeypatch.setattr("birch.ui.tasks.SLICE_MS", 0)  # one step per slice: every progress is reported
    done, progress = [], []
    task = view.load_manuscript(html, 100, 500, on_finished=lambda: done.append(True))
    task.progressed.connect(lambda value, total: progress.append(value * 100 // total))
    qtbot.waitUntil(lambda: bool(done), timeout=10_000)
    assert progress == sorted(progress) and progress[-1] == 100
    assert any(80 <= value < 100 for value in progress)  # reading in chunks is most of the work
    expected = QTextDocument()
    expected.setDefaultStyleSheet(DEFAULT_STYLE_SHEET)
    expected.setHtml(html)
    assert view.document.toPlainText() == expected.toPlainText()
    assert view.chapter_index.titles == [f"Chapter {n}" for n in range(1, 6)]
    assert view.editor.textCursor().position() == 500
    assert not view.document.isUndoAvailable()


@pytest.fixture
def window(qtbot, settings):
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


def test_cancelled_loading_leaves_an_empty_story(window, monkeypatch, tmp_path):
    from birch.ui.editor import loading

    monkeypatch.setattr(loading, "SMALL_HTML", 0)
    monkeypatch.setattr(loading, "CHUNK_CHARACTERS", 200)
    window.manuscript_editor.setHtml(long_html(10, 30))
    window.document.save(tmp_path / "long.birch")
    window.document.story.manuscript_html = window.manuscript_editor.toHtml()
    monkeypatch.setattr("birch.ui.tasks.SLICE_MS", 0)
    task = window.chapters_view.load_manuscript(window.document.story.manuscript_html, 100, 0,
                                                on_cancelled=window._story_load_cancelled)
    assert task.running
    task.cancel()
    assert window.document.path is None
    assert window.manuscript_editor.toPlainText() == ""


def test_word_count_uses_locale_grouping(window):
    QLocale.setDefault(QLocale("de_CH"))
    try:
        window._show_word_count(1234567)
        assert window.word_count_label.text() == "1'234'567 words"
        QLocale.setDefault(QLocale("sk_SK"))
        window._show_word_count(1234567)
        assert window.word_count_label.text() == "1 234 567 words"
        window._show_page_count(8393, False)
        assert window.page_count_label.text() == "about 8 393 pages…"
        window._show_page_count(1, True)
        window._show_word_count(1)
        assert window.page_count_label.text() == "1 page" and window.word_count_label.text() == "1 word"
    finally:
        QLocale.setDefault(QLocale.system())


def test_view_menu_toggles_page_view(window, settings):
    action = window.chapters_view.actions["page_view"]
    assert not action.isChecked() and not window.chapters_view.page_view_shown
    action.trigger()
    assert settings.page_view and window.chapters_view.page_view_shown
    assert window.page_count_label.isVisible()
    action.trigger()
    assert not settings.page_view and not window.chapters_view.page_view_shown
    assert not window.page_count_label.isVisible()


def test_page_view_switches_every_translation(window):
    view = window.chapters_view
    view.primary_language = "en"
    view.add_translation("de")
    view.add_translation("fr")
    for shown in (True, False, True):
        view.actions["page_view"].setChecked(shown)
        view.page_view_toggled.emit(shown)
        assert all(pane.page_view_shown == shown for pane in view.panes)


def test_settings_dialog_stores_page_options(settings, qtbot, window):
    dialog = SettingsDialog(settings)
    qtbot.addWidget(dialog)
    dialog.scrolling_combo.setCurrentIndex(dialog.scrolling_combo.findData(True))
    dialog.zoomed_out_combo.setCurrentIndex(dialog.zoomed_out_combo.findData(False))
    dialog.accept()
    assert settings.scroll_by_page and not settings.pages_side_by_side
    assert window.manuscript_editor.scroll_by_page
    assert not window.chapters_view.page_view.side_by_side


@pytest.mark.parametrize("start_in_page_view", [False, True])
def test_layout_changes_never_mark_the_story_modified(qtbot, settings, tmp_path, start_in_page_view):
    """Switching views, zooming and changing the font change the layout, not the story."""
    settings.page_view = start_in_page_view
    window = MainWindow(settings)
    window.show()
    try:
        document = window.manuscript_editor.document()

        def unchanged():
            assert not window.document.modified and not document.isModified()
            assert not document.isUndoAvailable()

        unchanged()
        settings.page_view = not start_in_page_view
        window.chapters_view.zoom_by(1)
        settings.editor_font = QFont("Monospace", 14)
        window.resize(window.width() - 120, window.height())
        qtbot.wait(100)
        unchanged()
        story = tmp_path / "story.birch"
        window.manuscript_editor.setHtml(long_html(2, 5))
        window.document.save(story)
        window.open_path(str(story))
        window.chapters_view.run_pending_layout()
        unchanged()
        settings.page_view = start_in_page_view
        window.chapters_view.zoom_by(-1)
        window.chapters_view.run_pending_layout()
        qtbot.wait(100)
        unchanged()
    finally:
        window.document.set_modified(False)
        window.close()
        window.deleteLater()


def test_keys_typed_while_laying_out_wait_their_turn(qtbot):
    from types import SimpleNamespace

    from PySide6.QtTest import QTest
    view = ChaptersView()
    qtbot.addWidget(view)
    view.show()
    view.editor.setPlainText("text")
    view._layout_task = SimpleNamespace(running=True)  # a relayout after a width change
    QTest.keyClicks(view.editor, "ab")
    assert view.document.toPlainText() == "text" and len(view._held_keys) == 2
    view._layout_task = SimpleNamespace(running=False)
    view._type_held_keys()
    assert view.document.toPlainText() == "abtext"
