"""The whole story: manuscript, boards and timelines — everything one .birch file holds."""

from __future__ import annotations

from dataclasses import dataclass, field

from birch.model.entities import Character, Event, GalleryPicture, Inspiration, Note, Place, Relationship, StoryObject, Technology
from birch.model.serialization import from_dict, to_dict
from birch.model.timeline import Timeline

ENTITY_TYPES = {
    "characters": Character,
    "places": Place,
    "technologies": Technology,
    "objects": StoryObject,
    "events": Event,
    "inspirations": Inspiration,
    "relationships": Relationship,
    "notes": Note,
}
WITH_GALLERY = ("characters", "places", "technologies", "objects", "inspirations")


@dataclass
class Story:
    title: str = ""
    manuscript_html: str = ""
    characters: list[Character] = field(default_factory=list)
    places: list[Place] = field(default_factory=list)
    technologies: list[Technology] = field(default_factory=list)
    objects: list[StoryObject] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    inspirations: list[Inspiration] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    timelines: list[Timeline] = field(default_factory=lambda: [Timeline()])
    document_settings: dict = field(default_factory=dict)
    pictures: dict[str, bytes] = field(default_factory=dict)  # file name -> image bytes
    translations: dict[str, str] = field(default_factory=dict)  # language code -> manuscript HTML

    def character(self, character_id: str | None) -> Character | None:
        return next((item for item in self.characters if item.id == character_id), None)

    def place(self, place_id: str | None) -> Place | None:
        return next((item for item in self.places if item.id == place_id), None)

    def event(self, event_id: str | None) -> Event | None:
        return next((item for item in self.events if item.id == event_id), None)

    def find(self, entity_id: str | None) -> tuple[str, object] | tuple[None, None]:
        """(list name such as "places", entity) for any board entity."""
        for key in ("characters", "places", "technologies", "objects", "events", "inspirations"):
            for item in getattr(self, key):
                if item.id == entity_id:
                    return key, item
        return None, None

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
        for timeline in self.timelines:
            for node in timeline.nodes:
                node.character_ids = [item for item in node.character_ids if item != character_id]
        self._forget(removed)

    def remove_place(self, place_id: str) -> None:
        removed = self.place(place_id)
        self.places = [item for item in self.places if item.id != place_id]
        for character in self.characters:
            if character.birthplace_id == place_id:
                character.birthplace_id = None
        for event in self.events:
            if event.place_id == place_id:
                event.place_id = None
        for timeline in self.timelines:
            for node in timeline.nodes:
                if node.place_id == place_id:
                    node.place_id = None
        self._forget(removed)

    def remove_entity(self, list_name: str, entity_id: str) -> None:
        """Removes an item nothing but notes and inspirations point at (technology, objects)."""
        items = getattr(self, list_name)
        removed = next((item for item in items if item.id == entity_id), None)
        setattr(self, list_name, [item for item in items if item.id != entity_id])
        self._forget(removed)

    def remove_event(self, event_id: str) -> None:
        removed = self.event(event_id)
        self.events = [item for item in self.events if item.id != event_id]
        for timeline in self.timelines:
            for node in timeline.nodes:
                if node.event_id == event_id:
                    node.event_id = None
        self._forget(removed)

    def remove_inspiration(self, inspiration_id: str) -> None:
        removed = next((item for item in self.inspirations if item.id == inspiration_id), None)
        self.inspirations = [item for item in self.inspirations if item.id != inspiration_id]
        self._forget(removed)

    def note(self, note_id: str | None) -> Note | None:
        return next((item for item in self.notes if item.id == note_id), None)

    def _forget(self, removed) -> None:
        """Drops what pointed at a removed entity: its picture, promotion marks and note links."""
        if removed is None:
            return
        for note in self.notes:
            for key in ("character_ids", "place_ids", "technology_ids", "object_ids", "event_ids", "inspiration_ids"):
                setattr(note, key, [item for item in getattr(note, key) if item != removed.id])
        # Its pictures aren't written with the next save (see used_pictures); another entity may share one.
        for inspiration in self.inspirations:
            if inspiration.promoted_to == removed.id:
                inspiration.promoted_to = ""

    def used_pictures(self) -> dict[str, bytes]:
        """Pictures something still shows (card or gallery); only these are saved."""
        names = set()
        for key in WITH_GALLERY:
            for item in getattr(self, key):
                if item.picture:
                    names.add(item.picture)
                names.update(picture.picture for picture in item.gallery if picture.picture)
        return {name: data for name, data in self.pictures.items() if name in names}

    def entities_to_dict(self) -> dict:
        return {key: [to_dict(item) for item in getattr(self, key)] for key in ENTITY_TYPES}

    def load_entities(self, data: dict) -> None:
        for key, item_type in ENTITY_TYPES.items():
            nested = {"gallery": GalleryPicture} if key in WITH_GALLERY else None
            setattr(self, key, [from_dict(item_type, item, nested) for item in data.get(key, [])])

    def timelines_to_list(self) -> list[dict]:
        return [timeline.to_dict() for timeline in self.timelines]

    def load_timelines(self, data: list[dict]) -> None:
        self.timelines = [Timeline.from_dict(item) for item in data] or [Timeline()]
