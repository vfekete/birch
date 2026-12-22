"""The form beside the character cards: details, picture and relationships of one character."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from birch.ui.tooltips import note, set_tip
from birch.model.entities import Character, Relationship
from birch.ui.boards.entity_board import Card
from birch.ui.boards.entity_form import EntityForm

MUTUAL_KINDS = ("friend", "best friend", "enemy", "rival", "lover", "spouse", "sibling", "cousin",
                "colleague", "neighbour", "acquaintance")
DIRECTIONAL_KINDS = ("parent", "mentor", "boss", "guardian", "protector", "admirer", "creditor")
BOTH_WAYS, FROM_THIS, TO_THIS = range(3)


def character_name(character: Character | None) -> str:
    return (character.name.strip() if character else "") or "Unnamed"


class RelationshipRow(QFrame):
    """One relationship of the character in the form, read from that character's side."""

    changed = Signal()
    remove_requested = Signal(object)

    def __init__(self, relationship: Relationship, character: Character, others: list[Character],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.relationship = relationship
        self.character = character
        self._loading = True
        self.setFrameShape(QFrame.Shape.StyledPanel)

        self.kind_combo = QComboBox()
        self.kind_combo.setEditable(True)
        self.kind_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.kind_combo.addItems(MUTUAL_KINDS)
        self.kind_combo.insertSeparator(len(MUTUAL_KINDS))
        self.kind_combo.addItems(DIRECTIONAL_KINDS)
        self.kind_combo.lineEdit().setPlaceholderText("kind, e.g. friend")
        self.kind_combo.setEditText(relationship.kind)
        set_tip(self.kind_combo, "Kind", "What they are to each other: pick one or type your own.")
        self.kind_combo.currentTextChanged.connect(self._kind_changed)

        self.other_combo = QComboBox()
        set_tip(self.other_combo, "With", "The other character.")
        for other in others:
            self.other_combo.addItem(character_name(other), other.id)
        self.other_combo.setCurrentIndex(self.other_combo.findData(relationship.other(character.id)))
        self.other_combo.currentIndexChanged.connect(self._other_changed)

        self.direction_combo = QComboBox()
        set_tip(self.direction_combo, "Direction", "Which way it goes:",
                "“Anna → Ben” with “parent” means <i>Anna is Ben's parent</i>.")
        self.direction_combo.addItems(["", "", ""])
        self.update_names()
        self.direction_combo.currentIndexChanged.connect(self._direction_changed)

        self.notes_edit = QLineEdit(relationship.notes)
        self.notes_edit.setPlaceholderText("Notes about the two of them")
        self.notes_edit.textEdited.connect(self._notes_edited)

        self.remove_button = QToolButton()
        self.remove_button.setText("✕")
        set_tip(self.remove_button, "Remove the relationship", "The two characters stay; only this link goes.")
        self.remove_button.clicked.connect(lambda: self.remove_requested.emit(self.relationship))

        for combo in (self.kind_combo, self.other_combo, self.direction_combo):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8)
        layout = QGridLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self.kind_combo, 0, 0)
        layout.addWidget(self.other_combo, 0, 1)
        layout.addWidget(self.remove_button, 0, 2)
        layout.addWidget(self.direction_combo, 1, 0)
        layout.addWidget(self.notes_edit, 1, 1, 1, 2)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 1)
        self._loading = False

    def direction(self) -> int:
        if self.relationship.mutual:
            return BOTH_WAYS
        return FROM_THIS if self.relationship.from_id == self.character.id else TO_THIS

    def update_names(self) -> None:
        me = character_name(self.character)
        other = self.other_combo.currentText() or "?"
        self.direction_combo.blockSignals(True)
        for index, text in enumerate((f"{me} ↔ {other}", f"{me} → {other}", f"{other} → {me}")):
            self.direction_combo.setItemText(index, text)
        self.direction_combo.setCurrentIndex(self.direction())
        self.direction_combo.blockSignals(False)

    def _kind_changed(self, text: str) -> None:
        if self._loading:
            return
        self.relationship.kind = text.strip()
        if self.relationship.kind in DIRECTIONAL_KINDS and self.relationship.mutual:
            self.direction_combo.setCurrentIndex(FROM_THIS)  # emits changed itself
        else:
            self.changed.emit()

    def _other_changed(self) -> None:
        other_id = self.other_combo.currentData()
        if self.relationship.from_id == self.character.id:
            self.relationship.to_id = other_id
        else:
            self.relationship.from_id = other_id
        self.update_names()
        self.changed.emit()

    def _direction_changed(self, index: int) -> None:
        other_id = self.relationship.other(self.character.id)
        self.relationship.mutual = index == BOTH_WAYS
        if index == TO_THIS:
            self.relationship.from_id, self.relationship.to_id = other_id, self.character.id
        else:
            self.relationship.from_id, self.relationship.to_id = self.character.id, other_id
        self.changed.emit()

    def _notes_edited(self, text: str) -> None:
        self.relationship.notes = text
        self.changed.emit()


