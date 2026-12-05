import pytest
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QFont, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtTest import QTest

from birch.ui.editor.chapters import find_chapters
from birch.ui.editor.manuscript_editor import CHAPTER_TOP_MARGIN, ManuscriptEditor
from birch.ui.editor.ornaments import SCENE_BREAK_TEXT


@pytest.fixture
def editor(qtbot):
    editor = ManuscriptEditor()
    qtbot.addWidget(editor)
    editor.set_base_font(QFont("Serif", 12))
    return editor


def type_text(editor, text):
    editor.textCursor().insertText(text)


def test_paragraph_level_and_chapter_heading(editor):
    type_text(editor, "The beginning")
    editor.set_paragraph_level(1)
    block = editor.document().begin()
    assert block.blockFormat().headingLevel() == 1
    assert block.blockFormat().topMargin() == CHAPTER_TOP_MARGIN
    assert [c.title for c in find_chapters(editor.document())] == ["The beginning"]
    editor.set_paragraph_level(0)
    assert editor.document().begin().blockFormat().headingLevel() == 0


def test_insert_chapter_puts_cursor_in_new_paragraph(editor):
    type_text(editor, "intro")
    editor.insert_chapter("Chapter 1")
    type_text(editor, "first words")
    document = editor.document()
    assert [document.findBlockByNumber(i).text() for i in range(3)] == ["intro", "Chapter 1", "first words"]
    assert document.findBlockByNumber(1).blockFormat().headingLevel() == 1
    assert document.findBlockByNumber(2).blockFormat().headingLevel() == 0


def test_insert_chapter_in_empty_document_uses_first_block(editor):
    editor.insert_chapter("Chapter 1")
    assert editor.document().begin().text() == "Chapter 1"


def test_scene_break_is_centred_text(editor):
    type_text(editor, "scene one")
    editor.insert_scene_break("diamonds")
    block = editor.document().findBlockByNumber(1)
    assert block.text() == SCENE_BREAK_TEXT["diamonds"]
    assert block.blockFormat().alignment() & 0x4  # AlignHCenter


def test_bold_toggle(editor):
    type_text(editor, "word")
    editor.selectAll()
    editor.toggle_bold()
    assert editor.document().begin().begin().fragment().charFormat().fontWeight() > 500
    editor.toggle_bold()
    assert editor.document().begin().begin().fragment().charFormat().fontWeight() <= 500


def test_zoom_limits_and_signal(editor, qtbot):
    with qtbot.waitSignal(editor.zoom_changed):
        editor.zoom_in()
    assert editor.zoom_percent == 110
    assert editor.font().pointSizeF() == pytest.approx(13.2)
    editor.set_zoom(1000)
    assert editor.zoom_percent == 300
    editor.set_zoom(1)
    assert editor.zoom_percent == 25
    editor.reset_zoom()
    assert editor.font().pointSizeF() == pytest.approx(12)


def test_paste_drops_pictures(editor):
    mime = QMimeData()
    mime.setHtml('<p>before<img src="data:image/png;base64,AAAA">after</p>')
    editor.insertFromMimeData(mime)
    assert editor.toPlainText() == "beforeafter"
    assert "<img" not in editor.toHtml()
    image_only = QMimeData()
    image_only.setImageData(QFont())  # anything non-text
    assert not editor.canInsertFromMimeData(image_only)


def test_duplicate_selection_and_paragraph(editor):
    type_text(editor, "abc")
    cursor = editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(2, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)
    editor.duplicate()
    assert editor.toPlainText() == "ababc"
    editor.document().undo()
    assert editor.toPlainText() == "abc"
    cursor.clearSelection()
    editor.setTextCursor(cursor)
    editor.duplicate()
    assert editor.toPlainText() == "abc\nabc"


def test_escape_clears_selection(editor, qtbot):
    from PySide6.QtCore import Qt
    type_text(editor, "abc")
    editor.selectAll()
    qtbot.keyClick(editor, Qt.Key.Key_Escape)
    assert not editor.textCursor().hasSelection()


def test_normalize_headings_after_plain_html(editor):
    editor.setHtml('<h1 style="margin-top:0px">Old</h1><p>x</p>')
    editor.normalize_headings()
    assert editor.document().begin().blockFormat().topMargin() == CHAPTER_TOP_MARGIN


def test_delimiters_paint_without_errors(editor, qtbot):
    editor.setHtml("<h1>One</h1><p>a</p><h1>Two</h1><p>b</p>")
    editor.show()
    for style in ("diamonds", "line", "asterism", "stars", "none"):
        editor.delimiter_style = style
        editor.viewport().repaint()


def type_keys(qtbot, editor, text):
    editor.setFocus()
    qtbot.keyClicks(editor, text)


