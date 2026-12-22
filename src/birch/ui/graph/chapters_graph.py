"""Chapters graph: chapters in reading order on the left, events in timeline order on the right.

Lines that cross show where the story is told out of order (flashbacks, parallel threads).
"""

from __future__ import annotations

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPalette,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsObject,
    QGraphicsScene,
    QGraphicsSceneContextMenuEvent,
    QGraphicsSceneMouseEvent,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QMenu,
    QStyleOptionGraphicsItem,
    QWidget,
)

from birch.ui.tooltips import Menu, esc, kbd, tip, warning
from birch.model.entities import Event
from birch.model.story import Story
from birch.model.timeline import Timeline
from birch.ui.boards.entity_board import seed_color
from birch.ui.graph.items import palette_of
from birch.ui.theme import selected_fill
from birch.ui.graph.time_axis import time_label

BOX_WIDTH = 240
BOX_HEIGHT = 46
GAP = 12
EVENTS_X = BOX_WIDTH + 320  # room for the lines to cross visibly
MISSING_COLOR = QColor("#d0453a")
CHAPTER, EVENT, MISSING = "chapter", "event", "missing"
MIN_ZOOM = 0.05


def event_times(timeline: Timeline) -> dict[str, float]:
    """Earliest start of each event's boxes on the timeline."""
    times: dict[str, float] = {}
    for node in timeline.nodes:
        if node.event_id and node.timed:
            times[node.event_id] = min(times.get(node.event_id, node.start), node.start)
    return times


class Box(QGraphicsObject):
    def __init__(self, graph: ChaptersGraph, kind: str, key, title: str, subtitle: str, color_seed: str,
                 link_title: str = "") -> None:
        super().__init__()
        self.graph = graph
        self.kind = kind
        self.key = key  # chapter index, event id, or a missing chapter's title
        self.link_title = link_title  # the chapter title events store
        self.title = title
        self.subtitle = subtitle
        self.color_seed = color_seed
        self.connect_target = False
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(1)
        tips = {CHAPTER: (f"{kbd('Double-click')} to go to the chapter",
                          f"{kbd('Shift+drag')} to an event to link them"),
                EVENT: (f"{kbd('Double-click')} to open the event card",
                        f"{kbd('Shift+drag')} to a chapter to link them"),
                MISSING: (warning("No chapter has this title any more (renamed?)"),
                          f"{kbd('Right-click')} to link to another one")}
        self.setToolTip(tip(esc(title), f"<i>{esc(subtitle)}</i>" if subtitle else "", *tips[kind]))

    def boundingRect(self) -> QRectF:
        return QRectF(-3, -3, BOX_WIDTH + 6, BOX_HEIGHT + 6)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        palette = palette_of(widget)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, BOX_WIDTH, BOX_HEIGHT)
        highlighted = self.isSelected() or self.connect_target
        if self.kind == EVENT and highlighted:
            painter.setBrush(palette.color(QPalette.ColorRole.Highlight))
            text_color = palette.color(QPalette.ColorRole.HighlightedText)
        elif self.kind == EVENT:
            painter.setBrush(seed_color(self.color_seed))
            text_color = QColor("white")
        else:
            painter.setBrush(selected_fill(palette) if highlighted else palette.color(QPalette.ColorRole.Base))
            text_color = MISSING_COLOR if self.kind == MISSING else palette.color(QPalette.ColorRole.Text)
        if highlighted:
            painter.setPen(QPen(palette.color(QPalette.ColorRole.Highlight), 3))
        elif self.kind == MISSING:
            painter.setPen(QPen(MISSING_COLOR, 1.5, Qt.PenStyle.DashLine))
        else:
            painter.setPen(QPen(palette.color(QPalette.ColorRole.Mid), 1))
        painter.drawRoundedRect(rect, 6, 6)
        painter.setPen(text_color)
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        painter.drawText(QRectF(8, 4, BOX_WIDTH - 16, metrics.height()), Qt.AlignmentFlag.AlignLeft,
                         metrics.elidedText(self.title, Qt.TextElideMode.ElideRight, BOX_WIDTH - 16))
        font.setBold(False)
        font.setPointSizeF(font.pointSizeF() * 0.85)
        painter.setFont(font)
        small = QFontMetrics(font)
        painter.drawText(QRectF(8, BOX_HEIGHT - small.height() - 5, BOX_WIDTH - 16, small.height()),
                         Qt.AlignmentFlag.AlignLeft,
                         small.elidedText(self.subtitle, Qt.TextElideMode.ElideRight, BOX_WIDTH - 16))

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self.kind == CHAPTER:
            self.graph.chapter_activated.emit(self.key)
        elif self.kind == EVENT:
            self.graph.open_requested.emit(self.key)

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        menu = self.graph.box_menu(self)
        if menu is not None:
            menu.exec(event.screenPos())


