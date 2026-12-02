"""The manuscript text editor: rich text, headings, zoom, chapter delimiters, no pictures."""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QMimeData, QObject, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import (
    QFont,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
    QWheelEvent,
)
from PySide6.QtWidgets import QTextEdit, QWidget

from birch.ui.editor.chapters import CHAPTER_HEADING_LEVEL
from birch.ui.editor.ornaments import DEFAULT_DELIMITER_STYLE, SCENE_BREAK_TEXT
from birch.ui.editor.pages import PageGeometry, desk_color, page_geometry, paint_delimiters, paint_page

ZOOM_MIN, ZOOM_MAX, ZOOM_STEP = 25, 300, 10
CHAPTER_TOP_MARGIN = 72.0  # room for the delimiter ornament
HEADING_TOP_MARGIN = {1: CHAPTER_TOP_MARGIN, 2: 24.0, 3: 16.0}
HEADING_BOTTOM_MARGIN = 12.0
HEADING_SIZE_ADJUSTMENT = {0: 0, 1: 3, 2: 2, 3: 1}  # relative to the base font, so zoom scales headings
IMAGE_TAG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
DEFAULT_STYLE_SHEET = f"h1 {{ margin-top: {CHAPTER_TOP_MARGIN:.0f}px; }}"
DRAFT_DOCUMENT_MARGIN = 4.0  # Qt's default
WHEEL_STEP = 120  # angleDelta of one wheel notch


