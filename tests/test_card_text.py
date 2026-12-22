"""The text on a card: its line breaks stay, … says there is more."""

from PySide6.QtGui import QFont, QFontMetrics

from birch.ui.boards.entity_board import elided_lines

WIDE = 10_000


def test_line_breaks_are_kept_and_empty_lines_are_not(qapp):
    assert elided_lines("calm\n\n  very   patient \nproud", QFont(), WIDE, 4) == ["calm", "very patient", "proud"]
    assert elided_lines(" \n ", QFont(), WIDE, 4) == []


def test_more_lines_than_fit_end_with_an_ellipsis(qapp):
    assert elided_lines("a\nb\nc", QFont(), WIDE, 3) == ["a", "b", "c"]
    assert elided_lines("a\nb\nc\nd", QFont(), WIDE, 3) == ["a", "b", "c …"]
    assert elided_lines("a\nb", QFont(), WIDE, 0) == []


def test_long_text_wraps_and_ends_with_an_ellipsis(qapp):
    font, width = QFont(), 200
    lines = elided_lines("short\n" + "many words " * 60 + "\nlast", font, width, 4)
    assert len(lines) == 4 and lines[0] == "short" and lines[-1].endswith("…")
    assert all(QFontMetrics(font).horizontalAdvance(line) <= width for line in lines)
