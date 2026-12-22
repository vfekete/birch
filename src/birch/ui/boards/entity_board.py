"""A board of cards with a detail form beside them; subclasses say what a card and the form show."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from PySide6.QtCore import QMimeData, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeyEvent, QPainter, QPainterPath, QPen, QPixmap, QTextLayout
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from birch.ui.boards.groups import (ENTITY_MIME, MARK_SIZE, GroupBar, GroupDialog, GroupsField, mark_icon,
                                    paint_mark, style_of)
from birch.ui.tooltips import Menu, esc, kbd, set_tip, tip
from birch.model.story import Story
from birch.ui.theme import selected_fill

if TYPE_CHECKING:
    from birch.ui.boards.entity_form import EntityForm

CARD_SIZE = QSize(250, 178)  # about four lines of text, and one for its group marks at the bottom
CARD_PADDING = 10
CARD_PICTURE_SIDE = 56
ID_ROLE = Qt.ItemDataRole.UserRole
CARD_ROLE = Qt.ItemDataRole.UserRole + 1


@dataclass
class Card:
    title: str
    subtitle: str = ""
    body: str = ""
    pixmap: QPixmap | None = None
    color_seed: str = ""
    marks: list = field(default_factory=list)  # (shape, colour, name) of each group the card is in


def initials(name: str) -> str:
    words = name.split()
    return "".join(word[0] for word in words[:2]).upper() or "?"


def seed_color(seed: str) -> QColor:
    """A stable colour per entity, so its placeholder picture doesn't change between runs."""
    hue = sum(ord(character) * (position + 1) for position, character in enumerate(seed)) % 360
    return QColor.fromHsl(hue, 110, 120)


def elided_lines(text: str, font: QFont, width: int, max_lines: int) -> list[str]:
    """Word-wrapped lines of text, its own line breaks kept (empty lines aren't); … ends it when it doesn't fit."""
    lines: list[str] = []
    rests: list[str] = []  # each line with everything after it in its paragraph
    for paragraph in (" ".join(line.split()) for line in text.splitlines()):
        if not paragraph:
            continue
        layout = QTextLayout(paragraph, font)
        layout.beginLayout()
        while len(lines) <= max_lines:  # one more than fits tells that text is left
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width)
            start = line.textStart()
            lines.append(paragraph[start:start + line.textLength()].rstrip())
            rests.append(paragraph[start:])
        layout.endLayout()
        if len(lines) > max_lines:
            break
    if len(lines) <= max_lines:
        return lines
    if max_lines < 1:
        return []
    last = QFontMetrics(font).elidedText(rests[max_lines - 1] + " …", Qt.TextElideMode.ElideRight, width)
    return [*lines[:max_lines - 1], last]


