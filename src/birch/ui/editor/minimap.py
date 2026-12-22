"""Bird's-eye view of the manuscript next to the text.

Click outside the highlighted box to jump there; drag the box to scroll
through the whole manuscript like a scrollbar thumb. The minimap draws the
continuous document; a source tells it what part is on screen, for the draft
editor or for the page view. Nothing here asks for the full document size,
which would force Qt to lay out the whole manuscript at once.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QTextDocument
from PySide6.QtWidgets import QTextEdit, QWidget

from birch.ui.tooltips import kbd, set_tip

MINIMAP_WIDTH = 110
REPAINT_DELAY_MS = 150


class MinimapSource(QObject):
    """What the minimap shows and scrolls; all values in document coordinates."""

    changed = Signal()

    def __init__(self, document: QTextDocument, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.document = document

    def content_width(self) -> float:
        return max(1.0, self.document.textWidth())

    def content_height(self) -> float:
        raise NotImplementedError

    def visible(self) -> tuple[float, float]:
        """(top, height) on screen."""
        raise NotImplementedError

    def scroll_to(self, top: float) -> None:
        raise NotImplementedError


class EditorSource(MinimapSource):
    def __init__(self, editor: QTextEdit, parent: QObject | None = None) -> None:
        super().__init__(editor.document(), parent)
        self.editor = editor
        editor.verticalScrollBar().valueChanged.connect(self.changed)
        editor.verticalScrollBar().rangeChanged.connect(self.changed)

    def content_width(self) -> float:
        width = self.document.textWidth()
        return width if width > 0 else max(1.0, float(self.editor.viewport().width()))

    def content_height(self) -> float:
        # The scrollbar follows Qt's lazy layout, so this never forces the rest to be laid out.
        return self.editor.verticalScrollBar().maximum() + self.editor.viewport().height()

    def visible(self) -> tuple[float, float]:
        return float(self.editor.verticalScrollBar().value()), float(self.editor.viewport().height())

    def scroll_to(self, top: float) -> None:
        self.editor.verticalScrollBar().setValue(int(top))


class PageViewSource(MinimapSource):
    def __init__(self, view, parent: QObject | None = None) -> None:
        super().__init__(view.document, parent)
        self.view = view
        view.verticalScrollBar().valueChanged.connect(self.changed)
        view.verticalScrollBar().rangeChanged.connect(self.changed)
        view.paginator.changed.connect(self.changed)

    def content_width(self) -> float:
        return self.view.page_geometry.text_width + 2 * self.view.inset

    def content_height(self) -> float:
        return max(1.0, self.view.paginator.estimated_height())

    def visible(self) -> tuple[float, float]:
        view, paginator = self.view, self.view.paginator
        rows = view.verticalScrollBar().value() / view.row_height()
        page = min(int(rows) * view.columns(), paginator.page_count() - 1)
        start = paginator.starts[page]
        top = start + (rows - int(rows)) * (paginator.page_end(page) - start)
        on_screen = view.viewport().height() / view.row_height() * view.columns()
        return top, on_screen * paginator.text_height

    def scroll_to(self, top: float) -> None:
        view = self.view
        page = view.paginator.page_of_y(top)
        view.scroll_to_page(page)


class Minimap(QWidget):
    def __init__(self, source: MinimapSource, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(MINIMAP_WIDTH)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        set_tip(self, "Overview", "The whole manuscript in small.", f"{kbd('Click')} or {kbd('drag')} to scroll there")
        self._repaint_timer = QTimer(self)
        self._repaint_timer.setSingleShot(True)
        self._repaint_timer.setInterval(REPAINT_DELAY_MS)
        self._repaint_timer.timeout.connect(self.update)
        self._drag_start_y: float | None = None
        self._drag_start_top = 0.0
        self.source: MinimapSource | None = None
        self.set_source(source)

    def set_source(self, source: MinimapSource) -> None:
        if self.source is not None:
            self.source.changed.disconnect(self.update)
            self.source.document.contentsChanged.disconnect(self._repaint_timer.start)
        self.source = source
        source.changed.connect(self.update)
        source.document.contentsChanged.connect(self._repaint_timer.start)
        self.update()

    def scale(self) -> float:
        return self.width() / self.source.content_width()

    def offset(self) -> float:
        """How far the minimap content is scrolled when it is taller than the widget."""
        overflow = self.source.content_height() * self.scale() - self.height()
        if overflow <= 0:
            return 0.0
        top, height = self.source.visible()
        scrollable = self.source.content_height() - height
        fraction = min(1.0, max(0.0, top / scrollable)) if scrollable > 0 else 0.0
        return overflow * fraction

    def viewport_rect(self) -> QRectF:
        scale = self.scale()
        top, height = self.source.visible()
        return QRectF(0, top * scale - self.offset(), self.width() - 1, height * scale)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.color(palette.ColorRole.Base))
        if not self.isEnabled():  # while a story loads: the text is still arriving
            painter.end()
            return
        scale, offset = self.scale(), self.offset()
        painter.save()
        painter.translate(0, -offset)
        painter.scale(scale, scale)
        clip = QRectF(0, offset / scale, self.width() / scale, self.height() / scale)
        self.source.document.drawContents(painter, clip)
        painter.restore()
        highlight = QColor(palette.color(palette.ColorRole.Highlight))
        highlight.setAlpha(50)
        rect = self.viewport_rect()
        painter.fillRect(rect, highlight)
        highlight.setAlpha(140)
        painter.setPen(highlight)
        painter.drawRect(rect)
        painter.end()

    def scroll_to(self, y: float) -> None:
        """Centres the text on screen on minimap position y."""
        _top, height = self.source.visible()
        self.source.scroll_to(max(0.0, (y + self.offset()) / self.scale() - height / 2))

    def drag_to(self, start_top: float, delta_y: float) -> None:
        """Scrolls like a scrollbar thumb: the full track maps to the whole document."""
        _top, height = self.source.visible()
        content = self.source.content_height()
        track = self.height() - self.viewport_rect().height()
        overflowing = content * self.scale() > self.height()
        per_pixel = (content - height) / track if overflowing and track > 0 else 1 / self.scale()
        self.source.scroll_to(max(0.0, start_top + delta_y * per_pixel))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        y = event.position().y()
        if not self.viewport_rect().contains(event.position()):
            self.scroll_to(y)
        self._drag_start_y = y
        self._drag_start_top = self.source.visible()[0]

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_start_y is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.drag_to(self._drag_start_top, event.position().y() - self._drag_start_y)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_start_y = None
