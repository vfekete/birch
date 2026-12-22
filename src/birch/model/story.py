"""The whole story: manuscript, boards and timelines — everything one .birch file holds."""

from __future__ import annotations

from dataclasses import dataclass, field

from birch.model.entities import (Character, EntityGroup, Event, GalleryPicture, Inspiration, Note, Place, Relationship,
                                  StoryObject, Technology)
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
    "groups": EntityGroup,
}
BOARD_LISTS = ("characters", "places", "technologies", "objects", "events", "inspirations")
# A distinct colour for each new group of a board, in this order (see Story.next_group_color).
GROUP_COLORS = ("#d0453a", "#2f7fd0", "#3a9a4a", "#c98a12", "#8a4fc4", "#1a9e9e", "#d0458f", "#6b7a1e",
                "#7a5230", "#4a5bd0")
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
    groups: list[EntityGroup] = field(default_factory=list)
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

    def groups_of_kind(self, kind: str) -> list[EntityGroup]:
        return [group for group in self.groups if group.kind == kind]

    def groups_of(self, entity_id: str) -> list[EntityGroup]:
        return [group for group in self.groups if entity_id in group.member_ids]

    def group(self, group_id: str | None) -> EntityGroup | None:
        return next((group for group in self.groups if group.id == group_id), None)

    def next_group_color(self, kind: str) -> str:
        """The first colour no group of this board has yet (then they repeat)."""
        used = [group.color.casefold() for group in self.groups_of_kind(kind)]
        free = [color for color in GROUP_COLORS if color not in used]
        return free[0] if free else GROUP_COLORS[len(used) % len(GROUP_COLORS)]

    def add_group(self, kind: str, name: str, purpose: str = "", color: str = "",
                  member_ids: list[str] | None = None) -> EntityGroup:
        group = EntityGroup(kind=kind, name=name, purpose=purpose, color=color or self.next_group_color(kind),
                            member_ids=list(member_ids or []))
        self.groups.append(group)
        return group

    def remove_group(self, group_id: str) -> None:
        """The group goes; its members stay."""
        self.groups = [group for group in self.groups if group.id != group_id]

    def set_member(self, group: EntityGroup, entity_id: str, member: bool) -> None:
        if member and entity_id not in group.member_ids:
            group.member_ids.append(entity_id)
        elif not member:
            group.member_ids = [item for item in group.member_ids if item != entity_id]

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
        for group in self.groups:
            if removed.id in group.member_ids:
                group.member_ids = [item for item in group.member_ids if item != removed.id]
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
        self.tags_to_groups()

    def tags_to_groups(self) -> None:
        """Inspiration tags (before 1.11) become themes: one group per tag, the same tag in any case."""
        by_name: dict[str, EntityGroup] = {group.name.casefold(): group for group in self.groups_of_kind("inspirations")}
        for inspiration in self.inspirations:
            for tag in inspiration.tags:
                group = by_name.get(tag.casefold())
                if group is None:
                    group = by_name[tag.casefold()] = self.add_group("inspirations", tag)
                self.set_member(group, inspiration.id, True)
            inspiration.tags = []

    def timelines_to_list(self) -> list[dict]:
        return [timeline.to_dict() for timeline in self.timelines]

    def load_timelines(self, data: list[dict]) -> None:
        self.timelines = [Timeline.from_dict(item) for item in data] or [Timeline()]
