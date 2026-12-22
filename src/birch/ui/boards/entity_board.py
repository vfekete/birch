"""A board of cards with a detail form beside them; subclasses say what a card and the form show."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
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

from birch.ui.tooltips import esc, note, set_tip, tip
from birch.model.story import Story
from birch.ui.theme import selected_fill

if TYPE_CHECKING:
    from birch.ui.boards.entity_form import EntityForm

CARD_SIZE = QSize(250, 124)
CARD_PADDING = 10
CARD_PICTURE_SIDE = 56
CARD_BODY_LINES = 2
ID_ROLE = Qt.ItemDataRole.UserRole
CARD_ROLE = Qt.ItemDataRole.UserRole + 1


@dataclass
class Card:
    title: str
    subtitle: str = ""
    body: str = ""
    pixmap: QPixmap | None = None
    color_seed: str = ""


def initials(name: str) -> str:
    words = name.split()
    return "".join(word[0] for word in words[:2]).upper() or "?"


def seed_color(seed: str) -> QColor:
    """A stable colour per entity, so its placeholder picture doesn't change between runs."""
    hue = sum(ord(character) * (position + 1) for position, character in enumerate(seed)) % 360
    return QColor.fromHsl(hue, 110, 120)


def elided_lines(text: str, font: QFont, width: int, max_lines: int) -> list[str]:
    """Word-wrapped lines of text; the last one ends with … when text doesn't fit."""
    text = " ".join(text.split())
    if not text:
        return []
    layout = QTextLayout(text, font)
    layout.beginLayout()
    lines = []
    while len(lines) < max_lines:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        lines.append((line.textStart(), line.textLength()))
    layout.endLayout()
    result = [text[start:start + length].rstrip() for start, length in lines]
    last_start, last_length = lines[-1]
    if last_start + last_length < len(text):
        result[-1] = QFontMetrics(font).elidedText(text[last_start:] + " …", Qt.TextElideMode.ElideRight, width)
    return result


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
        for line in elided_lines(card.body, option.font, inner.width(), CARD_BODY_LINES):
            painter.drawText(QRect(inner.left(), top, inner.width(), metrics.height()), Qt.AlignmentFlag.AlignLeft, line)
            top += metrics.height()
        painter.restore()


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

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setWrapping(True)
        self.setUniformItemSizes(True)
        self.setSpacing(4)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.setItemDelegate(CardDelegate(self))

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
        cards_layout.addWidget(self.cards_stack, 1)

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

    # --- board ------------------------------------------------------------

    def set_read_only(self, read_only: bool) -> None:
        self.read_only = read_only
        self.new_button.setEnabled(not read_only)
        self.delete_button.setEnabled(not read_only and self.current_entity is not None)
        self.form.set_read_only(read_only)

    def refresh(self) -> None:
        """Shows edits made elsewhere, e.g. a place added from a character's birthplace."""
        self.refresh_cards()

    def open_entity(self, entity_id: str) -> None:
        self.select(entity_id)

    def set_story(self, story: Story) -> None:
        self.story = story
        self.form.set_story(story)
        self.filter_edit.clear()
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
        visible = 0
        for row in range(self.card_list.count()):
            item = self.card_list.item(row)
            entity = self.entity(item.data(ID_ROLE))
            shown = entity is not None and self.accepts(entity) \
                and (not needle or needle in self.search_text(entity).casefold())
            item.setHidden(not shown)
            visible += shown
        if self.card_list.count() == 0:
            self.empty_label.setText("Click “New” to add a new entry.")
        elif visible == 0:
            self.empty_label.setText(f"No {self.plural} match the filter.")
        self.cards_stack.setCurrentWidget(self.card_list if visible else self.empty_label)

    def _item(self, entity_id: str | None) -> QListWidgetItem | None:
        for row in range(self.card_list.count()):
            item = self.card_list.item(row)
            if item.data(ID_ROLE) == entity_id:
                return item
        return None

    def _fill_item(self, item: QListWidgetItem, entity) -> None:
        card = self.card(entity)
        item.setText(card.title)
        item.setData(CARD_ROLE, card)
        item.setToolTip(tip(esc(card.title), note("Click to edit it in the form")))

    def _current_item_changed(self, item: QListWidgetItem | None, _previous=None) -> None:
        entity = self.entity(item.data(ID_ROLE)) if item is not None else None
        self.delete_button.setEnabled(entity is not None and not self.read_only)
        self.show_in_form(entity)
        self.current_changed.emit(entity)
