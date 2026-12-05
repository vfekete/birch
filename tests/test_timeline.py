import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from birch.model import Character, Event, Place, Timeline, TimelineEdge, TimelineNode
from birch.model.story import Story
from birch.storage.birch_file import load_story, save_story
from birch.ui.boards.events_board import EventsBoard
from birch.ui.graph.chapters_graph import MISSING, event_times
from birch.ui.graph.time_axis import span_label, tick_step, time_label
from birch.ui.graph.timeline_graph import LANE_HEIGHT, free_lane
from birch.ui.main_window import MainWindow
from birch.ui.timeline_view import CHAPTERS_TAB, VARIANT_SETTING, TimelineView


def sample_story():
    arrive, letter, past = Event(title="Arrive", chapters=["One"]), Event(title="Letter", chapters=["Two"]), \
        Event(title="Childhood", chapters=["Three", "Gone"])
    timeline = Timeline(name="Main")
    first = TimelineNode(start=1, end=3, lane=0, event_id=arrive.id)
    second = TimelineNode(start=3, end=4, lane=1, event_id=letter.id)
    third = TimelineNode(title="Storm", start=2, end=6, lane=2)
    timeline.nodes = [first, second, third]
    timeline.edges = [TimelineEdge(first.id, second.id, "finds")]
    story = Story(events=[arrive, letter, past], timelines=[timeline])
    return story, timeline, (first, second, third)


def make_view(qtbot, story, titles=("One", "Two", "Three")):
    view = TimelineView()
    qtbot.addWidget(view)
    view.chapter_titles = lambda: list(titles)
    view.resize(1200, 700)
    view.show()
    view.set_story(story)
    return view


# --- model and labels ------------------------------------------------------------------

def test_duplicate_gets_new_ids_and_keeps_arrows():
    _story, timeline, (first, second, _third) = sample_story()
    copy = timeline.duplicate("Alt")
    assert copy.name == "Alt" and copy.id != timeline.id
    assert {node.id for node in copy.nodes}.isdisjoint({node.id for node in timeline.nodes})
    edge = copy.edges[0]
    assert (copy.node(edge.from_id).start, copy.node(edge.to_id).start) == (1, 3)
    copy.nodes[0].lane = 5
    assert first.lane == 0


def test_removing_nodes_and_entities_cleans_the_timeline():
    story, timeline, (first, second, third) = sample_story()
    anna, cafe = Character(name="Anna"), Place(name="Café")
    story.characters, story.places = [anna], [cafe]
    third.character_ids, third.place_id = [anna.id], cafe.id
    story.remove_character(anna.id)
    story.remove_place(cafe.id)
    assert third.character_ids == [] and third.place_id is None
    timeline.remove_node(first.id)
    assert timeline.edges == []


def test_saved_timelines_round_trip(tmp_path):
    story, timeline, _nodes = sample_story()
    timeline.unit, timeline.start_date = "month", "1961-05-01"
    save_story(story, tmp_path / "t.birch")
    loaded = load_story(tmp_path / "t.birch")
    assert loaded.timelines[0].unit == "month" and loaded.timelines[0].start_date == "1961-05-01"
    assert loaded.timelines[0].edges[0].label == "finds"
    assert loaded.events[2].chapters == ["Three", "Gone"]


@pytest.mark.parametrize("unit, start, time, expected", [
    ("day", "", 3, "Day 3"),
    ("year", "", 2.5, "Year 2.5"),
    ("day", "1961-05-12", 1, "12 May 1961"),
    ("day", "1961-05-12", 21, "1 Jun 1961"),
    ("week", "1961-05-12", 2, "19 May 1961"),
    ("month", "1961-05-12", 9, "Jan 1962"),
    ("year", "1961-05-12", 0, "1960"),
    ("hour", "1961-05-12", 25, "13 May 1961, 00:00"),
])
def test_time_labels(unit, start, time, expected):
    assert time_label(Timeline(unit=unit, start_date=start), time) == expected


