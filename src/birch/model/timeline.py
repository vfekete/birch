"""Story timeline variants: nodes placed in time, joined by "leads to" edges."""

from __future__ import annotations

from dataclasses import dataclass, field

from birch.model.serialization import from_dict, new_id, to_dict


@dataclass
class TimelineNode:
    title: str = ""
    start: float = 0.0
    end: float = 0.0
    lane: int = 0
    event_id: str | None = None
    notes: str = ""
    id: str = field(default_factory=new_id)


@dataclass
class TimelineEdge:
    from_id: str = ""
    to_id: str = ""
    label: str = ""
    id: str = field(default_factory=new_id)


@dataclass
class Timeline:
    name: str = "Main"
    nodes: list[TimelineNode] = field(default_factory=list)
    edges: list[TimelineEdge] = field(default_factory=list)
    id: str = field(default_factory=new_id)

    def to_dict(self) -> dict:
        return to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Timeline:
        return from_dict(cls, data, nested={"nodes": TimelineNode, "edges": TimelineEdge})
