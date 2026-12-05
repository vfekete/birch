"""The manuscript text editor: rich text, headings, zoom, chapter delimiters, no pictures."""

from __future__ import annotations

import re

from PySide6.QtCore import QPointF, QMimeData, QRectF, Qt, Signal
from PySide6.QtGui import (
    QFont,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QWheelEvent,
)
from PySide6.QtWidgets import QAbstractScrollArea, QTextEdit, QWidget

from birch.ui.editor.chapters import CHAPTER_HEADING_LEVEL
from birch.ui.editor.ornaments import DEFAULT_DELIMITER_STYLE, SCENE_BREAK_TEXT
from birch.ui.editor.pages import paint_delimiters
from birch.ui.editor.note_marks import is_dark_palette, paint_note_marks
from birch.ui.editor.spelling import paint_misspellings

ZOOM_MIN, ZOOM_MAX, ZOOM_STEP = 25, 300, 10
CHAPTER_TOP_MARGIN = 72.0  # room for the delimiter ornament
HEADING_TOP_MARGIN = {1: CHAPTER_TOP_MARGIN, 2: 24.0, 3: 16.0}
HEADING_BOTTOM_MARGIN = 12.0
HEADING_SIZE_ADJUSTMENT = {0: 0, 1: 3, 2: 2, 3: 1}  # relative to the base font, so zoom scales headings
IMAGE_TAG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
DEFAULT_STYLE_SHEET = f"h1 {{ margin-top: {CHAPTER_TOP_MARGIN:.0f}px; }}"
WHEEL_STEP = 120  # angleDelta of one wheel notch


