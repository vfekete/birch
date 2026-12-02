"""Page view: page size, margins and the painting shared by the editor and the page grid.

In page view the manuscript document is paginated (QTextDocument.setPageSize):
page i covers document y from i * height to (i + 1) * height, and the layout
keeps every line inside the page's margins. Pages are drawn behind the text;
the gap between two pages is painted over the bottom and top margins, so the
gap costs no text space (docs/comments-details.md [9]).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QLocale, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPageSize, QPalette, QPen, QTextDocument

from birch.ui.editor.chapters import CHAPTER_HEADING_LEVEL
from birch.ui.editor.ornaments import DELIMITER_TEXT, LINE

PAGE_MARGIN_MM = 25.0
PAGE_GAP = 20.0  # px at 100 % zoom
MM_PER_INCH = 25.4


def page_size() -> QPageSize:
    """A4, or Letter where the locale measures in inches (US)."""
    if QLocale().measurementSystem() == QLocale.MeasurementSystem.ImperialUSSystem:
        return QPageSize(QPageSize.PageSizeId.Letter)
    return QPageSize(QPageSize.PageSizeId.A4)


@dataclass(frozen=True)
class PageGeometry:
    """Sizes in screen pixels at the current zoom."""

    width: int
    height: int
    margin: float
    gap: float

    def page_at(self, y: float) -> int:
        return max(0, int(y // self.height))

    def page_top(self, index: int) -> float:
        return index * self.height

    def visible_page_rect(self, index: int) -> QRectF:
        """The page as drawn in document coordinates: its full height minus half a gap at each end."""
        top = self.page_top(index) + self.gap / 2
        return QRectF(0, top, self.width, self.height - self.gap)


def page_geometry(dpi: float, zoom_percent: int, size: QPageSize | None = None) -> PageGeometry:
    """Scales with zoom exactly like the font, so line breaks don't change when zooming."""
    size = size or page_size()
    millimetres = size.size(QPageSize.Unit.Millimeter)
    pixels_per_mm = dpi / MM_PER_INCH * zoom_percent / 100
    return PageGeometry(
        width=round(millimetres.width() * pixels_per_mm),
        height=round(millimetres.height() * pixels_per_mm),
        margin=PAGE_MARGIN_MM * pixels_per_mm,
        gap=PAGE_GAP * zoom_percent / 100,
    )


def page_count(document: QTextDocument, geometry: PageGeometry) -> int:
    return max(1, math.ceil(document.size().height() / geometry.height - 0.001))


def desk_color(palette: QPalette) -> QColor:
    """The surface the pages lie on: a shade away from the page colour."""
    base = palette.color(QPalette.ColorRole.Base)
    return base.darker(125) if base.lightness() > 128 else base.lighter(170)


def paint_page(painter: QPainter, rect: QRectF, number: int, palette: QPalette, font: QFont,
               margin: float) -> None:
    painter.fillRect(rect, palette.color(QPalette.ColorRole.Base))
    edge = QColor(palette.color(QPalette.ColorRole.Text))
    edge.setAlphaF(0.18)
    painter.setPen(QPen(edge, 1))
    painter.drawRect(rect)
    number_color = QColor(palette.color(QPalette.ColorRole.Text))
    number_color.setAlphaF(0.45)
    painter.setPen(number_color)
    number_font = QFont(font)
    number_font.setPointSizeF(max(1.0, font.pointSizeF() * 0.8))
    painter.setFont(number_font)
    footer = QRectF(rect.left(), rect.bottom() - margin * 0.75, rect.width(), margin * 0.5)
    painter.drawText(footer, Qt.AlignmentFlag.AlignCenter, str(number))


def paint_delimiters(painter: QPainter, document: QTextDocument, style: str, clip: QRectF,
                     color: QColor, font: QFont, page_height: float | None = None) -> None:
    """Draws the chapter ornaments that fall into clip (document coordinates).

    page_height (page view): a chapter pushed to a new page gets no ornament, because Qt
    leaves the heading's top margin at the bottom of the previous page; the page break
    separates the chapters already.
    """
    if style not in DELIMITER_TEXT and style != LINE:
        return
    layout = document.documentLayout()
    ornament_color = QColor(color)
    ornament_color.setAlphaF(0.55)
    painter.setPen(QPen(ornament_color, 1.2))
    position = layout.hitTest(QPointF(max(clip.left(), 0.0) + 1, clip.top()), Qt.HitTestAccuracy.FuzzyHit)
    block = document.findBlock(position) if position >= 0 else document.begin()
    if block.previous().isValid():
        block = block.previous()  # its margin may reach into the clip
    while block.isValid():
        rect = layout.blockBoundingRect(block)
        if rect.top() > clip.bottom() + 200:
            break
        if (block.blockFormat().headingLevel() == CHAPTER_HEADING_LEVEL and block.previous().isValid()
                and rect.bottom() >= clip.top()):
            # The block rect starts below its top margin; the ornament sits in that margin.
            margin = max(block.blockFormat().topMargin(), 24.0)
            area = QRectF(rect.left(), rect.top() - margin, rect.width(), margin)
            if area.intersects(clip) and not _pushed_to_next_page(block, area, page_height):
                _paint_delimiter(painter, area, style, font)
        block = block.next()


def _pushed_to_next_page(block, area: QRectF, page_height: float | None) -> bool:
    if not page_height or block.layout().lineCount() == 0:
        return False
    first_line_top = area.bottom() + block.layout().lineAt(0).y()
    return int(area.top() // page_height) != int(first_line_top // page_height)


def _paint_delimiter(painter: QPainter, area: QRectF, style: str, font: QFont) -> None:
    if style == LINE:
        middle = area.center().y()
        half = area.width() * 0.15
        painter.drawLine(QPointF(area.center().x() - half, middle), QPointF(area.center().x() + half, middle))
        return
    ornament_font = QFont(font)
    ornament_font.setPointSizeF(max(1.0, min(font.pointSizeF(), area.height() * 0.3)))
    painter.setFont(ornament_font)
    painter.drawText(area, Qt.AlignmentFlag.AlignCenter, DELIMITER_TEXT[style])
