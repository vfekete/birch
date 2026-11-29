"""The Chapters section: toolbar, chapter list + search on the left, editor, minimap."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from birch.ui.editor import chapters
from birch.ui.editor.chapter_panel import ChapterPanel
from birch.ui.editor.manuscript_editor import ManuscriptEditor
from birch.ui.editor.minimap import Minimap
from birch.ui.editor.ornaments import DEFAULT_DELIMITER_STYLE
from birch.ui.editor.search_panel import SearchPanel

REFRESH_DELAY_MS = 250
WORD = re.compile(r"\w+(?:['’-]\w+)*")
PARAGRAPH_STYLES = (("Normal text", 0), ("Chapter heading", 1), ("Heading 2", 2), ("Heading 3", 3))


def count_words(text: str) -> int:
    return len(WORD.findall(text))


class ChaptersView(QWidget):
    word_count_changed = Signal(int)
    message = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.editor = ManuscriptEditor()
        self.document = self.editor.document()
        self.delimiter_style = DEFAULT_DELIMITER_STYLE
        self.chapter_panel = ChapterPanel()
        self.search_panel = SearchPanel(self.document)
        self.search_panel.hide()
        self.minimap = Minimap(self.editor)

        self.actions: dict[str, QAction] = {}
        self._create_actions()
        self.toolbar = self._create_toolbar()

        left = QSplitter(Qt.Orientation.Vertical)
        left.addWidget(self.chapter_panel)
        left.addWidget(self.search_panel)
        left.setChildrenCollapsible(False)

        editor_area = QWidget()
        editor_layout = QHBoxLayout(editor_area)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(2)
        editor_layout.addWidget(self.editor)
        editor_layout.addWidget(self.minimap)

        self.splitter = QSplitter()
        self.splitter.addWidget(left)
        self.splitter.addWidget(editor_area)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([220, 800])

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.splitter)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(REFRESH_DELAY_MS)
        self._refresh_timer.timeout.connect(self.refresh_chapters)
        self.document.contentsChanged.connect(self._refresh_timer.start)
        self.editor.cursorPositionChanged.connect(self._refresh_timer.start)
        self.editor.cursorPositionChanged.connect(self._update_format_state)
        self.document.undoAvailable.connect(self.actions["undo"].setEnabled)
        self.document.redoAvailable.connect(self.actions["redo"].setEnabled)
        self.editor.copyAvailable.connect(self.actions["cut"].setEnabled)
        self.editor.copyAvailable.connect(self.actions["copy"].setEnabled)

        panel = self.chapter_panel
        panel.chapter_activated.connect(self.go_to_chapter)
        panel.move_requested.connect(self.move_chapter)
        panel.duplicate_requested.connect(self.duplicate_chapter)
        panel.delete_requested.connect(self.delete_chapter)
        panel.cut_requested.connect(self.cut_chapter)
        panel.copy_requested.connect(self.copy_chapter)
        panel.paste_requested.connect(self.paste_chapters)
        panel.new_chapter_requested.connect(self.new_chapter)
        self.search_panel.hit_activated.connect(self.select_range)
        self.search_panel.closed.connect(self.editor.setFocus)
        self.refresh_chapters()

    # --- actions ----------------------------------------------------------

    def _action(self, key: str, text: str, slot, shortcut=None, checkable: bool = False,
                tooltip: str = "") -> QAction:
        action = QAction(text, self)
        if shortcut is not None:
            action.setShortcut(shortcut)
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        action.setCheckable(checkable)
        if tooltip:
            action.setToolTip(tooltip)
        action.triggered.connect(slot)
        self.actions[key] = action
        return action

    def _create_actions(self) -> None:
        editor = self.editor
        keys = QKeySequence.StandardKey
        self._action("undo", "&Undo", editor.undo, keys.Undo).setEnabled(False)
        self._action("redo", "&Redo", editor.redo, keys.Redo).setEnabled(False)
        self._action("cut", "Cu&t", editor.cut, keys.Cut).setEnabled(False)
        self._action("copy", "&Copy", editor.copy, keys.Copy).setEnabled(False)
        self._action("paste", "&Paste", editor.paste, keys.Paste)
        self._action("duplicate", "D&uplicate", editor.duplicate, "Ctrl+D",
                     tooltip="Duplicate the selection or the current paragraph")
        self._action("delete", "&Delete", editor.delete_selection)
        self._action("select_all", "Select &All", editor.selectAll, keys.SelectAll)
        self._action("find", "&Find…", lambda: self.open_search(), keys.Find)
        self._action("replace", "&Replace…", lambda: self.open_search(replace=True), "Ctrl+H")
        self._action("bold", "&Bold", editor.toggle_bold, keys.Bold, checkable=True)
        self._action("italic", "&Italic", editor.toggle_italic, keys.Italic, checkable=True)
        self._action("underline", "&Underline", editor.toggle_underline, keys.Underline, checkable=True)
        for text, level in PARAGRAPH_STYLES:
            self._action(f"style_{level}", text, lambda _c=False, lv=level: self.set_paragraph_level(lv),
                         f"Ctrl+Alt+{level}")
        self._action("new_chapter", "New &chapter", self.new_chapter, "Ctrl+Shift+Return")
        self._action("scene_break", "Scene &break", self.insert_scene_break, "Ctrl+Alt+Return")
        self._action("zoom_in", "Zoom &in", editor.zoom_in, keys.ZoomIn)
        self._action("zoom_out", "Zoom &out", editor.zoom_out, keys.ZoomOut)
        self._action("zoom_reset", "&Reset zoom", editor.reset_zoom, "Ctrl+0")

    def _create_toolbar(self) -> QToolBar:
        toolbar = QToolBar()
        toolbar.setMovable(False)
        for key in ("undo", "redo"):
            toolbar.addAction(self.actions[key])
        toolbar.addSeparator()
        self.style_combo = QComboBox()
        self.style_combo.setToolTip("Paragraph style (Ctrl+Alt+0…3)")
        for text, level in PARAGRAPH_STYLES:
            self.style_combo.addItem(text, level)
        self.style_combo.activated.connect(
            lambda index: self.set_paragraph_level(self.style_combo.itemData(index)))
        toolbar.addWidget(self.style_combo)
        for key, label in (("bold", "B"), ("italic", "I"), ("underline", "U")):
            action = self.actions[key]
            toolbar.addAction(action)
            toolbar.widgetForAction(action).setText(label)
        toolbar.addSeparator()
        toolbar.addAction(self.actions["new_chapter"])
        toolbar.addAction(self.actions["scene_break"])
        toolbar.addSeparator()
        toolbar.addAction(self.actions["find"])
        toolbar.addSeparator()
        toolbar.addAction(self.actions["zoom_out"])
        toolbar.addAction(self.actions["zoom_reset"])
        toolbar.addAction(self.actions["zoom_in"])
        self.editor.zoom_changed.connect(
            lambda percent: self.actions["zoom_reset"].setText(f"{percent} %"))
        self.actions["zoom_reset"].setText("100 %")
        return toolbar

    def _update_format_state(self) -> None:
        editor = self.editor
        self.actions["bold"].setChecked(editor.fontWeight() > 500)
        self.actions["italic"].setChecked(editor.fontItalic())
        self.actions["underline"].setChecked(editor.fontUnderline())
        index = self.style_combo.findData(editor.paragraph_level())
        self.style_combo.setCurrentIndex(max(index, 0))

    # --- settings ---------------------------------------------------------

    def set_delimiter_style(self, style: str) -> None:
        self.delimiter_style = style
        self.editor.delimiter_style = style
        self.editor.viewport().update()

    # --- paragraph and chapter editing -----------------------------------

    def set_paragraph_level(self, level: int) -> None:
        self.editor.set_paragraph_level(level)
        self._update_format_state()
        self.editor.setFocus()

    def new_chapter(self) -> None:
        count = len(chapters.find_chapters(self.document))
        self.editor.insert_chapter(f"Chapter {count + 1}")
        self.editor.setFocus()

    def insert_scene_break(self) -> None:
        self.editor.insert_scene_break(self.delimiter_style)
        self.editor.setFocus()

    def refresh_chapters(self) -> None:
        found = chapters.find_chapters(self.document)
        text = self.document.toPlainText()
        counts = [count_words(text[c.start:c.end]) for c in found]
        current = chapters.chapter_index_at(found, self.editor.textCursor().position())
        self.chapter_panel.set_chapters([c.title for c in found], counts, current)
        self.word_count_changed.emit(count_words(text))

    def go_to_chapter(self, index: int) -> None:
        found = chapters.find_chapters(self.document)
        if not 0 <= index < len(found):
            return
        cursor = QTextCursor(self.document)
        cursor.setPosition(found[index].start)
        self.editor.setTextCursor(cursor)
        block = cursor.block()
        block_top = self.document.documentLayout().blockBoundingRect(block).top()
        self.editor.verticalScrollBar().setValue(int(block_top - block.blockFormat().topMargin()))
        self.chapter_panel.list.setCurrentRow(index)
        self.editor.setFocus()

    def _after_chapter_change(self, select: int, text: str) -> None:
        self.refresh_chapters()
        self.go_to_chapter(select)
        self.message.emit(text)

    def move_chapter(self, source: int, target: int) -> None:
        chapters.move_chapter(self.document, source, target)
        self._after_chapter_change(target, "Chapter moved (Ctrl+Z to undo)")

    def duplicate_chapter(self, index: int) -> None:
        chapters.duplicate_chapter(self.document, index)
        self._after_chapter_change(index + 1, "Chapter duplicated")

    def delete_chapter(self, index: int) -> None:
        chapters.delete_chapter(self.document, index)
        remaining = len(chapters.find_chapters(self.document))
        self._after_chapter_change(min(index, remaining - 1), "Chapter deleted (Ctrl+Z to undo)")

    def copy_chapter(self, index: int) -> None:
        QApplication.clipboard().setMimeData(chapters.chapters_to_mime(self.document, [index]))
        self.message.emit("Chapter copied")

    def cut_chapter(self, index: int) -> None:
        self.copy_chapter(index)
        self.delete_chapter(index)
        self.message.emit("Chapter cut (Ctrl+Z to undo)")

    def paste_chapters(self, after_index: int) -> None:
        contents = chapters.chapters_from_mime(QApplication.clipboard().mimeData())
        if not contents:
            self.message.emit("The clipboard holds no chapters. Copy a chapter from the list first.")
            return
        if after_index < 0:
            after_index = len(chapters.find_chapters(self.document)) - 1
        chapters.insert_chapters(self.document, after_index, contents)
        self._after_chapter_change(after_index + 1, f"Pasted {len(contents)} chapter(s)")

    # --- search -----------------------------------------------------------

    def open_search(self, replace: bool = False) -> None:
        selected = self.editor.textCursor().selectedText()
        self.search_panel.open_panel(selected if " " not in selected else "", focus_replace=replace)

    def select_range(self, start: int, end: int) -> None:
        cursor = QTextCursor(self.document)
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)
        self.editor.ensureCursorVisible()
