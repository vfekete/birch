"""Technology board: ideas for devices, machines and inventions — in the story or just in the drawer."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from birch.model.entities import Technology
from birch.ui.boards.idea_board import IdeaBoard, IdeaForm


class TechnologyBoard(IdeaBoard):
    def __init__(self, parent: QWidget | None = None) -> None:
        self.technology_form = IdeaForm(
            "technology", "technology_ids", "Name, e.g. Phonograph diary",
            "What it is, how it works, what it costs the people who use it…",
            "What it shows, e.g. a sketch, inside, in use")
        super().__init__("technology", "technologies", Technology, self.technology_form, parent)
