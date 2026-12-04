"""The form beside the character cards: details, picture and relationships of one character."""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from birch.model.entities import Character, Place, Relationship
from birch.model.serialization import new_id
from birch.model.story import Story
from birch.ui.boards.entity_board import Card, draw_picture
from birch.ui.boards.pictures import PixmapCache, image_file_filter, load_picture_file

PICTURE_SIDE = 120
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
        self.kind_combo.setToolTip("What they are to each other; pick one or type your own")
        self.kind_combo.currentTextChanged.connect(self._kind_changed)

        self.other_combo = QComboBox()
        self.other_combo.setToolTip("The other character")
        for other in others:
            self.other_combo.addItem(character_name(other), other.id)
        self.other_combo.setCurrentIndex(self.other_combo.findData(relationship.other(character.id)))
        self.other_combo.currentIndexChanged.connect(self._other_changed)

        self.direction_combo = QComboBox()
        self.direction_combo.setToolTip("Which way it goes: “Anna → Ben” with “parent” means Anna is Ben's parent")
        self.direction_combo.addItems(["", "", ""])
        self.update_names()
        self.direction_combo.currentIndexChanged.connect(self._direction_changed)

        self.notes_edit = QLineEdit(relationship.notes)
        self.notes_edit.setPlaceholderText("Notes about the two of them")
        self.notes_edit.textEdited.connect(self._notes_edited)

        self.remove_button = QToolButton()
        self.remove_button.setText("✕")
        self.remove_button.setToolTip("Remove this relationship")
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


