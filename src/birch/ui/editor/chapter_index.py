"""Where the chapters are, kept up to date edit by edit, and word counts computed in slices.

find_chapters() walks every block of the document. On a manuscript of
millions of words that's about 0.1 s, too slow to repeat after every
keystroke. ChapterIndex scans once, then on each edit rescans only the
blocks the edit touched and shifts the chapters after it.
"""

from __future__ import annotations

import bisect
import re

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QTextDocument

from birch.ui.editor.chapters import chapter_title, is_chapter_heading
from birch.ui.tasks import Steps

WORD = re.compile(r"\w+(?:['’-]\w+)*")
SPACE = re.compile(r"\s")
WORD_COUNT_SLICE = 200_000
REBUILD_BLOCKS_PER_STEP = 2000  # characters counted per step


def count_words(text: str) -> int:
    return len(WORD.findall(text))


class ChapterIndex(QObject):
    """Sorted chapter heading positions and titles of one document."""

    changed = Signal()  # positions or titles changed

    def __init__(self, document: QTextDocument, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.document = document
        self.starts: list[int] = []
        self.titles: list[str] = []
        self.paused = False
        document.documentLayout()  # Qt emits contentsChange only for documents with a layout
        document.contentsChange.connect(self._contents_change)
        self.rebuild()

    def rebuild(self) -> None:
        self.starts, self.titles = self._scan(0, self.document.characterCount())
        self.changed.emit()

    def pause(self) -> None:
        """Stop following edits (while a whole story is being loaded); rebuild_steps() catches up."""
        self.paused = True

    def rebuild_steps(self) -> Steps:
        """A full scan in slices, then following edits again."""
        starts, titles = [], []
        block = self.document.begin()
        total = max(1, self.document.blockCount())
        while block.isValid():
            for _ in range(REBUILD_BLOCKS_PER_STEP):
                if not block.isValid():
                    break
                if is_chapter_heading(block):
                    starts.append(block.position())
                    titles.append(chapter_title(block))
                block = block.next()
            yield (block.blockNumber() if block.isValid() else total, total)
        self.starts, self.titles = starts, titles
        self.paused = False
        self.changed.emit()

    def __len__(self) -> int:
        return len(self.starts)

    def index_at(self, position: int) -> int:
        """Chapter holding position, or -1 before the first chapter."""
        return bisect.bisect_right(self.starts, position) - 1

    def ranges(self) -> list[tuple[int, int]]:
        """(start, end) of the text before chapter 1, then of every chapter."""
        end = self.document.characterCount() - 1
        bounds = [0, *self.starts, end]
        return [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]

    def _scan(self, first: int, last: int) -> tuple[list[int], list[str]]:
        """Headings of the blocks that start between first and last (inclusive)."""
        starts, titles = [], []
        block = self.document.findBlock(first)
        while block.isValid() and block.position() <= last:
            if is_chapter_heading(block):
                starts.append(block.position())
                titles.append(chapter_title(block))
            block = block.next()
        return starts, titles

    def _contents_change(self, position: int, removed: int, added: int) -> None:
        if self.paused:
            return
        if position == 0 and added >= self.document.characterCount() - 1:
            self.rebuild()  # the whole text was replaced
            return
        delta = added - removed
        first = self.document.findBlock(position).position()
        # Old headings from the touched block to the end of the removed text are replaced by a rescan.
        low = bisect.bisect_left(self.starts, first)
        high = bisect.bisect_right(self.starts, position + removed)
        new_starts, new_titles = self._scan(first, position + added)
        shifted = [start + delta for start in self.starts[high:]]
        starts = self.starts[:low] + new_starts + shifted
        titles = self.titles[:low] + new_titles + self.titles[high:]
        if starts != self.starts or titles != self.titles:
            self.starts, self.titles = starts, titles
            self.changed.emit()


def word_count_steps(document: QTextDocument, ranges: list[tuple[int, int]]) -> Steps:
    """Counts words of the whole text and of each range, a slice at a time.

    Returns (total, counts per range). The text is copied first, so edits made
    meanwhile don't disturb the count (the caller restarts it after edits).
    """
    text = document.toPlainText()
    yield (0, len(text))
    counts = []
    for start, end in ranges:
        count = 0
        position = start
        while position < end:
            stop = min(end, position + WORD_COUNT_SLICE)
            if stop < end:  # don't cut a word in two
                space = SPACE.search(text, stop, end)
                stop = space.start() if space else end
            count += count_words(text[position:stop])
            position = stop
            yield (position, len(text))
        counts.append(count)
    return sum(counts), counts
