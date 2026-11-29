"""Bird's-eye view of the manuscript next to the editor.

Click outside the highlighted viewport to jump there; drag the viewport box
to scroll through the whole manuscript like a scrollbar thumb.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QTextEdit, QWidget

MINIMAP_WIDTH = 110
REPAINT_DELAY_MS = 150


class Minimap(QWidget):
    def __init__(self, editor: QTextEdit, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.editor = editor
        self.setFixedWidth(MINIMAP_WIDTH)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Overview: click or drag to scroll")
        self._repaint_timer = QTimer(self)
        self._repaint_timer.setSingleShot(True)
        self._repaint_timer.setInterval(REPAINT_DELAY_MS)
        self._repaint_timer.timeout.connect(self.update)
        editor.document().contentsChanged.connect(self._repaint_timer.start)
        editor.verticalScrollBar().valueChanged.connect(self.update)
        editor.verticalScrollBar().rangeChanged.connect(self.update)
        self._drag_start_y: float | None = None
        self._drag_start_value = 0

    def scale(self) -> float:
        text_width = self.editor.document().textWidth()
        if text_width <= 0:
            text_width = self.editor.viewport().width() or 1
        return self.width() / text_width

    def offset(self) -> float:
        """How far the minimap content is scrolled when it is taller than the widget."""
        scaled_height = self.editor.document().size().height() * self.scale()
        overflow = scaled_height - self.height()
        if overflow <= 0:
            return 0.0
        bar = self.editor.verticalScrollBar()
        fraction = bar.value() / bar.maximum() if bar.maximum() else 0.0
        return overflow * fraction

    def viewport_rect(self) -> QRectF:
        scale = self.scale()
        top = self.editor.verticalScrollBar().value() * scale - self.offset()
        return QRectF(0, top, self.width() - 1, self.editor.viewport().height() * scale)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.color(palette.ColorRole.Base))
        scale, offset = self.scale(), self.offset()
        painter.save()
        painter.translate(0, -offset)
        painter.scale(scale, scale)
        clip = QRectF(0, offset / scale, self.width() / scale, self.height() / scale)
        self.editor.document().drawContents(painter, clip)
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
        """Centres the editor viewport on minimap position y."""
        document_y = (y + self.offset()) / self.scale()
        bar = self.editor.verticalScrollBar()
        bar.setValue(int(document_y - self.editor.viewport().height() / 2))

    def drag_to(self, start_value: int, delta_y: float) -> None:
        """Scrolls like a scrollbar thumb: the full track maps to the whole document."""
        bar = self.editor.verticalScrollBar()
        track = self.height() - self.viewport_rect().height()
        overflowing = self.editor.document().size().height() * self.scale() > self.height()
        per_pixel = bar.maximum() / track if overflowing and track > 0 else 1 / self.scale()
        bar.setValue(int(start_value + delta_y * per_pixel))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        y = event.position().y()
        if not self.viewport_rect().contains(event.position()):
            self.scroll_to(y)
        self._drag_start_y = y
        self._drag_start_value = self.editor.verticalScrollBar().value()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_start_y is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.drag_to(self._drag_start_value, event.position().y() - self._drag_start_y)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_start_y = None
