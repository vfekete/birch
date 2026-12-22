"""Inspirations board: loose ideas, links and images that may become part of the story."""

from __future__ import annotations

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QWidget

from birch.ui.tooltips import note, set_tip
from birch.model.entities import Character, Event, GalleryPicture, Inspiration, Place, StoryObject, Technology
from birch.model.serialization import new_id
from birch.ui.boards.entity_board import Card, EntityBoard
from birch.ui.boards.entity_form import EntityForm
from birch.ui.boards.fields import display_name
from birch.ui.boards.places_board import link_label, links_html

PROMOTE_COLUMNS = 3
PROMOTION_KINDS = {"character": "characters", "place": "places", "technology": "technologies", "object": "objects",
                   "event": "events"}


def link_url(text: str) -> QUrl:
    """A typed address as a URL; “example.com” becomes https://example.com."""
    text = text.strip()
    url = QUrl.fromUserInput(text)
    return url if url.isValid() and text else QUrl()


class InspirationForm(EntityForm):
    promote_requested = Signal(str)  # "character", "place", "technology", "object" or "event"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("inspiration", parent)
        self.add_picture()
        self.title_edit = self.line_edit("title", "A few words to recognise it by")
        self.tags_field = self.tags_edit("tags")
        self.link_edit = self.line_edit("link", "A web address or a file, optional")
        self.open_link_button = QPushButton("Open")
        set_tip(self.open_link_button, "Open the link", "In your browser, or the file in its viewer.")
        self.open_link_button.clicked.connect(self.open_link)
        self.link_edit.textChanged.connect(lambda text: self.open_link_button.setEnabled(bool(text.strip())))
        link_row = QHBoxLayout()
        link_row.addWidget(self.link_edit, 1)
        link_row.addWidget(self.open_link_button)
        self.notes_edit = self.text_edit("notes", "The idea, a quote, what it reminds you of…", minimum=200)
        self.fields.addRow("Title", self.title_edit)
        self.fields.addRow("Tags", self.tags_field)
        self.fields.addRow("Link", link_row)
        self.fields.addRow("Notes", self.notes_edit)
        self.add_gallery()

        # A grid, not a row: five buttons side by side would make the form wider than its panel.
        promote_grid = QGridLayout()
        promote_grid.addWidget(QLabel("Turn into a new"), 0, 0, 1, PROMOTE_COLUMNS)
        self.promote_buttons: dict[str, QPushButton] = {}
        for index, kind in enumerate(PROMOTION_KINDS):
            button = QPushButton(kind)
            set_tip(button, f"Turn into a {kind}", f"Makes a new {kind} card from this inspiration",
                    "(its title, notes, link and pictures).", note("The inspiration stays here too."))
            button.clicked.connect(lambda _checked=False, chosen=kind: self.promote_requested.emit(chosen))
            promote_grid.addWidget(button, 1 + index // PROMOTE_COLUMNS, index % PROMOTE_COLUMNS)
            self.promote_buttons[kind] = button
        self.content_layout.addSpacing(8)
        self.content_layout.addLayout(promote_grid)
        self.promoted_label = link_label()
        self.promoted_label.linkActivated.connect(self.open_requested)
        self.content_layout.addWidget(self.promoted_label)
        self.show_entity(None)

    def card_for(self, inspiration: Inspiration) -> Card:
        parts = [" ".join(f"#{tag}" for tag in inspiration.tags)] if inspiration.tags else []
        _key, promoted = self.story.find(inspiration.promoted_to)
        if promoted is not None:
            parts.append(f"→ {display_name(getattr(promoted, 'name', '') or getattr(promoted, 'title', ''))}")
        body = inspiration.notes or inspiration.link
        return Card(title=inspiration.title.strip(), subtitle=" · ".join(parts), body=body,
                    pixmap=self.pixmaps.get(inspiration.picture, self.story.pictures), color_seed=inspiration.id)

    def fill_extra(self, inspiration: Inspiration | None) -> None:
        if inspiration is None:
            return
        self.open_link_button.setEnabled(bool(inspiration.link.strip()))
        key, promoted = self.story.find(inspiration.promoted_to)
        if promoted is None:
            self.promoted_label.hide()
            return
        kind = next(name for name, list_name in PROMOTION_KINDS.items() if list_name == key)
        name = getattr(promoted, "name", None) or getattr(promoted, "title", "")
        self.promoted_label.setText(links_html(f"Became the {kind}", [(promoted.id, name)]))
        self.promoted_label.show()

    def extra_read_only(self, read_only: bool) -> None:
        for button in self.promote_buttons.values():
            button.setEnabled(not read_only)

    def open_link(self) -> None:
        url = link_url(self.link_edit.text())
        if not url.isEmpty():
            QDesktopServices.openUrl(url)


class InspirationsBoard(EntityBoard):
    def __init__(self, parent: QWidget | None = None) -> None:
        self.inspiration_form = InspirationForm()
        super().__init__("inspiration", "inspirations", self.inspiration_form, parent)
        self.inspiration_form.promote_requested.connect(self.promote)

    def entities(self) -> list[Inspiration]:
        return self.story.inspirations

    def new_entity(self) -> Inspiration:
        inspiration = Inspiration()
        self.story.inspirations.append(inspiration)
        return inspiration

    def remove_entity(self, inspiration: Inspiration) -> None:
        self.story.remove_inspiration(inspiration.id)

    def search_text(self, inspiration: Inspiration) -> str:
        return " ".join((inspiration.title, inspiration.notes, inspiration.link, *inspiration.tags,
                         *(f"#{tag}" for tag in inspiration.tags)))

    def promote(self, kind: str):
        """Makes a character, place, technology, object or event from the selected inspiration and shows it."""
        inspiration: Inspiration = self.current_entity
        if inspiration is None:
            return None
        notes = "\n\n".join(part for part in (inspiration.notes.strip(), inspiration.link.strip()) if part)
        if kind == "character":
            created = Character(name=inspiration.title, notes=notes)
        elif kind == "place":
            created = Place(name=inspiration.title, description=notes)
        elif kind == "technology":
            created = Technology(name=inspiration.title, description=notes)
        elif kind == "object":
            created = StoryObject(name=inspiration.title, description=notes)
        else:
            created = Event(title=inspiration.title, notes=notes)
        if hasattr(created, "picture") and inspiration.picture in self.story.pictures:
            # A copy, so deleting either one keeps the other's picture.
            extension = inspiration.picture.rsplit(".", 1)[-1]
            created.picture = f"{created.id}-{new_id()[:8]}.{extension}"
            self.story.pictures[created.picture] = self.story.pictures[inspiration.picture]
        if hasattr(created, "gallery"):
            created.gallery = [GalleryPicture(picture=item.picture, caption=item.caption)
                               for item in inspiration.gallery]  # the images themselves are shared
        getattr(self.story, PROMOTION_KINDS[kind]).append(created)
        inspiration.promoted_to = created.id
        self.update_card(inspiration)
        self.show_in_form(inspiration)
        self.changed.emit()
        self.open_requested.emit(created.id)
        return created