class ManuscriptEditor(QTextEdit):
    """The draft view, and the hidden input handler of the page view.

    In draft view the text wraps at the widget's width and zoom scales the
    font. In page view the document is laid out at the width of a page's
    text area with the unzoomed font (the reference layout); the page view
    then scales its painting by the zoom.
    """

    zoom_changed = Signal(int)
    zoom_requested = Signal(int)  # Ctrl+wheel: +1 / -1; the Chapters view decides
    layout_about_to_change = Signal()  # font or width is about to change: remember the place
    layout_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptRichText(True)
        self.document().setDefaultStyleSheet(DEFAULT_STYLE_SHEET)
        justify_by_default(self.document())
        self._base_font = QFont(self.font())
        self._zoom_percent = 100
        self._reference_width: float | None = None  # set in page view
        self.delimiter_style = DEFAULT_DELIMITER_STYLE
        self.scroll_by_page = False
        self._wheel_notches = WheelNotches()
        self.cursorPositionChanged.connect(self.match_typing_format_to_paragraph)
        self.document().contentsChanged.connect(self.match_typing_format_to_paragraph)
        self.before_long_jump = None  # set by the Chapters view; returns True if it takes the key
        self.hold_key = None  # set by the Chapters view; returns True if it keeps the key for later
        self.spelling = None  # set by the Chapters view
        self.note_marks = None  # set by the Chapters view
        self.context_menu_hook = None  # (document position, global position), set by the Chapters view
        self.note_clicked = None  # (note id), set by the Chapters view: a note's dot was clicked
        self.viewport().setMouseTracking(True)  # hovering a note's dot underlines its passage

    # --- fonts, zoom and layout width ---------------------------------------

    @property
    def base_font(self) -> QFont:
        return QFont(self._base_font)

    def set_base_font(self, font: QFont) -> None:
        if QFont(font) == self._base_font:
            return
        self._base_font = QFont(font)
        self._apply_layout()

    @property
    def zoom_percent(self) -> int:
        return self._zoom_percent

    def set_zoom(self, percent: int) -> None:
        percent = max(ZOOM_MIN, min(ZOOM_MAX, int(percent)))
        if percent != self._zoom_percent:
            self._zoom_percent = percent
            if self._reference_width is None:  # the page view scales its painting instead
                self._apply_layout()
            self.zoom_changed.emit(percent)

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom_percent + ZOOM_STEP)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom_percent - ZOOM_STEP)

    def reset_zoom(self) -> None:
        self.set_zoom(100)

    @property
    def reference_layout(self) -> bool:
        return self._reference_width is not None

    def set_reference_width(self, width: float | None, force: bool = False) -> None:
        """width: page view text width in layout pixels; None: draft view."""
        if force or width != self._reference_width:
            self._reference_width = width
            self._apply_layout()

    def zoomed_font(self) -> QFont:
        font = QFont(self._base_font)
        font.setPointSizeF(max(1.0, self._base_font.pointSizeF() * self._zoom_percent / 100))
        return font

    def _apply_layout(self) -> None:
        """Every change here makes Qt lay the document out again, lazily from the top. Only font and
        width change: the document margin is never touched, Qt counts that as an edit (and an undo step)."""
        self.layout_about_to_change.emit()
        document = self.document()
        if self._reference_width is not None:
            font = QFont(self._base_font)
            # The page view draws this layout scaled; sub-pixel antialiasing then gives coloured fringes.
            font.setStyleStrategy(QFont.StyleStrategy.NoSubpixelAntialias)
            self.setFont(font)
            document.setDefaultFont(font)
            self.setLineWrapMode(QTextEdit.LineWrapMode.FixedPixelWidth)
            self.setLineWrapColumnOrWidth(max(1, round(self._reference_width)))
        else:
            font = self.zoomed_font()
            self.setFont(font)
            document.setDefaultFont(font)
            self.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.layout_changed.emit()

    def resizeEvent(self, event) -> None:
        """A new width re-wraps everything; announce it so the view can keep its place without
        QTextEdit laying out the whole text above the scroll position at once."""
        if self._reference_width is not None:
            # Page view: the width is fixed, but QTextEdit would still restart the whole layout and
            # lay it out down to its (hidden) scroll position at once. Only resize the scroll area.
            QAbstractScrollArea.resizeEvent(self, event)
            return
        rewraps = event.size().width() != event.oldSize().width()
        if rewraps and event.oldSize().width() > 0:
            self.layout_about_to_change.emit()
            super().resizeEvent(event)
            self.layout_changed.emit()
        else:
            super().resizeEvent(event)

    # --- scrolling ----------------------------------------------------------

    def scroll_pages(self, steps: int) -> None:
        """Page-by-page scrolling in the draft view: one screenful (minus a line) per step."""
        bar = self.verticalScrollBar()
        step = max(1, self.viewport().height() - self.fontMetrics().lineSpacing())
        bar.setValue(bar.value() + steps * step)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y():
                self.zoom_requested.emit(1 if event.angleDelta().y() > 0 else -1)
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

    def match_typing_format_to_paragraph(self) -> None:
        """New text is typed in the paragraph style shown in the toolbar.

        Qt types with the format of the character before the cursor. That can belong to another
        style: after Select all, Delete starting in a heading, the paragraph was "Normal text" but
        typing came out large and bold; text pasted into a heading typed small. Only the heading
        size is compared, so bold, italic or underline chosen on purpose carry on as usual."""
        cursor = self.textCursor()
        if cursor.hasSelection():
            return
        level = cursor.blockFormat().headingLevel()
        wanted = heading_char_format(level)
        current = self.currentCharFormat()
        adjustment = QTextFormat.Property.FontSizeAdjustment
        if current.intProperty(adjustment) == wanted.intProperty(adjustment):
            return
        fixed = QTextCharFormat(current)
        fixed.setProperty(adjustment, wanted.intProperty(adjustment))
        fixed.setFontWeight(wanted.fontWeight())
        fixed.clearProperty(QTextFormat.Property.FontPointSize)
        self.setCurrentCharFormat(fixed)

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
        cursor.setBlockFormat(body_aligned(cursor.blockFormat()))
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def normalize_headings(self) -> None:
        """Gives every heading its margins, relative size and alignment; call right after loading."""
        block = self.document().begin()
        while block.isValid():
            level = block.blockFormat().headingLevel()
            block_format = block.blockFormat()
            margins_off = level in HEADING_TOP_MARGIN and block_format.topMargin() != HEADING_TOP_MARGIN[level]
            if margins_off or (level and not has_own_alignment(block_format)):
                if level in HEADING_TOP_MARGIN:
                    block_format.setTopMargin(HEADING_TOP_MARGIN[level])
                    block_format.setBottomMargin(HEADING_BOTTOM_MARGIN)
                QTextCursor(block).setBlockFormat(heading_aligned(block_format))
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
        if self.hold_key is not None and self.hold_key(event):
            return
        if event.key() == Qt.Key.Key_Escape and self.textCursor().hasSelection():
            cursor = self.textCursor()
            cursor.clearSelection()
            self.setTextCursor(cursor)
            return
        if (event.key() == Qt.Key.Key_End and event.modifiers() & Qt.KeyboardModifier.ControlModifier
                and self.before_long_jump is not None and self.before_long_jump(event)):
            return  # the text below isn't laid out yet; the event comes back when it is
        if self.scroll_by_page and event.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self._jump_page(event)
            return
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not self.isReadOnly()
                and not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier):
            self.insert_paragraph()  # Shift+Enter (a line break inside the paragraph) stays Qt's
            return
        super().keyPressEvent(event)

    def insert_paragraph(self) -> None:
        """Enter: always a new paragraph, in one undo step.

        Qt 6.12's own Enter, on an empty paragraph with any block format of its own (margins,
        indent, alignment — every paragraph loaded from HTML has margins), only clears that format,
        so a second Enter was needed for each empty line. After a heading comes normal text, and
        body text is justified rather than taking the heading's left alignment."""
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        block_format = cursor.blockFormat()
        char_format = cursor.charFormat()
        block_format.clearProperty(QTextFormat.Property.BlockTrailingHorizontalRulerWidth)
        if block_format.headingLevel():
            block_format.setHeadingLevel(0)
            block_format.setTopMargin(0.0)
            block_format.setBottomMargin(0.0)
            char_format = heading_char_format(0)
        if block_format.alignment() == Qt.AlignmentFlag.AlignLeft:
            body_aligned(block_format)
        cursor.insertBlock(block_format, char_format)
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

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

    def createMimeDataFromSelection(self) -> QMimeData:
        """Copy, cut and drag: notes inside the selection are remembered, so a paste of the same text
        gives them back their passage if it was cut."""
        cursor = self.textCursor()
        if self.note_marks is not None and cursor.hasSelection():
            start, end = cursor.selectionStart(), cursor.selectionEnd()
            self.note_marks.park(start, end, self.document().toPlainText()[start:end])
        return super().createMimeDataFromSelection()

    def insertFromMimeData(self, source: QMimeData) -> None:
        start = self.textCursor().selectionStart()
        self._insert_mime_data(source)
        if self.note_marks is not None and self.note_marks.parked:
            self.note_marks.attach_parked(start, self.textCursor().position())

    def _insert_mime_data(self, source: QMimeData) -> None:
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
        offset_x = self.horizontalScrollBar().value()
        offset_y = self.verticalScrollBar().value()
        visible = QRectF(event.rect()).translated(offset_x, offset_y)  # in document coordinates
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(-offset_x, -offset_y)
        paint_delimiters(painter, self.document(), self.delimiter_style, visible,
                         self.palette().color(self.palette().ColorRole.Text), self.font())
        paint_note_marks(painter, self.document(), visible, self.note_marks, is_dark_palette(self.palette()))
        paint_misspellings(painter, self.document(), visible, self.spelling)
        painter.end()

    def _document_point(self, point) -> QPointF:
        return QPointF(point.x() + self.horizontalScrollBar().value(), point.y() + self.verticalScrollBar().value())

    def mouseMoveEvent(self, event) -> None:
        if self.note_marks is not None and not event.buttons():
            note_id = self.note_marks.marker_at(self._document_point(event.position()))
            self.note_marks.hover(note_id)
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if note_id else Qt.CursorShape.IBeamCursor)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if (event.button() == Qt.MouseButton.LeftButton and self.note_marks is not None
                and self.note_clicked is not None):
            note_id = self.note_marks.marker_at(self._document_point(event.position()))
            if note_id is not None:
                self.note_clicked(note_id)
                return
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:
        if self.note_marks is not None:
            self.note_marks.hover(None)
        super().leaveEvent(event)

    def contextMenuEvent(self, event) -> None:
        position = self.cursorForPosition(event.pos()).position()
        if self.context_menu_hook is not None:
            self.context_menu_hook(position, event.globalPos())
        else:
            super().contextMenuEvent(event)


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
    if level:
        heading_aligned(block_format)
    elif block_format.alignment() == Qt.AlignmentFlag.AlignLeft:  # a heading's: body text is justified
        body_aligned(block_format)
    cursor.setBlockFormat(block_format)
    char_format = heading_char_format(level)
    block_cursor = QTextCursor(cursor.block())
    block_cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
    block_cursor.mergeCharFormat(char_format)
    cursor.mergeBlockCharFormat(char_format)