class LinkItem(QGraphicsLineItem):
    def __init__(self, graph: ChaptersGraph, chapter: Box, event_box: Box) -> None:
        super().__init__(QLineF(chapter.pos() + QPointF(BOX_WIDTH, BOX_HEIGHT / 2),
                                event_box.pos() + QPointF(0, BOX_HEIGHT / 2)))
        self.graph = graph
        self.chapter = chapter
        self.event_box = event_box
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setToolTip(tip(f"“{esc(chapter.title)}” tells “{esc(event_box.title)}”",
                            f"{kbd('Right-click')} to remove the link"))

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        palette = palette_of(widget)
        if self.isSelected():
            color = palette.color(QPalette.ColorRole.Highlight)
        elif self.chapter.kind == MISSING:
            color = QColor(MISSING_COLOR)
        else:
            color = palette.color(QPalette.ColorRole.Text)
            color.setAlphaF(0.55)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(color, 2.5 if self.isSelected() else 1.5))
        painter.drawLine(self.line())

    def shape(self) -> QPainterPath:
        path = QPainterPath(self.line().p1())
        path.lineTo(self.line().p2())
        stroker = QPainterPathStroker()
        stroker.setWidth(10)
        return stroker.createStroke(path)

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        menu = Menu(self.graph)
        menu.add("Remove link", "Remove the link", f"“{esc(self.chapter.title)}” no longer tells this event.",
                 slot=lambda: self.graph.unlink(self.chapter.link_title, self.event_box.key),
                 enabled=not self.graph.read_only)
        menu.exec(event.screenPos())