def test_span_label_and_ticks():
    timeline = Timeline()
    assert span_label(timeline, 3, 5) == "Day 3 – Day 4"
    assert span_label(timeline, 3, 4) == "Day 3"
    assert tick_step(80) == 1 and tick_step(10) == 10


# --- timeline graph ------------------------------------------------------------------------

def test_graph_draws_boxes_and_arrows(qtbot):
    story, timeline, (first, _second, _third) = sample_story()
    view = make_view(qtbot, story)
    graph = view.graph
    assert len(graph.items) == 3 and len(graph.edge_items) == 1
    item = graph.items[first.id]
    assert item.pos().x() == graph.x_of(1)
    assert item.width == 2 * graph.pixels_per_unit


def test_boxes_move_freely_and_lose_their_time_sideways(qtbot, tmp_path):
    story, timeline, (first, second, third) = sample_story()
    view = make_view(qtbot, story)
    graph = view.graph
    changes = []
    graph.changed.connect(lambda: changes.append(1))
    item = graph.items[first.id]
    item.setPos(QPointF(graph.x_of(1), graph.y_of(3)))  # straight down: the time stays
    graph.node_item_released(item)
    assert first.lane == 3 and first.timed and (first.start, first.end) == (1, 3) and changes

    graph.select_node(first.id)
    item.setPos(QPointF(graph.x_of(20), graph.y_of(3)))  # sideways: stays there, time cleared
    graph.node_item_released(item)
    assert not first.timed and first.start == pytest.approx(20) and first.end - first.start == pytest.approx(2)
    assert item.pos().x() == pytest.approx(graph.x_of(20))
    assert view.form.start_spin.text().strip() == "" and "No time" in view.form.span_label.text()
    assert first.event_id not in event_times(timeline)

    path = tmp_path / "moved.birch"
    save_story(story, path)
    assert not load_story(path).timelines[0].nodes[0].timed

    item.setPos(QPointF(graph.x_of(3), graph.y_of(2)))  # Storm (2-6) is there
    messages = []
    graph.message.connect(messages.append)
    graph.node_item_released(item)
    assert messages and first.lane == 3 and first.start == pytest.approx(20) and not first.timed

    view.form.end_spin.setValue(9)  # typing a time gives it one again, keeping its length
    assert first.timed and (first.start, first.end) == (pytest.approx(7), 9)


def test_adding_a_box_finds_a_free_lane(qtbot):
    story, timeline, (first, _second, _third) = sample_story()
    view = make_view(qtbot, story)
    node = view.graph.add_node(2, 0)
    assert node.lane == 1  # Arrive (1-3) takes lane 0; Letter starts at 3, so lane 1 is free
    assert view.form.entity is node
    assert free_lane(timeline, TimelineNode(start=10, end=11), 0) == 0


