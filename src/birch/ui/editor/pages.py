"""Page view: page size, page breaks, and the painting shared by the editor and the page view.

The document is never paginated by Qt (that makes every keystroke re-flow
all following pages). It stays one continuous column with the width of a
page's text area, laid out once at print resolution (when it fits, see
layout_dpi_for) so line breaks match the PDF. The Paginator cuts that
column into pages at line boundaries, lazily and in small steps, and the
page view paints each page's slice of the column scaled by the zoom.
Zooming therefore never re-lays out the text, and a page holds the same
text at every zoom (docs/comments-details.md [9]).
"""

from __future__ import annotations

import bisect
import time
from dataclasses import dataclass

from PySide6.QtCore import QObject, QPointF, QRectF, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPageSize, QPainter, QPalette, QPen, QTextBlock, QTextDocument

from birch.ui.editor.chapters import CHAPTER_HEADING_LEVEL
from birch.ui.editor.ornaments import DELIMITER_TEXT, LINE

MM_PER_INCH = 25.4
PRINT_LAYOUT_DPI = 300  # line breaks then match the PDF; screen metrics give about 7 % wider text
QT_LAYOUT_LIMIT = 8_388_608  # Qt can't place text lower than 2**23 px in one document
CHARACTERS_PER_PAGE_AT_12PT = 1500  # on A4; a low guess, so the estimate errs on the safe side
A4_TEXT_AREA_MM2 = 160 * 247
BACKGROUND_SLICE_S = 0.008  # page breaks computed per event-loop turn in the background


REGION_EU = "Europe (ISO and British book sizes)"
REGION_US = "US (inches)"


@dataclass(frozen=True)
class PageFormat:
    """A paper or book size with the margin that suits it (the same on all four sides)."""

    key: str
    name: str
    region: str
    width_mm: float
    height_mm: float
    margin_mm: float
    page_size_id: QPageSize.PageSizeId | None = None  # a standard Qt size, when there is one

    @property
    def label(self) -> str:
        if self.region == REGION_US:
            dimensions = f"{round(self.width_mm / MM_PER_INCH, 2):g} × {round(self.height_mm / MM_PER_INCH, 2):g} in"
        else:
            dimensions = f"{self.width_mm:g} × {self.height_mm:g} mm"
        return f"{self.name} — {dimensions}"

    def page_size(self) -> QPageSize:
        if self.page_size_id is not None:
            return QPageSize(self.page_size_id)
        return QPageSize(QSizeF(self.width_mm, self.height_mm), QPageSize.Unit.Millimeter, self.name)


def _inches(value: float) -> float:
    return round(value * MM_PER_INCH, 2)


# Books are mostly A5 or smaller in Europe and 6 × 9 in or smaller in the US; A4 and
# Letter are for manuscripts sent to publishers. Smaller pages get smaller margins.
PAGE_FORMATS = (
    PageFormat("a4", "A4", REGION_EU, 210, 297, 25, QPageSize.PageSizeId.A4),
    PageFormat("b5", "B5", REGION_EU, 176, 250, 20, QPageSize.PageSizeId.B5),
    PageFormat("royal", "Royal", REGION_EU, 156, 234, 18),
    PageFormat("a5", "A5", REGION_EU, 148, 210, 17, QPageSize.PageSizeId.A5),
    PageFormat("demy", "Demy", REGION_EU, 138, 216, 17),
    PageFormat("b_format", "B-format paperback", REGION_EU, 129, 198, 15),
    PageFormat("a6", "A6 pocket", REGION_EU, 105, 148, 12, QPageSize.PageSizeId.A6),
    PageFormat("letter", "Letter", REGION_US, _inches(8.5), _inches(11), _inches(1), QPageSize.PageSizeId.Letter),
    PageFormat("us_trade", "Trade", REGION_US, _inches(6), _inches(9), _inches(0.75)),
    PageFormat("digest", "Digest", REGION_US, _inches(5.5), _inches(8.5), _inches(0.7)),
    PageFormat("us_novel", "Novel", REGION_US, _inches(5), _inches(8), _inches(0.6)),
    PageFormat("mass_market", "Mass-market paperback", REGION_US, _inches(4.25), _inches(6.87), _inches(0.5)),
)
DEFAULT_PAGE_FORMAT = "a5"
PAGE_FORMAT_SETTING = "page_format"  # key in the story's document settings


def page_format(key: str | None = None) -> PageFormat:
    """The format with this key; A5 for None or an unknown key."""
    by_key = {candidate.key: candidate for candidate in PAGE_FORMATS}
    return by_key.get(key) or by_key[DEFAULT_PAGE_FORMAT]


@dataclass(frozen=True)
class PageGeometry:
    """A page in pixels of the layout resolution (dpi)."""

    width: int
    height: int
    margin: float
    dpi: float = 96.0

    @property
    def text_width(self) -> float:
        return self.width - 2 * self.margin

    @property
    def text_height(self) -> float:
        return self.height - 2 * self.margin


