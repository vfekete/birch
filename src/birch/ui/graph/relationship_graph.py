"""Relationships graph: characters as cards, relationships as labelled lines (arrows when one-way)."""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QLineF, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QBrush,
    QFocusEvent,
    QFontMetrics,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPalette,
    QPen,
    QPolygonF,
    QTextCursor,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsObject,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsSceneContextMenuEvent,
    QGraphicsSceneMouseEvent,
    QGraphicsSimpleTextItem,
    QGraphicsTextItem,
    QGraphicsView,
    QMenu,
    QStyle,
    QStyleOptionGraphicsItem,
    QWidget,
)

from birch.model.entities import Character, Relationship
from birch.model.story import Story
from birch.ui.boards.entity_board import Card, draw_picture
from birch.ui.boards.pictures import PixmapCache

POSITIONS_SETTING = "character_positions"
NODE_WIDTH = 160
NODE_HEIGHT = 52
NODE_PICTURE_SIDE = 36
PARALLEL_EDGE_SPACING = 34
ARROW_SIZE = 10
MIN_ZOOM, MAX_ZOOM = 0.15, 4.0
SCENE_MARGIN = 400
EDITING_MIN_WIDTH = 80


def palette_of(widget: QWidget | None) -> QPalette:
    return widget.palette() if widget is not None else QApplication.palette()


class CharacterNode(QGraphicsObject):
    """Draggable; Shift+drag draws a connection to another character."""

    def __init__(self, graph: RelationshipGraph, character: Character, card: Card) -> None:
        super().__init__()
        self.graph = graph
        self.character = character
        self.card = card
        self.connect_target = False  # highlighted while a connection is dragged onto it
        self._connecting = False
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable
                      | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
                      | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setZValue(1)
        self.setToolTip(f"{card.title or 'Unnamed'}\nDrag to move · Shift+drag to another character to connect"
                        " · double-click to open the card")

    def rect(self) -> QRectF:
        return QRectF(-NODE_WIDTH / 2, -NODE_HEIGHT / 2, NODE_WIDTH, NODE_HEIGHT)

    def boundingRect(self) -> QRectF:
        return self.rect().adjusted(-3, -3, 3, 3)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(self.rect(), 8, 8)
        return path

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        palette = palette_of(widget)
        highlighted = self.isSelected() or self.connect_target
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        border = palette.color(QPalette.ColorRole.Highlight) if highlighted else palette.color(QPalette.ColorRole.Mid)
        painter.setPen(QPen(border, 2.5 if highlighted else 1.2))
        painter.setBrush(palette.color(QPalette.ColorRole.Base))
        painter.drawRoundedRect(self.rect(), 8, 8)
        picture = QRect(int(-NODE_WIDTH / 2 + 8), int(-NODE_PICTURE_SIDE / 2), NODE_PICTURE_SIDE, NODE_PICTURE_SIDE)
        draw_picture(painter, picture, self.card)
        text_rect = QRectF(picture.right() + 8, -NODE_HEIGHT / 2, NODE_WIDTH / 2 - picture.right() - 16, NODE_HEIGHT)
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(palette.color(QPalette.ColorRole.Text))
        name = QFontMetrics(font).elidedText(self.card.title or "Unnamed", Qt.TextElideMode.ElideRight,
                                             int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, name)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.graph.node_moved(self)
        return super().itemChange(change, value)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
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
        self.graph.node_released(self)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self.graph.character_activated.emit(self.character.id)

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        self.graph.show_node_menu(self, event.screenPos())