def test_double_click_on_empty_space_adds_a_box(qtbot):
    story, timeline, _nodes = sample_story()
    view = make_view(qtbot, story)
    graph = view.graph
    point = graph.mapFromScene(QPointF(graph.x_of(12.5), 4 * LANE_HEIGHT + 10))
    QTest.mouseDClick(graph.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    node = timeline.nodes[-1]
    assert (node.start, node.end, node.lane) == (12, 13, 4)


def test_form_changes_the_time_span(qtbot):
    story, timeline, (first, second, third) = sample_story()
    view = make_view(qtbot, story)
    view.graph.select_node(second.id)
    form = view.form
    assert form.start_spin.value() == 3
    form.end_spin.setValue(2)  # before the start: becomes start + 1
    assert (second.start, second.end) == (3, 4)
    form.start_spin.setValue(10)
    assert (second.start, second.end) == (10, 11)
    assert view.graph.items[second.id].pos().x() == view.graph.x_of(10)
    form.start_spin.setValue(2)  # would cover Arrive on lane 0? no: lane 1 is free at 2-3
    assert second.lane == 1
    view.graph.select_node(first.id)
    form.end_spin.setValue(4)  # now covers Letter? Letter is on lane 1, Arrive on lane 0: fine
    assert first.lane == 0


def test_form_links_and_creates_events(qtbot):
    story, timeline, (first, second, third) = sample_story()
    view = make_view(qtbot, story)
    opened = []
    view.open_requested.connect(opened.append)
    view.graph.select_node(third.id)
    form = view.form
    assert form.new_event_button.isEnabled() and not form.open_event_button.isEnabled()
    event = form.new_event()
    assert third.event_id == event.id and event.title == "Storm"
    form.open_event_button.click()
    assert opened == [event.id]
    form.event_combo.setCurrentIndex(0)
    form.event_combo.activated.emit(0)
    assert third.event_id is None


def test_connect_rename_and_delete_arrows(qtbot):
    story, timeline, (first, second, third) = sample_story()
    view = make_view(qtbot, story)
    graph = view.graph
    messages = []
    graph.message.connect(messages.append)
    edge = graph.connect_nodes(third, first)
    assert edge in timeline.edges and "back in time" in messages[-1]
    assert graph.connect_nodes(third, first) is edge  # no duplicates
    arrow = next(item for item in graph.edge_items if item.edge is edge)
    assert arrow.goes_back()
    assert not arrow.label.isVisible()  # empty label
    arrow.label.start_editing()
    arrow.label.setPlainText("causes")
    arrow.label.finish_editing(keep=True)
    assert edge.label == "causes"
    graph.delete_edge(edge)
    assert edge not in timeline.edges


def test_shift_drag_connects_boxes(qtbot):
    story, timeline, (first, second, third) = sample_story()
    view = make_view(qtbot, story)
    graph = view.graph
    start = graph.mapFromScene(graph.items[third.id].sceneBoundingRect().center())
    end = graph.mapFromScene(graph.items[second.id].sceneBoundingRect().center())
    viewport = graph.viewport()
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, start)
    QTest.mouseMove(viewport, end)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, end)
    assert (timeline.edges[-1].from_id, timeline.edges[-1].to_id) == (third.id, second.id)
    assert (third.start, third.lane) == (2, 2)


def test_node_menu_deletes_and_connects(qtbot):
    story, timeline, (first, second, third) = sample_story()
    view = make_view(qtbot, story)
    menu = view.graph.node_menu(view.graph.items[first.id])
    leads_to = next(action.menu() for action in menu.actions() if action.text() == "Leads to")
    next(action for action in leads_to.actions() if action.text().startswith("Storm")).trigger()
    assert timeline.edges[-1].to_id == third.id
    next(action for action in menu.actions() if action.text() == "Delete box").trigger()
    assert first not in timeline.nodes and all(first.id not in (e.from_id, e.to_id) for e in timeline.edges)


def test_zoom_keeps_the_time_under_the_mouse(qtbot):
    story, _timeline, _nodes = sample_story()
    view = make_view(qtbot, story)
    graph = view.graph
    before = graph.time_at(graph.mapToScene(200, 0).x())
    graph.zoom_by(2, 200)
    after = graph.time_at(graph.mapToScene(200, 0).x())
    assert abs(after - before) < 0.1


# --- variants -------------------------------------------------------------------------------

def test_variants_duplicate_rename_switch_and_delete(qtbot, monkeypatch):
    story, timeline, (first, _second, _third) = sample_story()
    view = make_view(qtbot, story)
    copy = view.duplicate_variant()
    assert copy.name == "Main copy" and view.timeline is copy
    assert story.document_settings[VARIANT_SETTING] == copy.id
    view.graph.items[copy.nodes[0].id].setPos(0, view.graph.y_of(4))
    view.graph.node_item_released(view.graph.items[copy.nodes[0].id])
    assert copy.nodes[0].lane == 4 and first.lane == 0

    view.variant_combo.setEditText("Flashback first")
    view.variant_combo.lineEdit().editingFinished.emit()
    assert copy.name == "Flashback first"

    view.compare_combo.setCurrentIndex(1)
    view.show_current()
    assert [(node.lane, matched) for node, matched in view.graph.compare_differences()] == [(0, True)]

    view.variant_combo.setCurrentIndex(0)
    view.variant_combo.activated.emit(0)
    assert view.timeline is timeline
    new = view.new_variant()
    assert new.name == "Variant" and new.nodes == []

    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    view.delete_variant()
    assert new not in story.timelines and len(story.timelines) == 2


