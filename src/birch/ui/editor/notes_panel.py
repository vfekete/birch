"""Notes tab beside the chapter list: notes on passages of the manuscript, with links to the boards."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPalette
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from birch.ui.tooltips import esc, note as italic, prose, set_tip, tip, warning
from birch.model.entities import Note
from birch.model.story import Story
from birch.ui.editor.note_marks import NoteMarks, give_colors
from birch.ui.theme import selected_fill

ID_ROLE = Qt.ItemDataRole.UserRole
LINK_KINDS = (("Characters", "characters", "character_ids", "name"), ("Places", "places", "place_ids", "name"),
              ("Technology", "technologies", "technology_ids", "name"), ("Objects", "objects", "object_ids", "name"),
              ("Events", "events", "event_ids", "title"), ("Inspirations", "inspirations", "inspiration_ids", "title"))
EXCERPT_LENGTH = 60


class LinkChecklist(QListWidget):
    """The story's characters, places, technology, objects, events and inspirations under headings, with tick boxes."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._filling = False
        set_tip(self, "About", "Tick the characters, places and other cards this note is about.")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.itemChanged.connect(lambda _item: None if self._filling else self.changed.emit())

    def show_note(self, story: Story, note: Note) -> None:
        self._filling = True
        self.clear()
        for heading, list_name, attribute, title_field in LINK_KINDS:
            entities = getattr(story, list_name)
            if not entities:
                continue
            header = QListWidgetItem(heading)
            font = QFont(header.font())
            font.setBold(True)
            header.setFont(font)
            header.setFlags(Qt.ItemFlag.NoItemFlags)
            self.addItem(header)
            ticked = getattr(note, attribute)
            for entity in sorted(entities, key=lambda item: getattr(item, title_field).casefold()):
                item = QListWidgetItem(getattr(entity, title_field).strip() or "Unnamed")
                item.setData(ID_ROLE, (attribute, entity.id))
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if entity.id in ticked else Qt.CheckState.Unchecked)
                self.addItem(item)
        if not self.count():
            empty = QListWidgetItem("Nothing on the boards yet.")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.addItem(empty)
        self._filling = False

    def store_into(self, note: Note) -> None:
        values: dict[str, list[str]] = {attribute: [] for _heading, _list, attribute, _field in LINK_KINDS}
        for row in range(self.count()):
            data = self.item(row).data(ID_ROLE)
            if data and self.item(row).checkState() == Qt.CheckState.Checked:
                values[data[0]].append(data[1])
        for attribute, ids in values.items():
            setattr(note, attribute, ids)

    def set_ticked(self, entity_id: str, ticked: bool) -> None:
        for row in range(self.count()):
            data = self.item(row).data(ID_ROLE)
            if data and data[1] == entity_id:
                self.item(row).setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)


NOTE_ROW_PADDING = 6
NOTE_DOT = 10


class NoteDelegate(QStyledItemDelegate):
    """A note in the list: its colour dot, the title, and the chapter with the start of the passage."""

    def __init__(self, panel: NotesPanel) -> None:
        super().__init__(panel)
        self.panel = panel

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        metrics = QFontMetrics(option.font)
        return QSize(100, 2 * metrics.height() + 2 * NOTE_ROW_PADDING + 2)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        note = self.panel.story.note(index.data(ID_ROLE))
        if note is None:
            return
        palette = option.palette
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = option.rect
        painter.fillRect(rect, selected_fill(palette) if selected else palette.color(QPalette.ColorRole.Base))
        metrics = QFontMetrics(option.font)
        top = rect.top() + NOTE_ROW_PADDING
        dot = QRectF(rect.left() + NOTE_ROW_PADDING, top + (metrics.height() - NOTE_DOT) / 2, NOTE_DOT, NOTE_DOT)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(note.color or "orange"))
        painter.drawEllipse(dot)
        left = int(dot.right()) + NOTE_ROW_PADDING
        width = rect.right() - left - NOTE_ROW_PADDING
        title_font = QFont(option.font)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(palette.color(QPalette.ColorRole.Text))
        title = (note.title or "Untitled note") + ("  ✓" if note.check else "")
        painter.drawText(QRect(left, top, width, metrics.height()), Qt.AlignmentFlag.AlignLeft,
                         QFontMetrics(title_font).elidedText(title, Qt.TextElideMode.ElideRight, width))
        painter.setFont(option.font)
        painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(QRect(left, top + metrics.height() + 2, width, metrics.height()), Qt.AlignmentFlag.AlignLeft,
                         metrics.elidedText(self.panel.second_line(note), Qt.TextElideMode.ElideRight, width))
        painter.restore()


