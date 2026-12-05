"""The manuscript as it gets exported: a copy of the editor's document, ready for any writer.

The copy differs from what the editor shows in these ways:
- every chapter starts on a new page (a page break before its heading); the
  chapter delimiter the draft view paints isn't needed on paper,
- headings have explicit point sizes instead of Qt's relative size adjustment,
  which the ODF writer ignores (docs/comments-details.md [8]),
- scene breaks get some space above and below,
- paragraphs without an alignment of their own are explicitly justified (the editor
  justifies them through the document's default, which the ODF and DOCX writers don't see),
- the editor's zoom and page view are gone: the base font is the one from Settings.
"""

from __future__ import annotations

from PySide6.QtCore import QSizeF, Qt
from PySide6.QtGui import QFont, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat

from birch.ui.editor.chapters import is_chapter_heading
from birch.ui.editor.ornaments import SCENE_BREAK_TEXT

HEADING_SCALE = {1: 2.0, 2: 1.5, 3: 1.2}  # what Qt makes of the editor's size adjustment +3, +2, +1
# Margins in px (Qt's unit for block margins; 1 px = 0.75 pt).
SCENE_BREAK_MARGIN = 16.0
HEADING_MARGIN_BOTTOM = 12.0


def export_document(source: QTextDocument, font: QFont) -> QTextDocument:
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
    _justify_body_text(document)
    _break_pages_before_chapters(document)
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


def _justify_body_text(document: QTextDocument) -> None:
    option = document.defaultTextOption()
    option.setAlignment(Qt.AlignmentFlag.AlignJustify)
    document.setDefaultTextOption(option)
    for block in blocks(document):
        if not block.blockFormat().hasProperty(QTextFormat.Property.BlockAlignment):
            block_format = block.blockFormat()
            heading = block_format.headingLevel() > 0  # headings aren't stretched
            block_format.setAlignment(Qt.AlignmentFlag.AlignLeft if heading else Qt.AlignmentFlag.AlignJustify)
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


def _break_pages_before_chapters(document: QTextDocument) -> None:
    for block in blocks(document):
        if is_chapter_heading(block):
            heading_format = block.blockFormat()
            heading_format.setTopMargin(0.0)  # the page's top margin is space enough
            heading_format.setPageBreakPolicy(QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore
                                              if block.previous().isValid() else QTextFormat.PageBreakFlag.PageBreak_Auto)
            QTextCursor(block).setBlockFormat(heading_format)
