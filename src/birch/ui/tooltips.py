"""Rich-text tooltips, all built the same way: a bold title, then short lines, one per thing to know.

Lines are HTML: wrap anything the user typed (titles, notes, captions) in `esc()`. Keys and mouse
gestures go in `kbd()`, so they stand out; `note()` is for a remark in italics, `warning()` for
why something can't be done. Each line is kept as it is (no wrapping), so keep lines short;
`prose()` is for longer text the user wrote, which wraps.

Menus show their actions' tooltips only when asked: use `Menu` for context menus, and
`show_menu_tips()` on menus Qt creates (the menu bar's).
"""

from __future__ import annotations

from html import escape

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMenu, QMenuBar, QWidget

WARNING_COLOR = "#d0453a"
PROSE_WIDTH = 360  # px: where text the user wrote wraps


def esc(text: str) -> str:
    return escape(text, quote=False)


def kbd(text: str) -> str:
    """A shortcut or a gesture: Ctrl+G, Shift+drag, double-click."""
    return f"<b><span style='font-family:monospace'>{esc(text)}</span></b>"


def note(html: str) -> str:
    return f"<i>{html}</i>"


def warning(html: str) -> str:
    return f"<span style='color:{WARNING_COLOR}'>{html}</span>"


def point(html: str) -> str:
    """An indented line of a list."""
    return f"&nbsp;&nbsp;•&nbsp;{html}"


def prose(text: str) -> str:
    """Longer text the user wrote: wraps, keeps its line breaks."""
    body = "<br>".join(esc(line) for line in text.splitlines())
    return f"<table width='{PROSE_WIDTH}'><tr><td>{body}</td></tr></table>"


def tip(title: str, *lines: str, keys: str = "") -> str:
    """A tooltip: `title` in bold (with its shortcut), then each line as it is."""
    head = f"<b>{title}</b>" if title else ""
    if keys:
        head += f"&nbsp;&nbsp;&nbsp;{kbd(keys)}"
    rows = [head] if head else []
    for line in lines:
        if line.startswith("<table"):
            rows.append(line)
        elif line:
            rows.append(f"<p style='white-space:pre; margin:0'>{line}</p>")
    return "<qt>" + "".join(f"<div>{row}</div>" for row in rows) + "</qt>"


def set_tip(target, title: str, *lines: str, keys: str = ""):
    """Gives an action or a widget its tooltip; an action's or button's own shortcut goes next to the title."""
    shortcut = getattr(target, "shortcut", None)
    if not keys and callable(shortcut):
        sequence = shortcut()
        if isinstance(sequence, QKeySequence) and not sequence.isEmpty():
            keys = sequence.toString(QKeySequence.SequenceFormat.NativeText)
    target.setToolTip(tip(title, *lines, keys=keys))
    return target


def show_menu_tips(menu: QMenu | QMenuBar) -> None:
    """Tooltips of a menu, its submenus (and a menu bar's menus) show when hovering their items."""
    if isinstance(menu, QMenu):
        menu.setToolTipsVisible(True)
    for action in menu.actions():
        if action.menu() is not None:
            show_menu_tips(action.menu())


class Menu(QMenu):
    """A context menu that shows its items' tooltips (submenus too)."""

    def __init__(self, parent: QWidget | None = None, title: str = "") -> None:
        super().__init__(title, parent)
        self.setToolTipsVisible(True)

    def addMenu(self, *args):  # noqa: N802 (Qt's name)
        menu = super().addMenu(*args)
        if isinstance(menu, QMenu):
            menu.setToolTipsVisible(True)
        return menu

    def add(self, text: str, title: str, *lines: str, slot=None, enabled: bool = True) -> QAction:
        """An item with its tooltip: `title` and `lines` as in tip()."""
        action = self.addAction(text)
        action.setToolTip(tip(title, *lines))
        action.setEnabled(enabled)
        if slot is not None:
            action.triggered.connect(slot)
        return action


STANDARD_TIPS = {  # Qt's own text editing menu items, by their object names
    "edit-undo": ("Undo", "Takes back the last change."),
    "edit-redo": ("Redo", "Does again what Undo took back."),
    "edit-cut": ("Cut", "Moves the selected text to the clipboard."),
    "edit-copy": ("Copy", "Copies the selected text to the clipboard."),
    "link-copy": ("Copy link", "Copies the link's address to the clipboard."),
    "edit-paste": ("Paste", "Puts the clipboard's text at the cursor."),
    "edit-delete": ("Delete", "Removes the selected text."),
    "select-all": ("Select all", "Selects all the text."),
}


def describe_standard_menu(menu: QMenu) -> QMenu:
    """Tooltips for the items of a menu from createStandardContextMenu."""
    menu.setToolTipsVisible(True)
    for action in menu.actions():
        if action.objectName() in STANDARD_TIPS:
            set_tip(action, *STANDARD_TIPS[action.objectName()])
    return menu
