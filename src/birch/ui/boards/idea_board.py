"""Boards of simple ideas — technology, objects: name, description, picture and gallery.

Nothing on them has to be in the story; notes can link to them and inspirations can become one.
"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from birch.ui.boards.entity_board import Card, EntityBoard
from birch.ui.boards.entity_form import EntityForm
from birch.ui.boards.fields import display_name
from birch.ui.boards.places_board import link_label, links_html, plural


class IdeaForm(EntityForm):
    def __init__(self, noun: str, note_links: str, name_hint: str, description_hint: str, caption_hint: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(noun, parent)
        self.note_links = note_links  # the Note field that links to these, e.g. "technology_ids"
        self.add_picture()
        self.name_edit = self.line_edit("name", name_hint)
        self.description_edit = self.text_edit("description", description_hint, minimum=180)
        self.fields.addRow("Name", self.name_edit)
        self.fields.addRow("Description", self.description_edit)
        self.add_gallery().caption_edit.setPlaceholderText(caption_hint)
        self.links_label = link_label()
        self.links_label.linkActivated.connect(self.open_requested)
        self.content_layout.addWidget(self.links_label)
        self.show_entity(None)

    def notes_about(self, entity) -> list:
        return [note for note in self.story.notes if entity.id in getattr(note, self.note_links)]

    def card_for(self, entity) -> Card:
        notes = len(self.notes_about(entity))
        return Card(title=entity.name.strip(), subtitle=plural(notes, "note") if notes else "",
                    body=entity.description,
                    pixmap=self.pixmaps.get(entity.picture, self.story.pictures), color_seed=entity.id)

    def fill_extra(self, entity) -> None:
        if entity is None:
            return
        made_from = [(item.id, item.title) for item in self.story.inspirations if item.promoted_to == entity.id]
        text = links_html("From the inspiration", made_from) if made_from else ""
        self.links_label.setText(text)
        self.links_label.setVisible(bool(text))


class IdeaBoard(EntityBoard):
    """A board over one of the story's lists (list_name), whose items are made by entity_type()."""

    def __init__(self, noun: str, list_name: str, entity_type: type, form: IdeaForm,
                 parent: QWidget | None = None) -> None:
        self.form_of_ideas = form
        self.list_name = list_name
        self.entity_type = entity_type
        super().__init__(noun, list_name, form, parent)

    def entities(self) -> list:
        return getattr(self.story, self.list_name)

    def new_entity(self):
        entity = self.entity_type()
        self.entities().append(entity)
        return entity

    def remove_entity(self, entity) -> None:
        self.story.remove_entity(self.list_name, entity.id)

    def search_text(self, entity) -> str:
        return " ".join((entity.name, entity.description))

    def delete_question(self, entity) -> str:
        question = f"Delete “{display_name(entity.name)}”?"
        notes = len(self.form_of_ideas.notes_about(entity))
        if notes:
            question += f" {plural(notes, 'note')} will no longer link to it."
        return question