class ChaptersGraph(QGraphicsView):
    changed = Signal()
    open_requested = Signal(str)  # event id
    chapter_activated = Signal(int)  # chapter index in the manuscript

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.story = Story()
        self.read_only = False
        self.timeline = Timeline()
        self.chapter_titles: list[str] = []
        self.chapter_boxes: list[Box] = []
        self.event_boxes: dict[str, Box] = {}
        self.links: list[LinkItem] = []
        self._connect_source: Box | None = None
        self._connect_line: QGraphicsLineItem | None = None
        self._connect_target: Box | None = None
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

    def show_story(self, story: Story, timeline: Timeline, chapter_titles: list[str]) -> None:
        self.story = story
        self.timeline = timeline
        self.chapter_titles = chapter_titles
        self.rebuild()

    def ordered_events(self) -> list[Event]:
        times = event_times(self.timeline)
        on_timeline = sorted((event for event in self.story.events if event.id in times),
                             key=lambda event: times[event.id])
        others = [event for event in self.story.events if event.id not in times]
        return on_timeline + others

    def rebuild(self) -> None:
        scene = self.scene()
        scene.clear()
        self._connect_line = None
        self.chapter_boxes, self.event_boxes, self.links = [], {}, []
        known = set(self.chapter_titles)
        missing = list(dict.fromkeys(title for event in self.story.events for title in event.chapters
                                     if title not in known))
        # Chapters are spread over the height of the events column, so the lines run mostly across.
        chapter_count = len(self.chapter_titles) + len(missing)
        spread = max(len(self.story.events), chapter_count) / max(chapter_count, 1)
        for index, title in enumerate(self.chapter_titles):
            self._add_box(Box(self, CHAPTER, index, title or "Untitled chapter", f"Chapter {index + 1}", "",
                              link_title=title), 0, index * spread)
            self.chapter_boxes.append(self._last_box)
        for offset, title in enumerate(missing):
            self._add_box(Box(self, MISSING, title, title, "missing chapter", "", link_title=title),
                          0, (len(self.chapter_titles) + offset) * spread)
            self.chapter_boxes.append(self._last_box)
        times = event_times(self.timeline)
        for index, event in enumerate(self.ordered_events()):
            when = time_label(self.timeline, times[event.id]) if event.id in times else "not on this timeline"
            self._add_box(Box(self, EVENT, event.id, event.title.strip() or "Untitled", when, event.id),
                          EVENTS_X, index)
            self.event_boxes[event.id] = self._last_box
        for event in self.story.events:
            for chapter_box in self.chapter_boxes:
                if chapter_box.link_title in event.chapters:
                    link = LinkItem(self, chapter_box, self.event_boxes[event.id])
                    scene.addItem(link)
                    self.links.append(link)
        if not self.chapter_boxes and not self.event_boxes:
            hint = QGraphicsSimpleTextItem("No chapters or events yet.")
            hint.setBrush(palette_of(self).color(QPalette.ColorRole.PlaceholderText))
            scene.addItem(hint)
        for title, x in (("Chapters, in reading order", 0), ("Events, in timeline order", EVENTS_X)):
            label = QGraphicsSimpleTextItem(title)
            label.setBrush(palette_of(self).color(QPalette.ColorRole.PlaceholderText))
            label.setPos(x, -28)
            scene.addItem(label)
        self.setSceneRect(scene.itemsBoundingRect().adjusted(-20, -20, 20, 20))

    def _add_box(self, box: Box, x: float, row: float) -> None:
        box.setPos(x, row * (BOX_HEIGHT + GAP))
        self.scene().addItem(box)
        self._last_box = box

    # --- linking ----------------------------------------------------------------------

    def link(self, chapter_title: str, event_id: str) -> None:
        if self.read_only:
            return None
        event = self.story.event(event_id)
        if event is not None and chapter_title not in event.chapters:
            event.chapters.append(chapter_title)
            self.rebuild()
            self.changed.emit()

    def unlink(self, chapter_title: str, event_id: str) -> None:
        if self.read_only:
            return None
        event = self.story.event(event_id)
        if event is not None and chapter_title in event.chapters:
            event.chapters.remove(chapter_title)
            self.rebuild()
            self.changed.emit()

    def relink(self, old_title: str, new_title: str | None) -> None:
        """Points every event's link to a missing chapter at another chapter (or removes it)."""
        if self.read_only:
            return None
        for event in self.story.events:
            if old_title in event.chapters:
                event.chapters = [title for title in event.chapters if title != old_title]
                if new_title is not None and new_title not in event.chapters:
                    event.chapters.append(new_title)
        self.rebuild()
        self.changed.emit()

    def box_menu(self, box: Box) -> QMenu | None:
        menu = Menu(self)
        if box.kind == MISSING:
            relink = menu.addMenu("Link to chapter")
            relink.menuAction().setToolTip(tip("Link to another chapter",
                                               "Events told by the missing chapter are linked to the one you pick."))
            for title in dict.fromkeys(self.chapter_titles):
                action = relink.addAction(title or "Untitled chapter")
                action.setToolTip(tip("Link to this chapter", f"The events go to “{esc(title or 'Untitled chapter')}”."))
                action.triggered.connect(lambda _checked=False, new=title: self.relink(box.key, new))
            relink.setEnabled(bool(self.chapter_titles) and not self.read_only)
            menu.add("Remove its links", "Remove its links", "The events no longer name this missing chapter.",
                     slot=lambda: self.relink(box.key, None), enabled=not self.read_only)
        elif box.kind == CHAPTER:
            menu.add("Go to chapter", "Go to the chapter", "Shows it in the manuscript.",
                     slot=lambda: self.chapter_activated.emit(box.key))
        else:
            menu.add("Open event card", "Open the event", "Shows its card on the Events board.",
                     slot=lambda: self.open_requested.emit(box.key))
        return menu

    def box_at(self, scene_position: QPointF) -> Box | None:
        return next((item for item in self.scene().items(scene_position) if isinstance(item, Box)), None)

    def _linkable(self, first: Box | None, second: Box | None) -> tuple[str, str] | None:
        """(chapter title, event id) when the two boxes are a chapter and an event."""
        if first is None or second is None:
            return None
        kinds = {first.kind, second.kind}
        if EVENT not in kinds or kinds == {EVENT}:
            return None
        chapter, event_box = (first, second) if second.kind == EVENT else (second, first)
        return chapter.link_title, event_box.key

    def fit(self) -> None:
        """Everything in view if it fits readably; else the full width, from the top."""
        bounds = self.scene().itemsBoundingRect().adjusted(-20, -20, 20, 20)
        if bounds.isEmpty():
            return
        self.resetTransform()
        scale = min(1.0, self.viewport().width() / bounds.width(), self.viewport().height() / bounds.height())
        scale = max(scale, min(1.0, self.viewport().width() / bounds.width(), 0.6))
        self.scale(scale, scale)
        self.centerOn(bounds.center().x(), bounds.top() + self.viewport().height() / scale / 2)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 ** (event.angleDelta().y() / 120)
            zoom = self.transform().m11() * factor
            if MIN_ZOOM <= zoom <= 1.5:
                self.scale(factor, factor)
            return
        super().wheelEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        box = self.box_at(self.mapToScene(event.position().toPoint()))
        if box is not None and event.button() == Qt.MouseButton.LeftButton and not self.read_only \
                and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._connect_source = box
            start = box.sceneBoundingRect().center()
            pen = QPen(palette_of(self).color(QPalette.ColorRole.Highlight), 2, Qt.PenStyle.DashLine)
            self._connect_line = self.scene().addLine(QLineF(start, start), pen)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._connect_line is not None:
            point = self.mapToScene(event.position().toPoint())
            self._connect_line.setLine(QLineF(self._connect_source.sceneBoundingRect().center(), point))
            target = self.box_at(point)
            target = target if self._linkable(self._connect_source, target) else None
            if target is not self._connect_target:
                for box in (self._connect_target, target):
                    if box is not None:
                        box.connect_target = box is target
                        box.update()
                self._connect_target = target
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._connect_line is not None:
            source = self._connect_source
            target = self.box_at(self.mapToScene(event.position().toPoint()))
            self.scene().removeItem(self._connect_line)
            self._connect_line = None
            if self._connect_target is not None:
                self._connect_target.connect_target = False
            self._connect_source = self._connect_target = None
            pair = self._linkable(source, target)
            if pair is not None:
                self.link(*pair)
            return
        super().mouseReleaseEvent(event)
