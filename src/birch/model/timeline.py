"""Story timeline variants: nodes placed in time, joined by "leads to" edges."""

from __future__ import annotations

from dataclasses import dataclass, field

from birch.model.serialization import from_dict, new_id, to_dict


UNITS = ("hour", "day", "week", "month", "year")


@dataclass
class TimelineNode:
    """A box on the timeline: from start to end (in the timeline's units) on one lane."""

    title: str = ""
    start: float = 1.0
    end: float = 2.0
    lane: int = 0
    timed: bool = True  # False: dragged somewhere by hand, start/end only keep its place until a time is typed
    event_id: str | None = None
    place_id: str | None = None
    character_ids: list[str] = field(default_factory=list)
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
    """One variant of the story's timeline; time 1 is the first unit (start_date, when set)."""

    name: str = "Main"
    unit: str = "day"
    start_date: str = ""  # ISO date of time 1, "" = no calendar
    lane_names: list[str] = field(default_factory=list)  # by lane number; "" = unnamed
    nodes: list[TimelineNode] = field(default_factory=list)
    edges: list[TimelineEdge] = field(default_factory=list)
    id: str = field(default_factory=new_id)

    def node(self, node_id: str | None) -> TimelineNode | None:
        return next((item for item in self.nodes if item.id == node_id), None)

    def remove_node(self, node_id: str) -> None:
        self.nodes = [item for item in self.nodes if item.id != node_id]
        self.edges = [item for item in self.edges if node_id not in (item.from_id, item.to_id)]

    def lane_name(self, lane: int) -> str:
        return self.lane_names[lane] if 0 <= lane < len(self.lane_names) else ""

    def set_lane_name(self, lane: int, name: str) -> None:
        if len(self.lane_names) <= lane:
            self.lane_names.extend([""] * (lane + 1 - len(self.lane_names)))
        self.lane_names[lane] = name
        while self.lane_names and not self.lane_names[-1]:
            self.lane_names.pop()

    def insert_lane(self, lane: int) -> None:
        """A new empty lane at `lane`; the boxes and names from there move one lane down."""
        for node in self.nodes:
            if node.lane >= lane:
                node.lane += 1
        if lane < len(self.lane_names):
            self.lane_names.insert(lane, "")

    def remove_lane(self, lane: int) -> None:
        """Removes an empty lane; the lanes below move up."""
        if any(node.lane == lane for node in self.nodes):
            raise ValueError("lane has boxes")
        for node in self.nodes:
            if node.lane > lane:
                node.lane -= 1
        if lane < len(self.lane_names):
            del self.lane_names[lane]

    def duplicate(self, name: str) -> Timeline:
        """A copy with new ids, so the two variants can change independently."""
        copy = Timeline.from_dict(self.to_dict())
        copy.id = new_id()
        copy.name = name
        new_ids = {}
        for node in copy.nodes:
            new_ids[node.id] = node.id = new_id()
        for edge in copy.edges:
            edge.id = new_id()
            edge.from_id, edge.to_id = new_ids.get(edge.from_id, ""), new_ids.get(edge.to_id, "")
        return copy

    def to_dict(self) -> dict:
        return to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Timeline:
        return from_dict(cls, data, nested={"nodes": TimelineNode, "edges": TimelineEdge})