def first_fragment_format(editor):
    return next(iter(editor.document().begin())).fragment().charFormat()


def test_select_all_delete_types_in_the_paragraph_style(editor, qtbot):
    """Deleting from a heading on keeps a normal paragraph but used to type large and bold."""
    editor.setHtml("<h1>Chapter</h1><p>Some text.</p>")
    editor.normalize_headings()
    editor.setFocus()
    qtbot.keyClick(editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    qtbot.keyClick(editor, Qt.Key.Key_Delete)
    assert editor.paragraph_level() == 0
    type_keys(qtbot, editor, "Hello")
    char_format = first_fragment_format(editor)
    assert char_format.fontWeight() <= QFont.Weight.Normal
    assert char_format.intProperty(QTextFormat.Property.FontSizeAdjustment) == 0


def test_correcting_the_typing_format_is_not_an_edit(editor):
    editor.setPlainText("")
    editor.document().setModified(False)
    editor.document().clearUndoRedoStacks()
    wrong = QTextCharFormat()
    wrong.setProperty(QTextFormat.Property.FontSizeAdjustment, 3)
    wrong.setFontWeight(QFont.Weight.Bold)
    editor.setCurrentCharFormat(wrong)
    editor.match_typing_format_to_paragraph()
    assert editor.currentCharFormat().intProperty(QTextFormat.Property.FontSizeAdjustment) == 0
    assert not editor.document().isModified() and not editor.document().isUndoAvailable()


def test_bold_chosen_in_an_empty_line_stays(editor, qtbot):
    editor.setPlainText("")
    editor.toggle_bold()
    type_keys(qtbot, editor, "Loud")
    assert first_fragment_format(editor).fontWeight() > QFont.Weight.Normal


def test_empty_heading_keeps_its_style(editor, qtbot):
    editor.setPlainText("")
    editor.set_paragraph_level(1)
    editor.match_typing_format_to_paragraph()
    type_keys(qtbot, editor, "Title")
    assert first_fragment_format(editor).intProperty(QTextFormat.Property.FontSizeAdjustment) == 3


def test_typing_follows_the_paragraph_style_mid_paragraph(editor, qtbot):
    """A normal paragraph that still carries a heading-formatted character types normal text."""
    editor.setHtml("<p>plain <span style='font-size:xx-large; font-weight:700'>BIG</span></p>")
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    editor.setTextCursor(cursor)
    editor.match_typing_format_to_paragraph()
    type_keys(qtbot, editor, "!")
    last = list(editor.document().begin())[-1].fragment().charFormat()
    assert last.intProperty(QTextFormat.Property.FontSizeAdjustment) == 0
    assert last.fontWeight() <= QFont.Weight.Normal


def test_text_typed_into_a_heading_is_heading_sized(editor, qtbot):
    editor.setHtml("<h1>Title</h1>")
    editor.normalize_headings()
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    cursor.insertText(" small", QTextCharFormat())  # e.g. pasted plain text
    editor.setTextCursor(cursor)
    editor.match_typing_format_to_paragraph()
    type_keys(qtbot, editor, "X")
    last = list(editor.document().begin())[-1].fragment().charFormat()
    assert last.intProperty(QTextFormat.Property.FontSizeAdjustment) == 3



def test_every_enter_makes_a_new_paragraph(editor):
    """Qt 6.12's own Enter only cleared the block format of an empty paragraph that had one
    (all paragraphs loaded from HTML have margins), so each empty line took two presses."""
    editor.setHtml('<p style=" margin-top:0px; margin-bottom:0px; margin-left:0px; margin-right:0px; '
                   '-qt-block-indent:0; text-indent:0px;">1:1 This is new line</p>')
    editor.moveCursor(QTextCursor.MoveOperation.End)
    for expected in (2, 3, 4):
        QTest.keyClick(editor, Qt.Key.Key_Return)
        assert editor.document().blockCount() == expected
    editor.document().undo()
    assert editor.document().blockCount() == 3  # one Enter, one undo step


def test_enter_after_new_chapter_then_text(editor):
    editor.insert_chapter("Chapter 1")
    QTest.keyClicks(editor, "1:1 This is new line")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QTest.keyClicks(editor, "Next")
    texts = [editor.document().findBlockByNumber(i).text() for i in range(editor.document().blockCount())]
    assert texts == ["Chapter 1", "1:1 This is new line", "", "Next"]
    assert editor.textCursor().blockFormat().headingLevel() == 0


def test_shift_enter_is_a_line_break_inside_the_paragraph(editor):
    type_text(editor, "one")
    QTest.keyClick(editor, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert editor.document().blockCount() == 1
