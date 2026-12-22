"""Help → Keyboard shortcuts: every menu action with a shortcut, plus the mouse gestures."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLineEdit,
    QMenu,
    QMenuBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from birch.ui.tooltips import set_tip

OVERVIEW_NAME = "overview_name"  # action property: its name here when its text changes (“100 %”)

# Gestures that aren't menu actions: (where, what, how).
GESTURES = (
    ("Manuscript", "Zoom", "Ctrl+wheel"),
    ("Manuscript", "Open a character's or place's card", "Right-click its name → Open card"),
    ("Manuscript", "Spelling suggestions", "Right-click a marked word"),
    ("Chapter list", "Move a chapter", "Drag it, or the ▲ ▼ buttons"),
    ("Boards", "Add a card", "Insert (in the card list)"),
    ("Boards", "Delete the selected card", "Delete (in the card list)"),
    ("Relationships graph", "Move a character", "Drag"),
    ("Relationships graph", "Connect two characters", "Shift+drag from one to the other"),
    ("Relationships graph", "Rename a relationship", "Double-click its label"),
    ("Relationships graph", "Open a character's card", "Double-click it"),
    ("Relationships graph", "Zoom", "Wheel"),
    ("Timeline", "Add a box", "Double-click empty space"),
    ("Timeline", "Move a box to another lane", "Drag up or down (its time stays)"),
    ("Timeline", "“Leads to” arrow", "Shift+drag from one box to another"),
    ("Timeline", "Name a lane", "Double-click the lane's name"),
    ("Timeline", "Zoom the time axis", "Ctrl+wheel"),
    ("Chapters graph", "Link a chapter and an event", "Shift+drag between them"),
    ("Chapters graph", "Zoom", "Ctrl+wheel"),
    ("Labels on graphs", "Keep / undo what you typed", "Enter / Escape"),
)


def menu_shortcuts(menu_bar: QMenuBar) -> list[tuple[str, str, str]]:
    """(menu path, action text, shortcut) for every action with a shortcut, in menu order."""
    found = []

    def walk(menu: QMenu, path: str) -> None:
        for action in menu.actions():
            if action.menu() is not None:
                walk(action.menu(), f"{path} › {plain(action.text())}")
            elif not action.isSeparator() and not action.shortcut().isEmpty():
                name = action.property(OVERVIEW_NAME) or plain(action.text())
                found.append((path, name,
                              action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)))

    for action in menu_bar.actions():
        if action.menu() is not None:
            walk(action.menu(), plain(action.text()))
    return found


def plain(text: str) -> str:
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&").rstrip("…").strip()


def conflicts(actions: list[QAction]) -> dict[str, list[str]]:
    """Shortcuts used by more than one action (a test keeps this empty)."""
    owners: dict[str, list[str]] = {}
    for action in actions:
        for sequence in action.shortcuts():
            owners.setdefault(sequence.toString(), []).append(plain(action.text()))
    return {key: names for key, names in owners.items() if len(names) > 1}


class ShortcutsDialog(QDialog):
    def __init__(self, menu_bar: QMenuBar, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Keyboard shortcuts")
        self.resize(620, 640)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter, e.g. zoom or Ctrl+S")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self.apply_filter)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["What", "Keys or mouse"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        groups: dict[str, QTreeWidgetItem] = {}
        rows = [(path, text, keys) for path, text, keys in menu_shortcuts(menu_bar)] + list(GESTURES)
        for group, text, keys in rows:
            if group not in groups:
                header = QTreeWidgetItem([group, ""])
                font = header.font(0)
                font.setBold(True)
                header.setFont(0, font)
                header.setFirstColumnSpanned(False)
                header.setFlags(Qt.ItemFlag.ItemIsEnabled)
                groups[group] = header
                self.tree.addTopLevelItem(header)
            item = QTreeWidgetItem([f"    {text}", keys])
            self.tree.addTopLevelItem(item)
            item.setData(0, Qt.ItemDataRole.UserRole, group)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        set_tip(buttons.button(QDialogButtonBox.StandardButton.Close), "Close", keys="Esc")
        set_tip(self.filter_edit, "Filter", "Shows only the shortcuts whose name or keys contain what you type.")
        layout = QVBoxLayout(self)
        layout.addWidget(self.filter_edit)
        layout.addWidget(self.tree, 1)
        layout.addWidget(buttons)

    def visible_rows(self) -> list[tuple[str, str]]:
        return [(self.tree.topLevelItem(row).text(0).strip(), self.tree.topLevelItem(row).text(1))
                for row in range(self.tree.topLevelItemCount())
                if not self.tree.topLevelItem(row).isHidden()
                and self.tree.topLevelItem(row).data(0, Qt.ItemDataRole.UserRole)]

    def apply_filter(self, text: str) -> None:
        needle = text.casefold().strip()
        shown_groups = set()
        for row in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(row)
            group = item.data(0, Qt.ItemDataRole.UserRole)
            if group is None:
                continue
            haystack = f"{group} {item.text(0)} {item.text(1)}".casefold()
            item.setHidden(bool(needle) and needle not in haystack)
            if not item.isHidden():
                shown_groups.add(group)
        for row in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(row)
            if item.data(0, Qt.ItemDataRole.UserRole) is None:
                item.setHidden(item.text(0) not in shown_groups)
