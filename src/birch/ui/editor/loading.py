"""Loading a manuscript into the editor's document in slices (docs/comments-details.md [11]).

QTextDocument.setHtml() parses everything in one call: over a second for a
few million words, with the UI frozen. Our manuscript HTML comes from
QTextDocument.toHtml(), which writes one paragraph per line, so it can be
fed in chunks of whole paragraphs: each chunk is parsed into a scratch
document and appended. Lists and tables don't survive being appended this
way (found by comparing with setHtml), so a manuscript containing any is
loaded in one go.
"""

from __future__ import annotations

import re

from PySide6.QtGui import QTextCursor, QTextDocument, QTextDocumentFragment

from birch.ui.tasks import Steps

CHUNK_CHARACTERS = 80_000  # about 20-40 ms of parsing per slice
SMALL_HTML = 400_000  # below this, setHtml is fast enough
BODY_START = re.compile(r"<body\b[^>]*>", re.IGNORECASE)
BODY_END = re.compile(r"</body>\s*</html>\s*$", re.IGNORECASE)
NESTED = re.compile(r"<(ul|ol|table)\b", re.IGNORECASE)
BODY_FONT = re.compile(r"\s*font-(?:family|size|weight|style)\s*:[^;\"]*;?", re.IGNORECASE)


def without_body_font(html: str) -> str:
    """The manuscript HTML without the font in its <body> tag.

    toHtml() writes the document's default font of the moment there (whatever the
    Settings font and zoom were when the story was saved), and setHtml() would put
    that font on every character, so a story would never follow the font chosen in
    Settings. Fonts set on words or paragraphs stay."""
    match = BODY_START.search(html)
    if match is None:
        return html
    return html[:match.start()] + BODY_FONT.sub("", match.group(0)) + html[match.end():]


def split_html(html: str, chunk_characters: int = CHUNK_CHARACTERS) -> tuple[str, list[str]] | None:
    """(head up to and including <body>, body chunks of whole paragraphs), or None if it can't be
    split safely."""
    start = BODY_START.search(html)
    end = BODY_END.search(html)
    if start is None or end is None:
        return None
    head = html[:start.end()]
    body = html[start.end():end.start()]
    if NESTED.search(body):
        return None
    chunks, current, size = [], [], 0
    for line in body.split("\n"):
        current.append(line)
        size += len(line) + 1
        if size >= chunk_characters:
            chunks.append("\n".join(current))
            current, size = [], 0
    if current:
        chunks.append("\n".join(current))
    return head, chunks


def loading_plan(html: str, chunk_characters: int | None = None, small: int | None = None) \
        -> tuple[str, list[str]] | None:
    """How html will be loaded: (head, chunks) in slices, or None for one setHtml() call."""
    if len(html) <= (SMALL_HTML if small is None else small):
        return None
    parts = split_html(html, CHUNK_CHARACTERS if chunk_characters is None else chunk_characters)
    return parts if parts is not None and len(parts[1]) >= 2 else None


def load_steps(document: QTextDocument, html: str, plan: tuple[str, list[str]] | None = None) -> Steps:
    """Replaces the document's content with html following plan (see loading_plan). Undo history is
    dropped (as with setHtml). Progress counts the body text appended so far, so it ends at 100 %."""
    if plan is None:
        document.setHtml(html)
        yield (1, 1)
        return None
    head, chunks = plan
    total = sum(len(chunk) for chunk in chunks)
    document.setUndoRedoEnabled(False)
    document.clear()
    cursor = QTextCursor(document)
    done = 0
    for number, chunk in enumerate(chunks):
        scratch = QTextDocument()
        scratch.setDefaultStyleSheet(document.defaultStyleSheet())
        scratch.setDefaultFont(document.defaultFont())
        scratch.setHtml(f"{head}{chunk}</body></html>")
        first = scratch.begin()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        # Qt doesn't carry the first block's formats over with a fragment; set them on the target block.
        if number:
            cursor.insertBlock(first.blockFormat(), first.charFormat())
        else:
            cursor.setBlockFormat(first.blockFormat())
            cursor.setBlockCharFormat(first.charFormat())
        cursor.insertFragment(QTextDocumentFragment(scratch))  # Qt lays each chunk out as it's appended
        done += len(chunk)
        yield (done, total)
    document.setUndoRedoEnabled(True)
    return None
