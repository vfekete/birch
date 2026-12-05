"""Technology board: ideas for devices, machines and inventions — in the story or just in the drawer."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from birch.model.entities import Technology
from birch.ui.boards.entity_board import Card, EntityBoard
from birch.ui.boards.entity_form import EntityForm
from birch.ui.boards.fields import display_name
from birch.ui.boards.places_board import link_label, links_html, plural


class TechnologyForm(EntityForm):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("technology", parent)
        self.add_picture()
        self.name_edit = self.line_edit("name", "Name, e.g. Phonograph diary")
        self.description_edit = self.text_edit(
            "description", "What it is, how it works, what it costs the people who use it…", minimum=180)
        self.fields.addRow("Name", self.name_edit)
        self.fields.addRow("Description", self.description_edit)
        self.add_gallery().caption_edit.setPlaceholderText("What it shows, e.g. a sketch, inside, in use")
        self.links_label = link_label()
        self.links_label.linkActivated.connect(self.open_requested)
        self.content_layout.addWidget(self.links_label)
        self.show_entity(None)

    def notes_about(self, technology: Technology) -> list:
        return [note for note in self.story.notes if technology.id in note.technology_ids]

    def card_for(self, technology: Technology) -> Card:
        notes = len(self.notes_about(technology))
        return Card(title=technology.name.strip(), subtitle=plural(notes, "note") if notes else "",
                    body=technology.description,
                    pixmap=self.pixmaps.get(technology.picture, self.story.pictures), color_seed=technology.id)

    def fill_extra(self, technology: Technology | None) -> None:
        if technology is None:
            return
        made_from = [(item.id, item.title) for item in self.story.inspirations if item.promoted_to == technology.id]
        text = links_html("From the inspiration", made_from) if made_from else ""
        self.links_label.setText(text)
        self.links_label.setVisible(bool(text))


class TechnologyBoard(EntityBoard):
    def __init__(self, parent: QWidget | None = None) -> None:
        self.technology_form = TechnologyForm()
        super().__init__("technology", "technologies", self.technology_form, parent)

    def entities(self) -> list[Technology]:
        return self.story.technologies

    def new_entity(self) -> Technology:
        technology = Technology()
        self.story.technologies.append(technology)
        return technology

    def remove_entity(self, technology: Technology) -> None:
        self.story.remove_technology(technology.id)

    def search_text(self, technology: Technology) -> str:
        return " ".join((technology.name, technology.description))

    def delete_question(self, technology: Technology) -> str:
        question = f"Delete “{display_name(technology.name)}”?"
        notes = len(self.technology_form.notes_about(technology))
        if notes:
            question += f" {plural(notes, 'note')} will no longer link to it."
        return question
