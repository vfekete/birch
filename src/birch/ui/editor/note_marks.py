"""Where the notes' passages are in the manuscript, kept up to date while the text is edited.

Each note's passage is a QTextCursor selection: Qt moves its ends with every edit, so a note stays
on its words when text is typed or deleted before or inside it. The positions go into the story
(Note.start/end) when it's saved; the manuscript's HTML is never touched, so exports stay clean.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QTextCursor, QTextDocument

from dataclasses import dataclass

from birch.model.entities import Note
from birch.ui.editor.chapters import find_chapters

LIGHT_MARK = QColor(255, 205, 0, 70)
DARK_MARK = QColor(255, 190, 40, 55)
SELECTED_ALPHA = 150


@dataclass(frozen=True)
class KeptNote:
    """A note's place relative to its chapter, so it can find the chapter again after it moved."""

    note_id: str
    chapter: int
    chapter_text: str
    start: int  # from the chapter's start
    end: int
    old_start: int


class NoteMarks(QObject):
    changed = Signal()  # a mark was added, removed or selected: repaint

    def __init__(self, document: QTextDocument, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.document = document
        self.cursors: dict[str, QTextCursor] = {}
        self.selected: str | None = None
        self.parked: dict[str, list[tuple[str, int, int]]] = {}  # removed text -> its notes (id, start, end)

    def set_notes(self, notes: list[Note]) -> None:
        self.cursors = {}
        self.parked = {}
        for note in notes:
            self.add(note.id, note.start, note.end, quiet=True)
        self.selected = None
        self.changed.emit()

    def add(self, note_id: str, start: int, end: int, quiet: bool = False) -> None:
        last = max(0, self.document.characterCount() - 1)
        cursor = QTextCursor(self.document)
        cursor.setPosition(min(max(start, 0), last))
        cursor.setPosition(min(max(end, 0), last), QTextCursor.MoveMode.KeepAnchor)
        self.cursors[note_id] = cursor
        if not quiet:
            self.changed.emit()

    def remove(self, note_id: str) -> None:
        self.cursors.pop(note_id, None)
        if self.selected == note_id:
            self.selected = None
        self.changed.emit()

    def range(self, note_id: str) -> tuple[int, int] | None:
        cursor = self.cursors.get(note_id)
        return (cursor.selectionStart(), cursor.selectionEnd()) if cursor is not None else None

    def store_into(self, notes: list[Note]) -> None:
        """Writes the current positions into the notes (before saving)."""
        for note in notes:
            found = self.range(note.id)
            if found is not None:
                note.start, note.end = found

    def note_at(self, position: int) -> str | None:
        """The note whose passage holds position; the shortest one when passages overlap."""
        holding = [(end - start, note_id) for note_id, (start, end) in
                   ((note_id, self.range(note_id)) for note_id in self.cursors) if start <= position <= end and end > start]
        return min(holding)[1] if holding else None

    # --- notes follow their text through cut, paste and chapter operations ------------------------

    def is_lost(self, note_id: str) -> bool:
        """Its whole passage was removed (cut, deleted)."""
        found = self.range(note_id)
        return found is not None and found[0] >= found[1]

    def park(self, start: int, end: int, text: str) -> None:
        """Text start..end is copied or cut: remember the notes inside it, to bring them back on paste."""
        inside = [(note_id, found[0] - start, found[1] - start) for note_id, found in
                  ((note_id, self.range(note_id)) for note_id in self.cursors)
                  if start <= found[0] < found[1] <= end]
        if inside:
            self.parked = {text: inside}

    def attach_parked(self, start: int, end: int) -> None:
        """Text was pasted at start..end: notes whose passage was cut get it back if it's the same text."""
        text = self.plain_text()[start:end]
        self._attach(text, start)

    def _attach(self, text: str, start: int) -> bool:
        entries = self.parked.get(text)
        if not entries:
            return False
        moved = False
        for note_id, note_start, note_end in entries:
            if note_id in self.cursors and self.is_lost(note_id):
                self.add(note_id, start + note_start, start + note_end, quiet=True)
                moved = True
        if moved:
            self.changed.emit()
        return moved

    def plain_text(self) -> str:
        return self.document.toPlainText()  # positions match: a paragraph break is one character

    def keep(self) -> list[KeptNote]:
        """Before chapters are rewritten (moved, duplicated, deleted, pasted)."""
        text = self.plain_text()
        chapters = find_chapters(self.document)
        kept = []
        for note_id in self.cursors:
            start, end = self.range(note_id)
            index = next((number for number, chapter in enumerate(chapters)
                          if chapter.start <= start <= chapter.end), None)
            if index is None or end <= start:
                continue  # before the first chapter (never rewritten), or already lost
            chapter = chapters[index]
            kept.append(KeptNote(note_id, index, text[chapter.start:chapter.end], start - chapter.start,
                                 end - chapter.start, start))
        return kept

    def restore(self, kept: list[KeptNote]) -> None:
        """After chapters were rewritten: each note goes back into its chapter, wherever that is now.
        Notes of a chapter that's gone are parked, so pasting the chapter brings them back."""
        text = self.plain_text()
        chapters = find_chapters(self.document)
        texts = [text[chapter.start:chapter.end] for chapter in chapters]
        targets: dict[int, int | None] = {}
        for item in kept:
            if item.chapter not in targets:
                matches = [index for index, chapter_text in enumerate(texts) if chapter_text == item.chapter_text]
                targets[item.chapter] = min(matches, key=lambda index: abs(index - item.chapter), default=None)
            target = targets[item.chapter]
            if target is not None:
                chapter = chapters[target]
                self.add(item.note_id, chapter.start + item.start, chapter.start + item.end, quiet=True)
            else:
                place = min(item.old_start, max(0, self.document.characterCount() - 1))
                self.add(item.note_id, place, place, quiet=True)
                self.parked.setdefault(item.chapter_text, []).append((item.note_id, item.start, item.end))
        self.changed.emit()

    def attach_parked_chapters(self) -> None:
        """After chapters were pasted: lost notes whose chapter came back get their passage again."""
        text = self.plain_text()
        for chapter in find_chapters(self.document):
            self._attach(text[chapter.start:chapter.end], chapter.start)

    def select(self, note_id: str | None) -> None:
        if note_id != self.selected:
            self.selected = note_id
            self.changed.emit()


def is_dark_palette(palette) -> bool:
    return palette.color(palette.ColorRole.Base).lightness() < 128


def paint_note_marks(painter: QPainter, document: QTextDocument, clip: QRectF, marks: NoteMarks | None,
                     dark: bool) -> None:
    """Highlighter-pen backgrounds over the noted passages in clip (document coordinates)."""
    if marks is None or not marks.cursors:
        return
    layout = document.documentLayout()
    first = layout.hitTest(QPointF(clip.left() + 1, clip.top()), Qt.HitTestAccuracy.FuzzyHit)
    last = layout.hitTest(QPointF(clip.left() + 1, clip.bottom()), Qt.HitTestAccuracy.FuzzyHit)
    first = document.findBlock(max(first, 0)).position()
    last = (document.findBlock(last).position() + document.findBlock(last).length()) if last >= 0 \
        else document.characterCount()
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    for note_id in marks.cursors:
        start, end = marks.range(note_id)
        if end <= start or end < first or start > last:
            continue
        color = QColor(DARK_MARK if dark else LIGHT_MARK)
        if note_id == marks.selected:
            color.setAlpha(SELECTED_ALPHA)
        painter.setBrush(color)
        _fill_range(painter, document, max(start, first), min(end, last))
    painter.restore()


def _fill_range(painter: QPainter, document: QTextDocument, start: int, end: int) -> None:
    layout = document.documentLayout()
    block = document.findBlock(start)
    while block.isValid() and block.position() <= end:
        rect = layout.blockBoundingRect(block)
        text_layout = block.layout()
        local_start = max(start - block.position(), 0)
        local_end = min(end - block.position(), block.length() - 1)
        for index in range(text_layout.lineCount()):
            line = text_layout.lineAt(index)
            line_start, line_end = line.textStart(), line.textStart() + line.textLength()
            if line_end <= local_start or line_start >= local_end:
                continue
            x1 = line.cursorToX(max(local_start, line_start))
            x2 = line.cursorToX(min(local_end, line_end))
            x1 = x1[0] if isinstance(x1, tuple) else x1
            x2 = x2[0] if isinstance(x2, tuple) else x2
            painter.drawRoundedRect(QRectF(rect.left() + x1, rect.top() + line.y(), x2 - x1, line.height()), 2, 2)
        block = block.next()