class EdgeLabel(QGraphicsTextItem):
    """The relationship's kind; double-click to type a new one (Enter keeps it, Escape doesn't)."""

    def __init__(self, edge: RelationshipEdge) -> None:
        super().__init__(edge)
        self.edge = edge
        self._before_editing = ""
        self.setZValue(2)
        self.show_kind()

    def show_kind(self) -> None:
        kind = self.edge.relationship.kind
        self.setPlainText(kind or "?")
        self.setToolTip(self.edge.description() + "\nDouble-click to rename · right-click for more")

    def boundingRect(self) -> QRectF:
        bounds = super().boundingRect()
        if self.is_editing() and bounds.width() < EDITING_MIN_WIDTH:
            bounds.setWidth(EDITING_MIN_WIDTH)  # room to click and type into an empty label
        return bounds

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        palette = palette_of(widget)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        editing = self.textInteractionFlags() != Qt.TextInteractionFlag.NoTextInteraction
        border = palette.color(QPalette.ColorRole.Highlight) if editing or self.edge.isSelected() \
            else palette.color(QPalette.ColorRole.Mid)
        painter.setPen(QPen(border, 1))
        painter.setBrush(palette.color(QPalette.ColorRole.Window))
        painter.drawRoundedRect(self.boundingRect().adjusted(1, 1, -1, -1), 6, 6)
        self.setDefaultTextColor(palette.color(QPalette.ColorRole.Text))
        option.state &= ~(QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus)  # no dashed frame
        super().paint(painter, option, widget)

    def start_editing(self) -> None:
        self._before_editing = self.edge.relationship.kind
        self.setPlainText(self._before_editing)
        self.prepareGeometryChange()
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        cursor = self.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        self.setTextCursor(cursor)
        self.edge.place_label()

    def is_editing(self) -> bool:
        return self.textInteractionFlags() != Qt.TextInteractionFlag.NoTextInteraction

    def finish_editing(self, keep: bool) -> None:
        if not self.is_editing():
            return
        self.prepareGeometryChange()
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        cursor = self.textCursor()
        cursor.clearSelection()
        self.setTextCursor(cursor)
        kind = " ".join(self.toPlainText().split()) if keep else self._before_editing
        self.show_kind()
        self.edge.graph.rename_relationship(self.edge.relationship, kind)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.finish_editing(keep=True)
        elif event.key() == Qt.Key.Key_Escape:
            self.finish_editing(keep=False)
        else:
            super().keyPressEvent(event)
            self.edge.place_label()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.finish_editing(keep=True)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if not self.is_editing():
            self.start_editing()
        else:
            super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        if not self.is_editing():
            self.edge.graph.show_edge_menu(self.edge, event.screenPos())


class RelationshipEdge(QGraphicsPathItem):
    """A line between two nodes; curved when the same two characters have several relationships."""

    def __init__(self, graph: RelationshipGraph, relationship: Relationship, source: CharacterNode,
                 target: CharacterNode, offset: float) -> None:
        super().__init__()
        self.graph = graph
        self.relationship = relationship
        self.source = source
        self.target = target
        self.offset = offset  # sideways bend in pixels, signed
        self.arrow = QPolygonF()
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(0)
        self.label = EdgeLabel(self)
        self.update_path()

    def description(self) -> str:
        source, target = self.source.card.title or "Unnamed", self.target.card.title or "Unnamed"
        kind = self.relationship.kind or "related"
        if self.relationship.mutual:
            return f"{source} and {target}: {kind}"
        return f"{source} → {target}: {kind}"

    def update_path(self) -> None:
        start, end = self.source.pos(), self.target.pos()
        line = QLineF(start, end)
        normal = QPointF(-line.dy(), line.dx())
        length = math.hypot(normal.x(), normal.y()) or 1.0
        normal /= length
        middle = (start + end) / 2
        control = middle + normal * (2 * self.offset)  # the curve passes through middle + offset
        start_point = clip_to_node(start, control if self.offset else end)
        end_point = clip_to_node(end, control if self.offset else start)
        path = QPainterPath(start_point)
        if self.offset:
            path.quadTo(control, end_point)
        else:
            path.lineTo(end_point)
        self.arrow = QPolygonF()
        if not self.relationship.mutual and line.length() > 1:
            tip_direction = QLineF(control if self.offset else start_point, end_point)
            self.arrow = arrow_head(end_point, tip_direction.angle())
        self.prepareGeometryChange()
        self.setPath(path)
        self.place_label()

    def place_label(self) -> None:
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
        color = palette.color(QPalette.ColorRole.Highlight) if self.isSelected() \
            else palette.color(QPalette.ColorRole.Text)
        if not self.isSelected():
            color.setAlphaF(0.55)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(color, 2.5 if self.isSelected() else 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self.path())
        if not self.arrow.isEmpty():
            painter.setBrush(QBrush(color))
            painter.drawPolygon(self.arrow)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self.label.start_editing()

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        self.graph.show_edge_menu(self, event.screenPos())


