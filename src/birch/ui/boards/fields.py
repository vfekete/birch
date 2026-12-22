"""Form fields shared by the boards: picture, place picker, character checklist, tags."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from birch.ui.tooltips import note, set_tip, tip, warning
from birch.model.entities import Place
from birch.model.serialization import new_id
from birch.model.story import Story
from birch.ui.boards.entity_board import Card, draw_picture
from birch.ui.boards.pictures import PixmapCache, image_file_filter, load_picture_file
from birch.ui.boards.picture_frame import ask_crop

PICTURE_SIDE = 120
CHECKLIST_ROWS = 6


def display_name(text: str) -> str:
    return text.strip() or "Unnamed"


class PictureField(QWidget):
    """An entity's optional picture; without one it shows the card's coloured initials."""

    changed = Signal()

    def __init__(self, pixmaps: PixmapCache, card_for: Callable[[object], Card],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pixmaps = pixmaps
        self.card_for = card_for
        self.story = Story()
        self.entity = None
        self.label = QLabel()
        self.label.setFixedSize(PICTURE_SIDE, PICTURE_SIDE)
        self.choose_button = QPushButton("Choose picture…")
        self.choose_button.clicked.connect(self.choose)
        set_tip(self.choose_button, "Choose a picture", "The picture on the card and at the top of the form.",
                note("It is stored inside the story file."))
        self.adjust_button = QPushButton("Adjust picture…")
        self.adjust_button.clicked.connect(self.adjust)
        set_tip(self.adjust_button, "Adjust the picture", "Zoom and move it to choose the part the card shows.",
                note("The whole picture stays in the story file."))
        self.remove_button = QPushButton("Remove picture")
        self.remove_button.clicked.connect(self.remove_picture)
        set_tip(self.remove_button, "Remove the picture", "The card shows its initials again.")
        buttons = QVBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.choose_button)
        buttons.addWidget(self.adjust_button)
        buttons.addWidget(self.remove_button)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label)
        layout.addLayout(buttons)
        layout.addStretch()

    def show_entity(self, story: Story, entity) -> None:
        self.story = story
        self.entity = entity
        self.refresh()

    def refresh(self) -> None:
        if self.entity is None:
            return
        ratio = self.devicePixelRatioF()
        canvas = QPixmap(QSize(PICTURE_SIDE, PICTURE_SIDE) * ratio)
        canvas.setDevicePixelRatio(ratio)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_picture(painter, QRect(0, 0, PICTURE_SIDE, PICTURE_SIDE), self.card_for(self.entity))
        painter.end()
        self.label.setPixmap(canvas)
        self._update_buttons()

    def set_read_only(self, read_only: bool) -> None:
        self.choose_button.setEnabled(not read_only)
        self._update_buttons()

    def _update_buttons(self) -> None:
        name = self.entity.picture if self.entity is not None else ""
        editable = self.choose_button.isEnabled()
        self.remove_button.setEnabled(editable and bool(name))
        self.adjust_button.setEnabled(editable and name in self.story.pictures)

    def ask_picture_path(self) -> str:
        path, _filter = QFileDialog.getOpenFileName(self, "Choose a picture", "", image_file_filter())
        return path

    def choose(self) -> None:
        if self.entity is None:
            return
        path = self.ask_picture_path()
        if path:
            self.set_picture_from_file(path, frame=True)

    def ask_crop(self, pixmap: QPixmap, crop: list[float]) -> list[float] | None:  # tests answer it
        return ask_crop(pixmap, crop, self.window())

    def adjust(self) -> None:
        """Lets the user choose the part of the picture the card shows."""
        pixmap = self.pixmaps.get(self.entity.picture, self.story.pictures) if self.entity is not None else None
        if pixmap is None or pixmap.isNull():
            return
        crop = self.ask_crop(pixmap, self.entity.picture_crop)
        if crop is not None and crop != self.entity.picture_crop:
            self.entity.picture_crop = crop
            self.refresh()
            self.changed.emit()

    def set_picture_from_file(self, path: str, frame: bool = False) -> bool:
        """With `frame`, the user frames it first; cancelling keeps the picture there was."""
        loaded = load_picture_file(path)
        if loaded is None:
            QMessageBox.warning(self, "Picture", "This file can't be read as a picture.")
            return False
        data, extension = loaded
        crop: list[float] | None = []
        if frame:
            pixmap = QPixmap()
            pixmap.loadFromData(data)
            crop = self.ask_crop(pixmap, [])
            if crop is None:
                return False
        self.set_picture_data(data, extension, crop)
        return True

    def set_picture_data(self, data: bytes, extension: str, crop: list[float]) -> None:
        self._drop_picture()
        name = f"{self.entity.id}-{new_id()[:8]}.{extension}"
        self.story.pictures[name] = data
        self.entity.picture = name
        self.entity.picture_crop = crop
        self.refresh()
        self.changed.emit()

    def remove_picture(self) -> None:
        if self.entity is not None and self.entity.picture:
            self._drop_picture()
            self.refresh()
            self.changed.emit()

    def _drop_picture(self) -> None:
        # The image itself stays in story.pictures: the gallery may show it too; saving drops unused ones.
        self.entity.picture = ""
        self.entity.picture_crop = []


class PlaceCombo(QComboBox):
    """Pick one of the story's places or type a new name, which adds a place."""

    place_chosen = Signal(object)  # place id or None, only when the user changed it
    place_added = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.story = Story()
        self.place_id: str | None = None
        self._filling = False
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(12)
        self.lineEdit().setPlaceholderText("Pick a place or type a new one")
        set_tip(self, "Place", "Pick a place, or type a new name:", "it is added to the Places board.")
        self.lineEdit().editingFinished.connect(self.commit)
        self.activated.connect(lambda _index: self.commit())

    def show_place(self, story: Story, place_id: str | None) -> None:
        self._filling = True
        self.story = story
        self.place_id = place_id
        self.blockSignals(True)
        self.clear()
        self.addItem("", None)
        for place in sorted(story.places, key=lambda item: item.name.casefold()):
            if place.name.strip():
                self.addItem(place.name, place.id)
        place = story.place(place_id)
        self.setCurrentIndex(max(self.findData(place.id), 0) if place else 0)
        self.setEditText(place.name if place else "")
        self.blockSignals(False)
        self._filling = False

    def commit(self) -> None:
        if self._filling:
            return
        name = self.currentText().strip()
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
        if place_id != self.place_id:
            self.show_place(self.story, place_id)
            self.place_chosen.emit(place_id)


