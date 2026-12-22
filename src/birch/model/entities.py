"""Story entities shown on the boards; linked to each other by id."""

from __future__ import annotations

from dataclasses import dataclass, field

from birch.model.serialization import new_id


@dataclass
class GalleryPicture:
    """One picture in a gallery: the image's name inside the .birch file and what it shows."""

    picture: str = ""
    caption: str = ""
    id: str = field(default_factory=new_id)


@dataclass
class Character:
    name: str = ""
    age: str = ""
    birth_date: str = ""
    birthplace_id: str | None = None
    nature: str = ""
    notes: str = ""
    picture: str = ""  # name of the image inside the .birch file, "" = none
    picture_crop: list[float] = field(default_factory=list)  # see ui.boards.pictures.crop_rect; [] = middle
    aliases: list[str] = field(default_factory=list)  # other names the text uses (“the Count”)
    gallery: list[GalleryPicture] = field(default_factory=list)  # e.g. in disguise, as a child
    id: str = field(default_factory=new_id)


@dataclass
class Place:
    name: str = ""
    description: str = ""
    details: str = ""
    character_ids: list[str] = field(default_factory=list)
    picture: str = ""
    picture_crop: list[float] = field(default_factory=list)  # see ui.boards.pictures.crop_rect; [] = middle
    aliases: list[str] = field(default_factory=list)
    gallery: list[GalleryPicture] = field(default_factory=list)
    id: str = field(default_factory=new_id)


@dataclass
class Technology:
    """An idea for a device, machine, method or invention; it may or may not end up in the story."""

    name: str = ""
    description: str = ""
    picture: str = ""
    picture_crop: list[float] = field(default_factory=list)  # see ui.boards.pictures.crop_rect; [] = middle
    gallery: list[GalleryPicture] = field(default_factory=list)
    id: str = field(default_factory=new_id)


@dataclass
class StoryObject:
    """A special thing (a sword, a pistol, a locket); it may or may not end up in the story."""

    name: str = ""
    description: str = ""
    picture: str = ""
    picture_crop: list[float] = field(default_factory=list)  # see ui.boards.pictures.crop_rect; [] = middle
    gallery: list[GalleryPicture] = field(default_factory=list)
    id: str = field(default_factory=new_id)


@dataclass
class Event:
    title: str = ""
    rough_time: str = ""
    character_ids: list[str] = field(default_factory=list)
    place_id: str | None = None
    notes: str = ""
    used: bool = False
    chapters: list[str] = field(default_factory=list)  # titles of the chapters that tell it
    id: str = field(default_factory=new_id)


@dataclass
class Inspiration:
    title: str = ""
    notes: str = ""
    tags: list[str] = field(default_factory=list)  # before 1.11: became groups (themes) on loading
    link: str = ""
    picture: str = ""
    picture_crop: list[float] = field(default_factory=list)  # see ui.boards.pictures.crop_rect; [] = middle
    gallery: list[GalleryPicture] = field(default_factory=list)
    promoted_to: str = ""  # id of the character, place, technology, object or event made from it
    id: str = field(default_factory=new_id)


@dataclass
class EntityGroup:
    """A group the user made on a board (family, villains, a city, military tech…).

    `kind` is the board's story list ("characters", "places", …); a card can be in several groups.
    """

    kind: str = ""
    name: str = ""
    purpose: str = ""
    color: str = ""  # "#rrggbb"
    member_ids: list[str] = field(default_factory=list)
    id: str = field(default_factory=new_id)


@dataclass
class Note:
    """A note on a passage of the manuscript, from start to end (character positions)."""

    title: str = ""
    text: str = ""
    start: int = 0
    end: int = 0
    character_ids: list[str] = field(default_factory=list)
    place_ids: list[str] = field(default_factory=list)
    event_ids: list[str] = field(default_factory=list)
    technology_ids: list[str] = field(default_factory=list)
    object_ids: list[str] = field(default_factory=list)
    inspiration_ids: list[str] = field(default_factory=list)
    check: bool = False  # the Story check looks at it (e.g. “these two should know each other by now”)
    color: str = ""  # “#rrggbb”, its marker in the text; "" = not given yet
    id: str = field(default_factory=new_id)

    def links(self) -> list[str]:
        return [*self.character_ids, *self.place_ids, *self.technology_ids, *self.object_ids, *self.event_ids,
                *self.inspiration_ids]


@dataclass
class Relationship:
    """Typed link between two characters; mutual means it reads the same both ways."""

    from_id: str = ""
    to_id: str = ""
    kind: str = ""
    mutual: bool = True
    notes: str = ""
    id: str = field(default_factory=new_id)

    def involves(self, character_id: str) -> bool:
        return character_id in (self.from_id, self.to_id)

    def other(self, character_id: str) -> str:
        return self.to_id if self.from_id == character_id else self.from_id