class NoteList(QListWidget):
    delete_pressed = Signal()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Delete:
            self.delete_pressed.emit()
        else:
            super().keyPressEvent(event)


class NotesPanel(QWidget):
    changed = Signal()  # a note was added, edited or deleted
    jump_requested = Signal(int, int)  # select this passage in the manuscript

    def __init__(self, marks: NoteMarks, chapter_title_at: Callable[[int], str],
                 passage_text: Callable[[int, int], str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.marks = marks
        self.chapter_title_at = chapter_title_at
        self.passage_text = passage_text
        self.story = Story()
        self.note: Note | None = None
        self.read_only = False
        self._filling = False

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter…")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self.apply_filter)
        self.list = NoteList()
        self.list.delete_pressed.connect(self.delete_current)
        self.list.setUniformItemSizes(True)
        self.list.setItemDelegate(NoteDelegate(self))
        self.list.currentItemChanged.connect(self._current_changed)
        self.list.itemActivated.connect(lambda _item: self.go_to_passage())
        self.empty_label = QLabel("No notes yet. Select some text and choose Add note (Ctrl+Alt+M), "
                                  "or right-click it.")
        self.empty_label.setWordWrap(True)
        self.empty_label.setEnabled(False)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Title, e.g. Anna and Ben should know each other")
        self.title_edit.textEdited.connect(self._edited)
        self.lost_label = QLabel("Its passage was removed from the text; the note stays at that place.")
        self.lost_label.setWordWrap(True)
        self.lost_label.setEnabled(False)
        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlaceholderText("What you don't know yet, what this should lead to…")
        self.text_edit.textChanged.connect(self._edited)
        self.links = LinkChecklist()
        self.links.changed.connect(self._edited)
        self.check_box = QCheckBox("Check in the Story check")
        set_tip(self.check_box, "Check in the Story check", "The Story check then looks at this note:",
                "the linked characters should know each other by this point of the story;",
                "otherwise it reminds you of the note.")
        self.check_box.toggled.connect(self._edited)
        self.go_button = QPushButton("Go to passage")
        self.go_button.clicked.connect(self.go_to_passage)
        set_tip(self.go_button, "Go to the passage", "Selects the noted text in the manuscript.")
        self.delete_button = QPushButton("Delete note")
        set_tip(self.delete_button, "Delete the note", "The text it was on stays as it is.")
        self.delete_button.clicked.connect(self.delete_current)
        buttons = QHBoxLayout()
        buttons.addWidget(self.go_button)
        buttons.addStretch()
        buttons.addWidget(self.delete_button)

        self.form = QWidget()
        form_layout = QVBoxLayout(self.form)
        form_layout.setContentsMargins(0, 0, 0, 0)
        form_layout.addWidget(self.title_edit)
        form_layout.addWidget(self.lost_label)
        form_layout.addWidget(self.text_edit, 2)
        form_layout.addWidget(QLabel("About"))
        form_layout.addWidget(self.links, 2)
        form_layout.addWidget(self.check_box)
        form_layout.addLayout(buttons)

        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.addWidget(self.filter_edit)
        top_layout.addWidget(self.empty_label)
        top_layout.addWidget(self.list, 1)
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(top)
        splitter.addWidget(self.form)
        splitter.setChildrenCollapsible(False)
        splitter.setSizes([200, 400])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(splitter)
        self.refresh()

    # --- notes ----------------------------------------------------------------------------------

    def set_story(self, story: Story) -> None:
        self.story = story
        self.marks.set_notes(story.notes)
        self.refresh()

    def ordered_notes(self) -> list[Note]:
        def start(note: Note) -> int:
            found = self.marks.range(note.id)
            return found[0] if found else note.start
        return sorted(self.story.notes, key=start)

    def refresh(self, select_id: str | None = None) -> None:
        select_id = select_id or (self.note.id if self.note else None)
        self.list.blockSignals(True)
        self.list.clear()
        for note in self.ordered_notes():
            item = QListWidgetItem()
            item.setData(ID_ROLE, note.id)
            self._fill_item(item, note)
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.apply_filter()
        self.empty_label.setVisible(not self.story.notes)
        self.list.setVisible(bool(self.story.notes))
        row = next((row for row in range(self.list.count()) if self.list.item(row).data(ID_ROLE) == select_id), -1)
        self.list.setCurrentRow(row)
        self._current_changed(self.list.currentItem())

    def link_names(self, note: Note) -> list[str]:
        names = []
        for _heading, _list_name, attribute, title_field in LINK_KINDS:
            for entity_id in getattr(note, attribute):
                _key, entity = self.story.find(entity_id)
                if entity is not None:
                    names.append(getattr(entity, title_field).strip() or "Unnamed")
        return names

    def _fill_item(self, item: QListWidgetItem, note: Note) -> None:
        item.setText(self._item_text(note))
        links = self.link_names(note)
        lines = [prose(note.text.strip()) if note.text.strip() else italic("No text yet.")]
        if note.check:
            lines.append("✓ Checked in the Story check")
        if links:
            lines.append("<b>About:</b> " + esc(", ".join(links)))
        if self.marks.is_lost(note.id):
            lines.append(warning("Its passage was removed; the note stays at that place."))
        item.setToolTip(tip(esc(note.title.strip() or "Untitled note"), *lines))

    def search_text(self, note: Note) -> str:
        found = self.marks.range(note.id) or (note.start, note.end)
        return " ".join((note.title, note.text, self.passage_text(*found), *self.link_names(note))).casefold()

    def apply_filter(self) -> None:
        needle = self.filter_edit.text().casefold().strip()
        for row in range(self.list.count()):
            item = self.list.item(row)
            note = self.story.note(item.data(ID_ROLE))
            item.setHidden(bool(needle) and (note is None or needle not in self.search_text(note)))

    def second_line(self, note: Note) -> str:
        found = self.marks.range(note.id) or (note.start, note.end)
        if self.marks.is_lost(note.id):
            return f"{self.chapter_title_at(found[0])} · passage removed"
        excerpt = " ".join(self.passage_text(*found).split())[:EXCERPT_LENGTH * 2]
        return f"{self.chapter_title_at(found[0])} · “{excerpt}”"

    def _item_text(self, note: Note) -> str:
        """For filtering and accessibility; the delegate draws the row."""
        return f"{note.title or 'Untitled note'}\n{self.second_line(note)}"

    def add_note(self, start: int, end: int) -> Note:
        note = Note(start=start, end=end)
        self.story.notes.append(note)
        give_colors(self.story.notes)
        self.marks.colors[note.id] = QColor(note.color)
        self.marks.add(note.id, start, end)
        self.refresh(select_id=note.id)
        self.title_edit.setFocus()
        self.changed.emit()
        return note

    def select_note(self, note_id: str | None) -> None:
        for row in range(self.list.count()):
            if self.list.item(row).data(ID_ROLE) == note_id:
                self.list.setCurrentRow(row)
                return

    def delete_current(self) -> None:
        if self.note is None or self.read_only:
            return
        if (self.note.title.strip() or self.note.text.strip()) and QMessageBox.question(
                self, "Delete note", f"Delete the note “{self.note.title or 'Untitled note'}”? The text stays.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.story.notes = [item for item in self.story.notes if item is not self.note]
        self.marks.remove(self.note.id)
        self.note = None
        self.refresh()
        self.changed.emit()

    def go_to_passage(self) -> None:
        found = self.marks.range(self.note.id) if self.note else None
        if found is not None:
            self.jump_requested.emit(*found)

    def set_read_only(self, read_only: bool) -> None:
        self.read_only = read_only
        self.title_edit.setReadOnly(read_only)
        self.text_edit.setReadOnly(read_only)
        for widget in (self.links, self.check_box, self.delete_button):
            widget.setEnabled(not read_only)

    # --- the form ---------------------------------------------------------------------------------

    def _current_changed(self, item: QListWidgetItem | None, _previous=None) -> None:
        self.note = self.story.note(item.data(ID_ROLE)) if item is not None else None
        self.marks.select(self.note.id if self.note else None)
        self.form.setVisible(self.note is not None)
        if self.note is None:
            return
        self._filling = True
        note = self.note
        if self.title_edit.text() != note.title:
            self.title_edit.setText(note.title)
        if self.text_edit.toPlainText() != note.text:
            self.text_edit.setPlainText(note.text)
        self.check_box.setChecked(note.check)
        self.links.show_note(self.story, note)
        lost = self.marks.is_lost(note.id)
        self.lost_label.setVisible(lost)
        self.go_button.setEnabled(not lost)
        set_tip(self.go_button, "Go to the passage",
                warning("Its passage was removed.") if lost else "Selects the noted text in the manuscript.")
        self._filling = False

    def _edited(self) -> None:
        if self._filling or self.note is None or self.read_only:
            return
        self.note.title = self.title_edit.text()
        self.note.text = self.text_edit.toPlainText()
        self.note.check = self.check_box.isChecked()
        self.links.store_into(self.note)
        item = self.list.currentItem()
        if item is not None:
            self._fill_item(item, self.note)
            self.list.viewport().update()
        self.changed.emit()
