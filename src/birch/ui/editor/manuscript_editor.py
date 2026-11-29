"""The manuscript text editor: rich text, headings, zoom, chapter delimiters, no pictures."""

from __future__ import annotations

import re

from PySide6.QtCore import QMimeData, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QFont,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
    QWheelEvent,
)
from PySide6.QtWidgets import QTextEdit, QWidget

from birch.ui.editor.chapters import CHAPTER_HEADING_LEVEL
from birch.ui.editor.ornaments import DEFAULT_DELIMITER_STYLE, DELIMITER_TEXT, LINE, SCENE_BREAK_TEXT

ZOOM_MIN, ZOOM_MAX, ZOOM_STEP = 50, 300, 10
CHAPTER_TOP_MARGIN = 72.0  # room for the delimiter ornament
HEADING_TOP_MARGIN = {1: CHAPTER_TOP_MARGIN, 2: 24.0, 3: 16.0}
HEADING_BOTTOM_MARGIN = 12.0
HEADING_SIZE_ADJUSTMENT = {0: 0, 1: 3, 2: 2, 3: 1}  # relative to the base font, so zoom scales headings
IMAGE_TAG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
DEFAULT_STYLE_SHEET = f"h1 {{ margin-top: {CHAPTER_TOP_MARGIN:.0f}px; }}"


class ManuscriptEditor(QTextEdit):
    zoom_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptRichText(True)
        self.document().setDefaultStyleSheet(DEFAULT_STYLE_SHEET)
        self._base_font = QFont(self.font())
        self._zoom_percent = 100
        self.delimiter_style = DEFAULT_DELIMITER_STYLE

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

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            elif event.angleDelta().y() < 0:
                self.zoom_out()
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
        super().keyPressEvent(event)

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
        super().paintEvent(event)
        if self.delimiter_style not in DELIMITER_TEXT and self.delimiter_style != LINE:
            return
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = self.palette().color(self.palette().ColorRole.Text)
        color.setAlphaF(0.55)
        painter.setPen(QPen(color, 1.2))
        layout = self.document().documentLayout()
        offset_y = self.verticalScrollBar().value()
        offset_x = self.horizontalScrollBar().value()
        visible = event.rect()
        block = self.cursorForPosition(visible.topLeft()).block()
        if block.previous().isValid():
            block = block.previous()  # its margin may reach into the visible area
        while block.isValid():
            rect = layout.blockBoundingRect(block).translated(-offset_x, -offset_y)
            if rect.top() > visible.bottom():
                break
            if (block.blockFormat().headingLevel() == CHAPTER_HEADING_LEVEL and block.previous().isValid()
                    and rect.bottom() >= visible.top()):
                # The block rect starts below its top margin; the ornament sits in that margin.
                margin = max(block.blockFormat().topMargin(), 24.0)
                area = QRectF(rect.left(), rect.top() - margin, rect.width(), margin)
                self._draw_delimiter(painter, area)
            block = block.next()
        painter.end()

    def _draw_delimiter(self, painter: QPainter, area: QRectF) -> None:
        if self.delimiter_style == LINE:
            middle = area.center().y()
            half = area.width() * 0.15
            painter.drawLine(QPointF(area.center().x() - half, middle), QPointF(area.center().x() + half, middle))
            return
        font = QFont(self.font())
        font.setPointSizeF(min(self.font().pointSizeF(), area.height() * 0.3))
        painter.setFont(font)
        painter.drawText(area, Qt.AlignmentFlag.AlignCenter, DELIMITER_TEXT[self.delimiter_style])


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
