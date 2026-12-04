"""The whole story: manuscript, boards and timelines — everything one .birch file holds."""

from __future__ import annotations

from dataclasses import dataclass, field

from birch.model.entities import Character, Event, Inspiration, Place, Relationship
from birch.model.serialization import from_dict, to_dict
from birch.model.timeline import Timeline

ENTITY_TYPES = {
    "characters": Character,
    "places": Place,
    "events": Event,
    "inspirations": Inspiration,
    "relationships": Relationship,
}


@dataclass
class Story:
    title: str = ""
    manuscript_html: str = ""
    characters: list[Character] = field(default_factory=list)
    places: list[Place] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    inspirations: list[Inspiration] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    timelines: list[Timeline] = field(default_factory=lambda: [Timeline()])
    document_settings: dict = field(default_factory=dict)
    pictures: dict[str, bytes] = field(default_factory=dict)  # file name -> image bytes

    def character(self, character_id: str | None) -> Character | None:
        return next((item for item in self.characters if item.id == character_id), None)

    def place(self, place_id: str | None) -> Place | None:
        return next((item for item in self.places if item.id == place_id), None)

    def relationships_of(self, character_id: str) -> list[Relationship]:
        return [item for item in self.relationships if item.involves(character_id)]

    def remove_character(self, character_id: str) -> None:
        """Removes the character and every reference to it."""
        removed = self.character(character_id)
        self.characters = [item for item in self.characters if item.id != character_id]
        self.relationships = [item for item in self.relationships if not item.involves(character_id)]
        for place in self.places:
            place.character_ids = [item for item in place.character_ids if item != character_id]
        for event in self.events:
            event.character_ids = [item for item in event.character_ids if item != character_id]
        if removed is not None and removed.picture:
            self.pictures.pop(removed.picture, None)

    def used_pictures(self) -> dict[str, bytes]:
        names = {item.picture for item in self.characters if item.picture}
        return {name: data for name, data in self.pictures.items() if name in names}

    def entities_to_dict(self) -> dict:
        return {key: [to_dict(item) for item in getattr(self, key)] for key in ENTITY_TYPES}

    def load_entities(self, data: dict) -> None:
        for key, item_type in ENTITY_TYPES.items():
            setattr(self, key, [from_dict(item_type, item) for item in data.get(key, [])])

    def timelines_to_list(self) -> list[dict]:
        return [timeline.to_dict() for timeline in self.timelines]

    def load_timelines(self, data: list[dict]) -> None:
        self.timelines = [Timeline.from_dict(item) for item in data] or [Timeline()]