def page_geometry(dpi: float, paper: PageFormat | None = None) -> PageGeometry:
    paper = paper or page_format()
    pixels_per_mm = dpi / MM_PER_INCH
    return PageGeometry(
        width=round(paper.width_mm * pixels_per_mm),
        height=round(paper.height_mm * pixels_per_mm),
        margin=paper.margin_mm * pixels_per_mm,
        dpi=dpi,
    )


def layout_dpi_for(characters: int, font_size: float, screen_dpi: float, paper: PageFormat | None = None) -> float:
    """Print resolution when the whole manuscript fits under Qt's layout limit at it, else the screen's."""
    paper = paper or page_format()
    text_height_inches = (paper.height_mm - 2 * paper.margin_mm) / MM_PER_INCH
    text_area = (paper.width_mm - 2 * paper.margin_mm) * (paper.height_mm - 2 * paper.margin_mm)
    per_page = CHARACTERS_PER_PAGE_AT_12PT * text_area / A4_TEXT_AREA_MM2
    pages = characters / (per_page * (12 / max(font_size, 1.0)) ** 2)
    if (pages + 1) * text_height_inches * PRINT_LAYOUT_DPI < QT_LAYOUT_LIMIT * 0.9:
        return float(PRINT_LAYOUT_DPI)
    return float(screen_dpi)


def layout_device(dpi: float) -> QImage:
    """A paint device whose only job is to tell the text layout which resolution to use."""
    device = QImage(4, 4, QImage.Format.Format_RGB32)
    dots_per_meter = round(dpi / 0.0254)
    device.setDotsPerMeterX(dots_per_meter)
    device.setDotsPerMeterY(dots_per_meter)
    return device


def frame_inset(device: QImage) -> float:
    """How far Qt places text from the document's edges at this device's resolution: the
    document margin (4 px, never changed, see ManuscriptEditor._apply_layout) scaled to the device."""
    probe = QTextDocument()
    probe.documentLayout().setPaintDevice(device)
    probe.setPlainText("x")
    return probe.documentLayout().blockBoundingRect(probe.begin()).left()


def starts_page(block: QTextBlock) -> bool:
    """A chapter heading begins a new page, unless nothing comes before it."""
    return block.blockFormat().headingLevel() == CHAPTER_HEADING_LEVEL and block.previous().isValid()