class CharacterForm(EntityForm):
    """Details, picture and relationships of one character."""

    relationships_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("character", parent)
        self.relationship_rows: list[RelationshipRow] = []
        self.add_picture()
        self.name_edit = self.line_edit("name", "Name")
        self.aliases_edit = self.tags_edit("aliases")
        self.aliases_edit.setPlaceholderText("Other names the text uses, e.g. the Count, Mrs. Harker")
        set_tip(self.aliases_edit, "Other names", "Nicknames, titles, short forms; separate them with commas.",
                note("The Story check finds these in the manuscript too."))
        self.age_edit = self.line_edit("age", "e.g. 34, or “late twenties”")
        self.birth_date_edit = self.line_edit("birth_date", "e.g. 12 May 1961, or “the winter of the flood”")
        self.birthplace_combo = self.place_combo("birthplace_id")
        self.nature_edit = self.text_edit("nature", "Nature, traits, habits, the way they talk…", height=90)
        self.notes_edit = self.text_edit("notes", "Anything else: background, secrets, what they want…",
                                         minimum=140)
        self.fields.addRow("Name", self.name_edit)
        self.fields.addRow("Also called", self.aliases_edit)
        self.fields.addRow("Age", self.age_edit)
        self.fields.addRow("Born", self.birth_date_edit)
        self.fields.addRow("Birthplace", self.birthplace_combo)
        self.fields.addRow("Nature", self.nature_edit)
        self.fields.addRow("Notes", self.notes_edit)
        self.add_gallery()

        relationships_title = QLabel("<b>Relationships</b>")
        self.add_relationship_button = QPushButton("Add relationship")
        self.add_relationship_button.clicked.connect(self.add_relationship)
        set_tip(self.add_relationship_button, "Add a relationship",
                "Links this character to another: parent, friend, rival or your own word.",
                note("It shows on the Relationships tab too."))
        relationships_header = QHBoxLayout()
        relationships_header.addWidget(relationships_title)
        relationships_header.addStretch()
        relationships_header.addWidget(self.add_relationship_button)
        self.relationships_layout = QVBoxLayout()
        self.relationships_layout.setSpacing(4)
        self.no_relationships_label = QLabel()
        self.no_relationships_label.setWordWrap(True)
        self.no_relationships_label.setEnabled(False)
        self.content_layout.addSpacing(8)
        self.content_layout.addLayout(relationships_header)
        self.content_layout.addWidget(self.no_relationships_label)
        self.content_layout.addLayout(self.relationships_layout)
        self.show_entity(None)

    @property
    def character(self) -> Character | None:
        return self.entity

    def card_for(self, character: Character) -> Card:
        """Card text and picture; used by the board and the graph so all show the same."""
        details = []
        if character.age.strip():
            age = character.age.strip()
            details.append(f"age {age}" if age.isdigit() else age)
        born = character.birth_date.strip()
        place = self.story.place(character.birthplace_id)
        if born or place:
            details.append(" ".join(part for part in (
                "born", born, f"in {place.name}" if place and place.name else "") if part))
        return Card(title=character.name.strip(), subtitle=" · ".join(details),
                    body=character.nature or character.notes,
                    pixmap=self.pixmaps.get(character.picture, self.story.pictures), color_seed=character.id)

    def fill_extra(self, character: Character | None) -> None:
        self.refresh_relationships()

    def extra_read_only(self, read_only: bool) -> None:
        self.refresh_relationships()

    def value_changed(self, attribute: str) -> None:
        if attribute == "name":
            for row in self.relationship_rows:
                row.update_names()

    # --- relationships ----------------------------------------------------

    def others(self) -> list[Character]:
        return [item for item in self.story.characters if self.character is None or item.id != self.character.id]

    def refresh_relationships(self) -> None:
        for row in self.relationship_rows:
            self.relationships_layout.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.relationship_rows = []
        if self.character is None:
            self.add_relationship_button.setEnabled(False)
            return
        others = self.others()
        for relationship in self.story.relationships_of(self.character.id):
            row = RelationshipRow(relationship, self.character, others)
            row.changed.connect(self.relationships_changed)
            row.remove_requested.connect(self.remove_relationship)
            self.relationships_layout.addWidget(row)
            self.relationship_rows.append(row)
        self.add_relationship_button.setEnabled(bool(others) and not self.read_only)
        for row in self.relationship_rows:
            row.setEnabled(not self.read_only)
        if not others:
            self.no_relationships_label.setText("Add another character to relate them.")
        else:
            self.no_relationships_label.setText(
                "None yet. In the Relationships tab you can also Shift+drag from one character to another.")
        self.no_relationships_label.setVisible(not self.relationship_rows)

    def add_relationship(self) -> None:
        others = self.others()
        if self.character is None or not others:
            return
        related = {item.other(self.character.id) for item in self.story.relationships_of(self.character.id)}
        other = next((item for item in others if item.id not in related), others[0])
        self.story.relationships.append(Relationship(from_id=self.character.id, to_id=other.id))
        self.refresh_relationships()
        self.relationship_rows[-1].kind_combo.setFocus()
        self.relationships_changed.emit()

    def remove_relationship(self, relationship: Relationship) -> None:
        self.story.relationships = [item for item in self.story.relationships if item is not relationship]
        self.refresh_relationships()
        self.relationships_changed.emit()
