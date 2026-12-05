"""Spellchecking in the editor: only what is on screen, never blocking typing (docs/comments-details.md [13]).

The views ask for each paragraph they paint. Unknown paragraphs are queued
and checked in slices; results are cached by paragraph text, so an edit
simply makes a new text to check and scrolling back costs nothing. Loading a
dictionary and finding suggestions take up to seconds in pure Python, so
they run in threads (pure-Python work lets the UI thread run in between).
"""

from __future__ import annotations

import gc
import threading
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QTextDocument

from birch.paths import data_directory
from birch.services.dictionaries import language
from birch.services.spellcheck import PersonalDictionary, SpanCache, SpellChecker
from birch.ui.tasks import Steps, Task

SUGGESTION_SECONDS = 10.0  # stop looking after this; the best suggestions come within a second
UNDERLINE_COLOR = QColor("#e0303c")
PERSONAL_DICTIONARY = "personal-dictionary.txt"


def emit_if_alive(signal, *arguments) -> None:
    """From a thread: the window may have been closed meanwhile; then there is nobody to tell."""
    try:
        signal.emit(*arguments)
    except RuntimeError:
        pass


@dataclass(frozen=True)
class Misspelling:
    start: int  # document position
    length: int
    word: str


class Spelling(QObject):
    changed = Signal()  # new results: repaint
    status_changed = Signal(str)  # for the status bar
    _loaded = Signal(object, object)  # (code, SpellChecker or error text), from the loading thread
    _suggested = Signal(int, str)  # (request number, one suggestion), from a suggestion thread
    _suggestions_done = Signal(int, bool)  # (request number, found any), from a suggestion thread

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.personal = PersonalDictionary(data_directory() / PERSONAL_DICTIONARY)
        self.checker: SpellChecker | None = None
        self.code = ""
        self._loading = ""
        self._cache = SpanCache()
        self._queue: dict[str, None] = {}  # paragraph texts waiting, in order
        self._task: Task | None = None
        self._suggestion_requests: dict[int, tuple[Callable[[str], None], Callable[[bool], None]]] = {}
        self._suggestion_number = 0
        self._loaded.connect(self._finish_loading)
        self._suggested.connect(self._deliver_suggestion)
        self._suggestions_done.connect(self._finish_suggestions)

    # --- language ----------------------------------------------------------------

    def set_language(self, code: str) -> None:
        """"" turns spellchecking off. A language whose dictionary isn't installed also means off."""
        if code == self.code and (self.checker is not None or not code):
            return
        self.code = code
        self.checker = None
        gc.unfreeze()  # let the previous dictionary be freed (see _finish_loading)
        self._reset()
        item = language(code) if code else None
        if item is None or not item.installed():
            self.status_changed.emit("Spelling off" if not code else f"No {code} dictionary")
            return
        self._loading = code
        self.status_changed.emit(f"Loading the {item.name} dictionary…")
        gc.disable()  # building it creates objects fast enough to trigger long full collections
        personal = self.personal

        def load() -> None:
            try:
                result = SpellChecker.load(item.base_path(), personal)
            except Exception as error:  # a damaged download must not take the editor down
                result = f"The {item.name} dictionary could not be read: {error}"
            emit_if_alive(self._loaded, code, result)

        threading.Thread(target=load, name=f"dictionary-{code}", daemon=True).start()

    def _finish_loading(self, code: str, result) -> None:
        if code != self._loading:
            return  # the writer picked another language meanwhile (its own load re-enables collection)
        gc.enable()
        self._loading = ""
        if isinstance(result, str):
            self.status_changed.emit(result)
            return
        self.checker = result
        # A dictionary is hundreds of thousands of long-lived objects; without this every full garbage
        # collection walks them all again, pausing the window for 100+ ms (docs/comments-details.md [13]).
        gc.freeze()
        item = language(code)
        self.status_changed.emit(f"Spelling: {item.name}")
        self.changed.emit()

    @property
    def active(self) -> bool:
        return self.checker is not None

    def _reset(self) -> None:
        if self._task is not None and self._task.running:
            self._task.cancel()
        self._queue.clear()
        self._cache.clear()
        self.changed.emit()

    # --- checking ------------------------------------------------------------------

    def spans(self, text: str) -> list[tuple[int, int]] | None:
        """Misspelled (start, length) in a paragraph, or None if not checked yet (it gets queued)."""
        if self.checker is None or not text.strip():
            return []
        spans = self._cache.get(text)
        if spans is None:
            self._queue[text] = None
            if self._task is None or not self._task.running:
                QTimer.singleShot(0, self._start_checking)
        return spans

    def _start_checking(self) -> None:
        if self._queue and self.checker is not None and (self._task is None or not self._task.running):
            self._task = Task(self._check_steps(), self, slice_ms=15)
            self._task.progressed.connect(self.changed)
            self._task.finished.connect(lambda _result: self.changed.emit())
            self._task.start()

    def _check_steps(self) -> Steps:
        checker = self.checker
        done = 0
        while self._queue and checker is self.checker:
            text = next(iter(self._queue))
            del self._queue[text]
            self._cache.put(text, checker.misspelled(text))
            done += 1
            yield (done, done + len(self._queue))

    def misspelling_at(self, document: QTextDocument, position: int) -> Misspelling | None:
        if self.checker is None:
            return None
        block = document.findBlock(position)
        text = block.text()
        spans = self._cache.get(text)
        if spans is None:  # one paragraph: quick enough to check right here
            spans = self.checker.misspelled(text)
            self._cache.put(text, spans)
        offset = position - block.position()
        for start, length in spans:
            if start <= offset <= start + length:
                return Misspelling(block.position() + start, length, text[start:start + length])
        return None

    # --- the writer's answers ----------------------------------------------------------

    def add_to_dictionary(self, word: str) -> None:
        self.personal.add(word)
        self._cache.clear()
        self.changed.emit()

    def ignore(self, word: str) -> None:
        if self.checker is not None:
            self.checker.ignored.add(word)
        self._cache.clear()
        self.changed.emit()

    def suggest(self, word: str, on_suggestion: Callable[[str], None], on_done: Callable[[bool], None]) -> Callable[[], None]:
        """Finds suggestions in a thread. on_suggestion(word) for each as soon as it is found,
        on_done(found_any) at the end, both on the UI thread. Returns a function that stops the search
        and drops anything still on its way (call it when the menu closes)."""
        checker = self.checker
        if checker is None:
            on_done(False)
            return lambda: None
        self._suggestion_number += 1
        number = self._suggestion_number
        stop = threading.Event()
        self._suggestion_requests[number] = (on_suggestion, on_done)

        def find() -> None:
            found_any = False
            try:
                for suggestion in checker.iter_suggestions(word, stop=stop, seconds=SUGGESTION_SECONDS):
                    found_any = True
                    emit_if_alive(self._suggested, number, suggestion)
            except Exception:  # spylls has edge cases; an empty list is better than a crash
                pass
            emit_if_alive(self._suggestions_done, number, found_any)

        def cancel() -> None:
            stop.set()
            self._suggestion_requests.pop(number, None)

        threading.Thread(target=find, name="suggestions", daemon=True).start()
        return cancel

    def _deliver_suggestion(self, number: int, suggestion: str) -> None:
        request = self._suggestion_requests.get(number)
        if request is not None:
            request[0](suggestion)

    def _finish_suggestions(self, number: int, found_any: bool) -> None:
        request = self._suggestion_requests.pop(number, None)
        if request is not None:
            request[1](found_any)


