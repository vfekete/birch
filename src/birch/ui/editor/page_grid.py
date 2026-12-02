"""Several pages side by side: shown instead of the editor when zoomed out far enough.

It draws the editor's own paginated document page by page, so there is
nothing to keep in sync. Keys and input-method events go to the (hidden)
editor, which does all the editing and owns cursor, undo and formats; mouse
clicks are mapped to document positions here (docs/comments-details.md [10]).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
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

from birch.ui.editor.manuscript_editor import ManuscriptEditor, WheelNotches
from birch.ui.editor.pages import PageGeometry, desk_color, page_count, paint_delimiters, paint_page

CARET_WIDTH = 1.5
SCROLL_STEP = 40  # px per wheel notch while scrolling smoothly


class PageGrid(QAbstractScrollArea):
    zoom_requested = Signal(int)  # +1 / -1

    def __init__(self, editor: ManuscriptEditor, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.editor = editor
        self.document = editor.document()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled)
        self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._caret_on = True
        self._caret_timer = QTimer(self)
        self._caret_timer.setInterval(max(200, QApplication.cursorFlashTime() // 2 or 500))
        self._caret_timer.timeout.connect(self._blink)
        self._selecting = False
        self._wheel_notches = WheelNotches()
        self.document.contentsChanged.connect(self._document_changed)
        editor.cursorPositionChanged.connect(self._cursor_moved)
        editor.selectionChanged.connect(self.viewport().update)

    # --- layout ---------------------------------------------------------------

    @property
    def page_geometry(self) -> PageGeometry | None:
        return self.editor.page_geometry

    @staticmethod
    def columns_for(width: int, geometry: PageGeometry) -> int:
        return max(1, int((width - geometry.gap) // (geometry.width + geometry.gap)))

    def columns(self) -> int:
        return self.columns_for(self.viewport().width(), self.page_geometry)

    def row_height(self) -> float:
        return self.page_geometry.height + self.page_geometry.gap

    def page_origin(self, index: int) -> QPointF:
        """Top-left corner of page index in viewport coordinates."""
        geometry, columns = self.page_geometry, self.columns()
        used = columns * geometry.width + (columns - 1) * geometry.gap
        left = max(geometry.gap, (self.viewport().width() - used) / 2)
        row, column = divmod(index, columns)
        x = left + column * (geometry.width + geometry.gap)
        y = geometry.gap + row * self.row_height() - self.verticalScrollBar().value()
        return QPointF(x, y)

    def update_scroll_range(self) -> None:
        if self.page_geometry is None:
            return
        rows = -(-page_count(self.document, self.page_geometry) // self.columns())
        content = rows * self.row_height() + self.page_geometry.gap
        bar = self.verticalScrollBar()
        bar.setPageStep(self.viewport().height())
        bar.setSingleStep(SCROLL_STEP)
        bar.setRange(0, max(0, int(content - self.viewport().height())))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.update_scroll_range()

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        self.viewport().update()

    # --- mapping ----------------------------------------------------------------

    def page_at_point(self, point: QPointF) -> int:
        """Page under point, or the nearest page in that row; -1 above or below all pages."""
        geometry = self.page_geometry
        pages = page_count(self.document, geometry)
        first = self.page_origin(0)
        row = int((point.y() - first.y()) // self.row_height())
        column = int((point.x() - first.x() + geometry.gap / 2) // (geometry.width + geometry.gap))
        column = max(0, min(column, self.columns() - 1))
        index = row * self.columns() + column
        return min(index, pages - 1) if row >= 0 else -1

    def position_at(self, point: QPointF) -> int:
        geometry = self.page_geometry
        index = self.page_at_point(point)
        if index < 0:
            return 0
        origin = self.page_origin(index)
        x = min(max(point.x() - origin.x(), 0.0), geometry.width - 1.0)
        y = min(max(point.y() - origin.y(), geometry.margin), geometry.height - geometry.margin)
        document_point = QPointF(x, geometry.page_top(index) + y)
        position = self.document.documentLayout().hitTest(document_point, Qt.HitTestAccuracy.FuzzyHit)
        return max(0, position)

    def cursor_rect(self) -> QRectF:
        """The caret in viewport coordinates."""
        cursor = self.editor.textCursor()
        block = cursor.block()
        layout = block.layout()
        block_rect = self.document.documentLayout().blockBoundingRect(block)
        relative = cursor.position() - block.position()
        line = layout.lineForTextPosition(relative)
        if not line.isValid():
            top = block_rect.top()
            return self._to_viewport(QRectF(block_rect.left(), top, CARET_WIDTH, self.fontMetrics().height()))
        x = line.cursorToX(relative)
        x = x[0] if isinstance(x, tuple) else x  # PySide returns (x, position) for the int* overload
        rect = QRectF(block_rect.left() + x, block_rect.top() + line.y(), CARET_WIDTH, line.height())
        return self._to_viewport(rect)

    def _to_viewport(self, rect: QRectF) -> QRectF:
        index = self.page_geometry.page_at(rect.center().y())
        origin = self.page_origin(index)
        return rect.translated(origin.x(), origin.y() - self.page_geometry.page_top(index))

    def ensure_cursor_visible(self) -> None:
        rect = self.cursor_rect()
        bar = self.verticalScrollBar()
        if rect.top() < 0:
            bar.setValue(int(bar.value() + rect.top() - self.page_geometry.gap))
        elif rect.bottom() > self.viewport().height():
            bar.setValue(int(bar.value() + rect.bottom() - self.viewport().height() + self.page_geometry.gap))

    def scroll_to_position(self, position: int) -> None:
        """Brings the row holding position to the top."""
        cursor = QTextCursor(self.document)
        cursor.setPosition(position)
        rect = self.document.documentLayout().blockBoundingRect(cursor.block())
        index = self.page_geometry.page_at(rect.top())
        self.verticalScrollBar().setValue(int((index // self.columns()) * self.row_height()))

    def first_visible_page(self) -> int:
        row = int(self.verticalScrollBar().value() // self.row_height())
        return row * self.columns()

    def scroll_rows(self, steps: int) -> None:
        bar = self.verticalScrollBar()
        row = round(bar.value() / self.row_height()) + steps
        bar.setValue(int(row * self.row_height()))

    # --- painting -----------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:
        geometry = self.page_geometry
        if geometry is None:
            return
        palette = self.editor.palette()
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(event.rect(), desk_color(palette))
        context = self._paint_context(palette)
        font = self.editor.font()
        for index in range(page_count(self.document, geometry)):
            origin = self.page_origin(index)
            page_rect = QRectF(origin.x(), origin.y(), geometry.width, geometry.height)
            if page_rect.bottom() < event.rect().top():
                continue
            if page_rect.top() > event.rect().bottom():
                break
            paint_page(painter, page_rect, index + 1, palette, font, geometry.margin)
            painter.save()
            painter.translate(origin.x(), origin.y() - geometry.page_top(index))
            clip = QRectF(0, geometry.page_top(index), geometry.width, geometry.height)
            painter.setClipRect(clip)
            context.clip = clip
            self.document.documentLayout().draw(painter, context)
            paint_delimiters(painter, self.document, self.editor.delimiter_style, clip,
                             palette.color(QPalette.ColorRole.Text), font, geometry.height)
            painter.restore()
        if self.hasFocus() and self._caret_on and not self.editor.textCursor().hasSelection():
            painter.fillRect(self.cursor_rect(), palette.color(QPalette.ColorRole.Text))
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

    def _document_changed(self) -> None:
        self.update_scroll_range()
        self.viewport().update()

    def _cursor_moved(self) -> None:
        if self.isVisible():
            self.ensure_cursor_visible()
            self._restart_caret()

    # --- input ----------------------------------------------------------------------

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
        if self.editor.scroll_by_page and event.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self._jump_row(event)
            return
        QApplication.sendEvent(self.editor, event)
        self.ensure_cursor_visible()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        QApplication.sendEvent(self.editor, event)

    def _jump_row(self, event: QKeyEvent) -> None:
        point = self.cursor_rect().center()
        self.scroll_rows(1 if event.key() == Qt.Key.Key_PageDown else -1)
        keep = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        self._place_cursor(point, bool(keep))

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

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        keep = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self._place_cursor(event.position(), keep)
        self._selecting = True
        self.setFocus()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._selecting and event.buttons() & Qt.MouseButton.LeftButton:
            self._place_cursor(event.position(), True)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._selecting = False
        clipboard = QApplication.clipboard()
        cursor = self.editor.textCursor()
        if cursor.hasSelection() and clipboard.supportsSelection():  # X11 middle-click paste
            clipboard.setText(cursor.selectedText().replace("\u2029", "\n"), clipboard.Mode.Selection)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        cursor = QTextCursor(self.document)
        cursor.setPosition(self.position_at(event.position()))
        cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        self.editor.setTextCursor(cursor)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = self.editor.createStandardContextMenu()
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
        super().wheelEvent(event)
