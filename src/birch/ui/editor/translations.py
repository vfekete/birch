"""Translation panes: the manuscript in another language, shown beside the primary text.

Scrolling is locked by chapter: a position is mapped to the same relative place
inside the same chapter of the other text (map_position).
"""

from __future__ import annotations

from difflib import SequenceMatcher

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QStackedWidget, QToolButton, QVBoxLayout, QWidget

from birch.ui.tooltips import esc, set_tip, warning
from birch.services.translate import TRANSLATION_LANGUAGES
from birch.ui.editor.chapter_index import ChapterIndex
from birch.ui.editor.chapters import CHAPTER_HEADING_LEVEL, UNTITLED_CHAPTER
from birch.ui.editor.loading import without_body_font
from birch.ui.editor.manuscript_editor import ManuscriptEditor, apply_paragraph_level, heading_char_format
from birch.ui.editor.page_view import PageView
from birch.ui.editor.pages import page_geometry

COUNTRY = {"en": "US", "uk": "UA", "cs": "CZ"}  # language code -> flag, where they differ (else the upper-cased code)


def flag(code: str) -> str:
    """The flag emoji for a language code (two regional-indicator letters)."""
    country = COUNTRY.get(code, code.upper())
    return "".join(chr(0x1F1E6 + ord(letter) - ord("A")) for letter in country)


def language_name(code: str) -> str:
    return TRANSLATION_LANGUAGES.get(code, code)


def language_label(code: str) -> str:
    return f"{flag(code)} {language_name(code)}"


def map_position(position: int, source: ChapterIndex, target: ChapterIndex) -> int:
    """The place in target that is as far into its chapter as position is into source's chapter."""
    chapter = source.index_at(position) + 1  # ranges(): 0 is the text before chapter 1
    target_ranges = target.ranges()
    if chapter >= len(target_ranges):  # the translation has fewer chapters so far
        return target_ranges[-1][1]
    start, end = source.ranges()[chapter]
    target_start, target_end = target_ranges[chapter]
    return target_start + int((position - start) / max(1, end - start) * (target_end - target_start))


def placeholder(title: str) -> str:
    """What a chapter written in the original is called in a translation until it's translated."""
    return f"<<{'' if title == UNTITLED_CHAPTER else title}>>"


def title_changes(old: list[str], new: list[str]) -> list[tuple[str, int, str, str]]:
    """Chapter list edits in order, as ("insert", index, "", title) and ("rename", index, old, new);
    indexes are positions in `new`. Deleted chapters are ignored, and so are chapters that only moved."""
    matcher = SequenceMatcher(None, old, new, autojunk=False)
    opcodes = matcher.get_opcodes()
    removed = {title for tag, i1, i2, _, _ in opcodes if tag in ("delete", "replace") for title in old[i1:i2]}
    changes = []
    for tag, i1, i2, j1, j2 in opcodes:
        for offset in range(j2 - j1):
            if tag == "replace" and offset < i2 - i1:
                changes.append(("rename", j1 + offset, old[i1 + offset], new[j1 + offset]))
            elif tag in ("insert", "replace") and new[j1 + offset] not in removed:
                changes.append(("insert", j1 + offset, "", new[j1 + offset]))
    return changes


def insert_placeholder_chapter(pane: "TranslationPane", number: int, title: str) -> None:
    """A `<<title>>` chapter heading as chapter `number` (counting from 0) of the pane's text."""
    document, starts = pane.editor.document(), pane.index.starts
    cursor = QTextCursor(document)
    cursor.beginEditBlock()
    if number < len(starts):
        cursor.setPosition(starts[number])
        cursor.insertBlock()
        cursor.movePosition(QTextCursor.MoveOperation.PreviousBlock)
    else:
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if cursor.block().length() > 1 or cursor.block().previous().isValid():
            cursor.insertBlock()
    apply_paragraph_level(cursor, CHAPTER_HEADING_LEVEL)
    cursor.insertText(placeholder(title), heading_char_format(CHAPTER_HEADING_LEVEL))
    cursor.endEditBlock()