# --- painting ------------------------------------------------------------------------


def paint_misspellings(painter: QPainter, document: QTextDocument, clip: QRectF, spelling: Spelling | None,
                       screen_scale: float = 1.0) -> None:
    """Red wavy lines under the misspelled words of the paragraphs in clip (document coordinates).
    screen_scale: screen pixels per document pixel, so the wave looks the same at every zoom."""
    if spelling is None or not spelling.active:
        return
    layout = document.documentLayout()
    position = layout.hitTest(QPointF(clip.left() + 1, clip.top()), Qt.HitTestAccuracy.FuzzyHit)
    block = document.findBlock(position) if position >= 0 else document.begin()
    pen = QPen(UNDERLINE_COLOR, 0)  # cosmetic: one screen pixel at any zoom
    painter.save()
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    amplitude = 1.5 / screen_scale
    while block.isValid():
        rect = layout.blockBoundingRect(block)
        if rect.top() > clip.bottom():
            break
        if rect.bottom() >= clip.top():
            spans = spelling.spans(block.text())
            if spans:
                _underline(painter, block, rect, spans, amplitude)
        block = block.next()
    painter.restore()


def _underline(painter: QPainter, block, rect: QRectF, spans, amplitude: float) -> None:
    text_layout = block.layout()
    for start, length in spans:
        end = start + length
        for index in range(text_layout.lineCount()):
            line = text_layout.lineAt(index)
            line_start, line_end = line.textStart(), line.textStart() + line.textLength()
            if line_end <= start or line_start >= end:
                continue
            x1 = _x(line, max(start, line_start))
            x2 = _x(line, min(end, line_end))
            y = rect.top() + line.y() + line.ascent() + line.descent() * 0.6
            _wave(painter, rect.left() + x1, rect.left() + x2, y, amplitude)


def _x(line, position: int) -> float:
    x = line.cursorToX(position)
    return x[0] if isinstance(x, tuple) else x  # PySide returns (x, position) for the int* overload


def _wave(painter: QPainter, x1: float, x2: float, y: float, amplitude: float) -> None:
    path = QPainterPath(QPointF(x1, y))
    x, up = x1, True
    while x < x2:
        x = min(x2, x + 2 * amplitude)
        path.lineTo(x, y - amplitude if up else y + amplitude)
        up = not up
    painter.drawPath(path)
