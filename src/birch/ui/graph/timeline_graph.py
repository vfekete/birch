"""Timeline graph: boxes placed in time (x) on lanes (y), joined by “leads to” arrows.

A box moved sideways keeps its place but loses its time until one is typed in the form. A group
(a box holding boxes) lays out like a summary row of a Gantt chart: expanded, it is only a border
around its boxes, with ▾ and its title on the top edge, and its lanes push the lanes below down;
collapsed, it is one box. Dragging never changes what is in which group: a box dragged out of its
group's border stays in and the group grows; Ungroup takes it out. Lanes count within their group
and are as tall as what they hold (see Layout).
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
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
    QMessageBox,
    QStyleOptionGraphicsItem,
    QWidget,
)

from birch.model.story import Story
from birch.model.timeline import Timeline, TimelineEdge, TimelineNode, overlaps
from birch.ui.boards.entity_board import seed_color
from birch.ui.graph.items import EdgeLabel, arrow_head, palette_of
from birch.ui.graph.time_axis import span_label, tick_step, ticks, time_label
from birch.ui.tooltips import Menu, esc, kbd, note, tip, warning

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


GROUP_CHEVRON_WIDTH = 20
LANE_MARGIN = (LANE_HEIGHT - NODE_HEIGHT) / 2
GROUP_TAB = 24  # the strip along the top of an open group's border: ▾ and the title
GROUP_BOTTOM = 6  # room under an open group's last lane, so nested borders don't touch
GROUP_PADDING = 6  # how far the border stands out of the group's time span
DIMMED = 0.3  # boxes outside the selected group


def free_lane(timeline: Timeline, node: TimelineNode, wanted: int) -> int:
    """The first lane from `wanted` down where node fits without covering another box of its group."""
    return timeline.free_lane(node, wanted)


@dataclass
class Layout:
    """Where the visible boxes are, in scene pixels, and where the lanes of each group start."""

    tops: dict[str, float] = field(default_factory=dict)  # visible box id -> y of its top (open group: border)
    lane_tops: dict[str | None, list[float]] = field(default_factory=dict)  # group id (None: the timeline)
    # -> top of each of its lanes, then the bottom of the last one
    lane_pads: dict[str | None, list[float]] = field(default_factory=dict)  # room above a lane's boxes for
    # the title strips of open groups on that lane
    blocks: dict[str, float] = field(default_factory=dict)  # open group id -> height of its border
    depths: dict[str, int] = field(default_factory=dict)  # visible box id -> how many groups it is in
    height: float = 0

    def lane_in(self, container: str | None, y: float) -> int:
        """The lane of a group (None: the timeline itself) at a height; below its last lane: a new lane
        (on the timeline itself, one per LANE_HEIGHT)."""
        tops = self.lane_tops.get(container) or [0, LANE_HEIGHT]
        if y < tops[0]:
            return 0
        if y >= tops[-1]:
            return len(tops) - 1 + (int((y - tops[-1]) // LANE_HEIGHT) if container is None else 0)
        return bisect.bisect_right(tops, y) - 1

    def lane_top(self, container: str | None, lane: int) -> float:
        tops = self.lane_tops.get(container) or [0, LANE_HEIGHT]
        if lane < len(tops) - 1:
            return tops[lane]
        return tops[-1] + (lane - (len(tops) - 1)) * LANE_HEIGHT

    def box_y(self, container: str | None, lane: int) -> float:
        """Top of an ordinary box on a lane."""
        pads = self.lane_pads.get(container) or []
        return self.lane_top(container, lane) + (pads[lane] if lane < len(pads) else 0) + LANE_MARGIN


def make_layout(timeline: Timeline, min_lanes: int = 0, closed: set[str] = frozenset()) -> Layout:
    """`closed`: groups laid out as if collapsed (the ones being dragged)."""
    layout = Layout()
    kids: dict[str | None, list[TimelineNode]] = {}
    for node in timeline.nodes:
        kids.setdefault(node.parent_id, []).append(node)

    def place(container: str | None, top: float, depth: int) -> float:
        nodes = kids.get(container, [])
        count = max([node.lane for node in nodes] + [min_lanes - 1 if container is None else 0], default=0) + 1
        by_lane: dict[int, list[TimelineNode]] = {}
        for node in nodes:
            by_lane.setdefault(node.lane, []).append(node)
        tops, pads, y = [], [], top
        for lane in range(count):
            lane_nodes = by_lane.get(lane, [])
            opened = [node for node in lane_nodes
                      if node.id in kids and not node.collapsed and node.id not in closed]
            pad = GROUP_TAB if opened else 0
            tops.append(y)
            pads.append(pad)
            height = LANE_HEIGHT + pad
            for node in lane_nodes:
                layout.depths[node.id] = depth
                if node in opened:
                    border = pad + place(node.id, y + pad, depth + 1) + GROUP_BOTTOM
                    layout.tops[node.id] = y + 2
                    layout.blocks[node.id] = border - 2
                    height = max(height, border)
                else:
                    layout.tops[node.id] = y + pad + LANE_MARGIN
            y += height
        layout.lane_tops[container] = tops + [y]
        layout.lane_pads[container] = pads
        return y - top

    layout.height = place(None, 0, 0)
    return layout


def node_span(timeline: Timeline, node: TimelineNode) -> str:
    return span_label(timeline, node.start, node.end) if node.timed else "No time"


def boxes(count: int) -> str:
    return f"{count} box" if count == 1 else f"{count} boxes"


def node_title(story: Story, node: TimelineNode) -> str:
    event = story.event(node.event_id)
    return node.title.strip() or (event.title.strip() if event else "") or "Untitled"


class TimelineNodeItem(QGraphicsObject):
    """A box; an open group is drawn as the border around its boxes instead."""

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
        self.sync()

    @property
    def child_count(self) -> int:
        return len(self.graph.timeline.children(self.node.id))

    def is_group(self) -> bool:
        return self.child_count > 0

    def is_open(self) -> bool:
        return self.node.id in self.graph.layout.blocks

    def sync(self) -> None:
        """Places the item where its node says (time and lane)."""
        self.prepareGeometryChange()
        depth = self.graph.layout.depths.get(self.node.id, 0) / 100
        self.setZValue(0.2 + depth if self.is_open() else 1 + depth)  # a border behind arrows and boxes
        self.width = max((self.node.end - self.node.start) * self.graph.pixels_per_unit, NODE_MIN_WIDTH)
        self.setPos(self.graph.x_of(self.node.start), self.graph.box_y(self.node))
        title = esc(node_title(self.graph.story, self.node))
        span = esc(node_span(self.graph.timeline, self.node))
        if self.is_group():
            fold = "expand" if self.node.collapsed else "collapse"
            self.setToolTip(tip(title, f"<i>{span}</i>",
                                f"A group of {boxes(self.child_count)}; its time is the one of its boxes.",
                                f"{kbd('Click ▸/▾')} to {fold} it",
                                f"{kbd('Drag')} to move it to another lane, with its boxes",
                                f"{kbd('Shift+drag')} to another box: leads to",
                                f"{kbd('Double-click')} to edit · {kbd('right-click')} for more"))
        else:
            self.setToolTip(tip(title, f"<i>{span}</i>",
                                f"{kbd('Drag')} to move it; moved sideways, its time is cleared",
                                note("Dragged out of its group's border, it stays in and the group grows."),
                                f"{kbd('Shift+drag')} to another box: leads to",
                                f"{kbd('Double-click')} to edit · {kbd('Delete')} removes it · "
                                f"{kbd('right-click')} for more"))
        self.update()

    def rect(self) -> QRectF:
        if self.is_open():
            return QRectF(-GROUP_PADDING, 0, self.width + 2 * GROUP_PADDING, self.graph.layout.blocks[self.node.id])
        return QRectF(0, 0, self.width, NODE_HEIGHT)

    def tab_rect(self) -> QRectF:
        """An open group's title strip: where it is clicked, dragged and arrows start."""
        return QRectF(-GROUP_PADDING, 0, self.width + 2 * GROUP_PADDING, GROUP_TAB)

    def anchor_rect(self) -> QRectF:
        """The scene rectangle arrows start and end at."""
        return self.mapRectToScene(self.tab_rect() if self.is_open() else self.rect().adjusted(-3, -3, 3, 3))

    def boundingRect(self) -> QRectF:
        return self.rect().adjusted(-6, -6, 8, 8)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        if self.is_open():  # the strip and the border; inside it, the boxes and the empty space are clicked
            path.addRect(self.tab_rect())
            border = QPainterPath()
            border.addRoundedRect(self.rect(), 8, 8)
            stroker = QPainterPathStroker()
            stroker.setWidth(8)
            return path.united(stroker.createStroke(border))
        path.addRoundedRect(self.rect(), 6, 6)
        return path

    def chevron_rect(self) -> QRectF | None:
        """Where a group's ▸/▾ button is (None: not a group, or too narrow to show it)."""
        if self.is_open():
            return QRectF(-GROUP_PADDING + 3, 3, GROUP_CHEVRON_WIDTH - 2, GROUP_TAB - 6)
        if not self.is_group() or self.width < GROUP_CHEVRON_WIDTH + 4:
            return None
        return QRectF(0, 0, GROUP_CHEVRON_WIDTH, NODE_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        palette = palette_of(widget)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.is_open():
            self._paint_border(painter, palette)
            return
        color = self.graph.color_of(self.node)
        text_color = QColor("white")
        group = self.is_group()
        if group:  # collapsed: a stack, there is more inside
            for offset in (6, 3):
                painter.setPen(QPen(color.darker(150), 1))
                painter.setBrush(color.darker(115 + offset * 5))
                painter.drawRoundedRect(self.rect().translated(offset, offset), 6, 6)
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
        chevron = self.chevron_rect()
        left = 6
        if chevron is not None:
            self._draw_chevron(painter, chevron, text_color)
            left = GROUP_CHEVRON_WIDTH
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        text_width = int(self.width - left - 6)
        title = metrics.elidedText(node_title(self.graph.story, self.node), Qt.TextElideMode.ElideRight, text_width)
        painter.drawText(QRectF(left, 4, text_width, metrics.height()), Qt.AlignmentFlag.AlignLeft, title)
        font.setBold(False)
        font.setPointSizeF(font.pointSizeF() * 0.85)
        painter.setFont(font)
        small = QFontMetrics(font)
        span = node_span(self.graph.timeline, self.node)
        if group:
            span += f" · {boxes(self.child_count)}"
        span = small.elidedText(span, Qt.TextElideMode.ElideRight, text_width)
        painter.drawText(QRectF(left, NODE_HEIGHT - small.height() - 5, text_width, small.height()),
                         Qt.AlignmentFlag.AlignLeft, span)

    def _draw_chevron(self, painter: QPainter, rect: QRectF, color: QColor) -> None:
        font = painter.font()
        big = QFont(font)
        big.setPointSizeF(font.pointSizeF() * 1.4)
        painter.setFont(big)
        painter.setPen(color)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "▸" if self.node.collapsed else "▾")
        painter.setFont(font)

    def _paint_border(self, painter: QPainter, palette: QPalette) -> None:
        """An open group: no box of its own, only the border with a ▾ button and the title on it."""
        color = self.graph.group_color(self.node)
        selected = self.isSelected() or self.connect_target
        line = palette.color(QPalette.ColorRole.Highlight) if selected else color
        painter.setPen(QPen(line, 3 if selected else 1.5,
                            Qt.PenStyle.SolidLine if self.node.timed else Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(self.rect(), 8, 8)
        button = self.chevron_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(line)
        painter.drawRoundedRect(button, 4, 4)
        self._draw_chevron(painter, button, QColor("white") if not selected
                           else palette.color(QPalette.ColorRole.HighlightedText))
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        left = button.right() + 6
        room = self.rect().right() - left - 6
        title = node_title(self.graph.story, self.node)
        details = f"  {node_span(self.graph.timeline, self.node)} · {boxes(self.child_count)}"
        painter.setPen(line if selected else palette.color(QPalette.ColorRole.Text))
        shown = metrics.elidedText(title, Qt.TextElideMode.ElideRight, int(room))
        strip = QRectF(left, 0, room, GROUP_TAB)
        painter.drawText(strip, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, shown)
        used = metrics.horizontalAdvance(shown)
        font.setBold(False)
        font.setPointSizeF(font.pointSizeF() * 0.85)
        painter.setFont(font)
        small = QFontMetrics(font)
        if room - used > 40:
            painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(QRectF(left + used, 0, room - used, GROUP_TAB),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                             small.elidedText(details, Qt.TextElideMode.ElideRight, int(room - used)))

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and not self.graph.syncing:
            return QPointF(value.x(), max(value.y(), 0))  # never over the time axis
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.graph.node_item_moved(self)
        return super().itemChange(change, value)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        chevron = self.chevron_rect()
        if (event.button() == Qt.MouseButton.LeftButton and chevron is not None
                and chevron.contains(event.pos()) and not event.modifiers()):
            node, graph = self.node, self.graph
            QTimer.singleShot(0, lambda: graph.toggle_collapsed(node))  # rebuilds: not while in this item's event
            event.accept()
            return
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
        chevron = self.chevron_rect()
        if chevron is not None and chevron.contains(event.pos()):
            node, graph = self.node, self.graph
            QTimer.singleShot(0, lambda: graph.toggle_collapsed(node))  # a quick second click on ▸/▾ toggles back
            return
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
        self.setPos(graph.x_of(node.start), graph.compare_layout.tops.get(node.id, LANE_MARGIN))
        self.setZValue(2)  # an outline over the boxes, so it shows even where one covers it
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        where = "here it is elsewhere" if matched else warning("it is not in this variant")
        self.setToolTip(tip(esc(node_title(graph.story, node)), f"In “{esc(graph.compare.name)}”: {where}",
                            f"<i>{esc(span_label(graph.compare, node.start, node.end))}</i>"))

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
        """source and target are the boxes shown for the edge's ends: a collapsed group stands for its boxes."""
        super().__init__()
        self.graph = graph
        self.edge = edge
        self.source = source
        self.target = target
        self.arrow = QPolygonF()
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(0.5)  # over the groups' borders, under the boxes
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
        source_rect = self.source.anchor_rect()
        target_rect = self.target.anchor_rect()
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
        self.layout = Layout()
        self.compare_layout = Layout()
        self.syncing = False
        self._connect_source: TimelineNodeItem | None = None
        self._connect_line: QGraphicsLineItem | None = None
        self._connect_target: TimelineNodeItem | None = None
        self._before_drag: dict[str, tuple[float, float, int, bool]] = {}  # start, end, lane, timed
        self._drag_origins: dict[str, QPointF] = {}  # where the boxes in a dragged group were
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

    def y_of(self, lane: int, container: str | None = None) -> float:
        """Top of an ordinary box on a lane of a group (None: of the timeline itself)."""
        return self.layout.box_y(container, lane)

    def lane_at(self, y: float, container: str | None = None) -> int:
        """The lane of a group (None: the timeline itself) at a height of the scene."""
        return self.layout.lane_in(container, y)

    def box_y(self, node: TimelineNode) -> float:
        top = self.layout.tops.get(node.id)
        return top if top is not None else self.layout.box_y(node.parent_id, node.lane)

    def content_height(self) -> float:
        return max(self.layout.height, self.compare_layout.height if self.compare is not None else 0, LANE_HEIGHT)

    def group_color(self, group: TimelineNode) -> QColor:
        """The colour of a group's boxes (and of its border)."""
        return seed_color(group.event_id or group.id)

    def color_of(self, node: TimelineNode) -> QColor:
        """The boxes of a group share its colour."""
        parent = self.timeline.node(node.parent_id)
        return self.group_color(parent if parent is not None else node)

    def container_at(self, point: QPointF) -> TimelineNode | None:
        """The innermost open group whose border (under its title strip) holds a scene point."""
        found, depth = None, -1
        for group_id, height in self.layout.blocks.items():
            item = self.items.get(group_id)
            if item is None:
                continue
            top = self.layout.tops[group_id]
            left, right = self.x_of(item.node.start), self.x_of(item.node.start) + item.width
            inside = left - GROUP_PADDING <= point.x() <= right + GROUP_PADDING
            if inside and top + GROUP_TAB <= point.y() < top + height:
                level = self.layout.depths.get(group_id, 0)
                if level > depth:
                    found, depth = item.node, level
        return found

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
        self._drag_origins = {}
        self.timeline.fit_groups()
        self.layout = make_layout(self.timeline, len(self.timeline.lane_names))
        self.compare_layout = make_layout(self.compare) if self.compare is not None else Layout()
        if self.compare is not None:
            for node, matched in self.compare_differences():
                if node.id in self.compare_layout.tops:
                    self.scene().addItem(GhostItem(self, node, matched))
        for node in self.timeline.nodes:
            if node.id not in self.layout.tops:
                continue  # in a collapsed group
            item = TimelineNodeItem(self, node)
            item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, not self.read_only)
            self.scene().addItem(item)
            self.items[node.id] = item
        shown = set()
        for edge in self.timeline.edges:
            source, target = self.shown_item(edge.from_id), self.shown_item(edge.to_id)
            if source is None or target is None or source is target or (source, target) in shown:
                continue
            shown.add((source, target))  # several arrows out of a collapsed group: drawn once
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
        self.apply_focus()
        self.node_selected.emit(self.selected_node())
        self.rebuilt.emit()

    def shown_item(self, node_id: str) -> TimelineNodeItem | None:
        """The box shown for a box: itself, or the collapsed group it is hidden in."""
        node = self.timeline.node(node_id)
        if node is None:
            return None
        for candidate in [node] + self.timeline.ancestors(node):
            if candidate.id in self.items:
                return self.items[candidate.id]
        return None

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
        height = self.content_height() + EXTRA_LANES * LANE_HEIGHT
        left = self.x_of(first) - self.lane_label_width()  # room for the lane names over it
        self.setSceneRect(QRectF(left, 0, self.x_of(last) - left, height + AXIS_HEIGHT))

    def relayout(self) -> None:
        """Puts the boxes where the timeline now says, keeping the items (one may be handling its own
        mouse event). If boxes must appear or go, the scene is rebuilt once the event is over."""
        self.timeline.fit_groups()
        layout = make_layout(self.timeline, len(self.timeline.lane_names))
        opened = {key for key, item in self.items.items() if item.is_open()}
        if set(layout.tops) != set(self.items) or set(layout.blocks) != opened:
            self.layout = layout
            QTimer.singleShot(0, self.rebuild)
            return
        self.layout = layout
        self.syncing = True
        for item in self.items.values():
            item.sync()
        self.syncing = False
        for edge_item in self.edge_items:
            edge_item.update_path()
            edge_item.update()
        self._update_scene_rect()
        self.apply_focus()
        self.viewport().update()
        self.rebuilt.emit()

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
        node = self.timeline.node(node_id)
        if node is not None and node_id not in self.items:
            for group in self.timeline.ancestors(node):  # shown: the groups it is in open
                group.collapsed = False
            self.rebuild()
        self.scene().clearSelection()
        item = self.items.get(node_id)
        if item is not None:
            item.setSelected(True)
            self.ensureVisible(item, self.lane_label_width() + 40, 40)  # not under the lane names

    def _selection_changed(self) -> None:
        self.apply_focus()
        self.node_selected.emit(self.selected_node())

    def apply_focus(self) -> None:
        """With an open group selected, what isn't in it is dimmed."""
        group = self.selected_node()
        members = None
        if group is not None and group.id in self.layout.blocks:
            members = {group.id} | {node.id for node in self.timeline.descendants(group.id)}
        for key, item in self.items.items():
            item.setOpacity(1 if members is None or key in members else DIMMED)
        for edge_item in self.edge_items:
            inside = members is None or (edge_item.source.node.id in members and edge_item.target.node.id in members)
            edge_item.setOpacity(1 if inside else DIMMED)

    # --- adding and moving ------------------------------------------------------------

    def add_node(self, start: float, lane: int, title: str = "", parent: TimelineNode | None = None,
                 select: bool = True) -> TimelineNode:
        """A new box on a lane of the timeline, or of a group; `select`: it becomes the selection, else
        what was selected stays so (a group keeps taking new boxes)."""
        if self.read_only:
            return None
        node = TimelineNode(title=title, start=start, end=start + 1, lane=lane,
                            parent_id=parent.id if parent is not None else None)
        node.lane = free_lane(self.timeline, node, lane)
        self.timeline.nodes.append(node)
        if parent is not None:
            parent.collapsed = False
        self._settle_groups()
        self.rebuild()
        if select:
            self.select_node(node.id)
        elif node.id in self.items:
            self.ensureVisible(self.items[node.id], self.lane_label_width() + 40, 40)
        self.changed.emit()
        return node

    def add_inside(self, group: TimelineNode) -> TimelineNode:
        """A box in a group; an ordinary box becomes a group, its first box taking its whole time.
        The group stays selected, so more boxes can be added to it."""
        if self.read_only:
            return None
        first = not self.timeline.is_group(group)
        node = self.add_node(group.start, 0, parent=group, select=False)
        if first:
            node.end, node.timed = group.end, group.timed
            self.rebuild()
        self.select_node(group.id)
        return node

    def _settle_groups(self) -> None:
        """Groups span their boxes again; one that grew over another box moves down a lane."""
        if self.timeline.fit_groups():
            self.message.emit("A group grew over another box and moved down a lane.")

    def add_node_in_view(self) -> TimelineNode:
        """A box in the middle of the view; with a group selected, a box in that group.

        In a group it starts at the middle of the view when that is within the group's time,
        else where the group starts, so the group doesn't grow by surprise.
        """
        center = math.floor(self.time_at(self.mapToScene(self.viewport().rect().center()).x()))
        group = self.selected_node()
        if group is not None and self.timeline.is_group(group):
            start = center if group.start <= center < group.end else math.floor(group.start)
            return self.add_node(start, 0, parent=group, select=False)  # the group stays selected
        return self.add_node(center, 0)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        lane = self.lane_at_view_point(event.position().toPoint())
        if lane is not None:
            self.edit_lane_name(lane)
            return
        under = self.itemAt(event.position().toPoint())
        if under is None and not self.read_only:
            point = self.mapToScene(event.position().toPoint())
            group = self.container_at(point)  # in a group's area: a box of that group
            container = group.id if group is not None else None
            node = self.add_node(math.floor(self.time_at(point.x())), self.lane_at(point.y(), container),
                                 parent=group)
            self.edit_requested.emit(node)
            return
        super().mouseDoubleClickEvent(event)

    def node_item_moved(self, item: TimelineNodeItem) -> None:
        if self.syncing:
            return
        node = item.node
        self._before_drag.setdefault(node.id, (node.start, node.end, node.lane, node.timed))
        moved = [item]
        if item.is_open():  # a group carries its boxes along
            origin = self._drag_origins.setdefault(node.id, QPointF(self.x_of(node.start), self.box_y(node)))
            delta = item.pos() - origin
            self.syncing = True
            for inner in self.timeline.descendants(node.id):
                inner_item = self.items.get(inner.id)
                if inner_item is None:
                    continue
                start = self._drag_origins.setdefault(inner.id, QPointF(self.x_of(inner.start), self.box_y(inner)))
                inner_item.setPos(start + delta)
                moved.append(inner_item)
            self.syncing = False
        for edge_item in self.edge_items:
            if edge_item.source in moved or edge_item.target in moved:
                edge_item.update_path()

    def node_item_released(self, item: TimelineNodeItem) -> None:
        """Boxes dropped (the dragged one and the selected ones that moved with it) settle on their lanes.

        Each stays in its group: dropped past the group's border, the group grows (a new lane at
        its bottom, a longer time). Moved sideways, a box stays where it was dropped but loses its
        time; a group only changes lanes (its time is its boxes'). If any of them would cover
        another box, they all go back, so the selection keeps its shape.
        """
        items = [item] + [other for other in self.scene().selectedItems()
                          if isinstance(other, TimelineNodeItem) and other is not item]
        before = {moved.node.id: self._before_drag.pop(moved.node.id, None) for moved in items}
        before = {key: state for key, state in before.items() if state is not None}
        self._before_drag.clear()
        self._drag_origins.clear()
        moved_items = [moved for moved in items if moved.node.id in before]
        moved_ids = {moved.node.id for moved in moved_items}
        # a box moved along with its group stays where it is in the group
        moved_items = [moved for moved in moved_items
                       if not any(group.id in moved_ids for group in self.timeline.ancestors(moved.node))]
        if not moved_items:
            return
        # lanes as they are without the dragged groups' insides, so a group can go one lane down
        probe = make_layout(self.timeline, len(self.timeline.lane_names),
                            closed={moved.node.id for moved in moved_items if moved.is_open()})
        for moved in moved_items:
            node = moved.node
            if not self.timeline.is_group(node) and abs(moved.pos().x() - self.x_of(node.start)) >= 1:
                length = node.end - node.start
                node.start = round(self.time_at(moved.pos().x()), 2)
                node.end = node.start + length
                node.timed = False
            middle = GROUP_TAB / 2 if moved.is_open() else NODE_HEIGHT / 2
            node.lane = probe.lane_in(node.parent_id, moved.pos().y() + middle)
        if any(other is not moved.node and other.parent_id == moved.node.parent_id
               and other.lane == moved.node.lane and overlaps(moved.node, other)
               for moved in moved_items for other in self.timeline.nodes):
            many = len(moved_items) > 1
            self.message.emit(f"Another box is there; {'these go' if many else 'this one goes'} back where "
                              f"{'they were' if many else 'it was'}.")
            for moved in moved_items:
                node = moved.node
                node.start, node.end, node.lane, node.timed = before[node.id]
        self._settle_groups()
        self.relayout()
        if any((moved.node.start, moved.node.end, moved.node.lane, moved.node.timed) != before[moved.node.id]
               for moved in moved_items):
            self.changed.emit()
            self.node_selected.emit(self.selected_node())  # the form shows the cleared time

    def set_span(self, node: TimelineNode, start: float, end: float) -> None:
        """Changes a box's time; it moves to a free lane if it would cover another box."""
        if self.read_only:
            return None
        if self.timeline.is_group(node):
            return None  # a group's time is its boxes'
        node.start, node.end = start, max(end, start + 0.01)
        node.timed = True
        lane = free_lane(self.timeline, node, node.lane)
        moved = lane != node.lane
        if moved:
            node.lane = lane
            self.message.emit("The box moved down a lane: another box is there at that time.")
        if node.parent_id is not None or moved:
            self._settle_groups()
            self.rebuild()
        else:
            self.sync_node(node)
        self.changed.emit()

    def delete_node(self, node: TimelineNode) -> None:
        self.delete_nodes([node])

    def delete_nodes(self, nodes: list[TimelineNode]) -> None:
        """Deletes boxes with what they hold; asks first when that includes boxes in groups."""
        if self.read_only or not nodes:
            return None
        ids = {node.id for node in nodes}
        nodes = [node for node in nodes if not any(group.id in ids for group in self.timeline.ancestors(node))]
        inner = sum(len(self.timeline.descendants(node.id)) for node in nodes)
        if inner:
            what = (f"the group “{node_title(self.story, nodes[0])}”" if len(nodes) == 1
                    else f"these {boxes(len(nodes))}")
            answer = QMessageBox.question(self, "Delete group", f"Delete {what} and the {boxes(inner)} in it?\n"
                                          "To keep the boxes, use Ungroup instead.",
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                          QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return None
        for node in nodes:
            self.timeline.remove_node(node.id)
        self.timeline.fit_groups()
        self.rebuild()
        self.changed.emit()

    # --- groups -----------------------------------------------------------------------------

    def toggle_collapsed(self, node: TimelineNode) -> None:
        self.set_collapsed([node], not node.collapsed)

    def set_collapsed(self, nodes: list[TimelineNode], collapsed: bool) -> None:
        """Opening and closing groups is allowed when read-only too: it only changes the view."""
        nodes = [node for node in nodes if self.timeline.is_group(node) and node.collapsed != collapsed]
        if not nodes:
            return
        selected = {node.id for node in self.selected_nodes()}
        for node in nodes:
            node.collapsed = collapsed
        self.rebuild()
        if collapsed and selected and not any(key in self.items for key in selected):
            self.select_node(nodes[0].id)  # what was selected inside is hidden: the group is
        if not self.read_only:
            self.changed.emit()

    def set_all_collapsed(self, collapsed: bool) -> None:
        self.set_collapsed([node for node in self.timeline.nodes if self.timeline.is_group(node)], collapsed)

    def can_group(self, nodes: list[TimelineNode]) -> bool:
        return bool(nodes) and len({node.parent_id for node in nodes}) == 1

    def group_nodes(self, nodes: list[TimelineNode]) -> TimelineNode | None:
        """Puts boxes of one group (or of the timeline itself) in a new group and lets its title be typed."""
        if self.read_only or not self.can_group(nodes):
            return None
        group = self.timeline.group(nodes)
        self._settle_groups()
        self.rebuild()
        self.select_node(group.id)
        self.changed.emit()
        self.edit_requested.emit(group)
        return group

    def can_take_out(self, nodes: list[TimelineNode]) -> bool:
        return any(node.parent_id is not None for node in nodes)

    def take_out(self, nodes: list[TimelineNode]) -> None:
        """Ungroup: the boxes leave their groups, each going next to the group it was in."""
        if self.read_only:
            return None
        ids = {node.id for node in nodes}
        nodes = [node for node in nodes if node.parent_id is not None and node.parent_id not in ids]
        if not nodes:
            return None
        for node in nodes:
            self.timeline.move_out(node)
        self._settle_groups()
        self.rebuild()
        self.scene().clearSelection()
        for node in nodes:
            if node.id in self.items:
                self.items[node.id].setSelected(True)
        self.changed.emit()

    def dissolve_group(self, group: TimelineNode) -> None:
        """The group's boxes take its place; the group and its own arrows go."""
        if self.read_only or not self.timeline.is_group(group):
            return None
        arrows = sum(1 for edge in self.timeline.edges if group.id in (edge.from_id, edge.to_id))
        kids = self.timeline.ungroup(group)
        self._settle_groups()
        self.rebuild()
        self.scene().clearSelection()
        for kid in kids:
            if kid.id in self.items:
                self.items[kid.id].setSelected(True)
        if arrows:
            self.message.emit(f"The group's {'arrow is' if arrows == 1 else f'{arrows} arrows are'} gone with it.")
        self.changed.emit()

    def move_into(self, node: TimelineNode, group: TimelineNode) -> None:
        if self.read_only:
            return None
        self.timeline.move_into(node, group)
        group.collapsed = False
        self._settle_groups()
        self.rebuild()
        self.select_node(node.id)
        self.changed.emit()

    def move_out(self, node: TimelineNode) -> None:
        self.take_out([node])

    def visible_groups(self) -> list[TimelineNode]:
        return [node for node in self.timeline.nodes if self.timeline.is_group(node)]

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
        top = self.mapFromScene(QPointF(0, self.layout.lane_top(None, lane))).y()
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
        menu = Menu(self)
        rename = menu.add("Name this lane…", "Name the lane", "Type its name in place, e.g. a character or a place.",
                          f"{kbd('Enter')} keeps it · {kbd('Esc')} doesn't", slot=lambda: self.edit_lane_name(lane))
        insert = menu.add("Insert a lane above", "Insert a lane", "A new empty lane here;",
                          "this lane and the ones below move down.", slot=lambda: self.insert_lane(lane))
        empty = not any(node.lane == lane for node in self.timeline.children(None))
        remove = menu.add("Remove this lane", "Remove the lane", "The lanes below move up.",
                          "" if empty else warning("Only an empty lane can be removed."),
                          slot=lambda: self.remove_lane(lane), enabled=empty)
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
        menu = Menu(self)
        node = item.node
        menu.add("Edit", "Edit", "Its title, time, event, place and characters, in the form on the right.",
                 slot=lambda: self.edit_requested.emit(node))
        linked = self.story.event(node.event_id) is not None
        menu.add("Open event card", "Open the event", "Shows the linked event on the Events board.",
                 "" if linked else note("No event is linked to this box."),
                 slot=lambda: self.open_requested.emit(node.event_id), enabled=linked)
        leads_to = menu.addMenu("Leads to")
        leads_to.menuAction().setToolTip(tip("Leads to", "An arrow from this box to the one you pick.",
                                             f"{kbd('Shift+drag')} to a box does the same."))
        others = sorted((other for other in self.timeline.nodes if other is not node), key=lambda other: other.start)
        leads_to.setEnabled(bool(others))
        for other in others:
            when = time_label(self.timeline, other.start) if other.timed else "no time"
            action = leads_to.addAction(f"{node_title(self.story, other)} ({when})")
            action.setToolTip(tip("Leads to", f"An arrow to “{esc(node_title(self.story, other))}”."))
            action.triggered.connect(lambda _checked=False, target=other: self.connect_nodes(node, target))
        menu.addSeparator()
        selected = self.selected_nodes()
        chosen = selected if node in selected else [node]  # right-click on a selected box: all of them
        group = self.timeline.is_group(node)
        inside = menu.add("Add a box inside", "Add a box inside", "Break this box down: it becomes a group,",
                          "and the new box takes its whole time.",
                          slot=lambda: self.add_inside(node))
        if group:
            menu.add("Expand" if node.collapsed else "Collapse",
                     "Expand" if node.collapsed else "Collapse",
                     "Shows the boxes in the group." if node.collapsed else "Closes the group into one box.",
                     slot=lambda: self.toggle_collapsed(node))
        groupable = self.can_group(chosen)
        make_group = menu.add("Group" if len(chosen) == 1 else f"Group {len(chosen)} boxes", "Group",
                              "Puts " + ("this box" if len(chosen) == 1 else f"these {len(chosen)} boxes")
                              + " in a new group.",
                              "" if groupable else warning("Only boxes of the same group can be grouped together."),
                              slot=lambda: self.group_nodes(chosen), enabled=groupable)
        parent = self.timeline.node(node.parent_id)
        ungroup = menu.add(f"Ungroup: take out of “{node_title(self.story, parent)}”" if parent
                           else "Ungroup: take out of its group", "Ungroup",
                           "Takes the box out of its group; it goes next to the group." if parent
                           else note("This box isn't in a group."),
                           slot=lambda: self.take_out(chosen), enabled=self.can_take_out(chosen))
        move_into = menu.addMenu("Move into")
        move_into.menuAction().setToolTip(tip("Move into", "Puts the box into a group next to it.",
                                              note("Only groups at the same level are listed.")))
        targets = [other for other in self.timeline.children(node.parent_id)
                   if other is not node and self.timeline.is_group(other)]
        move_into.setEnabled(bool(targets))
        for target in targets:
            action = move_into.addAction(node_title(self.story, target))
            action.setToolTip(tip("Move into", f"Puts the box into “{esc(node_title(self.story, target))}”;",
                                  "the group grows to cover it."))
            action.triggered.connect(lambda _checked=False, target=target: self.move_into(node, target))
        dissolve = menu.add("Dissolve group (keep its boxes)", "Dissolve the group",
                            "Its boxes take its place; the group and its own arrows go.",
                            "" if group else note("This box isn't a group."),
                            slot=lambda: self.dissolve_group(node), enabled=group)
        menu.addSeparator()
        inner = sum(len(self.timeline.descendants(item.id)) for item in chosen)
        if len(chosen) == 1:
            text = f"Delete group and its {boxes(inner)}" if inner else "Delete box"
        else:
            text = f"Delete {len(chosen)} boxes" + (f" and {boxes(inner)} in them" if inner else "")
        delete = menu.add(text, "Delete", "Removes the box and its arrows from this variant.",
                          warning("Boxes in a group go with it (you are asked first).") if inner else "",
                          slot=lambda: self.delete_nodes(chosen))
        for action in (leads_to.menuAction(), inside, make_group, ungroup, move_into.menuAction(), dissolve, delete):
            action.setEnabled(action.isEnabled() and not self.read_only)
        return menu

    def edge_menu(self, edge_item: TimelineEdgeItem) -> QMenu:
        menu = Menu(self)
        rename = menu.add("Label…", "Label the arrow", "Type what leads from one to the other, e.g. “finds”.",
                          slot=edge_item.label.start_editing)
        delete = menu.add("Delete arrow", "Delete the arrow", "The two boxes stay.",
                          slot=lambda: self.delete_edge(edge_item.edge))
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
        for lane, top, rows in self.visible_lanes(rect):
            if lane % 2:  # a lane with an open group is as tall as the group
                painter.fillRect(QRectF(rect.left(), top, rect.width(), rows), stripe)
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
        for lane, top, _rows in self.visible_lanes(visible):
            name = self.timeline.lane_name(lane)
            color = palette.color(QPalette.ColorRole.Text if name else QPalette.ColorRole.PlaceholderText)
            painter.setPen(color)
            top = self.layout.box_y(None, lane) - LANE_MARGIN  # level with the lane's boxes
            row = QRectF(column.left() + 6, top, width - 10, LANE_HEIGHT)
            text = metrics.elidedText(name or self.lane_placeholder(lane), Qt.TextElideMode.ElideRight,
                                      int(row.width()))
            painter.drawText(row, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

    def visible_lanes(self, rect: QRectF) -> list[tuple[int, float, float]]:
        """(top lane, its top, its height) of the lanes a scene rectangle shows, with empty ones below."""
        tops = self.layout.lane_tops.get(None) or [0, LANE_HEIGHT]
        bottom = max(self.content_height(), tops[-1]) + EXTRA_LANES * LANE_HEIGHT
        while tops[-1] < bottom:
            tops = tops + [tops[-1] + LANE_HEIGHT]
        return [(lane, tops[lane], tops[lane + 1] - tops[lane]) for lane in range(len(tops) - 1)
                if tops[lane + 1] > rect.top() and tops[lane] <= rect.bottom()]

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        self.viewport().update()  # redraw the pinned axis