def test_unit_and_calendar(qtbot):
    story, timeline, _nodes = sample_story()
    view = make_view(qtbot, story)
    view.unit_combo.setCurrentIndex(view.unit_combo.findData("year"))
    view.unit_combo.activated.emit(view.unit_combo.currentIndex())
    assert timeline.unit == "year"
    view.calendar_box.setChecked(True)
    assert timeline.start_date == view.date_edit.date().toString("yyyy-MM-dd")
    view.calendar_box.setChecked(False)
    assert timeline.start_date == ""


# --- chapters graph -------------------------------------------------------------------------

def test_chapters_graph_orders_events_by_time_and_shows_missing_chapters(qtbot):
    story, timeline, (first, second, _third) = sample_story()
    first.start, first.end = 20, 21  # Arrive now happens after Letter
    view = make_view(qtbot, story)
    view.tabs.setCurrentIndex(CHAPTERS_TAB)
    graph = view.chapters_graph
    assert [event.title for event in graph.ordered_events()] == ["Letter", "Arrive", "Childhood"]
    assert [box.kind for box in graph.chapter_boxes][-1] == MISSING
    assert len(graph.links) == 4
    assert graph.event_boxes[story.events[2].id].subtitle == "not on this timeline"


def test_chapters_graph_links_unlinks_and_relinks(qtbot):
    story, timeline, _nodes = sample_story()
    view = make_view(qtbot, story)
    view.tabs.setCurrentIndex(CHAPTERS_TAB)
    graph = view.chapters_graph
    arrive, letter, past = story.events
    pair = graph._linkable(graph.event_boxes[arrive.id], graph.chapter_boxes[2])
    graph.link(*pair)
    assert arrive.chapters == ["One", "Three"]
    graph.unlink("One", arrive.id)
    assert arrive.chapters == ["Three"]
    assert graph._linkable(graph.chapter_boxes[0], graph.chapter_boxes[1]) is None
    graph.relink("Gone", "Two")
    assert past.chapters == ["Three", "Two"]
    assert all(box.kind != MISSING for box in graph.chapter_boxes)


def test_chapters_graph_shift_drag(qtbot):
    story, _timeline, _nodes = sample_story()
    view = make_view(qtbot, story)
    view.tabs.setCurrentIndex(CHAPTERS_TAB)
    graph = view.chapters_graph
    arrive = story.events[0]
    start = graph.mapFromScene(graph.chapter_boxes[1].sceneBoundingRect().center())
    end = graph.mapFromScene(graph.event_boxes[arrive.id].sceneBoundingRect().center())
    viewport = graph.viewport()
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, start)
    QTest.mouseMove(viewport, end)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, end)
    assert arrive.chapters == ["One", "Two"]


def test_event_form_ticks_chapters(qtbot):
    story, _timeline, _nodes = sample_story()
    board = EventsBoard()
    qtbot.addWidget(board)
    board.form.chapter_titles = lambda: ["One", "Two", "Three"]
    board.show()
    board.set_story(story)
    board.select(story.events[2].id)
    checklist = board.event_form.chapters_list
    assert checklist.count() == 4  # three chapters and the missing one
    assert "no such chapter" in checklist.item(3).text()
    checklist.set_ticked("Gone", False)
    checklist.set_ticked("One", True)
    assert story.events[2].chapters == ["One", "Three"]


# --- main window ---------------------------------------------------------------------------

@pytest.fixture
def window(qtbot, settings):
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


