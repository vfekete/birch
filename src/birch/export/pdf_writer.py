"""PDF: printed page by page like QTextDocument.print(), in parts for very long manuscripts.

Qt's layout can't place text further than about 8.7 million device units
from the top of a document; QTextDocument.print() of a longer one ends in
blank pages (docs/comments-details.md [12]). At 1200 dpi that is about 660
pages. So a long manuscript is printed as consecutive parts, each laid out
on its own, preferably split where a chapter starts. A normal novel is a
single part and looks exactly as before; between parts there is a page
break.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QFont,
    QPageLayout,
    QPainter,
    QPalette,
    QPdfWriter,
    QTextCursor,
    QTextDocument,
    QTextDocumentFragment,
    QTextFormat,
)

from birch import APP_NAME, __version__
from birch.export.prepare import blocks
from birch.export.writers import ExportError, check_writable
from birch.ui.editor.chapters import is_chapter_heading
from birch.ui.editor.pages import MM_PER_INCH, PageFormat, page_format

PART_CHARACTERS_AT_12PT = 600_000  # about 250 pages: far below the layout limit even for short lines

Progress = Callable[[int, int], None]


def part_starts(document: QTextDocument, limit: int) -> list[int]:
    """Block positions where parts begin: at a chapter once a part is long enough, else anywhere
    once it is half as long again."""
    starts = [0]
    for block in blocks(document):
        since = block.position() - starts[-1]
        if (since >= limit and is_chapter_heading(block)) or since >= limit * 1.5:
            starts.append(block.position())
    return starts


def part_document(document: QTextDocument, start: int, end: int) -> QTextDocument:
    cursor = QTextCursor(document)
    cursor.setPosition(start)
    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    part = QTextDocument()
    part.setDefaultFont(document.defaultFont())
    part.setDefaultStyleSheet(document.defaultStyleSheet())
    part.setDefaultTextOption(document.defaultTextOption())
    part.setDocumentMargin(0)
    target = QTextCursor(part)
    first = document.findBlock(start)
    # A fragment doesn't carry its first block's format (a known Qt trait); set it on the target.
    # Without its page break: a part starts on a new page anyway, and Qt might add a blank one.
    first_format = first.blockFormat()
    first_format.setPageBreakPolicy(QTextFormat.PageBreakFlag.PageBreak_Auto)
    target.setBlockFormat(first_format)
    target.setBlockCharFormat(first.charFormat())
    target.insertFragment(QTextDocumentFragment(cursor))
    return part


def write_pdf(document: QTextDocument, path: Path, title: str, progress: Progress | None = None,
              paper: PageFormat | None = None) -> None:
    paper = paper or page_format()
    check_writable(path)
    writer = QPdfWriter(str(path))
    writer.setTitle(title)
    writer.setCreator(f"{APP_NAME} {__version__}")
    writer.setPageSize(paper.page_size())
    margin = paper.margin_mm
    writer.setPageMargins(QMarginsF(margin, margin, margin, margin), QPageLayout.Unit.Millimeter)
    painter = QPainter()
    if not painter.begin(writer):
        raise ExportError(f"Cannot write {path}")
    try:
        _print_parts(document, writer, painter, progress, margin)
    finally:
        painter.end()
    del writer  # the file is finished when the writer goes away
    if not path.exists() or path.stat().st_size == 0:
        raise ExportError(f"Cannot write {path}")


def _print_parts(document: QTextDocument, writer: QPdfWriter, painter: QPainter, progress: Progress | None,
                 margin_mm: float) -> None:
    body = QRectF(writer.pageLayout().paintRectPixels(writer.resolution()))
    body.moveTo(0, 0)  # the painter starts at the top-left corner of the area inside the margins
    margin_pixels = margin_mm / MM_PER_INCH * writer.resolution()
    font_size = max(document.defaultFont().pointSizeF(), 1.0)
    limit = int(PART_CHARACTERS_AT_12PT * (12 / font_size) ** 2)
    starts = part_starts(document, limit)
    end_of_text = document.characterCount() - 1
    number_font = QFont(document.defaultFont())
    number_font.setPointSizeF(font_size * 0.8)
    page_number = 0
    for index, start in enumerate(starts):
        end = starts[index + 1] - 1 if index + 1 < len(starts) else end_of_text
        part = part_document(document, start, end)
        part.documentLayout().setPaintDevice(writer)
        part.setPageSize(body.size())
        for page in range(part.pageCount()):
            if page_number:
                writer.newPage()
            page_number += 1
            _print_page(painter, part, body, page, page_number, number_font, margin_pixels)
        if progress is not None:
            progress(end, end_of_text)


def _print_page(painter: QPainter, part: QTextDocument, body: QRectF, page: int, number: int,
                number_font: QFont, margin_pixels: float) -> None:
    painter.save()
    view = QRectF(0, page * body.height(), body.width(), body.height())
    painter.translate(0, -view.top())
    painter.setClipRect(view)
    context = QAbstractTextDocumentLayout.PaintContext()
    context.clip = view
    context.palette.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.black)
    part.documentLayout().draw(painter, context)
    painter.restore()
    painter.save()
    painter.setFont(number_font)
    painter.setPen(Qt.GlobalColor.black)
    footer = QRectF(0, body.height() + margin_pixels * 0.25, body.width(), margin_pixels * 0.5)
    painter.drawText(footer, Qt.AlignmentFlag.AlignCenter, str(number))
    painter.restore()
