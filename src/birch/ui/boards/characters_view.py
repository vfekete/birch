"""Characters section: the card board with its form, and the relationships graph."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QTabWidget, QVBoxLayout, QWidget

from birch.ui.tooltips import kbd, note, set_tip, tip
from birch.model.entities import Character
from birch.model.story import Story
from birch.ui.boards.character_form import CharacterForm, character_name
from birch.ui.boards.entity_board import EntityBoard
from birch.ui.graph.relationship_graph import POSITIONS_SETTING, RelationshipGraph

CARDS_TAB, GRAPH_TAB = range(2)


class CharactersBoard(EntityBoard):
    def __init__(self, parent: QWidget | None = None) -> None:
        self.character_form = CharacterForm()
        super().__init__("character", "characters", self.character_form, parent)
        self.character_form.relationships_changed.connect(self.changed)

    def entities(self) -> list[Character]:
        return self.story.characters

    def new_entity(self) -> Character:
        character = Character()
        self.story.characters.append(character)
        return character

    def remove_entity(self, character: Character) -> None:
        self.story.remove_character(character.id)
        positions = self.story.document_settings.get(POSITIONS_SETTING)
        if isinstance(positions, dict):
            positions.pop(character.id, None)

    def search_text(self, character: Character) -> str:
        return " ".join((character.name, *character.aliases, character.age, character.birth_date, character.nature,
                         character.notes))

    def delete_question(self, character: Character) -> str:
        count = len(self.story.relationships_of(character.id))
        question = f"Delete “{character_name(character)}”?"
        if count:
            question += f" {'Their relationship' if count == 1 else f'Their {count} relationships'}" \
                        " with other characters will be deleted too."
        return question


class CharactersView(QWidget):
    """`changed` means the story's data was edited here."""

    changed = Signal()
    open_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.story = Story()
        self.board = CharactersBoard()
        self.graph = RelationshipGraph()
        self.graph.pixmaps = self.board.character_form.pixmaps
        self.graph.card_for = self.board.card
        self._graph_outdated = False

        self.arrange_button = arrange_button = QPushButton("Arrange in a circle")
        arrange_button.clicked.connect(self.graph.arrange_in_circle)
        set_tip(arrange_button, "Arrange in a circle", "Puts every character on a circle,",
                note("so the lines between them are easy to follow."))
        self.fit_button = fit_button = QPushButton("Fit to window")
        fit_button.clicked.connect(self.graph.fit)
        set_tip(fit_button, "Fit to window", "Zooms so that every character shows.")
        graph_buttons = QHBoxLayout()
        graph_buttons.addWidget(arrange_button)
        graph_buttons.addWidget(fit_button)
        graph_buttons.addStretch(1)
        graph_page = QWidget()
        graph_layout = QVBoxLayout(graph_page)
        graph_layout.setContentsMargins(6, 6, 6, 6)
        graph_layout.addLayout(graph_buttons)
        graph_layout.addWidget(self.graph, 1)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self.board, "Cards")
        self.tabs.addTab(graph_page, "Relationships")
        self.tabs.setTabToolTip(0, tip("Cards", "Every character, with their details in the form."))
        self.tabs.setTabToolTip(1, tip("Relationships", "The characters and how they are related, as a graph.",
                                       f"{kbd('Drag')} a character to move it",
                                       f"{kbd('Shift+drag')} to another character to connect them",
                                       f"{kbd('Double-click')} a label to rename it · {kbd('right-click')} for more",
                                       f"{kbd('Wheel')} to zoom"))
        self.tabs.currentChanged.connect(self._tab_changed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tabs)

        self.board.changed.connect(self._board_changed)
        self.board.open_requested.connect(self.open_requested)
        self.graph.changed.connect(self.changed)
        self.graph.relationships_changed.connect(self.board.character_form.refresh_relationships)
        self.graph.character_activated.connect(self.open_card)
        self.graph.rebuilt.connect(self._update_graph_buttons)

    def _update_graph_buttons(self) -> None:
        has_characters = bool(self.story.characters)
        self.arrange_button.setEnabled(has_characters and not self.graph.read_only)
        self.fit_button.setEnabled(has_characters)

    def set_story(self, story: Story) -> None:
        self.story = story
        self.board.set_story(story)
        self.graph.set_story(story)
        self._graph_outdated = False

    def set_read_only(self, read_only: bool) -> None:
        self.board.set_read_only(read_only)
        self.graph.set_read_only(read_only)
        self._update_graph_buttons()

    def refresh(self) -> None:
        self.board.refresh()
        self._graph_outdated = True
        if self.tabs.currentIndex() == GRAPH_TAB:
            self._refresh_graph()

    def open_entity(self, character_id: str) -> None:
        self.open_card(character_id)

    def open_card(self, character_id: str) -> None:
        self.tabs.setCurrentIndex(CARDS_TAB)
        self.board.select(character_id)

    def show_graph(self) -> None:
        self.tabs.setCurrentIndex(GRAPH_TAB)

    def _board_changed(self) -> None:
        # The graph is drawn again only when it's looked at, so typing in the form stays cheap.
        self._graph_outdated = True
        if self.tabs.currentIndex() == GRAPH_TAB:
            self._refresh_graph()
        self.changed.emit()

    def _refresh_graph(self) -> None:
        self._graph_outdated = False
        self.graph.rebuild()

    def _tab_changed(self, index: int) -> None:
        if index == GRAPH_TAB:
            if self._graph_outdated:
                self._refresh_graph()
            current = self.board.current_entity
            self.graph.select_character(current.id if current else None)
        else:
            self.board.character_form.refresh_relationships()