class CharacterForm(QWidget):
    """Edits write straight into the character; signals tell the board what to refresh."""

    character_edited = Signal(object)  # card text or picture changed
    relationships_changed = Signal()
    place_added = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.story = Story()
        self.character: Character | None = None
        self.pixmaps = PixmapCache()
        self._loading = False
        self.relationship_rows: list[RelationshipRow] = []

        self.picture_label = QLabel()
        self.picture_label.setFixedSize(PICTURE_SIDE, PICTURE_SIDE)
        self.choose_picture_button = QPushButton("Choose picture…")
        self.choose_picture_button.clicked.connect(self.choose_picture)
        self.remove_picture_button = QPushButton("Remove picture")
        self.remove_picture_button.clicked.connect(self.remove_picture)
        picture_buttons = QVBoxLayout()
        picture_buttons.addStretch()
        picture_buttons.addWidget(self.choose_picture_button)
        picture_buttons.addWidget(self.remove_picture_button)
        picture_row = QHBoxLayout()
        picture_row.addWidget(self.picture_label)
        picture_row.addLayout(picture_buttons)
        picture_row.addStretch()

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Name")
        self.age_edit = QLineEdit()
        self.age_edit.setPlaceholderText("e.g. 34, or “late twenties”")
        self.birth_date_edit = QLineEdit()
        self.birth_date_edit.setPlaceholderText("e.g. 12 May 1961, or “the winter of the flood”")
        for edit, attribute in ((self.name_edit, "name"), (self.age_edit, "age"),
                                (self.birth_date_edit, "birth_date")):
            edit.textEdited.connect(lambda text, name=attribute: self._set_text(name, text))

        self.birthplace_combo = QComboBox()
        self.birthplace_combo.setEditable(True)
        self.birthplace_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.birthplace_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.birthplace_combo.setMinimumContentsLength(12)
        self.birthplace_combo.lineEdit().setPlaceholderText("Pick a place or type a new one")
        self.birthplace_combo.setToolTip("A new name is added to the story's places")
        self.birthplace_combo.lineEdit().editingFinished.connect(self.commit_birthplace)
        self.birthplace_combo.activated.connect(lambda _index: self.commit_birthplace())

        self.nature_edit = QPlainTextEdit()
        self.nature_edit.setPlaceholderText("Nature, traits, habits, the way they talk…")
        self.nature_edit.setFixedHeight(90)
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText("Anything else: background, secrets, what they want…")
        self.notes_edit.setMinimumHeight(140)
        for edit, attribute in ((self.nature_edit, "nature"), (self.notes_edit, "notes")):
            edit.textChanged.connect(lambda edit=edit, name=attribute: self._set_text(name, edit.toPlainText()))

        fields = QFormLayout()
        fields.addRow("Name", self.name_edit)
        fields.addRow("Age", self.age_edit)
        fields.addRow("Born", self.birth_date_edit)
        fields.addRow("Birthplace", self.birthplace_combo)
        fields.addRow("Nature", self.nature_edit)
        fields.addRow("Notes", self.notes_edit)

        relationships_title = QLabel("<b>Relationships</b>")
        self.add_relationship_button = QPushButton("Add relationship")
        self.add_relationship_button.clicked.connect(self.add_relationship)
        relationships_header = QHBoxLayout()
        relationships_header.addWidget(relationships_title)
        relationships_header.addStretch()
        relationships_header.addWidget(self.add_relationship_button)
        self.relationships_layout = QVBoxLayout()
        self.relationships_layout.setSpacing(4)
        self.no_relationships_label = QLabel()
        self.no_relationships_label.setWordWrap(True)
        self.no_relationships_label.setEnabled(False)

        self.content = QWidget()
        content_layout = QVBoxLayout(self.content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.addLayout(picture_row)
        content_layout.addLayout(fields)
        content_layout.addSpacing(8)
        content_layout.addLayout(relationships_header)
        content_layout.addWidget(self.no_relationships_label)
        content_layout.addLayout(self.relationships_layout)
        self.nothing_label = QLabel("Select a character, or add one with “New character”.")
        self.nothing_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.nothing_label.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(self.nothing_label)
        layout.addWidget(self.content)
        layout.addStretch()
        self.show_character(None)

    def set_story(self, story: Story) -> None:
        self.story = story
        self.pixmaps.clear()

    def show_character(self, character: Character | None) -> None:
        self._loading = True
        self.character = character
        self.content.setVisible(character is not None)
        self.nothing_label.setVisible(character is None)
        if character is not None:
            for edit, value in ((self.name_edit, character.name), (self.age_edit, character.age),
                                (self.birth_date_edit, character.birth_date)):
                if edit.text() != value:
                    edit.setText(value)
            for edit, value in ((self.nature_edit, character.nature), (self.notes_edit, character.notes)):
                if edit.toPlainText() != value:
                    edit.setPlainText(value)
            self._fill_birthplaces()
            self._show_picture()
        self.refresh_relationships()
        self._loading = False

    def card_for(self, character: Character) -> Card:
        """Card text and picture; used by the board so both show the same."""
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

    def focus_name(self) -> None:
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def _set_text(self, attribute: str, value: str) -> None:
        if self._loading or self.character is None:
            return
        setattr(self.character, attribute, value)
        if attribute == "name":
            for row in self.relationship_rows:
                row.update_names()
            self._show_picture()
        self.character_edited.emit(self.character)

    # --- birthplace -------------------------------------------------------

    def _fill_birthplaces(self) -> None:
        combo = self.birthplace_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("", None)
        for place in sorted(self.story.places, key=lambda item: item.name.casefold()):
            if place.name.strip():
                combo.addItem(place.name, place.id)
        place = self.story.place(self.character.birthplace_id) if self.character else None
        combo.setCurrentIndex(max(combo.findData(place.id), 0) if place else 0)
        combo.setEditText(place.name if place else "")
        combo.blockSignals(False)

    def commit_birthplace(self) -> None:
        if self._loading or self.character is None:
            return
        name = self.birthplace_combo.currentText().strip()
        if not name:
            place_id = None
        else:
            place = next((item for item in self.story.places if item.name.strip().casefold() == name.casefold()),
                         None)
            if place is None:
                place = Place(name=name)
                self.story.places.append(place)
                self.place_added.emit(place)
            place_id = place.id
        if place_id != self.character.birthplace_id:
            self.character.birthplace_id = place_id
            self._fill_birthplaces()
            self.character_edited.emit(self.character)

    # --- picture ----------------------------------------------------------

    def _show_picture(self) -> None:
        if self.character is None:
            return
        ratio = self.devicePixelRatioF()
        canvas = QPixmap(QSize(PICTURE_SIDE, PICTURE_SIDE) * ratio)
        canvas.setDevicePixelRatio(ratio)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_picture(painter, QRect(0, 0, PICTURE_SIDE, PICTURE_SIDE), self.card_for(self.character))
        painter.end()
        self.picture_label.setPixmap(canvas)
        self.remove_picture_button.setEnabled(bool(self.character.picture))

    def ask_picture_path(self) -> str:
        path, _filter = QFileDialog.getOpenFileName(self, "Choose a picture", "", image_file_filter())
        return path

    def choose_picture(self) -> None:
        if self.character is None:
            return
        path = self.ask_picture_path()
        if path:
            self.set_picture_from_file(path)

    def set_picture_from_file(self, path: str) -> bool:
        loaded = load_picture_file(path)
        if loaded is None:
            QMessageBox.warning(self, "Picture", "This file can't be read as a picture.")
            return False
        data, extension = loaded
        name = f"{self.character.id}-{new_id()[:8]}.{extension}"
        self._drop_picture()
        self.story.pictures[name] = data
        self.character.picture = name
        self._show_picture()
        self.character_edited.emit(self.character)
        return True

    def remove_picture(self) -> None:
        if self.character is not None and self.character.picture:
            self._drop_picture()
            self._show_picture()
            self.character_edited.emit(self.character)

    def _drop_picture(self) -> None:
        if self.character.picture:
            self.story.pictures.pop(self.character.picture, None)
        self.character.picture = ""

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
            return
        others = self.others()
        for relationship in self.story.relationships_of(self.character.id):
            row = RelationshipRow(relationship, self.character, others)
            row.changed.connect(self.relationships_changed)
            row.remove_requested.connect(self.remove_relationship)
            self.relationships_layout.addWidget(row)
            self.relationship_rows.append(row)
        self.add_relationship_button.setEnabled(bool(others))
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