def test_timeline_section_follows_the_manuscript(qtbot, window):
    story, timeline, _nodes = sample_story()
    story.manuscript_html = "<h1>One</h1><p>a</p><h1>Two</h1><p>b</p><h1>Three</h1><p>c</p>"
    window.document.story = story
    window.document.story_replaced.emit()
    qtbot.waitUntil(lambda: not window._loading_story)
    assert window.chapter_titles() == ["One", "Two", "Three"]
    window.show_section("timeline")
    view = window.timeline_view
    view.tabs.setCurrentIndex(CHAPTERS_TAB)
    assert [box.title for box in view.chapters_graph.chapter_boxes] == ["One", "Two", "Three", "Gone"]
    view.chapters_graph.chapter_activated.emit(1)
    assert window.section_stack.currentWidget() is window.chapters_view
    assert window.chapters_view.chapter_panel.list.currentRow() == 1

    window.show_section("timeline")
    view.graph.add_node(30, 0, "New")
    assert window.document.modified
    view.graph.open_requested.emit(story.events[0].id)
    assert window.boards["events"].current_entity is story.events[0]


# --- lane names --------------------------------------------------------------------------------

def test_lane_names_model():
    _story, timeline, (first, second, third) = sample_story()
    timeline.set_lane_name(2, "Weather")
    assert timeline.lane_names == ["", "", "Weather"] and timeline.lane_name(7) == ""
    timeline.insert_lane(1)
    assert (first.lane, second.lane, third.lane) == (0, 2, 3)
    assert timeline.lane_names == ["", "", "", "Weather"]
    timeline.remove_lane(1)
    assert (second.lane, timeline.lane_names) == (1, ["", "", "Weather"])
    with pytest.raises(ValueError):
        timeline.remove_lane(0)
    timeline.set_lane_name(2, "")
    assert timeline.lane_names == []  # trailing empty names are dropped
    copy = timeline.duplicate("Alt")
    timeline.set_lane_name(0, "Anna")
    assert copy.lane_names == []