def rename_placeholder_chapter(pane: "TranslationPane", number: int, old: str, new: str) -> None:
    """Follows a title being typed in the original, unless the translator has replaced the placeholder."""
    if number >= len(pane.index.starts):
        return
    cursor = QTextCursor(pane.editor.document().findBlock(pane.index.starts[number]))
    if cursor.block().text().strip() == placeholder(old):
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(placeholder(new), heading_char_format(CHAPTER_HEADING_LEVEL))


def top_position(editor: ManuscriptEditor) -> int:
    y = editor.verticalScrollBar().value()
    return max(0, editor.document().documentLayout().hitTest(QPointF(1, y + 1), Qt.HitTestAccuracy.FuzzyHit))


def scroll_to(editor: ManuscriptEditor, position: int) -> None:
    cursor = QTextCursor(editor.document())
    cursor.setPosition(min(max(position, 0), editor.document().characterCount() - 1))
    block = cursor.block()
    top = editor.document().documentLayout().blockBoundingRect(block).top()
    editor.verticalScrollBar().setValue(int(top - block.blockFormat().topMargin()))


class LanguageHeader(QWidget):
    """Flag and name above a text; translations also get a button to remove them."""

    remove_requested = Signal()

    def __init__(self, code: str, removable: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = QLabel()
        self.remove_button = QToolButton()
        self.remove_button.setText("Remove translation")
        self.remove_button.setAutoRaise(True)
        self.remove_button.clicked.connect(self.remove_requested)
        policy = self.remove_button.sizePolicy()
        policy.setRetainSizeWhenHidden(True)  # keeps every header the same height
        self.remove_button.setSizePolicy(policy)
        self.remove_button.setVisible(removable)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 0, 0)
        layout.addWidget(self.label)
        layout.addStretch()
        layout.addWidget(self.remove_button)
        self.set_code(code)

    def set_code(self, code: str) -> None:
        self.label.setText(language_label(code) if code else "")
        set_tip(self.remove_button, f"Remove the {esc(language_name(code))} translation",
                warning("Its text goes with it (you are asked first if it has any)."))


class TranslationPane(QWidget):
    changed = Signal()  # the text was edited
    remove_requested = Signal(str)  # language code

    def __init__(self, code: str, html: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.code = code
        self.editor = ManuscriptEditor()
        self.editor.setHtml(without_body_font(html))
        self.editor.normalize_headings()
        self.editor.document().clearUndoRedoStacks()
        self.index = ChapterIndex(self.editor.document(), self)
        self.editor.document().contentsChanged.connect(self.changed)
        self.header = LanguageHeader(code, removable=True)
        self.header.remove_requested.connect(lambda: self.remove_requested.emit(code))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        self.page_view = PageView(self.editor, page_geometry(self.logicalDpiY()))
        self.stack = QStackedWidget()  # the draft editor, or the page view (follows the original's)
        self.stack.addWidget(self.editor)
        self.stack.addWidget(self.page_view)
        layout.addWidget(self.stack)

    @property
    def page_view_shown(self) -> bool:
        return self.stack.currentWidget() is self.page_view

    def top_position(self) -> int:
        return self.page_view.first_visible_position() if self.page_view_shown else top_position(self.editor)

    def scroll_to_position(self, position: int) -> None:
        if self.page_view_shown:
            self.page_view.scroll_to_position(position)
        else:
            scroll_to(self.editor, position)

    def has_content(self) -> bool:
        """Any text at all, the automatic `<<title>>` headings included."""
        return bool(self.editor.toPlainText().strip())

    def set_read_only(self, read_only: bool) -> None:
        self.editor.setReadOnly(read_only)
        self.header.remove_button.setEnabled(not read_only)
