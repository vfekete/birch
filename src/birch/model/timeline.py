"""Story timeline variants: nodes placed in time, joined by "leads to" edges.

A box can hold other boxes (a group): its children's `lane` counts from the group's first inner row,
and its time span is always the one of its children (see Timeline.fit_groups). A group stays a group
while it has children; emptied, it is an ordinary box again and keeps its last span.
"""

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
    parent_id: str | None = None  # the group this box is in; None = on the timeline itself
    collapsed: bool = False  # a group shown as one box, its children hidden
    id: str = field(default_factory=new_id)


def overlaps(node: TimelineNode, other: TimelineNode) -> bool:
    return node.start < other.end and other.start < node.end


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
        """Removes a box with everything in it, and their arrows."""
        doomed = {node_id} | {item.id for item in self.descendants(node_id)}
        self.nodes = [item for item in self.nodes if item.id not in doomed]
        self.edges = [item for item in self.edges if item.from_id not in doomed and item.to_id not in doomed]

    # --- groups ------------------------------------------------------------------------------

    def children(self, parent_id: str | None) -> list[TimelineNode]:
        return [item for item in self.nodes if item.parent_id == parent_id]

    def is_group(self, node: TimelineNode) -> bool:
        return any(item.parent_id == node.id for item in self.nodes)

    def descendants(self, node_id: str) -> list[TimelineNode]:
        found, todo = [], [node_id]
        while todo:
            kids = self.children(todo.pop())
            found.extend(kids)
            todo.extend(kid.id for kid in kids)
        return found

    def ancestors(self, node: TimelineNode) -> list[TimelineNode]:
        """The groups a box is in, innermost first."""
        result, seen = [], {node.id}
        parent = self.node(node.parent_id)
        while parent is not None and parent.id not in seen:
            result.append(parent)
            seen.add(parent.id)
            parent = self.node(parent.parent_id)
        return result

    def free_lane(self, node: TimelineNode, wanted: int) -> int:
        """The first lane from `wanted` down, among the box's siblings, where it covers no other box."""
        lane = max(wanted, 0)
        while any(other is not node and other.parent_id == node.parent_id and other.lane == lane
                  and overlaps(node, other) for other in self.nodes):
            lane += 1
        return lane

    def fit_groups(self) -> list[TimelineNode]:
        """Every group spans its children; a group that grew over a sibling moves down. Returns those moved."""
        moved = []

        def fit(node: TimelineNode) -> None:
            kids = self.children(node.id)
            if not kids:
                return
            for kid in kids:
                fit(kid)
            node.start, node.end = min(kid.start for kid in kids), max(kid.end for kid in kids)
            node.timed = any(kid.timed for kid in kids)
            lane = self.free_lane(node, node.lane)
            if lane != node.lane:
                node.lane = lane
                moved.append(node)

        for node in self.children(None):
            fit(node)
        return moved

    def group(self, nodes: list[TimelineNode], title: str = "") -> TimelineNode:
        """Puts sibling boxes in a new group, which takes the place of the topmost of them."""
        if not nodes or len({node.parent_id for node in nodes}) != 1:
            raise ValueError("only boxes in the same place can be grouped")
        top = min(node.lane for node in nodes)
        group = TimelineNode(title=title, lane=top, parent_id=nodes[0].parent_id)
        for node in nodes:
            node.parent_id, node.lane = group.id, node.lane - top
        self.nodes.insert(self.nodes.index(nodes[0]), group)
        self.fit_groups()
        group.lane = self.free_lane(group, top)
        return group

    def ungroup(self, group: TimelineNode) -> list[TimelineNode]:
        """The group's children take its place; the group and its arrows go. Returns the children."""
        kids = self.children(group.id)
        for kid in kids:
            kid.parent_id, kid.lane = group.parent_id, group.lane + kid.lane
        self.nodes = [item for item in self.nodes if item is not group]
        self.edges = [item for item in self.edges if group.id not in (item.from_id, item.to_id)]
        for kid in sorted(kids, key=lambda item: item.lane):
            kid.lane = self.free_lane(kid, kid.lane)
        self.fit_groups()
        return kids

    def move_into(self, node: TimelineNode, group: TimelineNode | None, lane: int = 0) -> None:
        """Moves a box (with what it holds) into a group, or onto the timeline itself for None."""
        if group is not None and (group is node or node in self.ancestors(group)):
            raise ValueError("a box can't go into itself")
        node.parent_id = group.id if group is not None else None
        node.lane = self.free_lane(node, lane)
        self.fit_groups()

    def move_out(self, node: TimelineNode) -> None:
        """Out of its group, next to the group (one level up)."""
        parent = self.node(node.parent_id)
        if parent is None:
            return
        self.move_into(node, self.node(parent.parent_id), parent.lane + node.lane)

    def _repair_groups(self) -> None:
        """Boxes of a group that isn't there, or in a loop of groups, go on the timeline itself."""
        by_id = {node.id: node for node in self.nodes}
        for node in self.nodes:
            seen, parent_id = {node.id}, node.parent_id
            while parent_id is not None:
                if parent_id in seen or parent_id not in by_id:
                    node.parent_id = None
                    break
                seen.add(parent_id)
                parent_id = by_id[parent_id].parent_id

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
        for node in self.children(None):
            if node.lane >= lane:
                node.lane += 1
        if lane < len(self.lane_names):
            self.lane_names.insert(lane, "")

    def remove_lane(self, lane: int) -> None:
        """Removes an empty lane; the lanes below move up."""
        if any(node.lane == lane for node in self.children(None)):
            raise ValueError("lane has boxes")
        for node in self.children(None):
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
        for node in copy.nodes:
            node.parent_id = new_ids.get(node.parent_id)
        for edge in copy.edges:
            edge.id = new_id()
            edge.from_id, edge.to_id = new_ids.get(edge.from_id, ""), new_ids.get(edge.to_id, "")
        return copy

    def to_dict(self) -> dict:
        return to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Timeline:
        timeline = from_dict(cls, data, nested={"nodes": TimelineNode, "edges": TimelineEdge})
        timeline._repair_groups()
        timeline.fit_groups()
        return timeline