def centered(block_format: QTextBlockFormat) -> QTextBlockFormat:
    block_format.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    return block_format


def body_aligned(block_format: QTextBlockFormat) -> QTextBlockFormat:
    """No alignment of its own: the paragraph follows the document's default (justified)."""
    block_format.clearProperty(QTextFormat.Property.BlockAlignment)
    return block_format


def has_own_alignment(block_format: QTextBlockFormat) -> bool:
    return block_format.hasProperty(QTextFormat.Property.BlockAlignment)


def heading_aligned(block_format: QTextBlockFormat) -> QTextBlockFormat:
    """A heading isn't stretched like body text: left, unless it was aligned on purpose (centred).
    Qt doesn't write left alignment into the HTML, so normalize_headings puts it back on loading."""
    if not has_own_alignment(block_format):
        block_format.setAlignment(Qt.AlignmentFlag.AlignLeft)
    return block_format


def justify_by_default(document: QTextDocument) -> None:
    """Paragraphs without an alignment of their own are justified: every line but a paragraph's
    last is stretched to the full width, as in printed books. Headings, centred scene breaks and
    any paragraph aligned on purpose keep their alignment. Qt never stores left alignment in the
    HTML, so stories written before this are justified as well."""
    option = document.defaultTextOption()
    option.setAlignment(Qt.AlignmentFlag.AlignJustify)
    document.setDefaultTextOption(option)
