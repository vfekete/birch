"""Objects board: special things — a sword, a pistol, a locket — in the story or just in the drawer."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from birch.model.entities import StoryObject
from birch.ui.boards.idea_board import IdeaBoard, IdeaForm


class ObjectsBoard(IdeaBoard):
    def __init__(self, parent: QWidget | None = None) -> None:
        self.object_form = IdeaForm(
            "object", "object_ids", "Name, e.g. Quincey’s Bowie knife",
            "What it looks like, where it comes from, who has it, what makes it special…",
            "What it shows, e.g. the blade, the engraving, in its case")
        super().__init__("object", "objects", StoryObject, self.object_form, parent)
