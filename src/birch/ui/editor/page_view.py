"""The page view: the manuscript as pages, one column or as many side by side as fit.

It draws the editor's own document page by page (pages come from the
Paginator), scaled by the zoom. Keys and input-method events go to the
hidden ManuscriptEditor, which does all the editing and owns cursor, undo
and formats; mouse clicks are mapped to document positions here
(docs/comments-details.md [10]).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QFont,
    QContextMenuEvent,
    QFocusEvent,
    QInputMethodEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QResizeEvent,
    QTextCharFormat,
    QTextCursor,
    QWheelEvent,
)
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QWidget

from birch.ui.tooltips import describe_standard_menu
from birch.ui.editor.manuscript_editor import ManuscriptEditor, WheelNotches
from birch.ui.editor.pages import PageGeometry, Paginator, desk_color, paint_delimiters, paint_page
from birch.ui.editor.note_marks import is_dark_palette, paint_note_marks
from birch.ui.editor.spelling import paint_misspellings

CARET_WIDTH = 1.5
GAP = 16  # screen pixels between pages, at any zoom
SCROLL_STEP = 48  # px per wheel notch while scrolling smoothly
OVERHANG = 8.0  # italic letters may reach a little past the text area


class PageView(QAbstractScrollArea):
    zoom_requested = Signal(int)  # +1 / -1

    def __init__(self, editor: ManuscriptEditor, geometry: PageGeometry, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.editor = editor
        self.document = editor.document()
        self.page_geometry = geometry
        self.inset = 0.0  # where Qt puts text inside the document's own margin (layout pixels)
        self.paginator = Paginator(self.document, geometry.text_height, self)
        self.paginator.changed.connect(self._pages_changed)
        self.side_by_side = True
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled)
        self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        self.viewport().setMouseTracking(True)  # hovering a note's dot underlines its passage
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self._caret_on = True
        self._caret_timer = QTimer(self)
        self._caret_timer.setInterval(max(200, QApplication.cursorFlashTime() // 2 or 500))
        self._caret_timer.timeout.connect(self._blink)
        self._selecting = False
        self._zoom = editor.zoom_percent / 100  # updated after measuring the old place, see _zoom_changed
        self._wheel_notches = WheelNotches()
        self.document.contentsChanged.connect(self.viewport().update)
        editor.cursorPositionChanged.connect(self._cursor_moved)
        editor.selectionChanged.connect(self.viewport().update)
        editor.zoom_changed.connect(self._zoom_changed)

    # --- geometry ----------------------------------------------------------------

    @property
    def zoom(self) -> float:
        """Screen pixels per layout pixel: the zoom, and the layout's own resolution (print or screen)."""
        return self._zoom * self.logicalDpiY() / self.page_geometry.dpi

    def layout_font(self, font: QFont) -> QFont:
        """font for drawing in layout pixels (ornaments, page numbers) with the painter scaled by zoom."""
        scaled = QFont(font)
        scaled.setPointSizeF(font.pointSizeF() * self.page_geometry.dpi / self.logicalDpiY())
        return scaled

    def page_size_on_screen(self) -> tuple[float, float]:
        return self.page_geometry.width * self.zoom, self.page_geometry.height * self.zoom

    def columns(self) -> int:
        if not self.side_by_side:
            return 1
        width, _ = self.page_size_on_screen()
        fitting = int((self.viewport().width() - GAP) // (width + GAP))
        # Never more columns than pages: a short story's pages are centred, not left in the first slots.
        return max(1, min(fitting, self.paginator.estimated_page_count()))

    def row_height(self) -> float:
        return self.page_size_on_screen()[1] + GAP

    def page_origin(self, index: int) -> QPointF:
        """Top-left corner of page index in viewport coordinates."""
        width, _ = self.page_size_on_screen()
        columns = self.columns()
        used = columns * width + (columns - 1) * GAP
        free = self.viewport().width() - used
        left = (free / 2 if free >= 0 else GAP) - self.horizontalScrollBar().value()
        row, column = divmod(index, columns)
        return QPointF(left + column * (width + GAP), GAP + row * self.row_height() - self.verticalScrollBar().value())

    def update_scroll_range(self) -> None:
        rows = -(-self.paginator.estimated_page_count() // self.columns())
        bar = self.verticalScrollBar()
        bar.setPageStep(self.viewport().height())
        bar.setSingleStep(SCROLL_STEP)
        bar.setRange(0, max(0, int(rows * self.row_height() + GAP - self.viewport().height())))
        width, _ = self.page_size_on_screen()
        horizontal = self.horizontalScrollBar()
        horizontal.setPageStep(self.viewport().width())
        overflow = width - self.viewport().width()  # only a page wider than the view scrolls sideways
        horizontal.setRange(0, int(overflow + 2 * GAP) if overflow > 0 else 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        top = self.first_visible_page()
        super().resizeEvent(event)
        self.update_scroll_range()
        self.scroll_to_page(top)

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        self.viewport().update()

    def _pages_changed(self) -> None:
        self.update_scroll_range()
        self.viewport().update()

    def _zoom_changed(self, percent: int) -> None:
        """Keeps the cursor on screen if it was, else the first page on screen."""
        if not self.isVisible():
            self._zoom = percent / 100
            return
        cursor_was_visible = self._cursor_on_screen()
        top_page = self.first_visible_page()
        self._zoom = percent / 100
        self.update_scroll_range()
        if cursor_was_visible:
            self.scroll_to_page(self.paginator.page_of_y(self.cursor_document_rect().top()))
            self.ensure_cursor_visible()
        else:
            self.scroll_to_page(top_page)
        self.viewport().update()

    # --- mapping -----------------------------------------------------------------------

    def page_at_point(self, point: QPointF) -> int:
        """Page under point, or the nearest page in that row (clamped to known pages)."""
        width, _ = self.page_size_on_screen()
        first = self.page_origin(0)
        row = max(0, int((point.y() - first.y() + GAP / 2) // self.row_height()))
        column = int((point.x() - first.x() + GAP / 2) // (width + GAP))
        column = max(0, min(column, self.columns() - 1))
        index = row * self.columns() + column
        self.paginator.extend_to_page(index)
        return min(index, self.paginator.page_count() - 1)

    def document_point(self, point: QPointF) -> QPointF:
        """Viewport point -> point in the continuous document."""
        geometry, zoom = self.page_geometry, self.zoom
        index = self.page_at_point(point)
        origin = self.page_origin(index)
        start, end = self.paginator.starts[index], self.paginator.page_end(index)
        x = (point.x() - origin.x()) / zoom - geometry.margin + self.inset
        y = (point.y() - origin.y()) / zoom - geometry.margin + start
        x = min(max(x, self.inset), self.inset + geometry.text_width - 1)
        return QPointF(x, min(max(y, start), max(start, end - 1)))

    def position_at(self, point: QPointF) -> int:
        position = self.document.documentLayout().hitTest(self.document_point(point), Qt.HitTestAccuracy.FuzzyHit)
        return max(0, position)

    def to_viewport(self, rect: QRectF) -> QRectF:
        """Rect in document coordinates -> viewport coordinates on its page."""
        index = self.paginator.page_of_y(rect.center().y())
        origin = self.page_origin(index)
        zoom, margin = self.zoom, self.page_geometry.margin
        top = origin.y() + (margin + rect.top() - self.paginator.starts[index]) * zoom
        left = origin.x() + (margin + rect.left() - self.inset) * zoom
        return QRectF(left, top, rect.width() * zoom, rect.height() * zoom)

    def cursor_document_rect(self) -> QRectF:
        cursor = self.editor.textCursor()
        block = cursor.block()
        block_rect = self.document.documentLayout().blockBoundingRect(block)
        relative = cursor.position() - block.position()
        line = block.layout().lineForTextPosition(relative)
        if not line.isValid():
            height = self.layout_font(self.editor.base_font).pointSizeF() * self.page_geometry.dpi / 72
            return QRectF(block_rect.left(), block_rect.top(), CARET_WIDTH / self.zoom, height)
        x = line.cursorToX(relative)
        x = x[0] if isinstance(x, tuple) else x  # PySide returns (x, position) for the int* overload
        return QRectF(block_rect.left() + x, block_rect.top() + line.y(), CARET_WIDTH / self.zoom, line.height())

    def cursor_rect(self) -> QRectF:
        return self.to_viewport(self.cursor_document_rect())

    def _cursor_on_screen(self) -> bool:
        rect = self.cursor_rect()
        return rect.bottom() >= 0 and rect.top() <= self.viewport().height()

    # --- scrolling ------------------------------------------------------------------------

    def first_visible_page(self) -> int:
        row = int(self.verticalScrollBar().value() // self.row_height())
        return row * self.columns()

    def first_visible_position(self) -> int:
        index = min(self.first_visible_page(), self.paginator.page_count() - 1)
        point = QPointF(self.inset, self.paginator.starts[index])
        return max(0, self.document.documentLayout().hitTest(point, Qt.HitTestAccuracy.FuzzyHit))

    def scroll_to_page(self, index: int) -> None:
        self.update_scroll_range()
        bar = self.verticalScrollBar()
        if (index // self.columns()) * self.row_height() > bar.maximum():
            self.paginator.extend_to_page(index)
            self.update_scroll_range()
        bar.setValue(int((index // self.columns()) * self.row_height()))

    def scroll_to_position(self, position: int) -> None:
        """Brings the page (row) holding position to the top."""
        cursor = QTextCursor(self.document)
        cursor.setPosition(min(max(position, 0), self.document.characterCount() - 1))
        top = self.document.documentLayout().blockBoundingRect(cursor.block()).top()
        self.scroll_to_page(self.paginator.page_of_y(top))

    def ensure_cursor_visible(self) -> None:
        rect = self.cursor_rect()
        bar = self.verticalScrollBar()
        if rect.top() < 0 or rect.bottom() > self.viewport().height():
            if rect.bottom() > self.viewport().height() and rect.top() >= 0:
                bar.setValue(int(bar.value() + rect.bottom() - self.viewport().height() + GAP))
            else:
                self.update_scroll_range()
                bar.setValue(int(bar.value() + rect.top() - GAP))

    def scroll_rows(self, steps: int) -> None:
        bar = self.verticalScrollBar()
        row = round(bar.value() / self.row_height()) + steps
        self.paginator.extend_to_page((row + 2) * self.columns())
        self.update_scroll_range()
        bar.setValue(int(row * self.row_height()))

    # --- painting ---------------------------------------------------------------------------

    def visible_pages(self) -> range:
        bar_value, rows_height = self.verticalScrollBar().value(), self.row_height()
        first_row = max(0, int((bar_value - GAP) // rows_height))
        last_row = int((bar_value + self.viewport().height()) // rows_height)
        columns = self.columns()
        last = (last_row + 1) * columns - 1
        self.paginator.extend_to_page(last)
        return range(first_row * columns, min(last, self.paginator.page_count() - 1) + 1)

    def paintEvent(self, event: QPaintEvent) -> None:
        palette = self.editor.palette()
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(event.rect(), desk_color(palette))
        geometry, zoom = self.page_geometry, self.zoom
        context = self._paint_context(palette)
        font = self.layout_font(self.editor.base_font)
        layout = self.document.documentLayout()
        text_color = palette.color(QPalette.ColorRole.Text)
        for index in self.visible_pages():
            origin = self.page_origin(index)
            start, end = self.paginator.starts[index], self.paginator.page_end(index)
            painter.save()
            painter.translate(origin)
            painter.scale(zoom, zoom)
            paint_page(painter, QRectF(0, 0, geometry.width, geometry.height), index + 1, palette, font,
                       geometry.margin)
            painter.translate(geometry.margin - self.inset, geometry.margin - start)
            clip = QRectF(self.inset - OVERHANG, start, geometry.text_width + 2 * OVERHANG, end - start)
            painter.setClipRect(clip)
            context.clip = clip
            layout.draw(painter, context)
            paint_delimiters(painter, self.document, self.editor.delimiter_style, clip, text_color, font,
                             (start, end))
            paint_note_marks(painter, self.document, clip, self.editor.note_marks, is_dark_palette(palette), zoom)
            paint_misspellings(painter, self.document, clip, self.editor.spelling, zoom)
            painter.restore()
        if self.hasFocus() and self._caret_on and not self.editor.textCursor().hasSelection():
            painter.fillRect(self.cursor_rect(), text_color)
        painter.end()

    def _paint_context(self, palette: QPalette) -> QAbstractTextDocumentLayout.PaintContext:
        context = QAbstractTextDocumentLayout.PaintContext()
        context.palette = palette
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            selection = QAbstractTextDocumentLayout.Selection()
            selection.cursor = cursor
            highlight = QTextCharFormat()
            highlight.setBackground(palette.color(QPalette.ColorRole.Highlight))
            highlight.setForeground(palette.color(QPalette.ColorRole.HighlightedText))
            selection.format = highlight
            context.selections = [selection]
        return context

    def _blink(self) -> None:
        self._caret_on = not self._caret_on
        self.viewport().update()

    def _restart_caret(self) -> None:
        self._caret_on = True
        if self.hasFocus():
            self._caret_timer.start()
        self.viewport().update()

    def _cursor_moved(self) -> None:
        # Disabled while a story loads: every appended chunk moves the cursor, and following it
        # would paginate down to the end of the text over and over.
        if self.isVisible() and self.isEnabled():
            self.ensure_cursor_visible()
            self._restart_caret()

    # --- input ---------------------------------------------------------------------------------

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self._restart_caret()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self._caret_timer.stop()
        self.viewport().update()

    def focusNextPrevChild(self, next_child: bool) -> bool:
        return False  # Tab is text, as in the editor

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self._page_key(event)
            return
        QApplication.sendEvent(self.editor, event)
        self.ensure_cursor_visible()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        QApplication.sendEvent(self.editor, event)

    def _page_key(self, event: QKeyEvent) -> None:
        """PgUp/PgDn: a row of pages (page by page) or a screenful, the cursor keeping its place."""
        point = self.cursor_rect().center()
        down = event.key() == Qt.Key.Key_PageDown
        if self.editor.scroll_by_page:
            self.scroll_rows(1 if down else -1)
        else:
            bar = self.verticalScrollBar()
            self.paginator.extend_to_y(self.document_point(QPointF(point.x(), self.viewport().height() * 2)).y())
            self.update_scroll_range()
            bar.setValue(bar.value() + (1 if down else -1) * bar.pageStep())
        keep = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self._place_cursor(point, keep)

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:
        QApplication.sendEvent(self.editor, event)

    def inputMethodQuery(self, query: Qt.InputMethodQuery):
        if query in (Qt.InputMethodQuery.ImCursorRectangle, Qt.InputMethodQuery.ImAnchorRectangle):
            return self.cursor_rect().toRect()
        return self.editor.inputMethodQuery(query)

    def event(self, event: QEvent) -> bool:
        # Shortcut overrides (e.g. Ctrl+Z inside the text) must reach the editor too.
        if event.type() == QEvent.Type.ShortcutOverride:
            QApplication.sendEvent(self.editor, event)
            return True
        return super().event(event)

    def _place_cursor(self, point: QPointF, keep_anchor: bool) -> None:
        cursor = self.editor.textCursor()
        mode = QTextCursor.MoveMode.KeepAnchor if keep_anchor else QTextCursor.MoveMode.MoveAnchor
        cursor.setPosition(self.position_at(point), mode)
        self.editor.setTextCursor(cursor)

    def _note_marker_at(self, point: QPointF) -> str | None:
        marks = self.editor.note_marks
        if marks is None or not marks.cursors or self.paginator.page_count() == 0:
            return None
        return marks.marker_at(self.document_point(point), self.zoom)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        note_id = self._note_marker_at(event.position())
        if note_id is not None and self.editor.note_clicked is not None:
            self.editor.note_clicked(note_id)
            return
        keep = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self._place_cursor(event.position(), keep)
        self._selecting = True
        self.setFocus()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._selecting and event.buttons() & Qt.MouseButton.LeftButton:
            self._place_cursor(event.position(), True)
        elif not event.buttons() and self.editor.note_marks is not None:
            note_id = self._note_marker_at(event.position())
            self.editor.note_marks.hover(note_id)
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if note_id else Qt.CursorShape.IBeamCursor)

    def leaveEvent(self, event) -> None:
        if self.editor.note_marks is not None:
            self.editor.note_marks.hover(None)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._selecting = False
        clipboard = QApplication.clipboard()
        cursor = self.editor.textCursor()
        if cursor.hasSelection() and clipboard.supportsSelection():  # X11 middle-click paste
            clipboard.setText(cursor.selectedText().replace(" ", "\n"), clipboard.Mode.Selection)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        cursor = QTextCursor(self.document)
        cursor.setPosition(self.position_at(event.position()))
        cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        self.editor.setTextCursor(cursor)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        position = self.position_at(QPointF(event.pos()))
        if self.editor.context_menu_hook is not None:
            self.editor.context_menu_hook(position, event.globalPos())
            return
        menu = describe_standard_menu(self.editor.createStandardContextMenu())
        menu.exec(event.globalPos())
        menu.deleteLater()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if delta:
                self.zoom_requested.emit(1 if delta > 0 else -1)
            event.accept()
            return
        if self.editor.scroll_by_page:
            steps = self._wheel_notches.take(delta)
            if steps:
                self.scroll_rows(steps)
            event.accept()
            return
        bar = self.verticalScrollBar()
        if delta < 0 and bar.value() >= bar.maximum() - SCROLL_STEP:
            self.paginator.extend_to_page(self.first_visible_page() + 4 * self.columns())
            self.update_scroll_range()
        super().wheelEvent(event)