class ManuscriptEditor(QTextEdit):
    zoom_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptRichText(True)
        self.document().setDefaultStyleSheet(DEFAULT_STYLE_SHEET)
        self._base_font = QFont(self.font())
        self._zoom_percent = 100
        self.delimiter_style = DEFAULT_DELIMITER_STYLE
        self.page_geometry: PageGeometry | None = None  # None = draft view
        self.scroll_by_page = False
        self._wheel_notches = WheelNotches()
        self.installEventFilter(self)  # paints the desk beside the page, see eventFilter

    # --- fonts and zoom ---------------------------------------------------

    def set_base_font(self, font: QFont) -> None:
        self._base_font = QFont(font)
        self._apply_zoom()

    @property
    def zoom_percent(self) -> int:
        return self._zoom_percent

    def set_zoom(self, percent: int) -> None:
        percent = max(ZOOM_MIN, min(ZOOM_MAX, int(percent)))
        if percent != self._zoom_percent:
            self._zoom_percent = percent
            self._apply_zoom()
            self.zoom_changed.emit(percent)

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom_percent + ZOOM_STEP)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom_percent - ZOOM_STEP)

    def reset_zoom(self) -> None:
        self.set_zoom(100)

    def _apply_zoom(self) -> None:
        font = QFont(self._base_font)
        font.setPointSizeF(max(1.0, self._base_font.pointSizeF() * self._zoom_percent / 100))
        self.setFont(font)
        self.document().setDefaultFont(font)
        if self.page_geometry is not None:
            self._apply_layout(True)

    # --- page view ---------------------------------------------------------

    @property
    def page_view(self) -> bool:
        return self.page_geometry is not None

    def set_page_view(self, enabled: bool) -> None:
        if enabled != self.page_view:
            self._apply_layout(enabled)

    def _apply_layout(self, pages: bool) -> None:
        document = self.document()
        if pages:
            geometry = page_geometry(self.logicalDpiY(), self._zoom_percent)
            self.page_geometry = geometry
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
            # QTextEdit keeps the document's page size only in fixed-width mode; set it last.
            self.setLineWrapMode(QTextEdit.LineWrapMode.FixedPixelWidth)
            self.setLineWrapColumnOrWidth(geometry.width)
            document.setDocumentMargin(geometry.margin)
            document.setPageSize(QSizeF(geometry.width, geometry.height))
        else:
            self.page_geometry = None
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            document.setDocumentMargin(DRAFT_DOCUMENT_MARGIN)
            self.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self._update_viewport_margins()
        self.viewport().update()

    def _update_viewport_margins(self) -> None:
        """Centres the page; the strips beside it show the desk."""
        side = 0
        if self.page_geometry is not None:
            available = self.width() - 2 * self.frameWidth() - self.verticalScrollBar().sizeHint().width()
            side = max(0, (available - self.page_geometry.width) // 2)
        self.setViewportMargins(side, 0, side, 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._update_viewport_margins()
        super().resizeEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self and event.type() == QEvent.Type.Paint and self.page_geometry is not None:
            painter = QPainter(self)
            painter.fillRect(self.rect(), desk_color(self.palette()))
            painter.end()
        return super().eventFilter(watched, event)

    # --- scrolling ----------------------------------------------------------

    def scroll_pages(self, steps: int) -> None:
        """Page view: snaps to page tops. Draft view: one screenful (minus a line) per step."""
        bar = self.verticalScrollBar()
        if self.page_geometry is not None:
            height = self.page_geometry.height
            bar.setValue(int((round(bar.value() / height) + steps) * height))
        else:
            step = max(1, self.viewport().height() - self.fontMetrics().lineSpacing())
            bar.setValue(bar.value() + steps * step)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            elif event.angleDelta().y() < 0:
                self.zoom_out()
            event.accept()
            return
        if self.scroll_by_page and event.angleDelta().y():
            steps = self._wheel_notches.take(event.angleDelta().y())
            if steps:
                self.scroll_pages(steps)
            event.accept()
            return
        super().wheelEvent(event)

    # --- character formatting --------------------------------------------

    def toggle_bold(self) -> None:
        bold = self.fontWeight() <= QFont.Weight.Normal
        self._merge_char_format(font_weight=QFont.Weight.Bold if bold else QFont.Weight.Normal)

    def toggle_italic(self) -> None:
        self._merge_char_format(italic=not self.fontItalic())

    def toggle_underline(self) -> None:
        self._merge_char_format(underline=not self.fontUnderline())

    def _merge_char_format(self, font_weight=None, italic=None, underline=None) -> None:
        char_format = QTextCharFormat()
        if font_weight is not None:
            char_format.setFontWeight(font_weight)
        if italic is not None:
            char_format.setFontItalic(italic)
        if underline is not None:
            char_format.setFontUnderline(underline)
        cursor = self.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        cursor.mergeCharFormat(char_format)
        self.mergeCurrentCharFormat(char_format)

    # --- paragraph styles -------------------------------------------------

    def paragraph_level(self) -> int:
        return self.textCursor().blockFormat().headingLevel()

    def set_paragraph_level(self, level: int) -> None:
        """0 = normal text, 1 = chapter heading, 2-3 = headings inside a chapter."""
        cursor = self.textCursor()
        cursor.beginEditBlock()
        start, end = sorted((cursor.anchor(), cursor.position()))
        block = self.document().findBlock(start)
        last = self.document().findBlock(end)
        while block.isValid():
            block_cursor = QTextCursor(block)
            apply_paragraph_level(block_cursor, level)
            if block == last:
                break
            block = block.next()
        cursor.endEditBlock()
        self.setCurrentCharFormat(heading_char_format(level))

    def insert_chapter(self, title: str) -> None:
        """New chapter heading after the current paragraph, with an empty paragraph to type in."""
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        if cursor.block().length() > 1 or cursor.block().previous().isValid():
            cursor.insertBlock()
        apply_paragraph_level(cursor, CHAPTER_HEADING_LEVEL)
        cursor.insertText(title, heading_char_format(CHAPTER_HEADING_LEVEL))
        cursor.insertBlock()
        apply_paragraph_level(cursor, 0)
        cursor.setCharFormat(heading_char_format(0))
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def insert_scene_break(self, style: str) -> None:
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        cursor.insertBlock()
        apply_paragraph_level(cursor, 0)
        cursor.setBlockFormat(centered(cursor.blockFormat()))
        cursor.insertText(SCENE_BREAK_TEXT[style], heading_char_format(0))
        cursor.insertBlock()
        cursor.setBlockFormat(left_aligned(cursor.blockFormat()))
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def normalize_headings(self) -> None:
        """Gives every heading its margins and relative size; call right after loading."""
        block = self.document().begin()
        while block.isValid():
            level = block.blockFormat().headingLevel()
            if level in HEADING_TOP_MARGIN and block.blockFormat().topMargin() != HEADING_TOP_MARGIN[level]:
                block_format = block.blockFormat()
                block_format.setTopMargin(HEADING_TOP_MARGIN[level])
                block_format.setBottomMargin(HEADING_BOTTOM_MARGIN)
                QTextCursor(block).setBlockFormat(block_format)
            block = block.next()

    # --- editing helpers --------------------------------------------------

    def duplicate(self) -> None:
        """Duplicates the selection, or the current paragraph when nothing is selected."""
        cursor = self.textCursor()
        cursor.beginEditBlock()
        if cursor.hasSelection():
            fragment = cursor.selection()
            cursor.setPosition(max(cursor.anchor(), cursor.position()))
            start = cursor.position()
            cursor.insertFragment(fragment)
            cursor.setPosition(start, QTextCursor.MoveMode.KeepAnchor)
        else:
            block = cursor.block()
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            cursor.insertBlock(block.blockFormat(), block.charFormat())
            source = QTextCursor(block)
            source.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertFragment(source.selection())
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def delete_selection(self) -> None:
        self.textCursor().removeSelectedText()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self.textCursor().hasSelection():
            cursor = self.textCursor()
            cursor.clearSelection()
            self.setTextCursor(cursor)
            return
        if self.scroll_by_page and event.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self._jump_page(event)
            return
        super().keyPressEvent(event)

    def _jump_page(self, event: QKeyEvent) -> None:
        """Scrolls one page and keeps the cursor at the same spot on the screen."""
        point = self.cursorRect().center()
        self.scroll_pages(1 if event.key() == Qt.Key.Key_PageDown else -1)
        target = self.cursorForPosition(point).position()
        cursor = self.textCursor()
        keep = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        cursor.setPosition(target, QTextCursor.MoveMode.KeepAnchor if keep else QTextCursor.MoveMode.MoveAnchor)
        self.setTextCursor(cursor)

    # --- clipboard: no pictures ------------------------------------------

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        return source.hasHtml() or source.hasText()

    def insertFromMimeData(self, source: QMimeData) -> None:
        if source.hasHtml():
            cleaned = QMimeData()
            cleaned.setHtml(IMAGE_TAG.sub("", source.html()))
            if source.hasText():
                cleaned.setText(source.text())
            super().insertFromMimeData(cleaned)
        elif source.hasText():
            self.textCursor().insertText(source.text())

    # --- chapter delimiters ----------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:
        offset_x = self.horizontalScrollBar().value()
        offset_y = self.verticalScrollBar().value()
        visible = QRectF(event.rect()).translated(offset_x, offset_y)  # in document coordinates
        if self.page_geometry is not None:
            self._paint_pages(event, visible, offset_x, offset_y)
        super().paintEvent(event)
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(-offset_x, -offset_y)
        page_height = self.page_geometry.height if self.page_geometry else None
        paint_delimiters(painter, self.document(), self.delimiter_style, visible,
                         self.palette().color(self.palette().ColorRole.Text), self.font(), page_height)
        painter.end()

    def _paint_pages(self, event: QPaintEvent, visible: QRectF, offset_x: int, offset_y: int) -> None:
        geometry = self.page_geometry
        painter = QPainter(self.viewport())
        painter.fillRect(event.rect(), desk_color(self.palette()))
        painter.translate(-offset_x, -offset_y)
        for index in range(geometry.page_at(visible.top()), geometry.page_at(visible.bottom()) + 1):
            paint_page(painter, geometry.visible_page_rect(index), index + 1, self.palette(), self.font(),
                       geometry.margin)
        painter.end()


class WheelNotches:
    """Turns wheel deltas into whole page steps; touchpad deltas add up until they make a notch."""

    def __init__(self) -> None:
        self._rest = 0

    def take(self, delta: int) -> int:
        """Steps to scroll: positive = down the document."""
        self._rest += delta
        notches = int(self._rest / WHEEL_STEP)
        self._rest -= notches * WHEEL_STEP
        return -notches


def heading_char_format(level: int) -> QTextCharFormat:
    char_format = QTextCharFormat()
    char_format.setProperty(QTextFormat.Property.FontSizeAdjustment, HEADING_SIZE_ADJUSTMENT.get(level, 0))
    char_format.setFontWeight(QFont.Weight.Bold if level else QFont.Weight.Normal)
    return char_format


def apply_paragraph_level(cursor: QTextCursor, level: int) -> None:
    block_format = cursor.blockFormat()
    block_format.setHeadingLevel(level)
    block_format.setTopMargin(HEADING_TOP_MARGIN.get(level, 0.0))
    block_format.setBottomMargin(HEADING_BOTTOM_MARGIN if level else 0.0)
    cursor.setBlockFormat(block_format)
    char_format = heading_char_format(level)
    block_cursor = QTextCursor(cursor.block())
    block_cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
    block_cursor.mergeCharFormat(char_format)
    cursor.mergeBlockCharFormat(char_format)


def centered(block_format: QTextBlockFormat) -> QTextBlockFormat:
    block_format.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    return block_format


def left_aligned(block_format: QTextBlockFormat) -> QTextBlockFormat:
    block_format.setAlignment(Qt.AlignmentFlag.AlignLeft)
    return block_format
