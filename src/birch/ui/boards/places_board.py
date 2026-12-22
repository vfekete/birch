"""Places board: where things happen, with the little details."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget

from birch.ui.tooltips import note, set_tip
from birch.model.entities import Place
from birch.ui.boards.entity_board import Card, EntityBoard
from birch.ui.boards.entity_form import EntityForm
from birch.ui.boards.fields import display_name


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def links_html(title: str, items: list[tuple[str, str]]) -> str:
    """“Title: a, b” with each name a link to its entity id."""
    links = ", ".join(f'<a href="{entity_id}">{escape(display_name(name))}</a>' for entity_id, name in items)
    return f"<b>{escape(title)}:</b> {links}"


def link_label() -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                  | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
    return label


class PlaceForm(EntityForm):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("place", parent)
        self.add_picture()
        self.name_edit = self.line_edit("name", "Name, e.g. Café Slavia")
        self.aliases_edit = self.tags_edit("aliases")
        self.aliases_edit.setPlaceholderText("Other names the text uses, e.g. the café")
        set_tip(self.aliases_edit, "Other names", "Other names of the place; separate them with commas.",
                note("The Story check finds these in the manuscript too."))
        self.description_edit = self.text_edit("description", "What it is and what it feels like", height=90)
        self.details_edit = self.text_edit(
            "details", "The little details: smells, sounds, the chipped cup, who sits where…", minimum=140)
        self.characters_list = self.checklist("character_ids")
        self.fields.addRow("Name", self.name_edit)
        self.fields.addRow("Also called", self.aliases_edit)
        self.fields.addRow("Description", self.description_edit)
        self.fields.addRow("Details", self.details_edit)
        self.fields.addRow("Characters", self.characters_list)
        self.add_gallery()
        self.links_label = link_label()
        self.links_label.linkActivated.connect(self.open_requested)
        self.content_layout.addWidget(self.links_label)
        self.show_entity(None)

    def card_for(self, place: Place) -> Card:
        parts = []
        if place.character_ids:
            parts.append(plural(len(place.character_ids), "character"))
        events = sum(1 for event in self.story.events if event.place_id == place.id)
        if events:
            parts.append(plural(events, "event"))
        born = sum(1 for character in self.story.characters if character.birthplace_id == place.id)
        if born:
            parts.append(f"{born} born here")
        return Card(title=place.name.strip(), subtitle=" · ".join(parts), body=place.description or place.details,
                    pixmap=self.pixmaps.get(place.picture, self.story.pictures), color_seed=place.id)

    def fill_extra(self, place: Place | None) -> None:
        if place is None:
            return
        lines = []
        born = [(item.id, item.name) for item in self.story.characters if item.birthplace_id == place.id]
        if born:
            lines.append(links_html("Born here", born))
        events = [(item.id, item.title) for item in self.story.events if item.place_id == place.id]
        if events:
            lines.append(links_html("Events here", events))
        self.links_label.setText("<br>".join(lines))
        self.links_label.setVisible(bool(lines))


class PlacesBoard(EntityBoard):
    def __init__(self, parent: QWidget | None = None) -> None:
        self.place_form = PlaceForm()
        super().__init__("place", "places", self.place_form, parent)

    def entities(self) -> list[Place]:
        return self.story.places

    def new_entity(self) -> Place:
        place = Place()
        self.story.places.append(place)
        return place

    def remove_entity(self, place: Place) -> None:
        self.story.remove_place(place.id)

    def search_text(self, place: Place) -> str:
        return " ".join((place.name, *place.aliases, place.description, place.details))

    def delete_question(self, place: Place) -> str:
        born = sum(1 for item in self.story.characters if item.birthplace_id == place.id)
        events = sum(1 for item in self.story.events if item.place_id == place.id)
        question = f"Delete “{display_name(place.name)}”?"
        losing = [text for count, text in ((born, plural(born, "character") + " born here"),
                                           (events, plural(events, "event") + " here")) if count]
        if losing:
            question += f" {' and '.join(losing)} will no longer have a place."
        return question
