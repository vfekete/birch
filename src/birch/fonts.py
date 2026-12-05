"""The book font that comes with Birch, made known to Qt at startup (never installed system-wide).

EB Garamond (SIL Open Font License, assets/fonts/EBGaramond/OFL.txt) is a
revival of Claude Garamond's 16th-century type, the face publishers have set
novels in for centuries (with Caslon, Baskerville, Sabon and Minion, which
aren't free). Only this process sees it: QFontDatabase.addApplicationFont.
"""

from __future__ import annotations

from pathlib import Path

import birch

BOOK_FONT_FAMILY = "EB Garamond"
FONT_SUFFIXES = (".ttf", ".otf")


def fonts_directory() -> Path | None:
    """birch/fonts next to the package in the packaged app, else assets/fonts of the source tree."""
    package = Path(birch.__file__).resolve().parent
    for candidate in (package / "fonts", package.parents[1] / "assets" / "fonts"):
        if candidate.is_dir():
            return candidate
    return None


def font_files() -> list[Path]:
    folder = fonts_directory()
    if folder is None:
        return []
    return sorted(path for path in folder.rglob("*") if path.suffix.lower() in FONT_SUFFIXES)


_loaded: list[str] | None = None


def load_bundled_fonts() -> list[str]:
    """Registers the bundled fonts with Qt (once per process; needs a QGuiApplication).
    Returns the font families they provide."""
    global _loaded
    if _loaded is not None:
        return _loaded
    from PySide6.QtGui import QFontDatabase

    families: list[str] = []
    for path in font_files():
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id >= 0:
            families.extend(family for family in QFontDatabase.applicationFontFamilies(font_id)
                            if family not in families)
    _loaded = families
    return families