def clip_to_node(center: QPointF, toward: QPointF) -> QPointF:
    """Where the line from a node's centre toward a point leaves the node's rectangle."""
    dx, dy = toward.x() - center.x(), toward.y() - center.y()
    if dx == 0 and dy == 0:
        return center
    scale = min((NODE_WIDTH / 2) / abs(dx) if dx else math.inf, (NODE_HEIGHT / 2) / abs(dy) if dy else math.inf)
    return QPointF(center.x() + dx * scale, center.y() + dy * scale)


def arrow_head(tip: QPointF, angle_degrees: float) -> QPolygonF:
    angle = math.radians(angle_degrees)
    back = QPointF(math.cos(angle), -math.sin(angle)) * ARROW_SIZE
    side = QPointF(math.sin(angle), math.cos(angle)) * (ARROW_SIZE / 2)
    return QPolygonF([tip, tip - back + side, tip - back - side])


def circle_positions(count: int) -> list[QPointF]:
    if count == 1:
        return [QPointF(0, 0)]
    radius = max(180.0, count * (NODE_WIDTH + 40) / (2 * math.pi))
    return [QPointF(radius * math.cos(2 * math.pi * index / count - math.pi / 2),
                    radius * math.sin(2 * math.pi * index / count - math.pi / 2)) for index in range(count)]


