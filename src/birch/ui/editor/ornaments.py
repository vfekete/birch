"""Chapter delimiter and scene break styles (OFU)."""

from __future__ import annotations

DIAMONDS = "diamonds"
LINE = "line"
ASTERISM = "asterism"
STARS = "stars"
NONE = "none"

DELIMITER_STYLES = (DIAMONDS, LINE, ASTERISM, STARS, NONE)
DEFAULT_DELIMITER_STYLE = DIAMONDS

DELIMITER_LABELS = {
    DIAMONDS: "Three diamonds  ◆ ◆ ◆",
    LINE: "Line  ———",
    ASTERISM: "Asterism  ⁂",
    STARS: "Stars  * * *",
    NONE: "None",
}

# Text drawn between chapters; LINE is painted as a real line, NONE draws nothing.
DELIMITER_TEXT = {DIAMONDS: "◆ ◆ ◆", ASTERISM: "⁂", STARS: "* * *"}

# Scene breaks are ordinary centred paragraphs, so they survive saving and export as text.
SCENE_BREAK_TEXT = {DIAMONDS: "◆ ◆ ◆", LINE: "———", ASTERISM: "⁂", STARS: "* * *", NONE: "* * *"}
