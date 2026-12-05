"""Timeline graph: boxes placed in time (x) on lanes (y), joined by “leads to” arrows.

Boxes keep their time span: dragging moves them only between lanes; the time is changed in the form.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPalette,
    QPen,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsObject,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsSceneContextMenuEvent,
    QGraphicsSceneMouseEvent,
    QGraphicsView,
    QLineEdit,
    QMenu,
    QStyleOptionGraphicsItem,
    QWidget,
)

from birch.model.story import Story
from birch.model.timeline import Timeline, TimelineEdge, TimelineNode
from birch.ui.boards.entity_board import seed_color
from birch.ui.graph.items import EdgeLabel, arrow_head, palette_of
from birch.ui.graph.time_axis import span_label, tick_step, ticks, time_label

LANE_HEIGHT = 64
NODE_HEIGHT = 46
NODE_MIN_WIDTH = 3  # wider would overlap the next day's box when zoomed out
AXIS_HEIGHT = 34
DEFAULT_PIXELS_PER_UNIT = 80.0
MIN_PIXELS_PER_UNIT, MAX_PIXELS_PER_UNIT = 0.5, 600.0
EMPTY_TIMELINE_UNITS = 20
EXTRA_LANES = 2
LANE_LABEL_MIN_WIDTH, LANE_LABEL_MAX_WIDTH = 70, 180
BACKWARDS_COLOR = QColor("#d0453a")


class LaneNameEdit(QLineEdit):
    def __init__(self, graph: TimelineGraph, parent: QWidget) -> None:
        super().__init__(parent)
        self.graph = graph
        self.returnPressed.connect(lambda: graph.finish_lane_edit(keep=True))

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.graph.finish_lane_edit(keep=False)
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if self.graph.lane_editor is self:
            self.graph.finish_lane_edit(keep=True)


def overlaps(node: TimelineNode, other: TimelineNode) -> bool:
    return node.start < other.end and other.start < node.end


def free_lane(timeline: Timeline, node: TimelineNode, wanted: int) -> int:
    """The first lane from `wanted` down where node fits without covering another box."""
    lane = max(wanted, 0)
    while any(other is not node and other.lane == lane and overlaps(node, other) for other in timeline.nodes):
        lane += 1
    return lane


def node_span(timeline: Timeline, node: TimelineNode) -> str:
    return span_label(timeline, node.start, node.end) if node.timed else "No time"


def node_title(story: Story, node: TimelineNode) -> str:
    event = story.event(node.event_id)
    return node.title.strip() or (event.title.strip() if event else "") or "Untitled"


class TimelineNodeItem(QGraphicsObject):
    def __init__(self, graph: TimelineGraph, node: TimelineNode) -> None:
        super().__init__()
        self.graph = graph
        self.node = node
        self.connect_target = False
        self._connecting = False
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable
                      | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
                      | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setZValue(1)
        self.sync()

    def sync(self) -> None:
        """Places the item where its node says (time and lane)."""
        self.prepareGeometryChange()
        self.width = max((self.node.end - self.node.start) * self.graph.pixels_per_unit, NODE_MIN_WIDTH)
        self.setPos(self.graph.x_of(self.node.start), self.graph.y_of(self.node.lane))
        title = node_title(self.graph.story, self.node)
        self.setToolTip(f"{title}\n{node_span(self.graph.timeline, self.node)}\n"
                        "Drag to move it (moved sideways, its time is cleared) · Shift+drag to another box: "
                        "leads to · Delete removes it")
        self.update()

    def rect(self) -> QRectF:
        return QRectF(0, 0, self.width, NODE_HEIGHT)

    def boundingRect(self) -> QRectF:
        return self.rect().adjusted(-6, -6, 6, 6)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(self.rect(), 6, 6)
        return path

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        palette = palette_of(widget)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = seed_color(self.node.event_id or self.node.id)
        text_color = QColor("white")
        if self.isSelected() or self.connect_target:
            # filled with the highlight colour and ringed, so a selected box can't be missed
            highlight = palette.color(QPalette.ColorRole.Highlight)
            painter.setPen(QPen(highlight, 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(self.rect().adjusted(-4, -4, 4, 4), 9, 9)
            color = highlight
            text_color = palette.color(QPalette.ColorRole.HighlightedText)
        painter.setPen(QPen(color.darker(130), 1) if self.node.timed
                       else QPen(palette.color(QPalette.ColorRole.Text), 1.5, Qt.PenStyle.DashLine))  # no time
        painter.setBrush(color)
        painter.drawRoundedRect(self.rect(), 6, 6)
        if self.width < 24:
            return
        painter.setPen(text_color)
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        text_width = int(self.width - 12)
        title = metrics.elidedText(node_title(self.graph.story, self.node), Qt.TextElideMode.ElideRight, text_width)
        painter.drawText(QRectF(6, 4, text_width, metrics.height()), Qt.AlignmentFlag.AlignLeft, title)
        font.setBold(False)
        font.setPointSizeF(font.pointSizeF() * 0.85)
        painter.setFont(font)
        small = QFontMetrics(font)
        span = small.elidedText(node_span(self.graph.timeline, self.node),
                                Qt.TextElideMode.ElideRight, text_width)
        painter.drawText(QRectF(6, NODE_HEIGHT - small.height() - 5, text_width, small.height()),
                         Qt.AlignmentFlag.AlignLeft, span)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and not self.graph.syncing:
            return QPointF(value.x(), max(value.y(), self.graph.y_of(0)))  # never over the time axis
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.graph.node_item_moved(self)
        return super().itemChange(change, value)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if (event.button() == Qt.MouseButton.LeftButton and event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                and not self.graph.read_only):
            self._connecting = True
            self.graph.start_connecting(self, event.scenePos())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._connecting:
            self.graph.update_connecting(event.scenePos())
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._connecting:
            self._connecting = False
            self.graph.finish_connecting(event.scenePos())
            return
        super().mouseReleaseEvent(event)
        self.graph.node_item_released(self)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self.graph.edit_requested.emit(self.node)

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        self.graph.node_menu(self).exec(event.screenPos())


class GhostItem(QGraphicsObject):
    """A box of the variant being compared: dashed, behind, not editable."""

    def __init__(self, graph: TimelineGraph, node: TimelineNode, matched: bool) -> None:
        super().__init__()
        self.graph = graph
        self.node = node
        self.matched = matched  # the current variant has this box, elsewhere
        self.width = max((node.end - node.start) * graph.pixels_per_unit, NODE_MIN_WIDTH)
        self.setPos(graph.x_of(node.start), graph.y_of(node.lane))
        self.setZValue(2)  # an outline over the boxes, so it shows even where one covers it
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        where = "here it is elsewhere" if matched else "not in this variant"
        self.setToolTip(f"In “{graph.compare.name}”: {node_title(graph.story, node)} ({where})\n"
                        f"{span_label(graph.compare, node.start, node.end)}")

    def boundingRect(self) -> QRectF:
        return QRectF(-2, -2, self.width + 4, NODE_HEIGHT + 4)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        palette = palette_of(widget)
        color = palette.color(QPalette.ColorRole.Text) if self.matched else BACKWARDS_COLOR
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(color, 1.5, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(0, 0, self.width, NODE_HEIGHT), 6, 6)
        if self.width >= 24:
            painter.setPen(color)
            metrics = QFontMetrics(painter.font())
            title = metrics.elidedText(node_title(self.graph.story, self.node), Qt.TextElideMode.ElideRight,
                                       int(self.width - 12))
            painter.drawText(QRectF(6, NODE_HEIGHT - metrics.height() - 4, self.width - 12, metrics.height()),
                             Qt.AlignmentFlag.AlignLeft, title)


class TimelineEdgeItem(QGraphicsPathItem):
    """“Leads to”: from the end of one box to the start of another; red when it goes back in time."""

    empty_label = ""

    def __init__(self, graph: TimelineGraph, edge: TimelineEdge, source: TimelineNodeItem,
                 target: TimelineNodeItem) -> None:
        super().__init__()
        self.graph = graph
        self.edge = edge
        self.source = source
        self.target = target
        self.arrow = QPolygonF()
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.label = EdgeLabel(self)
        self.update_path()

    def goes_back(self) -> bool:
        source, target = self.source.node, self.target.node
        return source.timed and target.timed and target.start < source.start

    def label_text(self) -> str:
        return self.edge.label

    def commit_label(self, text: str) -> None:
        self.graph.rename_edge(self.edge, text)

    def show_menu(self, screen_position) -> None:
        self.graph.edge_menu(self).exec(screen_position)

    def description(self) -> str:
        text = f"{node_title(self.graph.story, self.source.node)} leads to {node_title(self.graph.story, self.target.node)}"
        if self.goes_back():
            text += "\nIt goes back in time: the second box starts earlier."
        return text

    def update_path(self) -> None:
        source_rect = self.source.sceneBoundingRect().adjusted(3, 3, -3, -3)
        target_rect = self.target.sceneBoundingRect().adjusted(3, 3, -3, -3)
        start = QPointF(source_rect.right(), source_rect.center().y())
        end = QPointF(target_rect.left(), target_rect.center().y())
        bend = max(abs(end.x() - start.x()) / 2, 12)  # small for close boxes, or the curve loops
        path = QPainterPath(start)
        path.cubicTo(start + QPointF(bend, 0), end - QPointF(bend, 0), end)
        self.prepareGeometryChange()
        self.setPath(path)
        self.arrow = arrow_head(end, QLineF(end - QPointF(10, 0), end).angle())
        self.place_label()

    def place_label(self) -> None:
        self.label.show_kind() if not self.label.is_editing() else None
        center = self.path().pointAtPercent(0.5)
        bounds = self.label.boundingRect()
        self.label.setPos(center - QPointF(bounds.width() / 2, bounds.height() / 2))

    def boundingRect(self) -> QRectF:
        return super().boundingRect().united(self.arrow.boundingRect()).adjusted(-4, -4, 4, 4)

    def shape(self) -> QPainterPath:
        stroker = QPainterPathStroker()
        stroker.setWidth(12)
        return stroker.createStroke(self.path())

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        palette = palette_of(widget)
        if self.isSelected():
            color = palette.color(QPalette.ColorRole.Highlight)
        elif self.goes_back():
            color = BACKWARDS_COLOR
        else:
            color = palette.color(QPalette.ColorRole.Text)
            color.setAlphaF(0.6)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(color, 2.5 if self.isSelected() else 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self.path())
        painter.setBrush(QBrush(color))
        painter.drawPolygon(self.arrow)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self.label.start_editing()

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        self.show_menu(event.screenPos())


class TimelineGraph(QGraphicsView):
    """Edits go straight into the timeline; `changed` says it was edited here."""

    changed = Signal()
    node_selected = Signal(object)  # TimelineNode or None
    edit_requested = Signal(object)  # double-clicked TimelineNode
    open_requested = Signal(str)  # an event id
    message = Signal(str)
    rebuilt = Signal()  # boxes or zoom changed: what the buttons can do may have changed

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.story = Story()
        self.timeline = Timeline()
        self.compare: Timeline | None = None
        self.read_only = False
        self.pixels_per_unit = DEFAULT_PIXELS_PER_UNIT
        self.items: dict[str, TimelineNodeItem] = {}
        self.edge_items: list[TimelineEdgeItem] = []
        self.syncing = False
        self._connect_source: TimelineNodeItem | None = None
        self._connect_line: QGraphicsLineItem | None = None
        self._connect_target: TimelineNodeItem | None = None
        self._before_drag: dict[str, tuple[float, float, int, bool]] = {}  # start, end, lane, timed
        self.lane_editor: QLineEdit | None = None
        self._edited_lane = -1
        self.setScene(QGraphicsScene(self))
        self.scene().selectionChanged.connect(self._selection_changed)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)  # the axis is pinned
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

    # --- coordinates ----------------------------------------------------------

    def x_of(self, time: float) -> float:
        return time * self.pixels_per_unit

    def time_at(self, x: float) -> float:
        return x / self.pixels_per_unit

    def y_of(self, lane: int) -> float:
        return lane * LANE_HEIGHT + (LANE_HEIGHT - NODE_HEIGHT) / 2

    def lane_at(self, y: float) -> int:
        return max(0, math.floor(y / LANE_HEIGHT))

    def lane_count(self) -> int:
        nodes = self.timeline.nodes + (self.compare.nodes if self.compare else [])
        return max([node.lane for node in nodes] + [len(self.timeline.lane_names) - 1], default=0) + 1

    def lane_label_width(self) -> int:
        """Width of the lane names column at the left of the view."""
        metrics = QFontMetrics(self.font())
        widest = max((metrics.horizontalAdvance(name) for name in self.timeline.lane_names), default=0)
        widest = max(widest, metrics.horizontalAdvance(self.lane_placeholder(99)))
        return min(max(widest + 16, LANE_LABEL_MIN_WIDTH), LANE_LABEL_MAX_WIDTH)

    @staticmethod
    def lane_placeholder(lane: int) -> str:
        return f"lane {lane + 1}"

    def lane_at_view_point(self, point) -> int | None:
        """The lane whose name is under a viewport point, or None outside the names column."""
        if point.x() > self.lane_label_width():
            return None
        return self.lane_at(self.mapToScene(point).y())

    # --- building ---------------------------------------------------------------

    def show_timeline(self, story: Story, timeline: Timeline, compare: Timeline | None = None) -> None:
        self.story = story
        self.timeline = timeline
        self.compare = compare if compare is not timeline else None
        self.rebuild()

    def rebuild(self) -> None:
        for edge_item in self.edge_items:
            edge_item.label.finish_editing(keep=True)
        selected = {node.id for node in self.selected_nodes()}
        self.syncing = True
        self.scene().blockSignals(True)
        self.scene().clear()
        self.scene().blockSignals(False)
        self.items = {}
        self.edge_items = []
        self._connect_line = None
        if self.compare is not None:
            for node, matched in self.compare_differences():
                self.scene().addItem(GhostItem(self, node, matched))
        for node in self.timeline.nodes:
            item = TimelineNodeItem(self, node)
            item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, not self.read_only)
            self.scene().addItem(item)
            self.items[node.id] = item
        for edge in self.timeline.edges:
            source, target = self.items.get(edge.from_id), self.items.get(edge.to_id)
            if source is not None and target is not None and source is not target:
                edge_item = TimelineEdgeItem(self, edge, source, target)
                self.scene().addItem(edge_item)
                self.edge_items.append(edge_item)
        self.syncing = False
        self._update_scene_rect()
        kept = [self.items[key] for key in selected if key in self.items]
        self.scene().blockSignals(True)
        for item in kept:
            item.setSelected(True)
        self.scene().blockSignals(False)
        self.node_selected.emit(self.selected_node())
        self.rebuilt.emit()

    def node_key(self, node: TimelineNode) -> str:
        """What makes boxes of two variants “the same”: the event, else the title."""
        return node.event_id or node_title(self.story, node)

    def compare_differences(self) -> list[tuple[TimelineNode, bool]]:
        """Boxes of the compared variant that differ: (box, whether this variant has it somewhere else)."""
        if self.compare is None:
            return []
        current: dict[str, list[TimelineNode]] = {}
        for node in self.timeline.nodes:
            current.setdefault(self.node_key(node), []).append(node)
        differences = []
        for node in self.compare.nodes:
            same = current.get(self.node_key(node), [])
            if not any((other.start, other.end, other.lane) == (node.start, node.end, node.lane) for other in same):
                differences.append((node, bool(same)))
        return differences

    def _update_scene_rect(self) -> None:
        nodes = self.timeline.nodes + (self.compare.nodes if self.compare else [])
        first = min((node.start for node in nodes), default=1) - 2
        last = max((node.end for node in nodes), default=1 + EMPTY_TIMELINE_UNITS) + 3
        last = max(last, first + EMPTY_TIMELINE_UNITS)
        lanes = self.lane_count() + EXTRA_LANES
        left = self.x_of(first) - self.lane_label_width()  # room for the lane names over it
        self.setSceneRect(QRectF(left, 0, self.x_of(last) - left, lanes * LANE_HEIGHT + AXIS_HEIGHT))

    def sync_node(self, node: TimelineNode) -> None:
        """Redraws one box and its arrows after its fields changed."""
        item = self.items.get(node.id)
        if item is None:
            return
        self.syncing = True
        item.sync()
        self.syncing = False
        for edge_item in self.edge_items:
            edge_item.update_path()
            edge_item.update()
        self._update_scene_rect()
        self.viewport().update()

    def selected_nodes(self) -> list[TimelineNode]:
        """The selected boxes, in the timeline's order."""
        selected = {item.node.id for item in self.scene().selectedItems() if isinstance(item, TimelineNodeItem)}
        return [node for node in self.timeline.nodes if node.id in selected]

    def selected_node(self) -> TimelineNode | None:
        """The selected box when exactly one is selected (the form edits one box at a time)."""
        nodes = self.selected_nodes()
        return nodes[0] if len(nodes) == 1 else None

    def select_node(self, node_id: str | None) -> None:
        self.scene().clearSelection()
        item = self.items.get(node_id)
        if item is not None:
            item.setSelected(True)
            self.ensureVisible(item, self.lane_label_width() + 40, 40)  # not under the lane names

    def _selection_changed(self) -> None:
        self.node_selected.emit(self.selected_node())

    # --- adding and moving ------------------------------------------------------------

    def add_node(self, start: float, lane: int, title: str = "") -> TimelineNode:
        if self.read_only:
            return None
        node = TimelineNode(title=title, start=start, end=start + 1, lane=lane)
        node.lane = free_lane(self.timeline, node, lane)
        self.timeline.nodes.append(node)
        self.rebuild()
        self.select_node(node.id)
        self.changed.emit()
        return node

    def add_node_in_view(self) -> TimelineNode:
        center = self.mapToScene(self.viewport().rect().center())
        return self.add_node(math.floor(self.time_at(center.x())), 0)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        lane = self.lane_at_view_point(event.position().toPoint())
        if lane is not None:
            self.edit_lane_name(lane)
            return
        if self.itemAt(event.position().toPoint()) is None and not self.read_only:
            point = self.mapToScene(event.position().toPoint())
            node = self.add_node(math.floor(self.time_at(point.x())), self.lane_at(point.y()))
            self.edit_requested.emit(node)
            return
        super().mouseDoubleClickEvent(event)

    def node_item_moved(self, item: TimelineNodeItem) -> None:
        if self.syncing:
            return
        node = item.node
        self._before_drag.setdefault(node.id, (node.start, node.end, node.lane, node.timed))
        for edge_item in self.edge_items:
            if edge_item.source is item or edge_item.target is item:
                edge_item.update_path()

    def node_item_released(self, item: TimelineNodeItem) -> None:
        """Boxes dropped (the dragged one and the selected ones that moved with it) settle on their lanes.

        Moved sideways, a box stays where it was dropped but loses its time. If any of them would
        cover another box, they all go back, so the group keeps its shape.
        """
        items = [item] + [other for other in self.scene().selectedItems()
                          if isinstance(other, TimelineNodeItem) and other is not item]
        before = {moved.node.id: self._before_drag.pop(moved.node.id, None) for moved in items}
        before = {key: state for key, state in before.items() if state is not None}
        moved_items = [moved for moved in items if moved.node.id in before]
        for moved in moved_items:
            node = moved.node
            if abs(moved.pos().x() - self.x_of(node.start)) >= 1:
                length = node.end - node.start
                node.start = round(self.time_at(moved.pos().x()), 2)
                node.end = node.start + length
                node.timed = False
            node.lane = self.lane_at(moved.pos().y() + NODE_HEIGHT / 2)
        if any(other is not moved.node and other.lane == moved.node.lane and overlaps(moved.node, other)
               for moved in moved_items for other in self.timeline.nodes):
            many = len(moved_items) > 1
            self.message.emit(f"Another box is there; {'these go' if many else 'this one goes'} back where "
                              f"{'they were' if many else 'it was'}.")
            for moved in moved_items:
                node = moved.node
                node.start, node.end, node.lane, node.timed = before[node.id]
        for moved in moved_items:
            self.sync_node(moved.node)
        if any((moved.node.start, moved.node.end, moved.node.lane, moved.node.timed) != before[moved.node.id]
               for moved in moved_items):
            self.changed.emit()
            self.node_selected.emit(self.selected_node())  # the form shows the cleared time

    def set_span(self, node: TimelineNode, start: float, end: float) -> None:
        """Changes a box's time; it moves to a free lane if it would cover another box."""
        if self.read_only:
            return None
        node.start, node.end = start, max(end, start + 0.01)
        node.timed = True
        lane = free_lane(self.timeline, node, node.lane)
        if lane != node.lane:
            node.lane = lane
            self.message.emit("The box moved down a lane: another box is there at that time.")
        self.sync_node(node)
        self.changed.emit()

    def delete_node(self, node: TimelineNode) -> None:
        self.delete_nodes([node])

    def delete_nodes(self, nodes: list[TimelineNode]) -> None:
        if self.read_only or not nodes:
            return None
        for node in nodes:
            self.timeline.remove_node(node.id)
        self.rebuild()
        self.changed.emit()

    def keyPressEvent(self, event) -> None:
        nodes = self.selected_nodes()
        if event.key() == Qt.Key.Key_Delete and nodes and not self.read_only:
            self.delete_nodes(nodes)
            event.accept()
            return
        super().keyPressEvent(event)

    # --- lanes ----------------------------------------------------------------------------

    def edit_lane_name(self, lane: int) -> QLineEdit:
        """Types a lane's name in place; Enter or leaving keeps it, Escape doesn't."""
        if self.read_only:
            return None
        self.finish_lane_edit(keep=True)
        top = self.mapFromScene(QPointF(0, lane * LANE_HEIGHT)).y()
        height = max(int(LANE_HEIGHT * self.transform().m22()), 24)
        editor = LaneNameEdit(self, self.viewport())
        editor.setText(self.timeline.lane_name(lane))
        editor.setPlaceholderText(self.lane_placeholder(lane))
        editor.setGeometry(0, top + (height - 28) // 2, LANE_LABEL_MAX_WIDTH, 28)
        editor.show()
        editor.setFocus()
        editor.selectAll()
        self.lane_editor, self._edited_lane = editor, lane
        return editor

    def finish_lane_edit(self, keep: bool) -> None:
        editor, lane = self.lane_editor, self._edited_lane
        if editor is None:
            return
        self.lane_editor, self._edited_lane = None, -1
        name = " ".join(editor.text().split())
        editor.hide()
        editor.deleteLater()
        if keep and name != self.timeline.lane_name(lane):
            self.timeline.set_lane_name(lane, name)
            self._update_scene_rect()
            self.viewport().update()
            self.changed.emit()

    def insert_lane(self, lane: int) -> None:
        if self.read_only:
            return None
        self.timeline.insert_lane(lane)
        self.rebuild()
        self.changed.emit()

    def remove_lane(self, lane: int) -> None:
        if self.read_only:
            return None
        self.timeline.remove_lane(lane)
        self.rebuild()
        self.changed.emit()

    def lane_menu(self, lane: int) -> QMenu:
        menu = QMenu(self)
        rename = menu.addAction("Name this lane…")
        rename.triggered.connect(lambda: self.edit_lane_name(lane))
        insert = menu.addAction("Insert a lane above")
        insert.triggered.connect(lambda: self.insert_lane(lane))
        remove = menu.addAction("Remove this lane")
        remove.setEnabled(not any(node.lane == lane for node in self.timeline.nodes))
        remove.setToolTip("Only an empty lane can be removed")
        remove.triggered.connect(lambda: self.remove_lane(lane))
        for action in (rename, insert, remove):
            action.setEnabled(action.isEnabled() and not self.read_only)
        return menu

    def contextMenuEvent(self, event) -> None:
        lane = self.lane_at_view_point(event.pos())
        if lane is not None:
            self.lane_menu(lane).exec(event.globalPos())
            return
        super().contextMenuEvent(event)

    # --- connecting ---------------------------------------------------------------------

    def start_connecting(self, source: TimelineNodeItem, scene_position: QPointF) -> None:
        self._connect_source = source
        color = palette_of(self).color(QPalette.ColorRole.Highlight)
        start = source.sceneBoundingRect().center()
        self._connect_line = self.scene().addLine(QLineF(start, scene_position), QPen(color, 2, Qt.PenStyle.DashLine))
        self._connect_line.setZValue(3)

    def item_at(self, scene_position: QPointF) -> TimelineNodeItem | None:
        return next((item for item in self.scene().items(scene_position) if isinstance(item, TimelineNodeItem)),
                    None)

    def update_connecting(self, scene_position: QPointF) -> None:
        if self._connect_line is None:
            return
        self._connect_line.setLine(QLineF(self._connect_source.sceneBoundingRect().center(), scene_position))
        target = self.item_at(scene_position)
        target = None if target is self._connect_source else target
        if target is not self._connect_target:
            for item in (self._connect_target, target):
                if item is not None:
                    item.connect_target = item is target
                    item.update()
            self._connect_target = target

    def finish_connecting(self, scene_position: QPointF) -> TimelineEdge | None:
        source, target = self._connect_source, self.item_at(scene_position)
        if self._connect_line is not None:
            self.scene().removeItem(self._connect_line)
            self._connect_line = None
        if self._connect_target is not None:
            self._connect_target.connect_target = False
            self._connect_target.update()
        self._connect_source = self._connect_target = None
        if source is None or target is None or target is source:
            return None
        return self.connect_nodes(source.node, target.node)

    def connect_nodes(self, source: TimelineNode, target: TimelineNode) -> TimelineEdge:
        if self.read_only:
            return None
        existing = next((edge for edge in self.timeline.edges
                         if (edge.from_id, edge.to_id) == (source.id, target.id)), None)
        if existing is not None:
            return existing
        edge = TimelineEdge(from_id=source.id, to_id=target.id)
        self.timeline.edges.append(edge)
        self.rebuild()
        self.changed.emit()
        if source.timed and target.timed and target.start < source.start:
            self.message.emit("Note: this arrow goes back in time (shown in red).")
        return edge

    def rename_edge(self, edge: TimelineEdge, label: str) -> None:
        if self.read_only:
            return None
        if label != edge.label:
            edge.label = label
            self.changed.emit()
        for edge_item in self.edge_items:
            if edge_item.edge is edge:
                edge_item.place_label()

    def delete_edge(self, edge: TimelineEdge) -> None:
        if self.read_only:
            return None
        self.timeline.edges = [item for item in self.timeline.edges if item is not edge]
        self.rebuild()
        self.changed.emit()

    # --- menus -------------------------------------------------------------------------------

    def node_menu(self, item: TimelineNodeItem) -> QMenu:
        menu = QMenu(self)
        node = item.node
        edit = menu.addAction("Edit")
        edit.triggered.connect(lambda: self.edit_requested.emit(node))
        open_event = menu.addAction("Open event card")
        open_event.setEnabled(self.story.event(node.event_id) is not None)
        open_event.triggered.connect(lambda: self.open_requested.emit(node.event_id))
        leads_to = menu.addMenu("Leads to")
        others = sorted((other for other in self.timeline.nodes if other is not node), key=lambda other: other.start)
        leads_to.setEnabled(bool(others))
        for other in others:
            when = time_label(self.timeline, other.start) if other.timed else "no time"
            action = leads_to.addAction(f"{node_title(self.story, other)} ({when})")
            action.triggered.connect(lambda _checked=False, target=other: self.connect_nodes(node, target))
        menu.addSeparator()
        selected = self.selected_nodes()
        doomed = selected if node in selected else [node]  # right-click on a selected box: all of them
        delete = menu.addAction("Delete box" if len(doomed) == 1 else f"Delete {len(doomed)} boxes")
        delete.triggered.connect(lambda: self.delete_nodes(doomed))
        for action in (leads_to.menuAction(), delete):
            action.setEnabled(action.isEnabled() and not self.read_only)
        return menu

    def edge_menu(self, edge_item: TimelineEdgeItem) -> QMenu:
        menu = QMenu(self)
        rename = menu.addAction("Label…")
        rename.triggered.connect(edge_item.label.start_editing)
        delete = menu.addAction("Delete arrow")
        delete.triggered.connect(lambda: self.delete_edge(edge_item.edge))
        for action in (rename, delete):
            action.setEnabled(not self.read_only)
        return menu

    # --- zoom and axis ---------------------------------------------------------------------

    def set_pixels_per_unit(self, value: float, anchor_x: float | None = None) -> None:
        """Zooms the time axis; the time under anchor_x (viewport pixels) stays where it is."""
        value = max(MIN_PIXELS_PER_UNIT, min(MAX_PIXELS_PER_UNIT, value))
        anchor_x = self.viewport().width() / 2 if anchor_x is None else anchor_x
        anchor_time = self.time_at(self.mapToScene(int(anchor_x), 0).x())
        center_y = self.mapToScene(self.viewport().rect().center()).y()
        self.pixels_per_unit = value
        self.rebuild()
        # centerOn, not the scroll bar: its range isn't updated to the new scene yet
        self.centerOn(self.x_of(anchor_time) - anchor_x + self.viewport().width() / 2, center_y)

    def zoom_by(self, steps: float, anchor_x: float | None = None) -> None:
        self.set_pixels_per_unit(self.pixels_per_unit * 1.25 ** steps, anchor_x)

    def fit(self) -> None:
        nodes = self.timeline.nodes
        if not nodes:
            self.set_pixels_per_unit(DEFAULT_PIXELS_PER_UNIT)
            return
        first, last = min(node.start for node in nodes), max(node.end for node in nodes)
        labels = self.lane_label_width()
        width = max(self.viewport().width() - labels - 60, 100)
        self.pixels_per_unit = max(MIN_PIXELS_PER_UNIT, min(MAX_PIXELS_PER_UNIT, width / max(last - first, 1)))
        self.rebuild()
        self.centerOn(self.x_of((first + last) / 2) - labels / 2, self.viewport().height() / 2)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_by(event.angleDelta().y() / 120, event.position().x())
            return
        super().wheelEvent(event)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        palette = palette_of(self)
        painter.fillRect(rect, palette.color(QPalette.ColorRole.Base))
        stripe = palette.color(QPalette.ColorRole.AlternateBase)
        first_lane = max(0, math.floor(rect.top() / LANE_HEIGHT))
        for lane in range(first_lane, math.ceil(rect.bottom() / LANE_HEIGHT) + 1):
            if lane % 2:
                painter.fillRect(QRectF(rect.left(), lane * LANE_HEIGHT, rect.width(), LANE_HEIGHT), stripe)
        grid = palette.color(QPalette.ColorRole.Mid)
        grid.setAlphaF(0.35)
        painter.setPen(QPen(grid, 0))
        step = self.tick_step()
        for time in ticks(self.time_at(rect.left()), self.time_at(rect.right()), step):
            painter.drawLine(QLineF(self.x_of(time), rect.top(), self.x_of(time), rect.bottom()))

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        """Lane names pinned to the left and the time axis pinned to the bottom of the view."""
        palette = palette_of(self)
        visible = self.mapToScene(self.viewport().rect()).boundingRect()
        self._draw_lane_names(painter, visible, palette)
        band = QRectF(visible.left(), visible.bottom() - AXIS_HEIGHT, visible.width(), AXIS_HEIGHT + 1)
        painter.fillRect(band, palette.color(QPalette.ColorRole.Window))
        painter.setPen(QPen(palette.color(QPalette.ColorRole.Mid), 0))
        painter.drawLine(QLineF(band.left(), band.top(), band.right(), band.top()))
        painter.setPen(palette.color(QPalette.ColorRole.Text))
        step = self.tick_step()
        metrics = QFontMetrics(painter.font())
        for time in ticks(self.time_at(visible.left()), self.time_at(visible.right()), step):
            x = self.x_of(time)
            painter.drawLine(QLineF(x, band.top(), x, band.top() + 6))
            label = time_label(self.timeline, time)
            width = metrics.horizontalAdvance(label)
            painter.drawText(QRectF(x - width / 2 - 2, band.top() + 8, width + 4, metrics.height()),
                             Qt.AlignmentFlag.AlignCenter, label)

    def set_read_only(self, read_only: bool) -> None:
        self.read_only = read_only
        self.rebuild()

    def tick_step(self) -> int:
        """Ticks far enough apart for their labels (calendar dates are wider than “Day 3”)."""
        metrics = QFontMetrics(self.font())
        sample = max((time_label(self.timeline, time) for time in (28, 210, 1000)), key=metrics.horizontalAdvance)
        return tick_step(self.pixels_per_unit, metrics.horizontalAdvance(sample) + 24)

    def _draw_lane_names(self, painter: QPainter, visible: QRectF, palette: QPalette) -> None:
        width = self.lane_label_width() / self.transform().m11()
        column = QRectF(visible.left(), visible.top(), width, visible.height())
        background = palette.color(QPalette.ColorRole.Window)
        background.setAlphaF(0.9)
        painter.fillRect(column, background)
        painter.setPen(QPen(palette.color(QPalette.ColorRole.Mid), 0))
        painter.drawLine(QLineF(column.right(), column.top(), column.right(), column.bottom()))
        metrics = QFontMetrics(painter.font())
        first = max(0, math.floor(visible.top() / LANE_HEIGHT))
        last = min(self.lane_count() + EXTRA_LANES, math.ceil(visible.bottom() / LANE_HEIGHT) + 1)
        for lane in range(first, last):
            name = self.timeline.lane_name(lane)
            color = palette.color(QPalette.ColorRole.Text if name else QPalette.ColorRole.PlaceholderText)
            painter.setPen(color)
            row = QRectF(column.left() + 6, lane * LANE_HEIGHT, width - 10, LANE_HEIGHT)
            text = metrics.elidedText(name or self.lane_placeholder(lane), Qt.TextElideMode.ElideRight,
                                      int(row.width()))
            painter.drawText(row, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        self.viewport().update()  # redraw the pinned axis