def test_lane_names_are_typed_in_place(qtbot):
    story, timeline, (first, _second, _third) = sample_story()
    view = make_view(qtbot, story)
    graph = view.graph
    changes = []
    graph.changed.connect(lambda: changes.append(1))
    point = graph.mapFromScene(QPointF(graph.sceneRect().left() + 5, LANE_HEIGHT * 1.5))
    assert graph.lane_at_view_point(point) == 1
    QTest.mouseDClick(graph.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    editor = graph.lane_editor
    assert editor is not None and editor.placeholderText() == "lane 2"
    QTest.keyClicks(editor, "Mina")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    assert timeline.lane_names == ["", "Mina"] and changes and graph.lane_editor is None

    editor = graph.edit_lane_name(1)
    editor.setText("Lucy")
    QTest.keyClick(editor, Qt.Key.Key_Escape)
    assert timeline.lane_names == ["", "Mina"]
    assert len(timeline.nodes) == 3  # double-clicking the names column adds no box


def test_lane_menu_inserts_and_removes_lanes(qtbot):
    story, timeline, (first, second, third) = sample_story()
    view = make_view(qtbot, story)
    menu = view.graph.lane_menu(1)
    actions = {action.text(): action for action in menu.actions()}
    assert not actions["Remove this lane"].isEnabled()  # Letter is on lane 1
    actions["Insert a lane above"].trigger()
    assert (second.lane, third.lane) == (2, 3)
    actions = {action.text(): action for action in view.graph.lane_menu(1).actions()}
    assert actions["Remove this lane"].isEnabled()
    actions["Remove this lane"].trigger()
    assert (second.lane, third.lane) == (1, 2)


# --- changing the unit keeps the dates -----------------------------------------------------

def test_changing_the_unit_keeps_every_box_on_its_date():
    from birch.ui.graph.time_axis import change_unit
    timeline = Timeline(unit="day", start_date="1893-05-03")
    node = TimelineNode(start=109, end=110)  # 19 August 1893
    timeline.nodes = [node]
    labels = {}
    for unit in ("year", "month", "week", "hour", "day"):
        change_unit(timeline, unit)
        labels[unit] = time_label(timeline, node.start)
    assert labels == {"year": "1893", "month": "Aug 1893", "week": "19 Aug 1893",
                      "hour": "19 Aug 1893, 00:00", "day": "19 Aug 1893"}
    assert (node.start, node.end) == (109, 110)  # exactly, after the round trip


def test_changing_the_unit_without_a_calendar_uses_average_lengths():
    from birch.ui.graph.time_axis import change_unit
    timeline = Timeline(unit="day")
    node = TimelineNode(start=1, end=366.2425)
    timeline.nodes = [node]
    change_unit(timeline, "year")
    assert (node.start, node.end) == (1, 2)
    change_unit(timeline, "day")
    assert (node.start, node.end) == (1, 366.2425)


def test_unit_box_converts_and_fits(qtbot):
    story, timeline, (first, _second, _third) = sample_story()
    timeline.start_date = "1893-05-03"
    view = make_view(qtbot, story)
    view.unit_combo.setCurrentIndex(view.unit_combo.findData("week"))
    view.unit_combo.activated.emit(view.unit_combo.currentIndex())
    assert timeline.unit == "week"
    assert time_label(timeline, first.start) == "3 May 1893"


def test_selected_things_get_a_tinted_background(qapp):
    from PySide6.QtGui import QPalette

    from birch.ui.theme import selected_fill
    palette = QPalette()
    base = palette.color(QPalette.ColorRole.Base)
    assert selected_fill(palette) != base
    assert selected_fill(palette, base) == selected_fill(palette)


def test_timeline_buttons_that_cannot_act_are_off(qtbot):
    view = make_view(qtbot, Story())
    assert not view.fit_button.isEnabled()  # no boxes
    assert not view.compare_combo.isEnabled()  # only one variant
    view.graph.add_node(1, 0)
    assert view.fit_button.isEnabled()
    view.graph.set_pixels_per_unit(10_000)
    assert not view.zoom_in_button.isEnabled() and view.zoom_out_button.isEnabled()
    view.duplicate_variant()
    assert view.compare_combo.isEnabled()


def test_delete_key_removes_the_selected_box(qtbot):
    timeline = Timeline(nodes=[TimelineNode(title="Arrival", start=1, end=2), TimelineNode(title="Ball", start=3, end=4)])
    view = make_view(qtbot, Story(timelines=[timeline]))
    first = timeline.nodes[0]
    view.graph.select_node(first.id)
    view.graph.setFocus()
    QTest.keyClick(view.graph, Qt.Key.Key_Delete)
    assert [node.title for node in timeline.nodes] == ["Ball"]
    QTest.keyClick(view.graph, Qt.Key.Key_Delete)  # nothing selected: nothing happens
    assert len(timeline.nodes) == 1


def test_selected_boxes_move_and_delete_together(qtbot):
    story, timeline, (first, second, third) = sample_story()
    view = make_view(qtbot, story)
    graph = view.graph
    graph.items[first.id].setSelected(True)
    graph.items[second.id].setSelected(True)
    assert view.form.entity is None and "2 boxes selected" in view.form.nothing_label.text()
    for node in (first, second):  # what Qt does when one of two selected boxes is dragged
        item = graph.items[node.id]
        item.setPos(item.pos() + QPointF(graph.x_of(20) - graph.x_of(0), LANE_HEIGHT * 3 + 7))
    graph.node_item_released(graph.items[first.id])
    assert (first.lane, second.lane) == (3, 4)
    for node in (first, second):
        assert not node.timed
        assert graph.items[node.id].pos().y() == graph.y_of(node.lane)  # both settle inside their lanes

    graph.items[third.id].setSelected(True)
    graph.setFocus()
    QTest.keyClick(graph, Qt.Key.Key_Delete)
    assert timeline.nodes == [] and timeline.edges == []
    assert "Nothing selected" in view.form.nothing_label.text()


def test_a_blocked_group_goes_back_together(qtbot):
    story, timeline, (first, second, third) = sample_story()
    view = make_view(qtbot, story)
    graph = view.graph
    for node in (first, second):
        graph.items[node.id].setSelected(True)
    for node in (first, second):  # one lane down: Letter (3-4) would land on Storm (2-6)
        graph.items[node.id].setPos(graph.items[node.id].pos() + QPointF(0, LANE_HEIGHT))
    graph.node_item_released(graph.items[first.id])
    assert (first.lane, second.lane) == (0, 1)
    assert graph.items[second.id].pos().y() == graph.y_of(1)
