"""Groups the user makes on a board: circles of characters, regions of places, fields of technology,
collections of objects, threads of events, themes of inspirations.

Each board names its groups after what its cards are and marks them with a shape of that meaning
(a ring of people, a map pin, a gear, a box, a bead on a thread, a spark), filled with the group's
own colour. A card can be in any number of groups; nothing is predefined.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QMimeData, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetItem,
)

from birch.model.entities import EntityGroup
from birch.ui.tooltips import Menu, esc, kbd, note, prose, set_tip, tip

ENTITY_MIME = "application/x-birch-entity"  # "<board list name>:<entity id>" of a dragged card
MARK_SIZE = 12


@dataclass(frozen=True)
class GroupStyle:
    noun: str  # "circle": what a group is called on this board
    plural: str
    shape: str  # see paint_mark
    examples: str  # for the name field
    meaning: str  # what such a group is for

    @property
    def title(self) -> str:
        return self.noun.capitalize()

    @property
    def titles(self) -> str:
        return self.plural.capitalize()


GROUP_STYLES = {
    "characters": GroupStyle("circle", "circles", "ring", "e.g. Family, Villains, Heroes, Minor characters",
                             "People who belong together: a family, a gang, the heroes."),
    "places": GroupStyle("region", "regions", "pin", "e.g. Komarno, Mars, Anna's childhood",
                         "Places that lie together, or belong to one part of the story."),
    "technologies": GroupStyle("field", "fields", "gear", "e.g. Military, Transport, Food processing, AI",
                               "Technology of one field."),
    "objects": GroupStyle("collection", "collections", "box", "e.g. Weapons, Cars, Fertilizers",
                          "Things of one kind."),
    "events": GroupStyle("thread", "threads", "bead", "e.g. Murder scene, When main protagonist came home",
                         "Events of one storyline or scene."),
    "inspirations": GroupStyle("theme", "themes", "spark", "e.g. Real events, Social media reels, Dreams",
                               "Inspirations around one idea."),
}


def style_of(kind: str) -> GroupStyle:
    return GROUP_STYLES.get(kind, GroupStyle("group", "groups", "ring", "", ""))


# --- marks -------------------------------------------------------------------------------------

def paint_mark(painter: QPainter, rect: QRectF, shape: str, color: QColor) -> None:
    """A group's mark: its board's shape in its colour."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    outline = QPen(color.darker(150), 1)
    painter.setPen(outline)
    painter.setBrush(color)
    side = min(rect.width(), rect.height())
    square = QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side)
    center = square.center()
    if shape == "ring":  # people around one another: a ring with a dot
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, side * 0.22))
        painter.drawEllipse(square.adjusted(side * 0.14, side * 0.14, -side * 0.14, -side * 0.14))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(center, side * 0.13, side * 0.13)
    elif shape == "pin":  # a map pin
        radius = side * 0.32
        top = QPointF(center.x(), square.top() + radius + 0.5)
        path = QPainterPath()
        path.moveTo(center.x(), square.bottom())
        path.lineTo(top.x() - radius * 0.85, top.y() + radius * 0.5)
        path.arcTo(QRectF(top.x() - radius, top.y() - radius, 2 * radius, 2 * radius), 210, -240)
        path.closeSubpath()
        painter.drawPath(path)
        painter.setBrush(QColor("white"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(top, radius * 0.38, radius * 0.38)
    elif shape == "gear":  # a cog
        teeth, outer, inner = 8, side * 0.5, side * 0.36
        points = []
        for index in range(teeth * 4):
            angle = math.pi * 2 * index / (teeth * 4)
            radius = outer if index % 4 in (1, 2) else inner
            points.append(QPointF(center.x() + radius * math.cos(angle), center.y() + radius * math.sin(angle)))
        painter.drawPolygon(QPolygonF(points))
        painter.setBrush(QColor("white"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(center, side * 0.13, side * 0.13)
    elif shape == "box":  # a box with its lid
        body = QRectF(square.left() + side * 0.08, square.top() + side * 0.3, side * 0.84, side * 0.64)
        painter.drawRoundedRect(body, 1.5, 1.5)
        painter.drawRoundedRect(QRectF(square.left(), square.top() + side * 0.1, side, side * 0.24), 1.5, 1.5)
    elif shape == "bead":  # a bead on a thread: events strung along a storyline
        painter.setPen(QPen(color.darker(130), max(1.2, side * 0.12)))
        painter.drawLine(QPointF(square.left(), center.y()), QPointF(square.right(), center.y()))
        painter.setPen(outline)
        bead = side * 0.32
        painter.drawPolygon(QPolygonF([QPointF(center.x(), center.y() - bead), QPointF(center.x() + bead, center.y()),
                                       QPointF(center.x(), center.y() + bead), QPointF(center.x() - bead, center.y())]))
    else:  # "spark": a four-pointed star, an idea
        outer, inner = side * 0.5, side * 0.16
        points = []
        for index in range(8):
            angle = math.pi / 4 * index - math.pi / 2
            radius = outer if index % 2 == 0 else inner
            points.append(QPointF(center.x() + radius * math.cos(angle), center.y() + radius * math.sin(angle)))
        painter.drawPolygon(QPolygonF(points))
    painter.restore()


def mark_icon(shape: str, color: str, size: int = 16) -> QIcon:
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    paint_mark(painter, QRectF(1, 1, size - 2, size - 2), shape, QColor(color))
    painter.end()
    return QIcon(pixmap)


def group_tip(group: EntityGroup, style: GroupStyle, count: int, extra: tuple[str, ...] = ()) -> str:
    lines = [f"<i>{style.title} of {count} {'card' if count == 1 else 'cards'}</i>"]
    if group.purpose.strip():
        lines.append(prose(group.purpose.strip()))
    return tip(f"<span style='color:{group.color}'>■</span> {esc(group.name or 'Unnamed')}", *lines, *extra)


# --- flow layout -------------------------------------------------------------------------------

class FlowLayout(QLayout):
    """Lays its widgets out left to right, wrapping onto new lines (like words)."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 4) -> None:
        super().__init__(parent)
        self._items: list = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addItem(self, item) -> None:  # noqa: N802 (Qt's name)
        self._items.append(item)

    def addWidget(self, widget: QWidget) -> None:  # noqa: N802
        self.addChildWidget(widget)
        self.addItem(QWidgetItem(widget))

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):  # noqa: N802
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def clear(self) -> None:
        while self._items:
            item = self._items.pop()
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._arrange(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._arrange(rect, move=True)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _arrange(self, rect: QRect, move: bool) -> int:
        x, y, line_height = rect.x(), rect.y(), 0
        spacing = self.spacing()
        for item in self._items:
            if item.widget() is not None and not item.widget().isVisibleTo(item.widget().parentWidget()):
                continue
            hint = item.sizeHint()
            if x + hint.width() > rect.right() and line_height > 0:
                x, y, line_height = rect.x(), y + line_height + spacing, 0
            if move:
                item.setGeometry(QRect(x, y, hint.width(), hint.height()))
            x += hint.width() + spacing
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y()


# --- editing a group ---------------------------------------------------------------------------

class GroupDialog(QDialog):
    """Name, purpose and colour of a new or existing group."""

    def __init__(self, style: GroupStyle, group: EntityGroup | None, color: str, card_name: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{'New' if group is None else 'Edit'} {style.noun}")
        self.style_ = style
        self.color = group.color if group is not None else color
        self.name_edit = QLineEdit(group.name if group is not None else "")
        self.name_edit.setPlaceholderText(style.examples)
        set_tip(self.name_edit, "Name", f"What this {style.noun} is called.", note(style.examples))
        self.purpose_edit = QPlainTextEdit(group.purpose if group is not None else "")
        self.purpose_edit.setPlaceholderText(f"What the {style.noun} is for, what holds it together (optional)")
        self.purpose_edit.setFixedHeight(80)
        set_tip(self.purpose_edit, "Purpose", f"What the {style.noun} is for, what holds it together.",
                note("Shown in its tooltip."))
        self.color_button = QPushButton()
        self.color_button.clicked.connect(self.choose_color)
        set_tip(self.color_button, "Colour", f"The colour of the {style.noun}'s mark on its cards.",
                note("Each new one gets a colour no other has yet."))
        self._show_color()
        self.add_card_box = QCheckBox(f"Put “{card_name}” in it") if card_name else None
        if self.add_card_box is not None:
            self.add_card_box.setChecked(True)
            set_tip(self.add_card_box, f"Put the selected card in the new {style.noun}",
                    note("You can add and remove cards any time."))

        form = QFormLayout()
        form.addRow("Name", self.name_edit)
        form.addRow("Purpose", self.purpose_edit)
        form.addRow("Colour", self.color_button)
        if self.add_card_box is not None:
            form.addRow("", self.add_card_box)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        set_tip(self.ok_button, "OK", f"Keeps the {style.noun}.")
        set_tip(self.buttons.button(QDialogButtonBox.StandardButton.Cancel), "Cancel", "Changes nothing.", keys="Esc")
        self.name_edit.textChanged.connect(self._update_ok)
        self._update_ok()
        layout = QVBoxLayout(self)
        intro = QLabel(f"<i>{esc(style.meaning)}</i>")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        layout.addLayout(form)
        layout.addWidget(self.buttons)
        self.resize(420, 0)

    def name(self) -> str:
        return " ".join(self.name_edit.text().split())

    def purpose(self) -> str:
        return self.purpose_edit.toPlainText().strip()

    def add_card(self) -> bool:
        return self.add_card_box is not None and self.add_card_box.isChecked()

    def _update_ok(self) -> None:
        self.ok_button.setEnabled(bool(self.name()))  # a group needs a name

    def _show_color(self) -> None:
        self.color_button.setIcon(mark_icon(self.style_.shape, self.color, 18))
        self.color_button.setText(f"  {self.color}")

    def choose_color(self) -> None:
        color = self.ask_color(QColor(self.color))
        if color.isValid():
            self.color = color.name()
            self._show_color()

    def ask_color(self, current: QColor) -> QColor:  # its own method so tests can answer
        return QColorDialog.getColor(current, self, "Colour")


# --- the bar of groups above the cards -------------------------------------------------------

class GroupChip(QToolButton):
    """One group in the bar: click to show only its cards, drop cards on it to add them."""

    dropped = Signal(str, str)  # group id, entity id
    clicked_with = Signal(str, bool)  # group id, Ctrl held
    menu_requested = Signal(str, object)  # group id, global position
    edit_requested = Signal(str)

    def __init__(self, group: EntityGroup, style: GroupStyle, kind: str, count: int,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.group_id = group.id
        self.kind = kind
        self.setCheckable(True)
        self.setAutoRaise(False)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setIcon(mark_icon(style.shape, group.color))
        self.setText(f"{group.name or 'Unnamed'}  {count}")
        self.setAcceptDrops(True)
        color = QColor(group.color)
        self.setStyleSheet(f"QToolButton {{ border: 1px solid {color.name()}; border-radius: 10px; padding: 1px 8px; }}"
                           f"QToolButton:checked {{ background: {color.lighter(170).name()}; color: black;"
                           f" border: 2px solid {color.darker(120).name()}; }}")
        self.setToolTip(group_tip(group, style, count, (
            f"{kbd('Click')} to show only its cards · {kbd('Ctrl+click')} to add it to those shown",
            f"{kbd('Drop')} a card here to put it in · {kbd('double-click')} to edit",
            f"{kbd('Right-click')} for more")))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked_with.emit(self.group_id, bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        self.edit_requested.emit(self.group_id)

    def contextMenuEvent(self, event) -> None:
        self.menu_requested.emit(self.group_id, event.globalPos())

    def _entity(self, mime: QMimeData) -> str | None:
        if not mime.hasFormat(ENTITY_MIME):
            return None
        kind, _sep, entity_id = bytes(mime.data(ENTITY_MIME)).decode().partition(":")
        return entity_id if kind == self.kind else None

    def dragEnterEvent(self, event) -> None:
        if self.isEnabled() and self._entity(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        entity_id = self._entity(event.mimeData())
        if entity_id:
            self.dropped.emit(self.group_id, entity_id)
            event.acceptProposedAction()


class GroupBar(QWidget):
    """The board's groups as chips, which filter the cards, and a button to make a new one."""

    filter_changed = Signal()

    def __init__(self, board, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.board = board
        self.shown: set[str] = set()  # ids of the chips that filter the cards
        self.flow = FlowLayout(self)
        self.chips: dict[str, GroupChip] = {}
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

    @property
    def style_(self) -> GroupStyle:
        return style_of(self.board.plural)

    def rebuild(self) -> None:
        story, kind, style = self.board.story, self.board.plural, self.style_
        groups = story.groups_of_kind(kind)
        self.shown &= {group.id for group in groups}
        self.flow.clear()
        self.chips = {}
        label = QLabel(f"<b>{style.titles}</b>")
        label.setMinimumHeight(QToolButton().sizeHint().height())  # level with the chips
        label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        set_tip(label, style.titles, style.meaning, note("You make them: nothing is predefined."))
        self.flow.addWidget(label)
        ids = {entity.id for entity in self.board.entities()}
        for group in groups:
            count = sum(1 for member in group.member_ids if member in ids)
            chip = GroupChip(group, style, kind, count)
            chip.setChecked(group.id in self.shown)
            chip.setEnabled(True)
            chip.clicked_with.connect(self._chip_clicked)
            chip.dropped.connect(lambda group_id, entity_id: self.board.set_in_group(group_id, entity_id, True))
            chip.menu_requested.connect(self._chip_menu)
            chip.edit_requested.connect(self.board.edit_group)
            self.flow.addWidget(chip)
            self.chips[group.id] = chip
        self.new_button = QToolButton()
        self.new_button.setText(f"+ New {style.noun}")
        self.new_button.setAutoRaise(True)
        self.new_button.clicked.connect(lambda: self.board.new_group())
        self.new_button.setEnabled(not self.board.read_only)
        set_tip(self.new_button, f"New {style.noun}", style.meaning,
                "You give it a name, a purpose and a colour.",
                note(style.examples))
        self.flow.addWidget(self.new_button)
        if self.shown:
            clear = QToolButton()
            clear.setText("Show all")
            clear.setAutoRaise(True)
            clear.clicked.connect(self.show_all)
            set_tip(clear, "Show all", f"Shows every card again, in any {style.noun} or none.")
            self.flow.addWidget(clear)
        self.updateGeometry()

    def _chip_clicked(self, group_id: str, add: bool) -> None:
        if add:
            self.shown ^= {group_id}
        else:
            self.shown = set() if self.shown == {group_id} else {group_id}
        self.rebuild()
        self.filter_changed.emit()

    def show_all(self) -> None:
        if self.shown:
            self.shown = set()
            self.rebuild()
            self.filter_changed.emit()

    def _chip_menu(self, group_id: str, position) -> None:
        self.group_menu(group_id).exec(position)

    def group_menu(self, group_id: str) -> Menu:
        style, group = self.style_, self.board.story.group(group_id)
        editable = not self.board.read_only
        menu = Menu(self)
        menu.add("Show only its cards", "Show only its cards", f"Hides the cards that aren't in this {style.noun}.",
                 slot=lambda: self._chip_clicked(group_id, False))
        current = self.board.current_entity
        if current is not None:
            inside = group_id in {item.id for item in self.board.story.groups_of(current.id)}
            name = esc(self.board.card(current).title or "Unnamed")
            menu.add("Take the selected card out" if inside else "Put the selected card in",
                     "Take the card out" if inside else "Put the card in",
                     f"“{name}” {'leaves' if inside else 'joins'} the {style.noun}.",
                     slot=lambda: self.board.set_in_group(group_id, current.id, not inside), enabled=editable)
        menu.addSeparator()
        menu.add("Edit…", f"Edit the {style.noun}", "Its name, purpose and colour.",
                 slot=lambda: self.board.edit_group(group_id), enabled=editable)
        menu.add(f"Delete {style.noun}", f"Delete the {style.noun}",
                 f"The {style.noun} goes; its cards stay where they are.",
                 slot=lambda: self.board.delete_group(group_id), enabled=editable and group is not None)
        return menu


# --- the groups of one card, in its form ------------------------------------------------------

class GroupsField(QWidget):
    """The card's groups as removable chips, and “Add to…” for the others."""

    def __init__(self, board, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.board = board
        self.entity = None
        self.flow = FlowLayout(self)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

    def show_entity(self, entity) -> None:
        self.entity = entity
        self.flow.clear()
        if entity is None:
            return
        story, style = self.board.story, style_of(self.board.plural)
        editable = not self.board.read_only
        member_of = [group for group in story.groups_of_kind(self.board.plural) if entity.id in group.member_ids]
        for group in member_of:
            chip = QWidget()
            row = QHBoxLayout(chip)
            row.setContentsMargins(6, 0, 0, 0)
            row.setSpacing(2)
            icon = QLabel()
            icon.setPixmap(mark_icon(style.shape, group.color).pixmap(14, 14))
            name = QLabel(esc(group.name or "Unnamed"))
            remove = QToolButton()
            remove.setText("✕")
            remove.setAutoRaise(True)
            remove.setEnabled(editable)
            set_tip(remove, f"Take it out of “{esc(group.name)}”", f"The card stays; only its {style.noun} changes.")
            remove.clicked.connect(lambda _checked=False, group_id=group.id:
                                   self.board.set_in_group(group_id, entity.id, False))
            for widget in (icon, name, remove):
                row.addWidget(widget)
            chip.setObjectName("groupChip")
            chip.setStyleSheet(f"#groupChip {{ border: 1px solid {group.color}; border-radius: 10px; }}")
            chip.setToolTip(group_tip(group, style, len(group.member_ids)))
            self.flow.addWidget(chip)
        add = QToolButton()
        add.setText("Add to…" if member_of else f"Add to a {style.noun}…")
        add.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        add.setEnabled(editable)
        set_tip(add, f"Add to a {style.noun}", f"Puts the card in another {style.noun}, or a new one.",
                f"{kbd('Drag')} the card onto a {style.noun} above the cards does the same.")
        menu = Menu(add)
        menu.aboutToShow.connect(lambda: self._fill_add_menu(menu))
        add.setMenu(menu)
        self.flow.addWidget(add)
        self.updateGeometry()

    def _fill_add_menu(self, menu: Menu) -> None:
        menu.clear()
        story, style, entity = self.board.story, style_of(self.board.plural), self.entity
        if entity is None:
            return
        others = [group for group in story.groups_of_kind(self.board.plural) if entity.id not in group.member_ids]
        for group in others:
            action = menu.add(group.name or "Unnamed", f"Add to “{esc(group.name)}”",
                              *( [prose(group.purpose)] if group.purpose.strip() else []),
                              slot=lambda _checked=False, group_id=group.id:
                              self.board.set_in_group(group_id, entity.id, True))
            action.setIcon(mark_icon(style.shape, group.color))
        if others:
            menu.addSeparator()
        menu.add(f"New {style.noun}…", f"New {style.noun}", f"Makes a {style.noun} with this card in it.",
                 slot=lambda: self.board.new_group())
