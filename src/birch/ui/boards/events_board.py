"""Events board: ideas tied to “some time during the story”, used in the text or not (yet)."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QWidget

from birch.ui.tooltips import set_tip
from birch.model.entities import Event
from birch.ui.boards.entity_board import Card, EntityBoard
from birch.ui.boards.entity_form import EntityForm
from birch.ui.boards.fields import display_name

SHOW_ALL, SHOW_UNUSED, SHOW_USED = range(3)


class EventForm(EntityForm):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("event", parent)
        self.title_edit = self.line_edit("title", "What happens, e.g. Anna meets the courier")
        self.time_edit = self.line_edit("rough_time", "e.g. “after the funeral”, “spring 1962”, “chapter 3”")
        self.place_combo_box = self.place_combo("place_id")
        self.characters_list = self.checklist("character_ids")
        self.notes_edit = self.text_edit("notes", "Who says what, why it matters, what it could lead to…",
                                         minimum=180)
        self.chapters_list = self.chapter_list("chapters")
        self.used_box = self.check_box("used", "Used in the story")
        set_tip(self.used_box, "Used in the story", "Tick it once the event is written into the manuscript.")
        self.fields.addRow("Title", self.title_edit)
        self.fields.addRow("When", self.time_edit)
        self.fields.addRow("Place", self.place_combo_box)
        self.fields.addRow("Characters", self.characters_list)
        self.fields.addRow("Notes", self.notes_edit)
        self.fields.addRow("Chapters", self.chapters_list)
        self.fields.addRow("", self.used_box)
        self.show_entity(None)

    def card_for(self, event: Event) -> Card:
        parts = ["✓ used"] if event.used else []
        if event.rough_time.strip():
            parts.append(event.rough_time.strip())
        place = self.story.place(event.place_id)
        if place is not None and place.name.strip():
            parts.append(f"at {place.name.strip()}")
        names = [display_name(character.name) for character in self.story.characters
                 if character.id in event.character_ids]
        body = event.notes
        if names and not body.strip():
            body = ", ".join(names)
        return Card(title=event.title.strip(), subtitle=" · ".join(parts), body=body, color_seed=event.id)


class EventsBoard(EntityBoard):
    def __init__(self, parent: QWidget | None = None) -> None:
        self.event_form = EventForm()
        super().__init__("event", "events", self.event_form, parent)
        self.show_combo = QComboBox()
        self.show_combo.addItems(["All", "Not used yet", "Used"])
        set_tip(self.show_combo, "Show", "All events, or only those used or not used in the story yet.")
        self.show_combo.currentIndexChanged.connect(self.apply_filter)
        self.buttons.insertWidget(2, self.show_combo)
        self.event_form.used_box.toggled.connect(lambda _checked: self.apply_filter())

    def entities(self) -> list[Event]:
        return self.story.events

    def new_entity(self) -> Event:
        event = Event()
        self.story.events.append(event)
        if self.show_combo.currentIndex() == SHOW_USED:
            self.show_combo.setCurrentIndex(SHOW_ALL)  # or the new event would be hidden
        return event

    def remove_entity(self, event: Event) -> None:
        self.story.remove_event(event.id)

    def accepts(self, event: Event) -> bool:
        shown = self.show_combo.currentIndex()
        return shown == SHOW_ALL or event.used == (shown == SHOW_USED)

    def search_text(self, event: Event) -> str:
        place = self.story.place(event.place_id)
        names = [character.name for character in self.story.characters if character.id in event.character_ids]
        return " ".join((event.title, event.rough_time, event.notes, place.name if place else "", *names))

    def delete_question(self, event: Event) -> str:
        return f"Delete “{display_name(event.title)}”?"