class RelationshipGraph(QGraphicsView):
    """Edits go straight into the story; `changed` says the story was edited here."""

    changed = Signal()
    relationships_changed = Signal()
    character_activated = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.story = Story()
        self.pixmaps = PixmapCache()
        self.card_for = lambda character: Card(title=character.name, color_seed=character.id)
        self.nodes: dict[str, CharacterNode] = {}
        self.edges: list[RelationshipEdge] = []
        self._rebuilding = False
        self._connect_source: CharacterNode | None = None
        self._connect_line: QGraphicsLineItem | None = None
        self._connect_target: CharacterNode | None = None
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.BoundingRectViewportUpdate)

    def set_story(self, story: Story) -> None:
        self.story = story
        self.pixmaps.clear()
        self.rebuild()
        self.fit()

    @property
    def positions(self) -> dict[str, list[float]]:
        positions = self.story.document_settings.get(POSITIONS_SETTING)
        if not isinstance(positions, dict):
            positions = self.story.document_settings[POSITIONS_SETTING] = {}
        return positions

    def rebuild(self) -> None:
        """Draws the story again; positions come from the story, new characters get a free spot."""
        for edge in self.edges:
            edge.label.finish_editing(keep=True)  # before its item is deleted
        self._rebuilding = True
        selected = [item.character.id for item in self.nodes.values() if item.isSelected()]
        scene = self.scene()
        scene.clear()
        self._connect_line = None
        self.nodes = {}
        self.edges = []
        self._place_new_characters()
        for character in self.story.characters:
            node = CharacterNode(self, character, self.card_for(character))
            x, y = self.positions[character.id]
            node.setPos(x, y)
            node.setSelected(character.id in selected)
            scene.addItem(node)
            self.nodes[character.id] = node
        pair_counts: dict[frozenset, int] = {}
        for relationship in self.story.relationships:
            source, target = self.nodes.get(relationship.from_id), self.nodes.get(relationship.to_id)
            if source is None or target is None or source is target:
                continue
            pair = frozenset((relationship.from_id, relationship.to_id))
            index = pair_counts.get(pair, 0)
            pair_counts[pair] = index + 1
            # 0, +1, -1, +2, … spacings to the side; flipped for the reverse direction so they don't overlap
            bend = ((index + 1) // 2) * PARALLEL_EDGE_SPACING * (1 if index % 2 else -1)
            if relationship.from_id > relationship.to_id:
                bend = -bend
            edge = RelationshipEdge(self, relationship, source, target, bend)
            scene.addItem(edge)
            self.edges.append(edge)
        if not self.story.characters:
            hint = QGraphicsSimpleTextItem("No characters yet: add them in the Cards tab.")
            hint.setBrush(palette_of(self).color(QPalette.ColorRole.PlaceholderText))
            scene.addItem(hint)
            hint.setPos(-hint.boundingRect().width() / 2, 0)
        self._update_scene_rect()
        self._rebuilding = False

    def _place_new_characters(self) -> None:
        positions = self.positions
        known = {key for key in positions if self.story.character(key)}
        for key in list(positions):
            if key not in known:
                del positions[key]  # deleted characters
        missing = [item for item in self.story.characters if item.id not in positions]
        if not missing:
            return
        if not known:
            for character, point in zip(missing, circle_positions(len(missing))):
                positions[character.id] = [point.x(), point.y()]
            return
        bottom = max(positions[key][1] for key in known) + NODE_HEIGHT * 2
        left = min(positions[key][0] for key in known)
        for index, character in enumerate(missing):
            positions[character.id] = [left + index * (NODE_WIDTH + 30), bottom]

    def arrange_in_circle(self) -> None:
        for character, point in zip(self.story.characters, circle_positions(len(self.story.characters))):
            self.positions[character.id] = [point.x(), point.y()]
        self.rebuild()
        self.fit()
        if self.story.characters:
            self.changed.emit()

    def fit(self) -> None:
        bounds = self.scene().itemsBoundingRect()
        if bounds.isEmpty():
            return
        self.resetTransform()
        self.fitInView(bounds.adjusted(-40, -40, 40, 40), Qt.AspectRatioMode.KeepAspectRatio)
        if self.transform().m11() > 1.0:
            self.resetTransform()
            self.centerOn(bounds.center())

    def select_character(self, character_id: str | None) -> None:
        for key, node in self.nodes.items():
            node.setSelected(key == character_id)
        node = self.nodes.get(character_id)
        if node is not None:
            self.ensureVisible(node, 40, 40)

    def edge_for(self, relationship: Relationship) -> RelationshipEdge | None:
        return next((edge for edge in self.edges if edge.relationship is relationship), None)

    def _update_scene_rect(self) -> None:
        bounds = self.scene().itemsBoundingRect()
        self.setSceneRect(bounds.adjusted(-SCENE_MARGIN, -SCENE_MARGIN, SCENE_MARGIN, SCENE_MARGIN))

    # --- moving -------------------------------------------------------------

    def node_moved(self, node: CharacterNode) -> None:
        if self._rebuilding:
            return
        for edge in self.edges:
            if edge.source is node or edge.target is node:
                edge.update_path()

    def node_released(self, node: CharacterNode) -> None:
        stored = self.positions.get(node.character.id)
        position = [round(node.pos().x(), 1), round(node.pos().y(), 1)]
        if stored != position:
            moved = {node, *(item for item in self.scene().selectedItems() if isinstance(item, CharacterNode))}
            for item in moved:
                self.positions[item.character.id] = [round(item.pos().x(), 1), round(item.pos().y(), 1)]
            self._update_scene_rect()
            self.changed.emit()

    # --- connecting -------------------------------------------------------

    def start_connecting(self, source: CharacterNode, scene_position: QPointF) -> None:
        self._connect_source = source
        color = palette_of(self).color(QPalette.ColorRole.Highlight)
        self._connect_line = self.scene().addLine(QLineF(source.pos(), scene_position),
                                                  QPen(color, 2, Qt.PenStyle.DashLine))
        self._connect_line.setZValue(3)

    def node_at(self, scene_position: QPointF) -> CharacterNode | None:
        for item in self.scene().items(scene_position):
            if isinstance(item, CharacterNode):
                return item
        return None

    def update_connecting(self, scene_position: QPointF) -> None:
        if self._connect_line is None:
            return
        self._connect_line.setLine(QLineF(self._connect_source.pos(), scene_position))
        target = self.node_at(scene_position)
        if target is self._connect_source:
            target = None
        if target is not self._connect_target:
            for node in (self._connect_target, target):
                if node is not None:
                    node.connect_target = node is target
                    node.update()
            self._connect_target = target

    def finish_connecting(self, scene_position: QPointF) -> Relationship | None:
        source = self._connect_source
        target = self.node_at(scene_position)
        if self._connect_line is not None:
            self.scene().removeItem(self._connect_line)
            self._connect_line = None
        if self._connect_target is not None:
            self._connect_target.connect_target = False
            self._connect_target.update()
        self._connect_source = self._connect_target = None
        if source is None or target is None or target is source:
            return None
        return self.connect_characters(source.character.id, target.character.id)

    def connect_characters(self, from_id: str, to_id: str) -> Relationship:
        """Adds a relationship and lets the user type its kind on the graph."""
        relationship = Relationship(from_id=from_id, to_id=to_id)
        self.story.relationships.append(relationship)
        self.rebuild()
        self.relationships_changed.emit()
        self.changed.emit()
        edge = self.edge_for(relationship)
        if edge is not None:
            edge.label.start_editing()
        return relationship

    # --- editing relationships ----------------------------------------------

    def rename_relationship(self, relationship: Relationship, kind: str) -> None:
        if kind != relationship.kind:
            relationship.kind = kind
            edge = self.edge_for(relationship)
            if edge is not None:
                edge.label.show_kind()
                edge.place_label()
            self.relationships_changed.emit()
            self.changed.emit()

    def set_mutual(self, relationship: Relationship, mutual: bool) -> None:
        relationship.mutual = mutual
        self._relationships_edited()

    def reverse(self, relationship: Relationship) -> None:
        relationship.from_id, relationship.to_id = relationship.to_id, relationship.from_id
        self._relationships_edited()

    def delete_relationship(self, relationship: Relationship) -> None:
        self.story.relationships = [item for item in self.story.relationships if item is not relationship]
        self._relationships_edited()

    def _relationships_edited(self) -> None:
        self.rebuild()
        self.relationships_changed.emit()
        self.changed.emit()

    # --- menus ----------------------------------------------------------------

    def edge_menu(self, edge: RelationshipEdge) -> QMenu:
        relationship = edge.relationship
        menu = QMenu(self)
        rename = menu.addAction("Rename…")
        rename.triggered.connect(edge.label.start_editing)
        both = menu.addAction("Both ways")
        both.setCheckable(True)
        both.setChecked(relationship.mutual)
        both.toggled.connect(lambda checked: self.set_mutual(relationship, checked))
        reverse = menu.addAction("Reverse direction")
        reverse.setEnabled(not relationship.mutual)
        reverse.triggered.connect(lambda: self.reverse(relationship))
        menu.addSeparator()
        delete = menu.addAction("Delete relationship")
        delete.triggered.connect(lambda: self.delete_relationship(relationship))
        return menu

    def show_edge_menu(self, edge: RelationshipEdge, screen_position) -> None:
        self.scene().clearSelection()
        edge.setSelected(True)
        self.edge_menu(edge).exec(screen_position)

    def node_menu(self, node: CharacterNode) -> QMenu:
        menu = QMenu(self)
        open_card = menu.addAction("Open card")
        open_card.triggered.connect(lambda: self.character_activated.emit(node.character.id))
        connect = menu.addMenu("Connect to")
        others = [item for item in self.story.characters if item.id != node.character.id]
        connect.setEnabled(bool(others))
        for other in sorted(others, key=lambda item: item.name.casefold()):
            action = QAction(other.name or "Unnamed", connect)
            action.triggered.connect(lambda _checked=False, target=other.id:
                                     self.connect_characters(node.character.id, target))
            connect.addAction(action)
        return menu

    def show_node_menu(self, node: CharacterNode, screen_position) -> None:
        self.node_menu(node).exec(screen_position)

    # --- view -----------------------------------------------------------------

    def wheelEvent(self, event: QWheelEvent) -> None:
        steps = event.angleDelta().y() / 120
        if not steps:
            return super().wheelEvent(event)
        factor = 1.15 ** steps
        zoom = self.transform().m11()
        factor = max(MIN_ZOOM / zoom, min(MAX_ZOOM / zoom, factor))
        self.scale(factor, factor)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self.scene().update()