class CardDelegate(QStyledItemDelegate):
    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        return CARD_SIZE

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        card: Card = index.data(CARD_ROLE)
        if card is None:
            return
        palette = option.palette
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        frame = QRectF(option.rect).adjusted(3, 3, -3, -3)
        border = palette.color(palette.ColorRole.Highlight) if selected else palette.color(palette.ColorRole.Mid)
        painter.setPen(QPen(border, 2.5 if selected else 1))
        painter.setBrush(selected_fill(palette) if selected else palette.color(palette.ColorRole.Base))
        painter.drawRoundedRect(frame, 8, 8)

        inner = frame.toRect().adjusted(CARD_PADDING, CARD_PADDING, -CARD_PADDING, -CARD_PADDING)
        picture = QRect(inner.left(), inner.top(), CARD_PICTURE_SIDE, CARD_PICTURE_SIDE)
        draw_picture(painter, picture, card)

        text_left = picture.right() + CARD_PADDING
        text_width = inner.right() - text_left
        title_font = QFont(option.font)
        title_font.setBold(True)
        title_font.setPointSizeF(option.font.pointSizeF() * 1.1)
        title_metrics = QFontMetrics(title_font)
        painter.setFont(title_font)
        painter.setPen(palette.color(palette.ColorRole.Text))
        title = card.title or "Unnamed"
        painter.drawText(QRect(text_left, picture.top(), text_width, title_metrics.height()),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         title_metrics.elidedText(title, Qt.TextElideMode.ElideRight, text_width))
        painter.setFont(option.font)
        metrics = QFontMetrics(option.font)
        dim = palette.color(palette.ColorRole.PlaceholderText)
        subtitle_lines = elided_lines(card.subtitle, option.font, text_width, 2)
        painter.setPen(dim)
        top = picture.top() + title_metrics.height() + 2
        for line in subtitle_lines:
            painter.drawText(QRect(text_left, top, text_width, metrics.height()), Qt.AlignmentFlag.AlignLeft, line)
            top += metrics.height()

        painter.setPen(palette.color(palette.ColorRole.Text))
        top = picture.bottom() + 6
        bottom = inner.bottom() - (MARK_SIZE + 4 if card.marks else 0)
        for line in elided_lines(card.body, option.font, inner.width(), (bottom - top) // metrics.height()):
            painter.drawText(QRect(inner.left(), top, inner.width(), metrics.height()), Qt.AlignmentFlag.AlignLeft, line)
            top += metrics.height()
        if card.marks:
            draw_marks(painter, frame, inner, card.marks, option.font, palette)
        painter.restore()


def draw_marks(painter: QPainter, frame: QRectF, inner: QRect, marks: list, font: QFont, palette) -> None:
    """A card's groups: a band of their colours down its left edge, and their marks and names at the bottom."""
    band = QRectF(frame.left() + 1, frame.top() + 8, 4, frame.height() - 16)
    step = band.height() / len(marks)
    for index, (_shape, color, _name) in enumerate(marks):
        painter.fillRect(QRectF(band.left(), band.top() + index * step, band.width(), step), QColor(color))
    small = QFont(font)
    small.setPointSizeF(font.pointSizeF() * 0.85)
    painter.setFont(small)
    metrics = QFontMetrics(small)
    y = inner.bottom() - MARK_SIZE
    x, right = inner.left(), inner.right()
    for index, (shape, color, name) in enumerate(marks):
        rest = len(marks) - index
        width = MARK_SIZE + 3 + metrics.horizontalAdvance(name) + 8
        more = f"+{rest}"
        if x + width > right and index:  # no room: say how many more
            painter.setPen(palette.color(palette.ColorRole.PlaceholderText))
            painter.drawText(QRect(x, y - 1, right - x, MARK_SIZE + 2), Qt.AlignmentFlag.AlignVCenter, more)
            break
        paint_mark(painter, QRectF(x, y, MARK_SIZE, MARK_SIZE), shape, QColor(color))
        painter.setPen(palette.color(palette.ColorRole.Text))
        text = metrics.elidedText(name, Qt.TextElideMode.ElideRight, max(right - x - MARK_SIZE - 3, 10))
        painter.drawText(QRect(x + MARK_SIZE + 3, y - 1, right - x, MARK_SIZE + 2), Qt.AlignmentFlag.AlignVCenter, text)
        x += width


def draw_picture(painter: QPainter, rect: QRect, card: Card) -> None:
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(rect), 6, 6)
    painter.save()
    painter.setClipPath(clip)
    if card.pixmap is not None and not card.pixmap.isNull():
        scaled = card.pixmap.scaled(rect.size() * painter.device().devicePixelRatio(),
                                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                    Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(painter.device().devicePixelRatio())
        logical = scaled.size() / scaled.devicePixelRatio()
        painter.drawPixmap(rect.left() - (logical.width() - rect.width()) // 2,
                           rect.top() - (logical.height() - rect.height()) // 2, scaled)
    else:
        painter.fillRect(rect, seed_color(card.color_seed or card.title))
        font = QFont(painter.font())
        font.setBold(True)
        font.setPixelSize(rect.height() * 2 // 5)
        painter.setFont(font)
        painter.setPen(QColor("white"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, initials(card.title))
    painter.restore()


class CardList(QListWidget):
    """Grid of cards; Insert adds one, Delete removes the selected one."""

    insert_pressed = Signal()
    delete_pressed = Signal()
    menu_requested = Signal(object, object)  # the item under the mouse (or None), global position

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = ""  # the board's story list, for dragged cards (see groups.ENTITY_MIME)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setWrapping(True)
        self.setUniformItemSizes(True)
        self.setSpacing(4)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.setItemDelegate(CardDelegate(self))
        self.setDragEnabled(True)  # onto a group's chip
        self.setDragDropMode(QListWidget.DragDropMode.DragOnly)

    def mimeData(self, items) -> QMimeData:  # noqa: N802 (Qt's name)
        mime = QMimeData()
        if items:
            mime.setData(ENTITY_MIME, f"{self.kind}:{items[0].data(ID_ROLE)}".encode())
        return mime

    def mimeTypes(self) -> list[str]:  # noqa: N802
        return [ENTITY_MIME]

    def contextMenuEvent(self, event) -> None:
        self.menu_requested.emit(self.itemAt(event.pos()), event.globalPos())

    def mousePressEvent(self, event) -> None:
        if self.itemAt(event.position().toPoint()) is None:  # a click on the empty space: nothing selected
            self.clear_current()
            return
        super().mousePressEvent(event)

    def clear_current(self) -> None:
        self.clearSelection()
        self.setCurrentItem(None)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self.currentItem() is not None:
            self.clear_current()
        elif event.key() == Qt.Key.Key_Insert:
            self.insert_pressed.emit()
        elif event.key() == Qt.Key.Key_Delete:
            self.delete_pressed.emit()
        else:
            super().keyPressEvent(event)


class EntityBoard(QWidget):
    """Cards on the left, the selected entity's form on the right. Edits change the story directly."""

    changed = Signal()  # the story's data was edited
    current_changed = Signal(object)  # the selected entity, or None
    open_requested = Signal(str)  # show this entity, maybe on another board

    def __init__(self, noun: str, plural: str, form: EntityForm, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.noun = noun
        self.plural = plural
        self.story = Story()
        self.read_only = False
        self.form = form
        form.edited.connect(self._entity_edited)
        form.place_added.connect(lambda _place: self.changed.emit())
        form.open_requested.connect(self.open_requested)

        self.new_button = QPushButton("New")
        set_tip(self.new_button, f"New {noun}", f"Adds a {noun} card and opens it in the form.",
                keys="Insert")
        self.new_button.clicked.connect(self.add_entity)
        self.delete_button = QPushButton("Delete")
        set_tip(self.delete_button, f"Delete the {noun}", f"Removes the selected {noun} (you are asked first);",
                "links to it from other cards go too.", keys="Delete")
        self.delete_button.clicked.connect(self.delete_current)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter…")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self.apply_filter)
        set_tip(self.filter_edit, "Filter", "Shows only the cards whose text contains what you type.")

        self.card_list = CardList()
        self.card_list.kind = plural
        self.card_list.menu_requested.connect(self._card_menu)
        self.card_list.currentItemChanged.connect(self._current_item_changed)
        self.card_list.insert_pressed.connect(self.add_entity)
        self.card_list.delete_pressed.connect(self.delete_current)
        self.empty_label = QLabel()
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.cards_stack = QStackedWidget()
        self.cards_stack.addWidget(self.empty_label)
        self.cards_stack.addWidget(self.card_list)

        self.buttons = QHBoxLayout()
        buttons = self.buttons
        buttons.addWidget(self.new_button)
        buttons.addWidget(self.delete_button)
        buttons.addWidget(self.filter_edit, 1)
        cards_area = QWidget()
        cards_layout = QVBoxLayout(cards_area)
        cards_layout.setContentsMargins(6, 6, 0, 6)
        cards_layout.addLayout(buttons)
        self.group_bar = GroupBar(self)
        self.group_bar.filter_changed.connect(self.apply_filter)
        cards_layout.addWidget(self.group_bar)
        cards_layout.addWidget(self.cards_stack, 1)
        self.groups_field = GroupsField(self)
        form.fields.insertRow(min(1, form.fields.rowCount()), style_of(plural).titles, self.groups_field)

        self.form_scroll = QScrollArea()
        self.form_scroll.setWidgetResizable(True)
        self.form_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.form_scroll.setWidget(form)
        form.panel = self.form_scroll  # the details show only while a card is selected
        self.form_scroll.setMinimumWidth(340)

        self.splitter = QSplitter()
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(cards_area)
        self.splitter.addWidget(self.form_scroll)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setSizes([560, 420])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.splitter)

    # --- hooks for subclasses -------------------------------------------

    def entities(self) -> list:
        raise NotImplementedError

    def new_entity(self):
        """Creates an entity and adds it to the story."""
        raise NotImplementedError

    def remove_entity(self, entity) -> None:
        raise NotImplementedError

    def card(self, entity) -> Card:
        return self.form.card_for(entity)

    def search_text(self, entity) -> str:
        card = self.card(entity)
        return " ".join((card.title, card.subtitle, card.body))

    def accepts(self, entity) -> bool:
        """Extra filter of a subclass (e.g. used / not used events)."""
        return True

    def delete_question(self, entity) -> str:
        return f"Delete “{self.card(entity).title or 'Unnamed'}”?"

    def show_in_form(self, entity) -> None:
        self.form.show_entity(entity)
        self.groups_field.show_entity(entity)

    # --- board ------------------------------------------------------------

    def set_read_only(self, read_only: bool) -> None:
        self.read_only = read_only
        self.new_button.setEnabled(not read_only)
        self.delete_button.setEnabled(not read_only and self.current_entity is not None)
        self.form.set_read_only(read_only)
        self.group_bar.rebuild()
        self.groups_field.show_entity(self.current_entity)

    def refresh(self) -> None:
        """Shows edits made elsewhere, e.g. a place added from a character's birthplace."""
        self.refresh_cards()

    def open_entity(self, entity_id: str) -> None:
        self.select(entity_id)

    def set_story(self, story: Story) -> None:
        self.story = story
        self.form.set_story(story)
        self.filter_edit.clear()
        self.group_bar.shown = set()
        self.refresh_cards()

    def _entity_edited(self, entity) -> None:
        self.update_card(entity)
        self.changed.emit()

    @property
    def current_entity(self):
        item = self.card_list.currentItem()
        return self.entity(item.data(ID_ROLE)) if item is not None else None

    def entity(self, entity_id: str | None):
        return next((item for item in self.entities() if item.id == entity_id), None)

    def refresh_cards(self, select_id: str | None = None) -> None:
        current = self.current_entity
        select_id = select_id or (current.id if current is not None else None)
        self.card_list.blockSignals(True)
        self.card_list.clear()
        for entity in self.entities():
            item = QListWidgetItem()
            item.setData(ID_ROLE, entity.id)
            self._fill_item(item, entity)
            self.card_list.addItem(item)
        self.card_list.blockSignals(False)
        self.group_bar.rebuild()
        self.apply_filter()
        item = self._item(select_id)  # no card chosen: none is selected and the details stay hidden
        if item is None:
            self.card_list.blockSignals(True)
            self.card_list.clear_current()
            self.card_list.blockSignals(False)
            self._current_item_changed(None)
        else:
            self.card_list.setCurrentItem(item)

    def update_card(self, entity) -> None:
        item = self._item(entity.id)
        if item is not None:
            self._fill_item(item, entity)

    def select(self, entity_id: str) -> None:
        item = self._item(entity_id)
        if item is not None:
            if item.isHidden():
                self.filter_edit.clear()
                self.group_bar.show_all()
            self.card_list.setCurrentItem(item)
            self.card_list.scrollToItem(item)

    def add_entity(self) -> None:
        if self.read_only:
            return
        entity = self.new_entity()
        self.filter_edit.clear()
        self.refresh_cards(select_id=entity.id)
        self.changed.emit()
        self.focus_form()

    def focus_form(self) -> None:
        self.form.focus_first()

    def delete_current(self) -> None:
        if self.read_only:
            return
        entity = self.current_entity
        if entity is None or not self.confirm_delete(entity):
            return
        self.remove_entity(entity)
        self.refresh_cards(select_id=None)  # nothing selected: the details hide until a card is clicked
        self.changed.emit()

    def confirm_delete(self, entity) -> bool:
        answer = QMessageBox.question(self, f"Delete {self.noun}", self.delete_question(entity),
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def apply_filter(self) -> None:
        needle = self.filter_edit.text().casefold().strip()
        chosen = [self.story.group(group_id) for group_id in self.group_bar.shown]
        members = {member for group in chosen if group is not None for member in group.member_ids}
        visible = 0
        for row in range(self.card_list.count()):
            item = self.card_list.item(row)
            entity = self.entity(item.data(ID_ROLE))
            text = ""
            if entity is not None and needle:  # a group's name finds its cards too
                text = " ".join([self.search_text(entity)] + [group.name for group in self.story.groups_of(entity.id)])
            shown = entity is not None and self.accepts(entity) \
                and (not chosen or entity.id in members) \
                and (not needle or needle in text.casefold())
            item.setHidden(not shown)
            visible += shown
        if self.card_list.count() == 0:
            self.empty_label.setText("Click “New” to add a new entry.")
        elif visible == 0:
            self.empty_label.setText(f"No {self.plural} match the filter."
                                     if needle or not chosen else f"No {self.plural} in the chosen "
                                     f"{style_of(self.plural).plural} yet.")
        self.cards_stack.setCurrentWidget(self.card_list if visible else self.empty_label)

    def _item(self, entity_id: str | None) -> QListWidgetItem | None:
        for row in range(self.card_list.count()):
            item = self.card_list.item(row)
            if item.data(ID_ROLE) == entity_id:
                return item
        return None

    def _fill_item(self, item: QListWidgetItem, entity) -> None:
        card = self.card(entity)
        style = style_of(self.plural)
        groups = [group for group in self.story.groups_of_kind(self.plural) if entity.id in group.member_ids]
        card.marks = [(style.shape, group.color, group.name or "Unnamed") for group in groups]
        item.setText(card.title)
        item.setData(CARD_ROLE, card)
        names = ", ".join(f"<span style='color:{group.color}'>■</span> {esc(group.name)}" for group in groups)
        item.setToolTip(tip(esc(card.title or "Unnamed"), f"{style.titles}: {names}" if groups else "",
                            f"{kbd('Click')} to edit it in the form · {kbd('drag')} onto a {style.noun} to put it in",
                            f"{kbd('Right-click')} for its {style.plural}"))

    # --- groups ----------------------------------------------------------------

    def new_group(self, entity=None):
        """Asks for a new group's name, purpose and colour; the selected card can go in. Returns the group."""
        if self.read_only:
            return None
        entity = entity if entity is not None else self.current_entity
        style = style_of(self.plural)
        name = (self.card(entity).title or "Unnamed") if entity is not None else ""
        dialog = self.group_dialog(style, None, self.story.next_group_color(self.plural), name)
        if not self.run_dialog(dialog):
            return None
        group = self.story.add_group(self.plural, dialog.name(), dialog.purpose(), dialog.color,
                                     [entity.id] if entity is not None and dialog.add_card() else [])
        self._groups_changed()
        return group

    def edit_group(self, group_id: str) -> None:
        group = self.story.group(group_id)
        if self.read_only or group is None:
            return
        dialog = self.group_dialog(style_of(self.plural), group, group.color)
        if not self.run_dialog(dialog):
            return
        group.name, group.purpose, group.color = dialog.name(), dialog.purpose(), dialog.color
        self._groups_changed()

    def delete_group(self, group_id: str) -> None:
        if self.read_only or self.story.group(group_id) is None:
            return
        self.story.remove_group(group_id)
        self.group_bar.shown.discard(group_id)
        self._groups_changed()

    def set_in_group(self, group_id: str, entity_id: str, member: bool) -> None:
        group = self.story.group(group_id)
        if self.read_only or group is None or (entity_id in group.member_ids) == member:
            return
        self.story.set_member(group, entity_id, member)
        self._groups_changed()

    def group_dialog(self, style, group, color: str, card_name: str = "") -> GroupDialog:
        return GroupDialog(style, group, color, card_name, self)

    def run_dialog(self, dialog: GroupDialog) -> bool:  # its own method so tests can answer the dialog
        return dialog.exec() == GroupDialog.DialogCode.Accepted

    def _groups_changed(self) -> None:
        for row in range(self.card_list.count()):
            item = self.card_list.item(row)
            entity = self.entity(item.data(ID_ROLE))
            if entity is not None:
                self._fill_item(item, entity)
        self.group_bar.rebuild()
        self.apply_filter()
        self.groups_field.show_entity(self.current_entity)
        self.card_list.viewport().update()
        self.changed.emit()

    def _card_menu(self, item, position) -> None:
        self.card_menu(item).exec(position)

    def card_menu(self, item) -> Menu:
        """Right-click on a card: its groups to tick, a new group; on the empty space: a new card."""
        style, editable = style_of(self.plural), not self.read_only
        menu = Menu(self)
        entity = self.entity(item.data(ID_ROLE)) if item is not None else None
        if entity is None:
            menu.add(f"New {self.noun}", f"New {self.noun}", f"Adds a {self.noun} card.",
                     slot=self.add_entity, enabled=editable)
            menu.add(f"New {style.noun}…", f"New {style.noun}", style.meaning,
                     slot=lambda: self.new_group(), enabled=editable)
            return menu
        self.card_list.setCurrentItem(item)
        name = esc(self.card(entity).title or "Unnamed")
        groups = self.story.groups_of_kind(self.plural)
        if groups:
            menu.addSection(style.titles)
        for group in groups:
            inside = entity.id in group.member_ids
            action = menu.add(group.name or "Unnamed", esc(group.name or "Unnamed"),
                              f"“{name}” {'leaves' if inside else 'joins'} the {style.noun}.",
                              slot=lambda _checked=False, group_id=group.id, member=not inside:
                              self.set_in_group(group_id, entity.id, member), enabled=editable)
            action.setCheckable(True)
            action.setChecked(inside)
            action.setIcon(mark_icon(style.shape, group.color))
        menu.add(f"New {style.noun} with it…", f"New {style.noun}", f"A new {style.noun}, with “{name}” in it.",
                 slot=lambda: self.new_group(entity), enabled=editable)
        menu.addSeparator()
        menu.add(f"Delete {self.noun}", f"Delete the {self.noun}", f"Removes “{name}” (you are asked first).",
                 slot=self.delete_current, enabled=editable)
        return menu

    def _current_item_changed(self, item: QListWidgetItem | None, _previous=None) -> None:
        entity = self.entity(item.data(ID_ROLE)) if item is not None else None
        self.delete_button.setEnabled(entity is not None and not self.read_only)
        self.show_in_form(entity)
        self.current_changed.emit(entity)
