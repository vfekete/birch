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

CHUNK_CHARACTERS = 200_000
SMALL_HTML = 400_000  # below this, setHtml is fast enough
BODY_START = re.compile(r"<body\b[^>]*>", re.IGNORECASE)
BODY_END = re.compile(r"</body>\s*</html>\s*$", re.IGNORECASE)
NESTED = re.compile(r"<(ul|ol|table)\b", re.IGNORECASE)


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


def load_steps(document: QTextDocument, html: str, chunk_characters: int = CHUNK_CHARACTERS,
               small: int = SMALL_HTML) -> Steps:
    """Replaces the document's content with html. Undo history is dropped (as with setHtml)."""
    parts = split_html(html, chunk_characters) if len(html) > small else None
    if parts is None or len(parts[1]) < 2:
        document.setHtml(html)
        yield (1, 1)
        return None
    head, chunks = parts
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
        cursor.insertFragment(QTextDocumentFragment(scratch))
        done += len(chunk)
        yield (done, len(html))
    document.setUndoRedoEnabled(True)
    return None
