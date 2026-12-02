import random

import pytest
from PySide6.QtGui import QTextBlockFormat, QTextCursor, QTextDocument

from birch.ui.editor import chapters
from birch.ui.editor.chapter_index import ChapterIndex, count_words, word_count_steps
from birch.ui.editor.manuscript_editor import DEFAULT_STYLE_SHEET
from birch.ui.tasks import Task

HTML = "<p>preamble</p><h1>One</h1><p>a1 a2</p><p>a3</p><h1>Two</h1><h1>Three</h1><p>c1 c2 c3</p>"


@pytest.fixture
def document(qapp):
    document = QTextDocument()
    document.setDefaultStyleSheet(DEFAULT_STYLE_SHEET)
    document.setHtml(HTML)
    return document


def expected(document):
    found = chapters.find_chapters(document)
    return [c.start for c in found], [c.title for c in found]


def test_initial_scan(document):
    index = ChapterIndex(document)
    assert (index.starts, index.titles) == expected(document)
    assert index.titles == ["One", "Two", "Three"]


def test_index_at(document):
    index = ChapterIndex(document)
    assert index.index_at(0) == -1
    assert index.index_at(index.starts[1]) == 1
    assert index.index_at(document.characterCount() - 1) == 2


def test_typing_in_a_heading_updates_its_title(document, qtbot):
    index = ChapterIndex(document)
    cursor = QTextCursor(document)
    cursor.setPosition(index.starts[1] + 3)
    with qtbot.waitSignal(index.changed):
        cursor.insertText("!")
    assert index.titles[1] == "Two!"


def heading_format(level):
    block_format = QTextBlockFormat()
    block_format.setHeadingLevel(level)
    return block_format


@pytest.mark.parametrize("seed", range(12))
def test_random_edits_match_a_full_scan(document, seed):
    rng = random.Random(seed)
    index = ChapterIndex(document)
    for _ in range(60):
        cursor = QTextCursor(document)
        length = document.characterCount() - 1
        a, b = sorted(rng.randint(0, length) for _ in range(2))
        cursor.setPosition(a)
        action = rng.choice(["type", "enter", "delete", "heading", "normal", "paste"])
        if action == "type":
            cursor.insertText(rng.choice(["x", "word ", "Ü"]))
        elif action == "enter":
            cursor.insertBlock()
        elif action == "delete" and b > a:
            cursor.setPosition(min(b, a + 15), QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()
        elif action in ("heading", "normal"):
            cursor.setBlockFormat(heading_format(1 if action == "heading" else 0))
        elif action == "paste":
            cursor.insertHtml("<p>pasted</p><h1>Pasted chapter</h1><p>more</p>")
        assert (index.starts, index.titles) == expected(document), action


def test_undo_and_whole_text_replacement(document):
    index = ChapterIndex(document)
    QTextCursor(document).insertText("<new>")
    document.undo()
    assert (index.starts, index.titles) == expected(document)
    document.setHtml("<h1>Only</h1><p>x</p>")
    assert index.titles == ["Only"] and index.starts == [0]


def test_word_count_steps_match_plain_count(document):
    index = ChapterIndex(document)
    total, counts = Task(word_count_steps(document, index.ranges())).start().run_to_end()
    assert total == count_words(document.toPlainText()) == 10
    assert counts == [1, 4, 1, 4]  # before chapter 1, then each chapter with its title


def test_word_count_slices_dont_split_words(qapp, monkeypatch):
    from birch.ui.editor import chapter_index

    monkeypatch.setattr(chapter_index, "WORD_COUNT_SLICE", 7)
    document = QTextDocument()
    document.setPlainText("alpha beta gamma delta epsilon\nzeta eta")
    steps = word_count_steps(document, [(0, document.characterCount() - 1)])
    total, counts = Task(steps).start().run_to_end()
    assert total == 7 and counts == [7]
