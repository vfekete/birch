"""Spellchecking with spylls (pure-Python Hunspell). No Qt here.

Looking a word up costs up to about 0.6 ms (Slovak), so results are cached
per word, and the caller checks paragraphs, not the whole manuscript at once.
"""

from __future__ import annotations

import re
import sys
import threading
import time
from contextlib import contextmanager
from collections import OrderedDict
from collections.abc import Iterable
from pathlib import Path

WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")
LINK_JOINER = re.compile(r"[@/:.]\w|:/")  # "@x", "/x", ".x", "://": the word continues as an address
Span = tuple[int, int]  # (start, length) within a paragraph


def in_link(text: str, start: int, end: int) -> bool:
    """True for a word that is part of an e-mail address or web address, like "birch" in birch.org."""
    if LINK_JOINER.match(text, end):
        return True
    return start >= 2 and LINK_JOINER.match(text, start - 1) is not None and text[start - 2].isalnum()


YIELD_EVERY_LINES = 200
FAST_SWITCH_INTERVAL = 0.001  # seconds; Python's default is 0.005
_switching_lock = threading.Lock()
_switching_users = 0
_default_switch_interval = sys.getswitchinterval()


def cooperative_reading() -> None:
    """Makes spylls pause briefly every few hundred dictionary lines while it reads a dictionary.

    Reading runs in a thread. Without pauses the UI thread, which gives up the GIL in every Qt call,
    waits up to the switch interval to get it back each time; thousands of short calls then add up
    to a frozen second (docs/comments-details.md [13])."""
    from spylls.hunspell.readers import file_reader

    reader = file_reader.BaseReader
    if getattr(reader, "_birch_cooperative", False):
        return
    original = reader.__next__

    def __next__(self):
        if self.line_no % YIELD_EVERY_LINES == 0:
            time.sleep(0)  # let the UI thread take the GIL
        return original(self)

    reader.__next__ = __next__
    reader._birch_cooperative = True


@contextmanager
def fast_thread_switching():
    """While spylls works in a thread, hand the GIL back and forth more often."""
    global _switching_users
    with _switching_lock:
        _switching_users += 1
        sys.setswitchinterval(FAST_SWITCH_INTERVAL)
    try:
        yield
    finally:
        with _switching_lock:
            _switching_users -= 1
            if _switching_users == 0:
                sys.setswitchinterval(_default_switch_interval)


class PersonalDictionary:
    """Words the writer added: one per line in a text file, shared by all languages."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        try:
            self.words = {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}
        except OSError:
            self.words = set()

    def __contains__(self, word: str) -> bool:
        return word in self.words or word.lower() in self.words

    def add(self, word: str) -> None:
        with self._lock:
            self.words.add(word)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text("\n".join(sorted(self.words)) + "\n", encoding="utf-8")


class SpellChecker:
    """One language's dictionary plus the personal word list."""

    def __init__(self, dictionary, personal: PersonalDictionary) -> None:
        self._dictionary = dictionary  # spylls Dictionary (anything with lookup() and suggest())
        self.personal = personal
        self._known: dict[str, bool] = {}
        self.ignored: set[str] = set()  # "Ignore" for this session

    @classmethod
    def load(cls, base_path: Path, personal: PersonalDictionary) -> SpellChecker:
        """base_path without extension: base_path.aff and base_path.dic. Takes up to a few seconds;
        meant for a background thread (see cooperative_reading)."""
        from spylls.hunspell import Dictionary

        cooperative_reading()
        with fast_thread_switching():
            return cls(Dictionary.from_files(str(base_path)), personal)

    def is_correct(self, word: str) -> bool:
        word = word.replace("’", "'")
        known = self._known.get(word)
        if known is None:
            known = self._lookup(word)
            self._known[word] = known
        return known or word in self.personal or word in self.ignored

    def _lookup(self, word: str) -> bool:
        try:
            return bool(self._dictionary.lookup(word))
        except Exception:  # spylls has edge cases with odd input; don't underline what we can't check
            return True

    def misspelled(self, text: str) -> list[Span]:
        spans = []
        for match in WORD.finditer(text):
            start, end = match.span()
            if in_link(text, start, end):
                continue
            if not self.is_correct(match.group()):
                spans.append((start, end - start))
        return spans

    def suggestions(self, word: str, limit: int = 8) -> list[str]:
        """All at once; slow for some languages (seconds). The editor streams them instead."""
        return list(self.iter_suggestions(word, limit))

    def iter_suggestions(self, word: str, limit: int = 8, stop: threading.Event | None = None,
                         seconds: float = 10.0):
        """Suggestions one by one as spylls finds them (the best ones usually come first, within a
        second, while the rest can take several). Ends at limit, when stop is set, or after seconds."""
        found: list[str] = []
        deadline = time.perf_counter() + seconds
        with fast_thread_switching():
            for suggestion in self._dictionary.suggest(word.replace("’", "'")):
                if stop is not None and stop.is_set():
                    return
                if suggestion not in found:
                    found.append(suggestion)
                    yield suggestion
                if len(found) >= limit or time.perf_counter() > deadline:
                    return

    def forget(self, words: Iterable[str]) -> None:
        for word in words:
            self._known.pop(word, None)


class SpanCache:
    """Misspelled spans per paragraph text, least recently used dropped first."""

    def __init__(self, size: int = 50_000) -> None:
        self._entries: OrderedDict[str, list[Span]] = OrderedDict()
        self._size = size

    def get(self, text: str) -> list[Span] | None:
        spans = self._entries.get(text)
        if spans is not None:
            self._entries.move_to_end(text)
        return spans

    def put(self, text: str, spans: list[Span]) -> None:
        self._entries[text] = spans
        self._entries.move_to_end(text)
        while len(self._entries) > self._size:
            self._entries.popitem(last=False)

    def clear(self) -> None:
        self._entries.clear()
