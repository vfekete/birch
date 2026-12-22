"""Small window to frame a card picture: zoom and move it under a square of fixed proportions."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPalette, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from birch.ui.boards.pictures import DEFAULT_CROP, MAX_ZOOM, clamp_crop, crop_rect, whole_zoom
from birch.ui.tooltips import kbd, note, set_tip

FRAME_SIDE = 300
MARGIN = 50  # around the frame: the part of the picture that is cut off shows here, dimmed
SLIDER_STEPS = 1000
WHEEL_FACTOR = 1.15  # per wheel notch
SAME_ZOOM = 1e-3


class FrameCanvas(QWidget):
    """The picture under a square frame; drag moves it, the wheel zooms at the mouse."""

    crop_changed = Signal()

    def __init__(self, pixmap: QPixmap, crop: list[float], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pixmap = pixmap
        self.crop = clamp_crop(pixmap.size(), crop or DEFAULT_CROP)
        self._drag_from: QPointF | None = None
        self.setFixedSize(QSize(FRAME_SIDE + 2 * MARGIN, FRAME_SIDE + 2 * MARGIN))
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        set_tip(self, "Picture", f"{kbd('Drag')} to move it", f"{kbd('Wheel')} to zoom in and out",
                note("The card shows what is inside the square."))

    def frame(self) -> QRectF:
        return QRectF(MARGIN, MARGIN, FRAME_SIDE, FRAME_SIDE)

    def scale(self) -> float:
        """Screen pixels per picture pixel."""
        return FRAME_SIDE / crop_rect(self.pixmap.size(), self.crop).width()

    def set_crop(self, crop: list[float]) -> None:
        crop = clamp_crop(self.pixmap.size(), crop)
        if crop != self.crop:
            self.crop = crop
            self.update()
            self.crop_changed.emit()

    def set_zoom(self, zoom: float, anchor: QPointF | None = None) -> None:
        """The point of the picture under `anchor` (by default the frame's middle) stays in place."""
        offset = (anchor or self.frame().center()) - self.frame().center()
        before = self.scale()
        zoom = min(max(zoom, whole_zoom(self.pixmap.size())), MAX_ZOOM)
        after = before * zoom / self.crop[2]
        self._set_middle(offset / before - offset / after, zoom)

    def move_by(self, delta: QPointF) -> None:
        self._set_middle(-delta / self.scale(), self.crop[2])

    def _set_middle(self, shift: QPointF, zoom: float) -> None:
        """`shift` is in picture pixels."""
        self.set_crop([self.crop[0] + shift.x() / self.pixmap.width(),
                       self.crop[1] + shift.y() / self.pixmap.height(), zoom])

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        background = self.palette().color(QPalette.ColorRole.Base)
        painter.fillRect(self.rect(), background)
        shown, scale, frame = crop_rect(self.pixmap.size(), self.crop), self.scale(), self.frame()
        target = QRectF(frame.left() - shown.left() * scale, frame.top() - shown.top() * scale,
                        self.pixmap.width() * scale, self.pixmap.height() * scale)
        painter.drawPixmap(target, self.pixmap, QRectF(self.pixmap.rect()))
        outside = QPainterPath()
        outside.addRect(QRectF(self.rect()))
        hole = QPainterPath()
        hole.addRoundedRect(frame, 12, 12)
        dim = QColor(background)
        dim.setAlpha(180)
        painter.fillPath(outside.subtracted(hole), dim)
        painter.setPen(QPen(self.palette().color(QPalette.ColorRole.Highlight), 2))
        painter.drawPath(hole)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_from = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None:
            self.move_by(event.position() - self._drag_from)
            self._drag_from = event.position()

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._drag_from = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def wheelEvent(self, event: QWheelEvent) -> None:
        self.set_zoom(self.crop[2] * WHEEL_FACTOR ** (event.angleDelta().y() / 120), event.position())
        event.accept()


class PictureFrameDialog(QDialog):
    """`crop()` is the chosen frame (see pictures.crop_rect); the picture itself isn't changed."""

    def __init__(self, pixmap: QPixmap, crop: list[float], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Adjust the card picture")
        self.canvas = FrameCanvas(pixmap, crop)
        self.canvas.crop_changed.connect(self._show_crop)
        self.lowest_zoom = whole_zoom(pixmap.size())
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, SLIDER_STEPS)
        self.slider.setPageStep(SLIDER_STEPS // 10)
        self.slider.setSingleStep(SLIDER_STEPS // 50)
        self.slider.valueChanged.connect(self._slider_moved)
        set_tip(self.slider, "Zoom", "Left: the whole picture.", "Right: a small piece of it.")
        self.whole_button = QPushButton("Whole picture")
        self.whole_button.clicked.connect(lambda: self.canvas.set_crop([0.5, 0.5, self.lowest_zoom]))
        set_tip(self.whole_button, "Whole picture", "Zooms out until all of it is in the square.",
                note("The rest of the square stays empty."))
        self.fill_button = QPushButton("Fill the square")
        self.fill_button.clicked.connect(lambda: self.canvas.set_crop(list(DEFAULT_CROP)))
        set_tip(self.fill_button, "Fill the square", "The middle of the picture, with no empty space.")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        set_tip(self.buttons.button(QDialogButtonBox.StandardButton.Ok), "OK", "The card shows what is in the square.",
                note("You can adjust it again any time."))
        set_tip(self.buttons.button(QDialogButtonBox.StandardButton.Cancel), "Cancel", "Changes nothing.", keys="Esc")

        zoom_row = QHBoxLayout()
        zoom_row.addWidget(QLabel("Zoom"))
        zoom_row.addWidget(self.slider, 1)
        presets = QHBoxLayout()
        presets.addWidget(self.whole_button)
        presets.addWidget(self.fill_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.canvas, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addLayout(zoom_row)
        layout.addLayout(presets)
        layout.addWidget(self.buttons)
        layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        self._show_crop()

    def crop(self) -> list[float]:
        return list(self.canvas.crop)

    def _slider_moved(self, value: int) -> None:
        self.canvas.set_zoom(self.lowest_zoom * (MAX_ZOOM / self.lowest_zoom) ** (value / SLIDER_STEPS))

    def _show_crop(self) -> None:
        zoom = self.canvas.crop[2]
        position = math.log(zoom / self.lowest_zoom) / math.log(MAX_ZOOM / self.lowest_zoom)
        self.slider.blockSignals(True)
        self.slider.setValue(round(position * SLIDER_STEPS))
        self.slider.blockSignals(False)
        self.whole_button.setEnabled(zoom > self.lowest_zoom + SAME_ZOOM)
        self.fill_button.setEnabled(any(abs(now - wanted) > SAME_ZOOM
                                        for now, wanted in zip(self.canvas.crop, DEFAULT_CROP)))


def ask_crop(pixmap: QPixmap, crop: list[float], parent: QWidget | None = None) -> list[float] | None:
    """The frame the user chose, None when cancelled."""
    dialog = PictureFrameDialog(pixmap, crop, parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    chosen = dialog.crop()
    dialog.deleteLater()
    return chosen if accepted else None
