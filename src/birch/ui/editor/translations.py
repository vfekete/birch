"""Translation panes: the manuscript in another language, shown beside the primary text.

Scrolling is locked by chapter: a position is mapped to the same relative place
inside the same chapter of the other text (map_position).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from birch.services.translate import TRANSLATION_LANGUAGES
from birch.ui.editor.chapter_index import ChapterIndex
from birch.ui.editor.loading import without_body_font
from birch.ui.editor.manuscript_editor import ManuscriptEditor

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


def top_position(editor: ManuscriptEditor) -> int:
    y = editor.verticalScrollBar().value()
    return max(0, editor.document().documentLayout().hitTest(QPointF(1, y + 1), Qt.HitTestAccuracy.FuzzyHit))


def scroll_to(editor: ManuscriptEditor, position: int) -> None:
    cursor = QTextCursor(editor.document())
    cursor.setPosition(min(max(position, 0), editor.document().characterCount() - 1))
    block = cursor.block()
    top = editor.document().documentLayout().blockBoundingRect(block).top()
    editor.verticalScrollBar().setValue(int(top - block.blockFormat().topMargin()))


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

        self.remove_button = QToolButton()
        self.remove_button.setText("✕")
        self.remove_button.setAutoRaise(True)
        self.remove_button.setToolTip(f"Remove the {language_name(code)} translation")
        self.remove_button.clicked.connect(lambda: self.remove_requested.emit(code))
        header = QHBoxLayout()
        header.setContentsMargins(4, 0, 0, 0)
        self.title = QLabel(language_label(code))
        header.addWidget(self.title)
        header.addStretch()
        header.addWidget(self.remove_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(header)
        layout.addWidget(self.editor)

    def set_read_only(self, read_only: bool) -> None:
        self.editor.setReadOnly(read_only)
        self.remove_button.setEnabled(not read_only)
