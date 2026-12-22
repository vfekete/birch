"""Base of the boards' forms: fields bound to an entity's attributes, written as the user types."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QCheckBox, QFormLayout, QLabel, QLineEdit, QPlainTextEdit, QVBoxLayout, QWidget

from birch.model.story import Story
from birch.ui.boards.entity_board import Card
from birch.ui.boards.fields import ChapterChecklist, CharacterChecklist, PictureField, PlaceCombo, TagsEdit
from birch.ui.boards.gallery import GalleryField
from birch.ui.boards.pictures import PixmapCache

TITLE_ATTRIBUTES = ("name", "title")


NOTHING_SELECTED = "Details\nNothing selected…"  # the empty form, in the middle of its panel


class EntityForm(QWidget):
    """Subclasses add bound fields in __init__ and say what the entity's card shows."""

    edited = Signal(object)  # the entity, after any change the card may show
    place_added = Signal(object)
    open_requested = Signal(str)  # an entity id from a link in the form

    def __init__(self, noun: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.noun = noun
        self.story = Story()
        self.entity = None
        self.pixmaps = PixmapCache()
        self.chapter_titles = lambda: []  # the manuscript's chapter titles, set by the main window
        self.picture_field: PictureField | None = None
        self.gallery: GalleryField | None = None
        self.read_only = False
        self._loading = False
        self._bindings: list[tuple[QWidget, str]] = []

        self.fields = QFormLayout()
        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.addLayout(self.fields)
        self.panel: QWidget | None = None  # what holds the form: shown only while something is selected
        self.nothing_label = QLabel(NOTHING_SELECTED)
        self.nothing_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.nothing_label.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(self.nothing_label, 1)  # takes the whole height, so the text sits in the middle
        layout.addWidget(self.content)
        layout.addStretch()

    # --- hooks ------------------------------------------------------------------

    def card_for(self, entity) -> Card:
        raise NotImplementedError

    def card_pixmap(self, entity) -> QPixmap | None:
        return self.pixmaps.framed(entity.picture, self.story.pictures, entity.picture_crop)

    def fill_extra(self, entity) -> None:
        """Shows what the bound fields don't (called while loading)."""

    def value_changed(self, attribute: str) -> None:
        """Called after the user changed an attribute, before `edited`."""

    # --- building -------------------------------------------------------------

    def add_picture(self) -> PictureField:
        self.picture_field = PictureField(self.pixmaps, self.card_for)
        self.picture_field.changed.connect(lambda: self.edited.emit(self.entity))
        self.content_layout.insertWidget(0, self.picture_field)
        return self.picture_field

    def add_gallery(self) -> GalleryField:
        """Adds the gallery where the form's content is now (subclasses call it at the right place)."""
        self.gallery = GalleryField(self.pixmaps)
        self.gallery.changed.connect(self._gallery_changed)
        self.content_layout.addSpacing(8)
        self.content_layout.addWidget(self.gallery)
        return self.gallery

    def _gallery_changed(self) -> None:
        if self.picture_field is not None:
            self.picture_field.refresh()  # “Use as card picture”
        self.edited.emit(self.entity)

    def line_edit(self, attribute: str, placeholder: str = "") -> QLineEdit:
        edit = QLineEdit()
        edit.setPlaceholderText(placeholder)
        edit.textEdited.connect(lambda text: self.set_value(attribute, text))
        self._bindings.append((edit, attribute))
        return edit

    def text_edit(self, attribute: str, placeholder: str = "", height: int = 0, minimum: int = 0) -> QPlainTextEdit:
        edit = QPlainTextEdit()
        edit.setPlaceholderText(placeholder)
        if height:
            edit.setFixedHeight(height)
        if minimum:
            edit.setMinimumHeight(minimum)
        edit.textChanged.connect(lambda: self.set_value(attribute, edit.toPlainText()))
        self._bindings.append((edit, attribute))
        return edit

    def check_box(self, attribute: str, text: str) -> QCheckBox:
        box = QCheckBox(text)
        box.toggled.connect(lambda checked: self.set_value(attribute, checked))
        self._bindings.append((box, attribute))
        return box

    def place_combo(self, attribute: str) -> PlaceCombo:
        combo = PlaceCombo()
        combo.place_chosen.connect(lambda place_id: self.set_value(attribute, place_id))
        combo.place_added.connect(self.place_added)
        self._bindings.append((combo, attribute))
        return combo

    def checklist(self, attribute: str) -> CharacterChecklist:
        checklist = CharacterChecklist()
        checklist.changed.connect(lambda ids: self.set_value(attribute, ids))
        self._bindings.append((checklist, attribute))
        return checklist

    def chapter_list(self, attribute: str) -> ChapterChecklist:
        checklist = ChapterChecklist()
        checklist.changed.connect(lambda titles: self.set_value(attribute, titles))
        self._bindings.append((checklist, attribute))
        return checklist

    def tags_edit(self, attribute: str) -> TagsEdit:
        edit = TagsEdit()
        edit.tags_changed.connect(lambda tags: self.set_value(attribute, tags))
        self._bindings.append((edit, attribute))
        return edit

    # --- showing and editing ------------------------------------------------------

    def set_story(self, story: Story) -> None:
        self.story = story
        self.pixmaps.clear()

    def show_entity(self, entity) -> None:
        """Shows an entity's details; with None, the details panel (`panel`, when set) is hidden."""
        if self.panel is not None:
            self.panel.setVisible(entity is not None)
        self._loading = True
        self.entity = entity
        self.content.setVisible(entity is not None)
        self.nothing_label.setVisible(entity is None)
        if entity is not None:
            for widget, attribute in self._bindings:
                self._fill(widget, getattr(entity, attribute))
            if self.picture_field is not None:
                self.picture_field.show_entity(self.story, entity)
            if self.gallery is not None:
                self.gallery.show_entity(self.story, entity)
        self.fill_extra(entity)
        self._loading = False

    def _fill(self, widget: QWidget, value) -> None:
        if isinstance(widget, PlaceCombo):
            widget.show_place(self.story, value)
        elif isinstance(widget, ChapterChecklist):
            widget.show_chapters(self.chapter_titles(), value)
        elif isinstance(widget, CharacterChecklist):
            widget.show_characters(self.story, value)
        elif isinstance(widget, TagsEdit):
            widget.show_tags(value)
        elif isinstance(widget, QPlainTextEdit):
            if widget.toPlainText() != value:
                widget.setPlainText(value)
        elif isinstance(widget, QCheckBox):
            widget.setChecked(bool(value))
        elif widget.text() != value:
            widget.setText(value)

    def set_value(self, attribute: str, value) -> None:
        if self._loading or self.entity is None or self.read_only:
            return
        setattr(self.entity, attribute, value)
        if attribute in TITLE_ATTRIBUTES and self.picture_field is not None:
            self.picture_field.refresh()  # the initials
        self.value_changed(attribute)
        self.edited.emit(self.entity)

    def set_read_only(self, read_only: bool) -> None:
        """Fields stay readable and selectable, but nothing can be changed."""
        self.read_only = read_only
        for widget, _attribute in self._bindings:
            if isinstance(widget, (QLineEdit, QPlainTextEdit)):
                widget.setReadOnly(read_only)
            else:
                widget.setEnabled(not read_only)
        if self.picture_field is not None:
            self.picture_field.set_read_only(read_only)
        if self.gallery is not None:
            self.gallery.set_read_only(read_only)
        self.extra_read_only(read_only)

    def extra_read_only(self, read_only: bool) -> None:
        """Subclasses lock what isn't a bound field."""

    def focus_first(self) -> None:
        if self._bindings:
            widget = self._bindings[0][0]
            widget.setFocus()
            if isinstance(widget, QLineEdit):
                widget.selectAll()
