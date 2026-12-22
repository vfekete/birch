"""Context search: every hit listed with its chapter and surrounding text; find and replace."""

from __future__ import annotations

import bisect

from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from birch.ui.tooltips import note, set_tip
from birch.ui.editor.chapter_index import ChapterIndex
from birch.ui.editor.chapters import find_chapters

CONTEXT_CHARACTERS = 40
MAX_RESULTS = 1000
SEARCH_DELAY_MS = 400


@dataclass(frozen=True)
class SearchHit:
    start: int
    end: int
    chapter: str
    context: str


def find_all(document: QTextDocument, text: str, case_sensitive: bool, whole_words: bool,
             chapter_index: ChapterIndex | None = None) -> list[SearchHit]:
    if not text:
        return []
    flags = QTextDocument.FindFlag(0)
    if case_sensitive:
        flags |= QTextDocument.FindFlag.FindCaseSensitively
    if whole_words:
        flags |= QTextDocument.FindFlag.FindWholeWords
    if chapter_index is None:
        found = find_chapters(document)
        starts, titles = [c.start for c in found], [c.title for c in found]
    else:
        starts, titles = chapter_index.starts, chapter_index.titles
    hits = []
    cursor = QTextCursor(document)
    while len(hits) < MAX_RESULTS:
        cursor = document.find(text, cursor, flags)
        if cursor.isNull():
            break
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        index = bisect.bisect_right(starts, start) - 1
        chapter = titles[index] if index >= 0 else "Before the first chapter"
        hits.append(SearchHit(start, end, chapter, context_around(cursor)))
    return hits


def context_around(cursor: QTextCursor) -> str:
    block = cursor.block()
    text = block.text()
    start = cursor.selectionStart() - block.position()
    end = cursor.selectionEnd() - block.position()
    before = text[max(0, start - CONTEXT_CHARACTERS):start]
    after = text[end:end + CONTEXT_CHARACTERS]
    prefix = "…" if start > CONTEXT_CHARACTERS else ""
    suffix = "…" if end + CONTEXT_CHARACTERS < len(text) else ""
    return f"{prefix}{before}[{text[start:end]}]{after}{suffix}"


class SearchPanel(QWidget):
    hit_activated = Signal(int, int)
    closed = Signal()

    def __init__(self, document: QTextDocument, chapter_index: ChapterIndex | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._document = document
        self._chapter_index = chapter_index
        self.hits: list[SearchHit] = []

        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find")
        self.find_edit.setClearButtonEnabled(True)
        self.read_only = False
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("Replace with")
        self.case_checkbox = QCheckBox("Match case")
        self.whole_words_checkbox = QCheckBox("Whole words")
        self.replace_button = QPushButton("Replace")
        self.replace_all_button = QPushButton("Replace all")
        self.close_button = QPushButton("✕")
        self.close_button.setFlat(True)
        set_tip(self.close_button, "Close search", keys="Esc")
        set_tip(self.case_checkbox, "Match case", "Finds “Anna” but not “anna”.")
        set_tip(self.whole_words_checkbox, "Whole words", "Finds “cat” but not “catch”.")
        set_tip(self.replace_button, "Replace", "Replaces the selected result and goes to the next one.")
        set_tip(self.replace_all_button, "Replace all", "Replaces every result in the manuscript at once.",
                note("Undo takes it all back."))
        set_tip(self.find_edit, "Find", "Results show as you type.")
        set_tip(self.replace_edit, "Replace with", "What the found text becomes.")
        self.summary = QLabel()
        self.results = QListWidget()
        self.results.setWordWrap(True)
        self.results.itemActivated.connect(self._activate)
        self.results.itemClicked.connect(self._activate)

        header = QHBoxLayout()
        header.addWidget(QLabel("<b>Search</b>"))
        header.addStretch()
        header.addWidget(self.close_button)
        grid = QGridLayout()
        grid.addWidget(self.find_edit, 0, 0, 1, 2)
        grid.addWidget(self.replace_edit, 1, 0, 1, 2)
        grid.addWidget(self.case_checkbox, 2, 0)
        grid.addWidget(self.whole_words_checkbox, 2, 1)
        grid.addWidget(self.replace_button, 3, 0)
        grid.addWidget(self.replace_all_button, 3, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(header)
        layout.addLayout(grid)
        layout.addWidget(self.summary)
        layout.addWidget(self.results)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(SEARCH_DELAY_MS)
        self._timer.timeout.connect(self.refresh)
        self.find_edit.textChanged.connect(self._timer.start)
        self.case_checkbox.toggled.connect(self.refresh)
        self.whole_words_checkbox.toggled.connect(self.refresh)
        self.find_edit.returnPressed.connect(self.activate_next)
        self.replace_button.clicked.connect(self.replace_current)
        self.replace_all_button.clicked.connect(self.replace_all)
        self.close_button.clicked.connect(self.close_panel)
        document.contentsChanged.connect(self._document_changed)
        self.current_index = -1

    def open_panel(self, text: str = "", focus_replace: bool = False) -> None:
        self.show()
        if text:
            self.find_edit.setText(text)
        (self.replace_edit if focus_replace else self.find_edit).setFocus()
        self.find_edit.selectAll()
        self.refresh()

    def close_panel(self) -> None:
        self.hide()
        self.closed.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_panel()
            return
        super().keyPressEvent(event)

    def _document_changed(self) -> None:
        if self.isVisible() and self.find_edit.text():
            self._timer.start()

    def refresh(self) -> None:
        self.hits = find_all(self._document, self.find_edit.text(), self.case_checkbox.isChecked(),
                             self.whole_words_checkbox.isChecked(), self._chapter_index)
        self.results.clear()
        for hit in self.hits:
            item = QListWidgetItem(f"{hit.chapter}\n{hit.context}")
            self.results.addItem(item)
        count = len(self.hits)
        more = "+" if count >= MAX_RESULTS else ""
        self.summary.setText(f"{count}{more} found" if self.find_edit.text() else "")
        self.current_index = min(self.current_index, count - 1)
        has_hits = count > 0 and not self.read_only
        self.replace_button.setEnabled(has_hits)
        self.replace_all_button.setEnabled(has_hits)

    def set_read_only(self, read_only: bool) -> None:
        self.read_only = read_only
        self.replace_edit.setEnabled(not read_only)
        if read_only:
            self.replace_button.setEnabled(False)
            self.replace_all_button.setEnabled(False)

    def _activate(self, item: QListWidgetItem) -> None:
        self.activate(self.results.row(item))

    def activate(self, index: int) -> None:
        if 0 <= index < len(self.hits):
            self.current_index = index
            self.results.setCurrentRow(index)
            self.hit_activated.emit(self.hits[index].start, self.hits[index].end)

    def activate_next(self) -> None:
        if self.hits:
            self.activate((self.current_index + 1) % len(self.hits))

    def replace_current(self) -> None:
        if not self.hits:
            return
        index = max(self.current_index, 0)
        hit = self.hits[index]
        cursor = QTextCursor(self._document)
        cursor.setPosition(hit.start)
        cursor.setPosition(hit.end, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(self.replace_edit.text())
        self.refresh()
        if self.hits:
            self.activate(min(index, len(self.hits) - 1))

    def replace_all(self) -> int:
        hits = list(self.hits)
        cursor = QTextCursor(self._document)
        cursor.beginEditBlock()
        for hit in reversed(hits):
            cursor.setPosition(hit.start)
            cursor.setPosition(hit.end, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(self.replace_edit.text())
        cursor.endEditBlock()
        self.refresh()
        self.summary.setText(f"Replaced {len(hits)}")
        return len(hits)
