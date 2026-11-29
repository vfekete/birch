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

    def entities_to_dict(self) -> dict:
        return {key: [to_dict(item) for item in getattr(self, key)] for key in ENTITY_TYPES}

    def load_entities(self, data: dict) -> None:
        for key, item_type in ENTITY_TYPES.items():
            setattr(self, key, [from_dict(item_type, item) for item in data.get(key, [])])

    def timelines_to_list(self) -> list[dict]:
        return [timeline.to_dict() for timeline in self.timelines]

    def load_timelines(self, data: list[dict]) -> None:
        self.timelines = [Timeline.from_dict(item) for item in data] or [Timeline()]
