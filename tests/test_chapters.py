import pytest
from PySide6.QtGui import QTextDocument

from birch.ui.editor import chapters
from birch.ui.editor.manuscript_editor import DEFAULT_STYLE_SHEET


def make_document(html: str) -> QTextDocument:
    document = QTextDocument()
    document.setDefaultStyleSheet(DEFAULT_STYLE_SHEET)
    document.setHtml(html)
    return document


def outline(document: QTextDocument) -> list[str]:
    blocks, block = [], document.begin()
    while block.isValid():
        level = block.blockFormat().headingLevel()
        blocks.append(f"{'H%d' % level if level else 'p'}:{block.text()}")
        block = block.next()
    return blocks


WITH_PREAMBLE = "<p>preamble</p><h1>One</h1><p>a1</p><p>a2</p><h1>Two</h1><h1>Three</h1><p>c1</p>"
NO_PREAMBLE = "<h1>One</h1><p>a1</p><h1>Two</h1><p>b1</p><h1>Three</h1><p>c1</p>"


@pytest.fixture(params=[WITH_PREAMBLE, NO_PREAMBLE], ids=["preamble", "no-preamble"])
def document(request, qapp):
    return make_document(request.param)


def titles(document):
    return [c.title for c in chapters.find_chapters(document)]


def test_find_chapters(qapp):
    document = make_document(WITH_PREAMBLE)
    found = chapters.find_chapters(document)
    assert [c.title for c in found] == ["One", "Two", "Three"]
    assert chapters.chapter_index_at(found, 0) == -1
    assert chapters.chapter_index_at(found, found[1].start) == 1
    assert chapters.chapter_index_at(found, document.characterCount() - 1) == 2


def test_empty_heading_gets_placeholder_title(qapp):
    from PySide6.QtGui import QTextCursor
    document = make_document("<p>x</p>")
    cursor = QTextCursor(document)
    cursor.insertBlock()
    cursor.movePosition(QTextCursor.MoveOperation.PreviousBlock)
    block_format = cursor.blockFormat()
    block_format.setHeadingLevel(1)
    cursor.setBlockFormat(block_format)
    assert titles(document) == [chapters.UNTITLED_CHAPTER]


@pytest.mark.parametrize("source, target, expected", [
    (2, 0, ["Three", "One", "Two"]),
    (0, 2, ["Two", "Three", "One"]),
    (1, 2, ["One", "Three", "Two"]),
])
def test_move_is_one_undo_step(document, source, target, expected):
    before = outline(document)
    chapters.move_chapter(document, source, target)
    assert titles(document) == expected
    assert len(outline(document)) == len(before)
    document.undo()
    assert outline(document) == before


def test_moves_keep_paragraphs_with_their_chapter(qapp):
    document = make_document(NO_PREAMBLE)
    chapters.move_chapter(document, 2, 0)
    assert outline(document) == ["H1:Three", "p:c1", "H1:One", "p:a1", "H1:Two", "p:b1"]


def test_preamble_stays_first(qapp):
    document = make_document(WITH_PREAMBLE)
    chapters.move_chapter(document, 2, 0)
    assert outline(document)[:3] == ["p:preamble", "H1:Three", "p:c1"]


def test_duplicate_and_delete(document):
    chapters.duplicate_chapter(document, 0)
    assert titles(document) == ["One", "One", "Two", "Three"]
    chapters.delete_chapter(document, 3)
    chapters.delete_chapter(document, 0)
    assert titles(document) == ["One", "Two"]


def test_delete_last_remaining_chapters_keeps_preamble(qapp):
    document = make_document(WITH_PREAMBLE)
    for _ in range(3):
        chapters.delete_chapter(document, 0)
    assert outline(document) == ["p:preamble"]


def test_copy_paste_chapters_through_mime(qapp):
    source = make_document(NO_PREAMBLE)
    mime = chapters.chapters_to_mime(source, [2])
    assert "c1" in mime.text()
    target = make_document(WITH_PREAMBLE)
    chapters.insert_chapters(target, 0, chapters.chapters_from_mime(mime))
    assert titles(target) == ["One", "Three", "Two", "Three"]
    assert chapters.chapters_from_mime(None) == []


def test_insert_into_document_without_chapters(qapp):
    document = make_document("<p>just text</p>")
    mime = chapters.chapters_to_mime(make_document(NO_PREAMBLE), [0])
    chapters.insert_chapters(document, -1, chapters.chapters_from_mime(mime))
    assert outline(document) == ["p:just text", "H1:One", "p:a1"]


def test_bold_text_survives_move(qapp):
    document = make_document("<h1>One</h1><p><b>bold</b> plain</p><h1>Two</h1><p>b</p>")
    chapters.move_chapter(document, 0, 1)
    block = document.findBlockByNumber(3)
    assert block.text() == "bold plain"
    assert block.begin().fragment().charFormat().fontWeight() > 500
