"""The manuscript as it gets exported: a copy of the editor's document, ready for any writer.

The copy differs from what the editor shows in these ways:
- chapter delimiters are real centred paragraphs (the editor only paints them),
- headings have explicit point sizes instead of Qt's relative size adjustment,
  which the ODF writer ignores (docs/comments-details.md [8]),
- scene breaks get some space above and below,
- the editor's zoom and page view are gone: the base font is the one from Settings.
"""

from __future__ import annotations

from PySide6.QtCore import QSizeF, Qt
from PySide6.QtGui import QFont, QTextBlock, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat

from birch.ui.editor.chapters import is_chapter_heading
from birch.ui.editor.ornaments import DELIMITER_TEXT, LINE, SCENE_BREAK_TEXT

HEADING_SCALE = {1: 2.0, 2: 1.5, 3: 1.2}  # what Qt makes of the editor's size adjustment +3, +2, +1
# Margins in px (Qt's unit for block margins; 1 px = 0.75 pt).
DELIMITER_MARGIN_TOP, DELIMITER_MARGIN_BOTTOM = 36.0, 24.0
SCENE_BREAK_MARGIN = 16.0
CHAPTER_MARGIN_TOP = 48.0  # when there is no delimiter
HEADING_MARGIN_BOTTOM = 12.0


def delimiter_text(style: str) -> str:
    """Text written between chapters; empty for no delimiter."""
    if style == LINE:
        return SCENE_BREAK_TEXT[LINE]
    return DELIMITER_TEXT.get(style, "")


def export_document(source: QTextDocument, font: QFont, delimiter_style: str) -> QTextDocument:
    document = source.clone()
    document.setUndoRedoEnabled(False)
    document.setPageSize(QSizeF())  # drop the editor's page view: each writer lays out pages itself
    # setDocumentMargin() would be a no-op here: clone() copies the root frame margins but not the
    # value setDocumentMargin() compares against.
    root_format = document.rootFrame().frameFormat()
    root_format.setMargin(QTextDocument().documentMargin())
    document.rootFrame().setFrameFormat(root_format)
    document.setDefaultFont(font)
    _resolve_heading_sizes(document, font)
    _space_scene_breaks(document)
    _insert_delimiters(document, delimiter_text(delimiter_style))
    first = document.begin()
    if first.blockFormat().topMargin():
        block_format = first.blockFormat()
        block_format.setTopMargin(0.0)
        QTextCursor(first).setBlockFormat(block_format)
    return document


def blocks(document: QTextDocument):
    block = document.begin()
    while block.isValid():
        yield block
        block = block.next()


def _resolve_heading_sizes(document: QTextDocument, font: QFont) -> None:
    base_size = font.pointSizeF() if font.pointSizeF() > 0 else 12.0
    for block in blocks(document):
        level = block.blockFormat().headingLevel()
        if level not in HEADING_SCALE:
            continue
        size = round(base_size * HEADING_SCALE[level], 1)
        for item in block:
            fragment = item.fragment()
            char_format = QTextCharFormat(fragment.charFormat())
            char_format.clearProperty(QTextFormat.Property.FontSizeAdjustment)
            char_format.setFontPointSize(size)
            cursor = QTextCursor(document)
            cursor.setPosition(fragment.position())
            cursor.setPosition(fragment.position() + fragment.length(), QTextCursor.MoveMode.KeepAnchor)
            cursor.setCharFormat(char_format)
        block_format = block.blockFormat()
        block_format.setBottomMargin(HEADING_MARGIN_BOTTOM)
        QTextCursor(block).setBlockFormat(block_format)


def _space_scene_breaks(document: QTextDocument) -> None:
    """In the editor they sit tight between paragraphs; on paper they need air."""
    texts = set(SCENE_BREAK_TEXT.values())
    for block in blocks(document):
        if block.text().strip() in texts and block.blockFormat().alignment() & Qt.AlignmentFlag.AlignHCenter:
            block_format = block.blockFormat()
            block_format.setTopMargin(SCENE_BREAK_MARGIN)
            block_format.setBottomMargin(SCENE_BREAK_MARGIN)
            QTextCursor(block).setBlockFormat(block_format)


def _insert_delimiters(document: QTextDocument, text: str) -> None:
    headings: list[QTextBlock] = [block for block in blocks(document)
                                  if is_chapter_heading(block) and block.previous().isValid()]
    for heading in headings:
        heading_format = heading.blockFormat()
        heading_format.setTopMargin(0.0 if text else CHAPTER_MARGIN_TOP)
        QTextCursor(heading).setBlockFormat(heading_format)
        if not text:
            continue
        cursor = QTextCursor(heading.previous())
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        delimiter_format = QTextBlockFormat()
        delimiter_format.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        delimiter_format.setTopMargin(DELIMITER_MARGIN_TOP)
        delimiter_format.setBottomMargin(DELIMITER_MARGIN_BOTTOM)
        cursor.insertBlock(delimiter_format, QTextCharFormat())
        cursor.insertText(text, QTextCharFormat())
