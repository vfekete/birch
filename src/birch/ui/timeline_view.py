"""Timeline section: timeline variants with their boxes, and the chapters graph."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from birch.model.entities import Event
from birch.model.story import Story
from birch.model.timeline import UNITS, Timeline, TimelineNode
from birch.services.consistency import VARIANT_SETTING
from birch.ui.boards.entity_board import Card
from birch.ui.boards.entity_form import NOTHING_SELECTED, EntityForm
from birch.ui.graph.chapters_graph import ChaptersGraph
from birch.ui.graph.time_axis import change_unit, span_label, start_date
from birch.ui.graph.timeline_graph import MAX_PIXELS_PER_UNIT, MIN_PIXELS_PER_UNIT, TimelineGraph
from birch.ui.tooltips import kbd, note, set_tip, tip as tip_text, warning

TIME_LIMIT = 1_000_000
NO_TIME = -TIME_LIMIT - 1  # the spin boxes' minimum, shown empty: the box has no time
TIMELINE_TAB, CHAPTERS_TAB = range(2)


class NodeForm(EntityForm):
    """The selected box: its title, time span, linked event, place and characters."""

    span_changed = Signal(object, float, float)  # node, start, end

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("box", parent)
        self.timeline = Timeline()
        self.title_edit = self.line_edit("title", "What happens (or leave empty to use the event's title)")
        self.start_spin, self.end_spin = QDoubleSpinBox(), QDoubleSpinBox()
        for spin in (self.start_spin, self.end_spin):
            spin.setRange(NO_TIME, TIME_LIMIT)
            spin.setSpecialValueText(" ")  # shown at NO_TIME
            spin.setDecimals(2)
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(self._span_edited)
        set_tip(self.start_spin, "Starts", "When it starts, in the timeline's units.",
                note("A group's time comes from its boxes."))
        set_tip(self.end_spin, "Ends", "When it ends: it covers the time up to here.",
                note("A group's time comes from its boxes."))
        self.span_label = QLabel()
        self.span_label.setEnabled(False)
        span_row = QHBoxLayout()
        span_row.addWidget(QLabel("from"))
        span_row.addWidget(self.start_spin, 1)
        span_row.addWidget(QLabel("to"))
        span_row.addWidget(self.end_spin, 1)

        self.event_combo = QComboBox()
        set_tip(self.event_combo, "Event", "The event on the Events board this box shows.",
                note("Linked events tie the box to their chapters."))
        self.event_combo.activated.connect(self._event_chosen)
        self.open_event_button = QToolButton()
        self.open_event_button.setText("Open")
        set_tip(self.open_event_button, "Open the event", "Shows the linked event's card on the Events board.")
        self.open_event_button.clicked.connect(
            lambda: self.entity and self.entity.event_id and self.open_requested.emit(self.entity.event_id))
        self.new_event_button = QToolButton()
        self.new_event_button.setText("New event")
        set_tip(self.new_event_button, "New event", "Makes an event on the Events board from this box",
                "(title, place, characters, notes) and links it.")
        self.new_event_button.clicked.connect(self.new_event)
        event_row = QHBoxLayout()
        event_row.addWidget(self.event_combo, 1)
        event_row.addWidget(self.open_event_button)
        event_row.addWidget(self.new_event_button)

        self.place_combo_box = self.place_combo("place_id")
        self.characters_list = self.checklist("character_ids")
        self.notes_edit = self.text_edit("notes", "Notes for this variant of the timeline", minimum=120)
        self.delete_button = QPushButton("Delete box")
        set_tip(self.delete_button, "Delete", "Removes the box and its arrows from this variant.",
                warning("A group goes with all the boxes in it (you are asked first)."))
        self.fields.addRow("Title", self.title_edit)
        self.fields.addRow("Time", span_row)
        self.fields.addRow("", self.span_label)
        self.fields.addRow("Event", event_row)
        self.fields.addRow("Place", self.place_combo_box)
        self.fields.addRow("Characters", self.characters_list)
        self.fields.addRow("Notes", self.notes_edit)
        self.content_layout.addWidget(self.delete_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.show_entity(None)

    def card_for(self, node: TimelineNode) -> Card:
        return Card(title=node.title, color_seed=node.id)

    def fill_extra(self, node: TimelineNode | None) -> None:
        if node is None:
            return
        for spin, value in ((self.start_spin, node.start), (self.end_spin, node.end)):
            spin.blockSignals(True)
            spin.setValue(value if node.timed else NO_TIME)
            spin.blockSignals(False)
        kids = len(self.timeline.children(node.id))
        for spin in (self.start_spin, self.end_spin):  # a group's time is its boxes'
            spin.setEnabled(not kids and not self.read_only)
        if kids:
            when = span_label(self.timeline, node.start, node.end) if node.timed else "no time yet"
            self.span_label.setText(f"A group: from its {kids} {'box' if kids == 1 else 'boxes'}, {when}")
        else:
            self.span_label.setText(span_label(self.timeline, node.start, node.end) if node.timed
                                    else "No time: it was moved by hand. Type when it starts.")
        self.delete_button.setText("Delete group" if kids else "Delete box")
        self.event_combo.clear()
        self.event_combo.addItem("(none)", None)
        for event in sorted(self.story.events, key=lambda item: item.title.casefold()):
            self.event_combo.addItem(event.title.strip() or "Untitled", event.id)
        self.event_combo.setCurrentIndex(max(self.event_combo.findData(node.event_id), 0))
        event = self.story.event(node.event_id)
        self.open_event_button.setEnabled(event is not None)
        self.new_event_button.setEnabled(event is None and not self.read_only)
        self.title_edit.setPlaceholderText(event.title if event and event.title.strip()
                                           else "What happens (or leave empty to use the event's title)")

    def _span_edited(self) -> None:
        if self._loading or self.entity is None or self.read_only:
            return
        start, end = self.start_spin.value(), self.end_spin.value()
        length = self.entity.end - self.entity.start
        if start == NO_TIME and end == NO_TIME:
            return
        if start == NO_TIME:  # only the end was typed: the box keeps its length
            start = end - length
            self._show_value(self.start_spin, start)
        if end == NO_TIME:
            end = start + length
            self._show_value(self.end_spin, end)
        if end <= start:
            end = start + 1
            self.end_spin.blockSignals(True)
            self.end_spin.setValue(end)
            self.end_spin.blockSignals(False)
        self.span_label.setText(span_label(self.timeline, start, end))
        self.span_changed.emit(self.entity, start, end)

    @staticmethod
    def _show_value(spin: QDoubleSpinBox, value: float) -> None:
        spin.blockSignals(True)
        spin.setValue(value)
        spin.blockSignals(False)

    def _event_chosen(self, index: int) -> None:
        if self.entity is not None:
            self.set_value("event_id", self.event_combo.itemData(index))
            self.show_entity(self.entity)

    def new_event(self) -> Event | None:
        node: TimelineNode = self.entity
        if node is None or self.read_only or self.story.event(node.event_id) is not None:
            return None
        event = Event(title=node.title, place_id=node.place_id, character_ids=list(node.character_ids),
                      notes=node.notes)
        self.story.events.append(event)
        self.set_value("event_id", event.id)
        self.show_entity(node)
        return event

    def extra_read_only(self, read_only: bool) -> None:
        group = self.entity is not None and bool(self.timeline.children(self.entity.id))
        for widget in (self.start_spin, self.end_spin):
            widget.setEnabled(not read_only and not group)
        for widget in (self.event_combo, self.delete_button):
            widget.setEnabled(not read_only)
        self.new_event_button.setEnabled(not read_only and self.entity is not None
                                         and self.story.event(self.entity.event_id) is None)

    def focus_title(self) -> None:
        self.title_edit.setFocus()
        self.title_edit.selectAll()


class TimelineView(QWidget):
    """`changed` means the story's data was edited here."""

    changed = Signal()
    variant_changed = Signal()  # another variant is shown (not an edit)
    open_requested = Signal(str)
    chapter_activated = Signal(int)
    message = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.story = Story()
        self.chapter_titles: Callable[[], list[str]] = lambda: []
        self.read_only = False
        self._filling = False
        self._fit_pending = False  # fit once the view is shown at its real size

        self.variant_combo = QComboBox()
        self.variant_combo.setEditable(True)
        self.variant_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        set_tip(self.variant_combo, "Timeline variant", "Pick the variant to show.",
                "Type here to rename it.")
        self.variant_combo.setMinimumContentsLength(14)
        self.variant_combo.activated.connect(self._variant_chosen)
        self.variant_combo.lineEdit().editingFinished.connect(self._rename_variant)
        self.duplicate_button = QPushButton("Duplicate")
        set_tip(self.duplicate_button, "Duplicate the variant", "A copy of this variant, to try another order of events.",
                note("The two change independently."))
        self.duplicate_button.clicked.connect(self.duplicate_variant)
        self.new_variant_button = QPushButton("New")
        set_tip(self.new_variant_button, "New variant", "An empty timeline variant, in the same time units.")
        self.new_variant_button.clicked.connect(self.new_variant)
        self.delete_variant_button = QPushButton("Delete")
        set_tip(self.delete_variant_button, "Delete the variant", "Removes this variant with all its boxes (you are asked first).",
                note("The last variant can't be deleted."))
        self.delete_variant_button.clicked.connect(self.delete_variant)
        self.compare_combo = QComboBox()
        set_tip(self.compare_combo, "Compare with", "Shows where another variant differs, as dashed outlines:",
                "&nbsp;&nbsp;• <b>grey</b>: the box is elsewhere in this variant",
                f"&nbsp;&nbsp;• {warning('<b>red</b>')}: the box is missing here")
        self.compare_combo.activated.connect(lambda _index: self.show_current())

        self.unit_combo = QComboBox()
        for unit in UNITS:
            self.unit_combo.addItem(f"{unit}s", unit)
        set_tip(self.unit_combo, "Time unit", "What one step of the time axis is.",
                note("Boxes keep their dates when you change it."))
        self.unit_combo.activated.connect(self._unit_chosen)
        self.calendar_box = QCheckBox("from")
        set_tip(self.calendar_box, "Calendar dates", "Shows dates instead of numbers on the axis;",
                "time 1 is the date beside.")
        self.calendar_box.toggled.connect(self._calendar_changed)
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDateRange(QDate(1, 1, 1), QDate(9999, 12, 31))
        self.date_edit.dateChanged.connect(self._calendar_changed)
        set_tip(self.date_edit, "First date", "The calendar date of time 1.")

        top = QHBoxLayout()
        top.setContentsMargins(6, 6, 6, 0)
        top.addWidget(QLabel("Variant"))
        top.addWidget(self.variant_combo)
        for button in (self.duplicate_button, self.new_variant_button, self.delete_variant_button):
            top.addWidget(button)
        top.addSpacing(12)
        top.addWidget(QLabel("Compare with"))
        top.addWidget(self.compare_combo)
        top.addSpacing(12)
        top.addWidget(QLabel("Time in"))
        top.addWidget(self.unit_combo)
        top.addWidget(self.calendar_box)
        top.addWidget(self.date_edit)
        top.addStretch()

        self.graph = TimelineGraph()
        self.add_box_button = QPushButton("Add box")
        set_tip(self.add_box_button, "Add a box", "A new box in the middle of the view.",
                "With a group selected, the box goes into that group.",
                f"{kbd('Double-click')} the timeline (or inside a group) to add one there.")
        self.add_box_button.clicked.connect(self.graph.add_node_in_view)
        self.fit_button = fit_button = QPushButton("Fit")
        fit_button.clicked.connect(self.graph.fit)
        set_tip(fit_button, "Fit", "Zooms so that every box shows.")
        self.zoom_out_button, self.zoom_in_button = zoom_out, zoom_in = QToolButton(), QToolButton()
        zoom_out.setText("−")
        zoom_in.setText("+")
        set_tip(zoom_out, "Zoom out", "Shows more time.", keys="Ctrl+wheel")
        set_tip(zoom_in, "Zoom in", "Shows less time, in more detail.", keys="Ctrl+wheel")
        zoom_out.clicked.connect(lambda: self.graph.zoom_by(-1))
        zoom_in.clicked.connect(lambda: self.graph.zoom_by(1))
        self.add_inside_button = QPushButton("Add inside")
        set_tip(self.add_inside_button, "Add inside", "Adds a box inside the selected box,",
                "which becomes a group: break a big event down into smaller ones.",
                note("The first box takes the whole time of the group."))
        self.add_inside_button.clicked.connect(self.add_inside)
        self.group_button = QPushButton("Group")
        set_tip(self.group_button, "Group", "Puts the selected boxes in a new group.",
                f"{kbd('Ctrl+click')} to select several.",
                note("They must all be in the same group, or all on the timeline itself."))
        self.group_button.clicked.connect(lambda: self.graph.group_nodes(self.graph.selected_nodes()))
        self.ungroup_button = QPushButton("Ungroup")
        set_tip(self.ungroup_button, "Ungroup", "Takes the selected boxes out of their group;",
                "each goes next to the group it was in.")
        self.ungroup_button.clicked.connect(lambda: self.graph.take_out(self.graph.selected_nodes()))
        self.expand_all_button = QToolButton()
        self.expand_all_button.setText("Expand all")
        set_tip(self.expand_all_button, "Expand all", "Opens every group to show the boxes in it.")
        self.expand_all_button.clicked.connect(lambda: self.graph.set_all_collapsed(False))
        self.collapse_all_button = QToolButton()
        self.collapse_all_button.setText("Collapse all")
        set_tip(self.collapse_all_button, "Collapse all", "Closes every group into one box.")
        self.collapse_all_button.clicked.connect(lambda: self.graph.set_all_collapsed(True))
        graph_bar = QHBoxLayout()
        graph_bar.addWidget(self.add_box_button)
        for button in (self.add_inside_button, self.group_button, self.ungroup_button, self.expand_all_button,
                       self.collapse_all_button):
            graph_bar.addWidget(button)
        graph_bar.addSpacing(8)
        graph_bar.addWidget(fit_button)
        graph_bar.addWidget(zoom_out)
        graph_bar.addWidget(zoom_in)
        graph_bar.addStretch(1)
        graph_area = QWidget()
        graph_layout = QVBoxLayout(graph_area)
        graph_layout.setContentsMargins(6, 6, 0, 6)
        graph_layout.addLayout(graph_bar)
        graph_layout.addWidget(self.graph, 1)

        self.form = NodeForm()
        form_scroll = QScrollArea()
        form_scroll.setWidgetResizable(True)
        form_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        form_scroll.setWidget(self.form)
        self.form.panel = form_scroll  # the details show only while one box is selected
        form_scroll.setMinimumWidth(320)
        timeline_page = QSplitter()
        timeline_page.setChildrenCollapsible(False)
        timeline_page.addWidget(graph_area)
        timeline_page.addWidget(form_scroll)
        timeline_page.setStretchFactor(0, 1)
        timeline_page.setSizes([800, 360])

        self.graph.rebuilt.connect(self._update_view_buttons)
        self.chapters_graph = ChaptersGraph()
        self.chapters_fit_button = chapters_fit = QPushButton("Fit")
        chapters_fit.clicked.connect(self.chapters_graph.fit)
        set_tip(chapters_fit, "Fit", "Zooms so that every chapter and event shows.")
        chapters_bar = QHBoxLayout()
        chapters_bar.addWidget(chapters_fit)
        chapters_bar.addStretch(1)
        chapters_page = QWidget()
        chapters_layout = QVBoxLayout(chapters_page)
        chapters_layout.setContentsMargins(6, 6, 6, 6)
        chapters_layout.addLayout(chapters_bar)
        chapters_layout.addWidget(self.chapters_graph, 1)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(timeline_page, "Timeline")
        self.tabs.addTab(chapters_page, "Chapters")
        self.tabs.setTabToolTip(TIMELINE_TAB, tip_text("Timeline", "Boxes placed in time on named lanes,",
                                                       "joined by “leads to” arrows; boxes can hold boxes.",
                                                       note("Hover a box or a button to see what it does.")))
        self.tabs.setTabToolTip(CHAPTERS_TAB, tip_text(
            "Chapters", "Which chapters tell which events.",
            note("Lines that cross: the story is told out of order."),
            f"{kbd('Shift+drag')} between a chapter and an event to link them",
            f"{kbd('Right-click')} a line to remove it · {kbd('double-click')} a box to open it",
            f"{kbd('Ctrl+wheel')} to zoom"))
        self.tabs.currentChanged.connect(lambda _index: self.refresh())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.tabs, 1)

        graph = self.graph
        graph.changed.connect(self.changed)
        graph.message.connect(self.message)
        graph.open_requested.connect(self.open_requested)
        graph.node_selected.connect(self._show_selected)
        graph.edit_requested.connect(self._edit_node)
        self.form.edited.connect(self._node_edited)
        self.form.place_added.connect(lambda _place: self.changed.emit())
        self.form.open_requested.connect(self.open_requested)
        self.form.span_changed.connect(graph.set_span)
        self.form.delete_button.clicked.connect(lambda: self.form.entity and graph.delete_node(self.form.entity))
        self.chapters_graph.changed.connect(self.changed)
        self.chapters_graph.open_requested.connect(self.open_requested)
        self.chapters_graph.chapter_activated.connect(self.chapter_activated)

    def _show_selected(self, node: TimelineNode | None) -> None:
        """The form edits one box; with several selected it says how many."""
        count = len(self.graph.selected_nodes())
        self.form.nothing_label.setText(f"Details\n{count} boxes selected" if count > 1 else NOTHING_SELECTED)
        self.form.show_entity(node)
        self._update_group_buttons()

    def _update_group_buttons(self) -> None:
        graph = self.graph
        selected, single = graph.selected_nodes(), graph.selected_node()
        editable = not self.read_only
        self.add_inside_button.setEnabled(editable and single is not None)
        self.group_button.setEnabled(editable and graph.can_group(selected))
        self.ungroup_button.setEnabled(editable and graph.can_take_out(selected))
        groups = graph.visible_groups()
        self.expand_all_button.setEnabled(any(node.collapsed for node in groups))
        self.collapse_all_button.setEnabled(any(not node.collapsed for node in groups))

    def add_inside(self) -> TimelineNode | None:
        group = self.graph.selected_node()
        if group is None or self.read_only:
            return None
        return self.graph.add_inside(group)  # the group stays selected for more

    def set_read_only(self, read_only: bool) -> None:
        """Variants can still be looked at and compared, but nothing changes."""
        self.read_only = read_only
        self.graph.set_read_only(read_only)
        self.chapters_graph.read_only = read_only
        self.form.set_read_only(read_only)
        self.variant_combo.lineEdit().setReadOnly(read_only)
        for widget in (self.duplicate_button, self.new_variant_button, self.add_box_button, self.unit_combo,
                       self.calendar_box, self.date_edit):
            widget.setEnabled(not read_only)
        self.delete_variant_button.setEnabled(not read_only and len(self.story.timelines) > 1)
        self._update_group_buttons()

    def _update_view_buttons(self) -> None:
        graph = self.graph
        self.fit_button.setEnabled(bool(graph.timeline.nodes))
        self._update_group_buttons()
        self.zoom_in_button.setEnabled(graph.pixels_per_unit < MAX_PIXELS_PER_UNIT)
        self.zoom_out_button.setEnabled(graph.pixels_per_unit > MIN_PIXELS_PER_UNIT)

    # --- variants -------------------------------------------------------------------------

    @property
    def timeline(self) -> Timeline:
        wanted = self.story.document_settings.get(VARIANT_SETTING)
        return next((item for item in self.story.timelines if item.id == wanted), self.story.timelines[0])

    def set_story(self, story: Story) -> None:
        self.story = story
        if not story.timelines:
            story.timelines.append(Timeline())
        self.form.set_story(story)
        self._fit_pending = True
        self.show_current(fit=self.isVisible())

    def refresh(self) -> None:
        """Shows edits made elsewhere (event titles, chapters)."""
        self.show_current(fit=self._fit_pending and self.isVisible())

    def select_variant(self, timeline: Timeline) -> None:
        self.story.document_settings[VARIANT_SETTING] = timeline.id
        self.show_current(fit=True)
        self.variant_changed.emit()

    def show_current(self, fit: bool = False) -> None:
        timeline = self.timeline
        compare_id = self.compare_combo.currentData()
        self._filling = True
        self.variant_combo.clear()
        self.compare_combo.clear()
        self.compare_combo.addItem("nothing", None)
        for item in self.story.timelines:
            self.variant_combo.addItem(item.name, item.id)
            if item is not timeline:
                self.compare_combo.addItem(item.name, item.id)
        self.variant_combo.setCurrentIndex(self.variant_combo.findData(timeline.id))
        self.compare_combo.setCurrentIndex(max(self.compare_combo.findData(compare_id), 0))
        self.delete_variant_button.setEnabled(len(self.story.timelines) > 1 and not self.read_only)
        self.compare_combo.setEnabled(len(self.story.timelines) > 1)
        self.unit_combo.setCurrentIndex(max(self.unit_combo.findData(timeline.unit), 0))
        date = start_date(timeline)
        self.calendar_box.setChecked(date is not None)
        self.date_edit.setEnabled(date is not None and not self.read_only)
        if date is not None:
            self.date_edit.setDate(date)
        self._filling = False

        compare = next((item for item in self.story.timelines if item.id == self.compare_combo.currentData()), None)
        self.form.timeline = timeline
        self.graph.show_timeline(self.story, timeline, compare)
        if fit:
            self._fit_pending = False
            self.graph.fit()
        if self.tabs.currentIndex() == CHAPTERS_TAB:
            self.chapters_graph.show_story(self.story, timeline, self.chapter_titles())
            if fit:
                self.chapters_graph.fit()
            self.chapters_fit_button.setEnabled(bool(self.chapters_graph.chapter_boxes or
                                                     self.chapters_graph.event_boxes))

    def _variant_chosen(self, index: int) -> None:
        timeline = next((item for item in self.story.timelines if item.id == self.variant_combo.itemData(index)),
                        None)
        if timeline is not None:
            self.select_variant(timeline)

    def _rename_variant(self) -> None:
        if self.read_only:
            return None
        if self._filling:
            return
        name = self.variant_combo.currentText().strip()
        timeline = self.timeline
        if name and name != timeline.name:
            timeline.name = name
            self.show_current()
            self.changed.emit()

    def unique_name(self, base: str) -> str:
        names = {item.name for item in self.story.timelines}
        if base not in names:
            return base
        number = 2
        while f"{base} {number}" in names:
            number += 1
        return f"{base} {number}"

    def duplicate_variant(self) -> Timeline:
        if self.read_only:
            return None
        copy = self.timeline.duplicate(self.unique_name(f"{self.timeline.name} copy"))
        self.story.timelines.append(copy)
        self.select_variant(copy)
        self.changed.emit()
        return copy

    def new_variant(self) -> Timeline:
        if self.read_only:
            return None
        current = self.timeline
        timeline = Timeline(name=self.unique_name("Variant"), unit=current.unit, start_date=current.start_date)
        self.story.timelines.append(timeline)
        self.select_variant(timeline)
        self.changed.emit()
        return timeline

    def delete_variant(self) -> None:
        if self.read_only:
            return None
        if len(self.story.timelines) < 2:
            return
        timeline = self.timeline
        answer = QMessageBox.question(self, "Delete variant",
                                      f"Delete the timeline variant “{timeline.name}” and its "
                                      f"{len(timeline.nodes)} boxes?",
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.story.timelines = [item for item in self.story.timelines if item is not timeline]
        self.select_variant(self.story.timelines[0])
        self.changed.emit()

    # --- time axis -------------------------------------------------------------------------

    def _unit_chosen(self, index: int) -> None:
        if self.read_only:
            return None
        unit = self.unit_combo.itemData(index)
        if unit == self.timeline.unit:
            return
        change_unit(self.timeline, unit)
        self.show_current(fit=True)
        self.changed.emit()

    def _calendar_changed(self) -> None:
        if self.read_only:
            return None
        if self._filling:
            return
        self.date_edit.setEnabled(self.calendar_box.isChecked())
        value = self.date_edit.date().toString("yyyy-MM-dd") if self.calendar_box.isChecked() else ""
        if value != self.timeline.start_date:
            self.timeline.start_date = value
            self.show_current()
            self.changed.emit()

    # --- boxes ------------------------------------------------------------------------------

    def _edit_node(self, node: TimelineNode) -> None:
        self.graph.select_node(node.id)
        self.form.focus_title()

    def _node_edited(self, node: TimelineNode) -> None:
        self.graph.sync_node(node)
        self.changed.emit()