class Paginator(QObject):
    """Page breaks of a continuously laid out document: page k shows document y in [starts[k], end(k)).

    Breaks are computed only as far as someone asks (extend_to_*), the rest in
    small background steps. An edit invalidates breaks from the page holding
    the edited block onwards; earlier pages can't change.
    """

    changed = Signal()  # pages were added, dropped or the count became final

    def __init__(self, document: QTextDocument, text_height: float, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.document = document
        self.text_height = text_height
        self.starts: list[float] = [0.0]
        self._start_blocks: list[int] = [0]  # block number holding each page's first line
        self._block = document.begin()
        self._page_top = 0.0
        self._end_y = 0.0
        self.complete = False
        self._dirty_from: int | None = None
        self.enabled = False
        self._background = QTimer(self)
        self._background.setInterval(0)
        self._background.timeout.connect(self._background_step)
        document.documentLayout()  # contentsChange needs a layout
        document.contentsChange.connect(self._contents_change)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if enabled:
            self.reset()
        else:
            self._background.stop()

    def reset(self, text_height: float | None = None) -> None:
        """Forget every break (after a font, width or whole-document change)."""
        if text_height is not None:
            self.text_height = text_height
        self.starts, self._start_blocks = [0.0], [0]
        self._block = self.document.begin()
        self._page_top = 0.0
        self._dirty_from = None
        self.complete = False
        self._schedule()
        self.changed.emit()

    # --- queries ---------------------------------------------------------

    def page_count(self) -> int:
        return len(self.starts)

    def estimated_page_count(self) -> int:
        if self.complete or not self._block.isValid():
            return len(self.starts)
        done = max(1, self._block.blockNumber())
        return max(len(self.starts), round(len(self.starts) * self.document.blockCount() / done))

    def page_end(self, index: int) -> float:
        if index + 1 < len(self.starts):
            return self.starts[index + 1]
        return self._end_y if self.complete else self.starts[index] + self.text_height

    def page_of_y(self, y: float) -> int:
        self.extend_to_y(y)
        return max(0, bisect.bisect_right(self.starts, y) - 1)

    def estimated_height(self) -> float:
        """Height of the whole column; an estimate until every break is known."""
        if self.complete:
            return self._end_y
        return self.estimated_page_count() * self.text_height

    # --- computing breaks ----------------------------------------------------

    def extend_to_page(self, index: int) -> None:
        self._extend(lambda: len(self.starts) > index + 1)

    def extend_to_y(self, y: float) -> None:
        self._extend(lambda: self.starts[-1] > y)

    def extend_steps(self, y: float, slice_seconds: float = BACKGROUND_SLICE_S):
        """Breaks down to y, a slice at a time (for a Task), so a deep jump never paginates in one go."""
        while not self.complete and self.starts[-1] <= y:
            self._extend(lambda: self.starts[-1] > y, deadline=time.perf_counter() + slice_seconds)
            yield (min(int(self.starts[-1]), int(y)), max(1, int(y)))

    def extend_all(self) -> None:
        self._extend(lambda: False)

    def _extend(self, enough, deadline: float | None = None) -> None:
        self._apply_dirty()
        if self.complete or enough():
            return
        layout = self.document.documentLayout()
        limit = self.text_height
        block, page_top = self._block, self._page_top
        before = len(self.starts)
        while block.isValid():
            if enough() or (deadline is not None and time.perf_counter() > deadline):
                break
            rect = layout.blockBoundingRect(block)
            if starts_page(block) and rect.top() > page_top:  # every chapter starts on a new page
                page_top = rect.top()
                self.starts.append(page_top)
                self._start_blocks.append(block.blockNumber())
            if rect.bottom() > page_top + limit:  # only blocks that cross the page bottom are looked into
                text_layout = block.layout()
                for line_index in range(text_layout.lineCount()):
                    line = text_layout.lineAt(line_index)
                    top = rect.top() + line.y()
                    if top + line.height() > page_top + limit and top > page_top:
                        page_top = top
                        self.starts.append(top)
                        self._start_blocks.append(block.blockNumber())
            self._end_y = rect.bottom()
            block = block.next()
        self._block, self._page_top = block, page_top
        if not block.isValid() and not self.complete:
            self.complete = True
            self.changed.emit()
        elif len(self.starts) != before:
            self.changed.emit()

    def _contents_change(self, position: int, removed: int, added: int) -> None:
        if not self.enabled:
            return
        # The layout isn't updated yet when Qt sends this; remember and recompute later.
        self._dirty_from = position if self._dirty_from is None else min(self._dirty_from, position)
        self._schedule()

    def _apply_dirty(self) -> None:
        if self._dirty_from is None:
            return
        block = self.document.findBlock(self._dirty_from)
        self._dirty_from = None
        if not block.isValid():
            block = self.document.lastBlock()
        # Text above the edited block didn't move, so its top is still valid.
        top = self.document.documentLayout().blockBoundingRect(block).top()
        page = max(0, bisect.bisect_right(self.starts, top) - 1)
        # An edit past the point where computing stopped leaves every known break alone.
        unvisited = (not self.complete and self._block.isValid()
                     and block.blockNumber() >= self._block.blockNumber())
        if not unvisited:
            del self.starts[page + 1:]
            del self._start_blocks[page + 1:]
            self._block = self.document.findBlockByNumber(self._start_blocks[page])
            self._page_top = self.starts[page]
            self.complete = False
            self.changed.emit()

    def _schedule(self) -> None:
        if self.enabled and not self._background.isActive():
            self._background.start()

    def _background_step(self) -> None:
        if not self.enabled:
            self._background.stop()
            return
        self._extend(lambda: False, deadline=time.perf_counter() + BACKGROUND_SLICE_S)
        if self.complete and self._dirty_from is None:
            self._background.stop()


# --- painting ------------------------------------------------------------------


def desk_color(palette: QPalette) -> QColor:
    """The surface the pages lie on: a shade away from the page colour."""
    base = palette.color(QPalette.ColorRole.Base)
    return base.darker(125) if base.lightness() > 128 else base.lighter(170)


def paint_page(painter: QPainter, rect: QRectF, number: int, palette: QPalette, font: QFont,
               margin: float) -> None:
    painter.fillRect(rect, palette.color(QPalette.ColorRole.Base))
    edge = QColor(palette.color(QPalette.ColorRole.Text))
    edge.setAlphaF(0.18)
    painter.setPen(QPen(edge, 0))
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
                     color: QColor, font: QFont, page_range: tuple[float, float] | None = None) -> None:
    """Draws the chapter ornaments that fall into clip (document coordinates).

    page_range (page view): no ornaments at all. Every chapter starts on a new
    page, and the page break separates the chapters already.
    """
    if page_range is not None:
        return
    if style not in DELIMITER_TEXT and style != LINE:
        return
    layout = document.documentLayout()
    ornament_color = QColor(color)
    ornament_color.setAlphaF(0.55)
    painter.setPen(QPen(ornament_color, 1.2))
    position = layout.hitTest(QPointF(1, clip.top()), Qt.HitTestAccuracy.FuzzyHit)
    block: QTextBlock = document.findBlock(position) if position >= 0 else document.begin()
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
            if area.intersects(clip):
                _paint_delimiter(painter, area, style, font)
        block = block.next()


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
