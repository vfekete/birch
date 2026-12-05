"""Chapters inside the manuscript document: every Heading 1 block starts one.

All chapter operations rewrite the span from the first chapter heading to the
end of the document in one edit block, so each is a single undo step
(see docs/comments-details.md [7]).
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QMimeData
from PySide6.QtGui import (
    QTextBlock,
    QTextBlockFormat,
    QTextCursor,
    QTextDocument,
    QTextDocumentFragment,
)

from birch.ui.editor.loading import without_body_font

CHAPTER_HEADING_LEVEL = 1
CHAPTERS_MIME_TYPE = "application/x-birch-chapters"
UNTITLED_CHAPTER = "(untitled chapter)"


@dataclass(frozen=True)
class Chapter:
    title: str
    start: int  # position of the heading block
    end: int  # last position of the chapter, exclusive of the next chapter's separator
    heading_format: QTextBlockFormat

    def contains(self, position: int) -> bool:
        return self.start <= position <= self.end


@dataclass(frozen=True)
class ChapterContent:
    fragment: QTextDocumentFragment
    heading_format: QTextBlockFormat


def is_chapter_heading(block: QTextBlock) -> bool:
    return block.blockFormat().headingLevel() == CHAPTER_HEADING_LEVEL


def chapter_title(block: QTextBlock) -> str:
    return block.text().strip() or UNTITLED_CHAPTER


def find_chapters(document: QTextDocument) -> list[Chapter]:
    headings = []
    block = document.begin()
    while block.isValid():
        if is_chapter_heading(block):
            headings.append(block)
        block = block.next()
    document_end = document.characterCount() - 1
    chapters = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].position() - 1 if index + 1 < len(headings) else document_end
        chapters.append(Chapter(chapter_title(heading), heading.position(), end, heading.blockFormat()))
    return chapters


def chapter_index_at(chapters: list[Chapter], position: int) -> int:
    """Index of the chapter holding position, or -1 for text before the first chapter."""
    for index, chapter in enumerate(chapters):
        if chapter.contains(position):
            return index
    return -1


def chapter_content(document: QTextDocument, chapter: Chapter) -> ChapterContent:
    cursor = QTextCursor(document)
    cursor.setPosition(chapter.start)
    cursor.setPosition(chapter.end, QTextCursor.MoveMode.KeepAnchor)
    return ChapterContent(cursor.selection(), chapter.heading_format)


def all_contents(document: QTextDocument) -> list[ChapterContent]:
    return [chapter_content(document, chapter) for chapter in find_chapters(document)]


def write_chapters(cursor: QTextCursor, contents: list[ChapterContent]) -> None:
    """Inserts chapters at cursor (which must be at an empty block), restoring heading formats."""
    for index, content in enumerate(contents):
        if index:
            cursor.insertBlock(content.heading_format)
        else:
            cursor.setBlockFormat(content.heading_format)
        heading_block = cursor.block()
        cursor.insertFragment(content.fragment)
        QTextCursor(heading_block).setBlockFormat(content.heading_format)


def rewrite_chapters(document: QTextDocument, contents: list[ChapterContent]) -> None:
    """Replaces every chapter with contents, as one undo step. Text before chapter 1 stays."""
    chapters = find_chapters(document)
    cursor = QTextCursor(document)
    cursor.beginEditBlock()
    if chapters:
        start = chapters[0].start
        cursor.setPosition(start)
        cursor.setPosition(chapters[-1].end, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
    else:
        cursor.movePosition(QTextCursor.MoveOperation.End)
        start = cursor.position()
        if cursor.block().length() > 1:
            cursor.insertBlock(QTextBlockFormat())
    if contents:
        write_chapters(cursor, contents)
    elif start > 0:
        # No chapters left: drop the empty block that held them.
        cursor.setPosition(start - 1)
        cursor.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
    cursor.endEditBlock()


def move_chapter(document: QTextDocument, source: int, target: int) -> None:
    """Moves chapter source so that it ends up at index target."""
    contents = all_contents(document)
    if source == target or not (0 <= source < len(contents)) or not (0 <= target < len(contents)):
        return
    contents.insert(target, contents.pop(source))
    rewrite_chapters(document, contents)


def duplicate_chapter(document: QTextDocument, index: int) -> None:
    contents = all_contents(document)
    if 0 <= index < len(contents):
        contents.insert(index + 1, contents[index])
        rewrite_chapters(document, contents)


def delete_chapter(document: QTextDocument, index: int) -> None:
    contents = all_contents(document)
    if 0 <= index < len(contents):
        del contents[index]
        rewrite_chapters(document, contents)


def insert_chapters(document: QTextDocument, after_index: int, new_contents: list[ChapterContent]) -> None:
    """Inserts after chapter after_index (-1 = before the first chapter)."""
    contents = all_contents(document)
    position = max(-1, min(after_index, len(contents) - 1)) + 1
    contents[position:position] = new_contents
    rewrite_chapters(document, contents)


def chapters_to_mime(document: QTextDocument, indexes: list[int]) -> QMimeData:
    """Clipboard data for whole chapters: our own type plus HTML and plain text for other apps."""
    contents = all_contents(document)
    scratch = QTextDocument()
    scratch.setDefaultStyleSheet(document.defaultStyleSheet())
    write_chapters(QTextCursor(scratch), [contents[i] for i in indexes if 0 <= i < len(contents)])
    html = scratch.toHtml()
    mime = QMimeData()
    mime.setData(CHAPTERS_MIME_TYPE, html.encode("utf-8"))
    mime.setHtml(html)
    mime.setText(scratch.toPlainText())
    return mime


def chapters_from_mime(mime: QMimeData) -> list[ChapterContent]:
    if mime is None or not mime.hasFormat(CHAPTERS_MIME_TYPE):
        return []
    scratch = QTextDocument()
    # Without the scratch document's font, which would stick to every pasted character.
    scratch.setHtml(without_body_font(bytes(mime.data(CHAPTERS_MIME_TYPE)).decode("utf-8")))
    return all_contents(scratch)
