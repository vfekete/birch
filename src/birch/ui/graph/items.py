"""Pieces shared by the graphs: palette lookup, arrowheads and editable edge labels."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFocusEvent, QKeyEvent, QPainter, QPalette, QPen, QPolygonF, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsSceneContextMenuEvent,
    QGraphicsSceneMouseEvent,
    QGraphicsTextItem,
    QStyle,
    QStyleOptionGraphicsItem,
    QWidget,
)

from birch.ui.tooltips import esc, kbd, tip, warning
from birch.ui.theme import selected_fill

ARROW_SIZE = 10
EDITING_MIN_WIDTH = 80


def palette_of(widget: QWidget | None) -> QPalette:
    return widget.palette() if widget is not None else QApplication.palette()


def arrow_head(tip: QPointF, angle_degrees: float) -> QPolygonF:
    angle = math.radians(angle_degrees)
    back = QPointF(math.cos(angle), -math.sin(angle)) * ARROW_SIZE
    side = QPointF(math.sin(angle), math.cos(angle)) * (ARROW_SIZE / 2)
    return QPolygonF([tip, tip - back + side, tip - back - side])


class EdgeLabel(QGraphicsTextItem):
    """An edge's label; double-click to type a new one (Enter keeps it, Escape doesn't).

    The edge provides label_text(), commit_label(text), description(), place_label(),
    show_menu(screen_position) and empty_label.
    """

    def __init__(self, edge) -> None:
        super().__init__(edge)
        self.edge = edge
        self._before_editing = ""
        self.setZValue(2)
        self.show_kind()

    def show_kind(self) -> None:
        text = self.edge.label_text() or self.edge.empty_label
        self.setPlainText(text)
        self.setVisible(bool(text))  # an empty label is drawn only while typing
        title, *rest = self.edge.description().split("\n")
        self.setToolTip(tip(esc(title), *(warning(esc(line)) for line in rest),
                            f"{kbd('Double-click')} to rename · {kbd('right-click')} for more"))
        self.edge.setToolTip(self.toolTip())  # the line itself says the same

    def boundingRect(self) -> QRectF:
        bounds = super().boundingRect()
        if self.is_editing() and bounds.width() < EDITING_MIN_WIDTH:
            bounds.setWidth(EDITING_MIN_WIDTH)  # room to click and type into an empty label
        return bounds

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        palette = palette_of(widget)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        editing = self.textInteractionFlags() != Qt.TextInteractionFlag.NoTextInteraction
        border = palette.color(QPalette.ColorRole.Highlight) if editing or self.edge.isSelected() \
            else palette.color(QPalette.ColorRole.Mid)
        painter.setPen(QPen(border, 1))
        window = palette.color(QPalette.ColorRole.Window)
        painter.setBrush(selected_fill(palette, window) if editing or self.edge.isSelected() else window)
        painter.drawRoundedRect(self.boundingRect().adjusted(1, 1, -1, -1), 6, 6)
        self.setDefaultTextColor(palette.color(QPalette.ColorRole.Text))
        option.state &= ~(QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus)  # no dashed frame
        super().paint(painter, option, widget)

    def start_editing(self) -> None:
        if getattr(self.edge.graph, "read_only", False):
            return
        self._before_editing = self.edge.label_text()
        self.setPlainText(self._before_editing)
        self.setVisible(True)
        self.prepareGeometryChange()
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        cursor = self.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        self.setTextCursor(cursor)
        self.edge.place_label()

    def is_editing(self) -> bool:
        return self.textInteractionFlags() != Qt.TextInteractionFlag.NoTextInteraction

    def finish_editing(self, keep: bool) -> None:
        if not self.is_editing():
            return
        self.prepareGeometryChange()
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        cursor = self.textCursor()
        cursor.clearSelection()
        self.setTextCursor(cursor)
        kind = " ".join(self.toPlainText().split()) if keep else self._before_editing
        self.show_kind()
        self.edge.commit_label(kind)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.finish_editing(keep=True)
        elif event.key() == Qt.Key.Key_Escape:
            self.finish_editing(keep=False)
        else:
            super().keyPressEvent(event)
            self.edge.place_label()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.finish_editing(keep=True)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if not self.is_editing():
            self.start_editing()
        else:
            super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        if not self.is_editing():
            self.edge.show_menu(event.screenPos())