class CharacterChecklist(QListWidget):
    """The story's characters with a tick box each; `changed` carries the ticked ids."""

    changed = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._filling = False
        set_tip(self, "Characters", "Tick the characters that belong here.")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrap(True)
        self.itemChanged.connect(self._item_changed)

    def show_characters(self, story: Story, ticked: list[str]) -> None:
        self._filling = True
        self.clear()
        for character in sorted(story.characters, key=lambda item: item.name.casefold()):
            item = QListWidgetItem(display_name(character.name))
            item.setData(Qt.ItemDataRole.UserRole, character.id)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if character.id in ticked else Qt.CheckState.Unchecked)
            self.addItem(item)
        if not story.characters:
            item = QListWidgetItem("No characters yet (Characters board).")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.addItem(item)
        rows = min(max(self.count(), 2), CHECKLIST_ROWS)
        self.setFixedHeight(rows * max(self.sizeHintForRow(0), 18) + 2 * self.frameWidth() + 4)
        self._filling = False

    def ticked(self) -> list[str]:
        return [self.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.count())
                if self.item(row).checkState() == Qt.CheckState.Checked]

    def set_ticked(self, character_id: str, ticked: bool) -> None:
        for row in range(self.count()):
            item = self.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == character_id:
                item.setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)

    def _item_changed(self, _item: QListWidgetItem) -> None:
        if not self._filling:
            self.changed.emit(self.ticked())


class ChapterChecklist(QListWidget):
    """The manuscript's chapter titles with tick boxes; links to titles no chapter has are shown as missing."""

    changed = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._filling = False
        set_tip(self, "Chapters", "Tick the chapters that tell this.",
                note("Chapters are linked by their titles."))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrap(True)
        self.itemChanged.connect(self._item_changed)

    def show_chapters(self, titles: list[str], ticked: list[str]) -> None:
        self._filling = True
        self.clear()
        known = list(dict.fromkeys(title for title in titles if title.strip()))
        for title in known + [title for title in ticked if title not in known]:
            missing = title not in known
            item = QListWidgetItem(f"{title}  (no such chapter now)" if missing else title)
            item.setData(Qt.ItemDataRole.UserRole, title)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if title in ticked else Qt.CheckState.Unchecked)
            if missing:
                item.setToolTip(tip("Missing chapter", warning("No chapter has this title any more (renamed or deleted)."),
                                    "Untick to drop the link."))
            self.addItem(item)
        if not self.count():
            item = QListWidgetItem("No chapters yet (Heading 1 in the manuscript).")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.addItem(item)
        rows = min(max(self.count(), 2), CHECKLIST_ROWS)
        self.setFixedHeight(rows * max(self.sizeHintForRow(0), 18) + 2 * self.frameWidth() + 4)
        self._filling = False

    def ticked(self) -> list[str]:
        return [self.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.count())
                if self.item(row).checkState() == Qt.CheckState.Checked]

    def set_ticked(self, title: str, ticked: bool) -> None:
        for row in range(self.count()):
            item = self.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == title:
                item.setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)

    def _item_changed(self, _item: QListWidgetItem) -> None:
        if not self._filling:
            self.changed.emit(self.ticked())


def parse_tags(text: str) -> list[str]:
    """Comma-separated, trimmed, without duplicates (ignoring case), in typed order."""
    tags: list[str] = []
    for part in text.split(","):
        tag = " ".join(part.split()).lstrip("#")
        if tag and tag.casefold() not in (item.casefold() for item in tags):
            tags.append(tag)
    return tags


class TagsEdit(QLineEdit):
    tags_changed = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText("Comma-separated, e.g. mood, winter, Prague")
        self.textEdited.connect(lambda text: self.tags_changed.emit(parse_tags(text)))

    def show_tags(self, tags: list[str]) -> None:
        text = ", ".join(tags)
        if parse_tags(self.text()) != tags:
            self.setText(text)
