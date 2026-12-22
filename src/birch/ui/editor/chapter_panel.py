"""List of chapters: click to jump, drag or buttons to reorder, context menu for chapter operations."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from birch.ui.tooltips import Menu, esc, kbd, note, tip, warning


class ChapterList(QListWidget):
    """Drag and drop only asks for a move; the list is rebuilt from the document afterwards."""

    move_requested = Signal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

    def dropEvent(self, event: QDropEvent) -> None:
        source = self.currentRow()
        target_item = self.itemAt(event.position().toPoint())
        target = self.row(target_item) if target_item else self.count() - 1
        event.ignore()
        if source >= 0 and target >= 0 and source != target:
            self.move_requested.emit(source, target)


class ChapterPanel(QWidget):
    chapter_activated = Signal(int)
    move_requested = Signal(int, int)
    duplicate_requested = Signal(int)
    delete_requested = Signal(int)
    cut_requested = Signal(int)
    copy_requested = Signal(int)
    paste_requested = Signal(int)  # after this chapter
    new_chapter_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.read_only = False
        self.list = ChapterList()
        self.list.itemClicked.connect(lambda item: self.chapter_activated.emit(self.list.row(item)))
        self.list.move_requested.connect(self.move_requested)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_menu)

        self.up_button = self._button("▲", tip("Move the chapter up", "It swaps places with the chapter before.",
                                               note("You can also drag chapters in the list.")),
                                      lambda: self._move_selected(-1))
        self.down_button = self._button("▼", tip("Move the chapter down", "It swaps places with the chapter after.",
                                                 note("You can also drag chapters in the list.")),
                                        lambda: self._move_selected(1))
        self.duplicate_button = self._button("⧉", tip("Duplicate the chapter", "A copy of it, right after it."),
                                             lambda: self._emit_for_selected(self.duplicate_requested))
        self.delete_button = self._button("✕", tip("Delete the chapter", warning("Its text goes with it."),
                                                   note("Undo brings it back.")),
                                          lambda: self._emit_for_selected(self.delete_requested))
        self.new_button = self._button("+", tip("New chapter", "Starts a chapter after the current one."),
                                       self.new_chapter_requested.emit)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        for button in (self.new_button, self.up_button, self.down_button, self.duplicate_button,
                       self.delete_button):
            buttons.addWidget(button)
        buttons.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.list)
        layout.addLayout(buttons)
        self._update_buttons()
        self.list.currentRowChanged.connect(self._update_buttons)

    def _button(self, text: str, tooltip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setText(text)
        button.setToolTip(tooltip)
        button.setAutoRaise(True)
        button.clicked.connect(slot)
        return button

    def set_chapters(self, titles: list[str], word_counts: list[int], current: int) -> None:
        self.list.blockSignals(True)
        if [self.list.item(i).text() for i in range(self.list.count())] != titles:
            self.list.clear()
            for title in titles:
                self.list.addItem(QListWidgetItem(title))
        for row, words in enumerate(word_counts):
            self.list.item(row).setToolTip(tip(esc(self.list.item(row).text()), f"{words} words",
                                               f"{kbd('Click')} to go there · {kbd('drag')} to move it · "
                                               f"{kbd('right-click')} for more"))
        self.list.setCurrentRow(current)
        self.list.blockSignals(False)
        self._update_buttons()

    def selected(self) -> int:
        return self.list.currentRow()

    def _move_selected(self, step: int) -> None:
        row = self.selected()
        if 0 <= row + step < self.list.count() and row >= 0:
            self.move_requested.emit(row, row + step)

    def _emit_for_selected(self, signal) -> None:
        if self.selected() >= 0:
            signal.emit(self.selected())

    def set_read_only(self, read_only: bool) -> None:
        self.read_only = read_only
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop if read_only
                                  else QAbstractItemView.DragDropMode.InternalMove)
        self._update_buttons()

    def _update_buttons(self, *_args) -> None:
        row, count = self.selected(), self.list.count()
        editable = not self.read_only
        self.up_button.setEnabled(editable and row > 0)
        self.down_button.setEnabled(editable and 0 <= row < count - 1)
        self.duplicate_button.setEnabled(editable and row >= 0)
        self.delete_button.setEnabled(editable and row >= 0)
        self.new_button.setEnabled(editable)

    def _show_menu(self, point: QPoint) -> None:
        item = self.list.itemAt(point)
        row = self.list.row(item) if item else -1
        if row >= 0:
            self.list.setCurrentRow(row)
        menu = Menu(self)
        entries = [
            ("Cu&t chapter", self.cut_requested, row >= 0 and not self.read_only,
             tip("Cut the chapter", "Takes the whole chapter out, to paste it elsewhere.")),
            ("&Copy chapter", self.copy_requested, row >= 0,
             tip("Copy the chapter", "Copies the whole chapter, to paste it elsewhere.")),
            ("&Paste chapter after", self.paste_requested, not self.read_only,
             tip("Paste the chapter", "Puts the cut or copied chapter after this one.")),
            None,
            ("D&uplicate chapter", self.duplicate_requested, row >= 0 and not self.read_only,
             tip("Duplicate the chapter", "A copy of it, right after it.")),
            ("&Delete chapter", self.delete_requested, row >= 0 and not self.read_only,
             tip("Delete the chapter", warning("Its text goes with it."), note("Undo brings it back."))),
        ]
        for entry in entries:
            if entry is None:
                menu.addSeparator()
                continue
            text, signal, enabled, tooltip = entry
            action = QAction(text, menu)
            action.setToolTip(tooltip)
            action.setEnabled(enabled)
            action.triggered.connect(lambda _checked=False, s=signal: s.emit(row))
            menu.addAction(action)
        menu.exec(self.list.mapToGlobal(point))
