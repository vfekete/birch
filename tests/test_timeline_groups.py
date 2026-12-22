"""Timeline groups: boxes holding boxes, laid out like summary rows, expanded or collapsed."""

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from birch.model import Timeline, TimelineEdge, TimelineNode
from birch.model.story import Story
from birch.storage.birch_file import load_story, save_story
from birch.ui.graph.timeline_graph import LANE_HEIGHT, make_layout
from birch.ui.timeline_view import TimelineView


def detective_story():
    """Something bad (lane 0) · Witness, a group of Who/Where/How (lane 1) · Murder (lane 2)."""
    timeline = Timeline(name="Main")
    bad = TimelineNode(title="Something bad", start=1, end=2, lane=0)
    witness = TimelineNode(title="Witness", lane=1)
    who = TimelineNode(title="Who", start=2, end=3, lane=0, parent_id=witness.id)
    where = TimelineNode(title="Where", start=3, end=4, lane=1, parent_id=witness.id)
    how = TimelineNode(title="How", start=4, end=6, lane=1, parent_id=witness.id)
    murder = TimelineNode(title="Murder", start=6, end=7, lane=2)
    timeline.nodes = [bad, witness, who, where, how, murder]
    timeline.edges = [TimelineEdge(bad.id, who.id), TimelineEdge(how.id, murder.id)]
    timeline.fit_groups()
    return Story(timelines=[timeline]), timeline, (bad, witness, who, where, how, murder)


def make_view(qtbot, story):
    view = TimelineView()
    qtbot.addWidget(view)
    view.resize(1200, 700)
    view.show()
    view.set_story(story)
    return view


# --- model -----------------------------------------------------------------------------------

def test_a_group_spans_its_boxes_and_keeps_the_span_when_emptied():
    _story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    assert (witness.start, witness.end) == (2, 6) and timeline.is_group(witness)
    how.end = 9
    assert timeline.fit_groups() == []  # nothing else on lane 1
    assert witness.end == 9
    who.timed = where.timed = how.timed = False
    timeline.fit_groups()
    assert not witness.timed
    for node in (who, where, how):
        timeline.remove_node(node.id)
    timeline.fit_groups()
    assert not timeline.is_group(witness) and (witness.start, witness.end) == (2, 9)


def test_a_group_that_grows_over_a_sibling_moves_down():
    _story, timeline, (bad, witness, who, *_rest) = detective_story()
    bad.lane = 1  # Something bad (1-2) next to Witness (2-6) on lane 1
    who.start = 1.5
    assert timeline.fit_groups() == [witness] and witness.lane == 2


def test_removing_a_group_removes_what_it_holds_and_their_arrows():
    _story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    timeline.remove_node(witness.id)
    assert timeline.nodes == [bad, murder] and timeline.edges == []


def test_group_ungroup_and_move_out():
    _story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    group = timeline.group([where, how], "Scene")
    assert (group.parent_id, group.lane, where.parent_id, where.lane, how.lane) == (witness.id, 1, group.id, 0, 0)
    assert (group.start, group.end) == (3, 6)
    with pytest.raises(ValueError):
        timeline.group([bad, where])  # not in the same place
    with pytest.raises(ValueError):
        timeline.move_into(witness, group)  # into itself

    kids = timeline.ungroup(group)
    assert kids == [where, how] and group not in timeline.nodes
    assert (where.parent_id, where.lane, how.lane) == (witness.id, 1, 1)

    timeline.move_out(how)  # next to Witness: lane 1 + 1, Murder (6-7) doesn't cover 4-6
    assert (how.parent_id, how.lane) == (None, 2)
    assert witness.end == 4


def test_lanes_and_duplicates_follow_the_groups():
    _story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    timeline.insert_lane(1)
    assert (witness.lane, murder.lane, who.lane, where.lane) == (2, 3, 0, 1)  # inner lanes stay
    with pytest.raises(ValueError):
        timeline.remove_lane(2)
    timeline.remove_lane(1)
    assert witness.lane == 1

    copy = timeline.duplicate("Alt")
    copied_witness = next(node for node in copy.nodes if node.title == "Witness")
    assert [node.title for node in copy.children(copied_witness.id)] == ["Who", "Where", "How"]
    assert copied_witness.id != witness.id


def test_groups_round_trip_and_broken_ones_are_repaired(tmp_path):
    story, timeline, (bad, witness, *_rest) = detective_story()
    witness.collapsed = True
    path = tmp_path / "groups.birch"
    save_story(story, path)
    loaded = load_story(path).timelines[0]
    loaded_witness = loaded.node(witness.id)
    assert loaded_witness.collapsed and len(loaded.children(witness.id)) == 3

    data = timeline.to_dict()
    data["nodes"][0]["parent_id"] = "gone"  # a group that isn't there
    data["nodes"][1]["parent_id"] = data["nodes"][2]["id"]  # Witness in its own box: a loop
    repaired = Timeline.from_dict(data)
    assert repaired.nodes[0].parent_id is None
    assert any(node.parent_id is None for node in repaired.nodes[1:3])


# --- layout ----------------------------------------------------------------------------------

def test_an_open_group_pushes_the_lanes_below_down():
    _story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    layout = make_layout(timeline)
    # lane 0 at 0 · lane 1 at 64: Witness's border, its title strip (24), its two lanes, 6 below · lane 2 at 222
    margin = (LANE_HEIGHT - 46) / 2
    assert layout.tops[bad.id] == margin and layout.tops[witness.id] == 66
    assert [layout.tops[node.id] for node in (who, where, how)] == [88 + margin, 152 + margin, 152 + margin]
    assert layout.blocks == {witness.id: 156} and layout.tops[murder.id] == 222 + margin
    assert layout.height == 286
    assert layout.lane_in(None, 150) == 1 and layout.lane_in(None, 286 + 2 * LANE_HEIGHT + 1) == 5
    assert layout.lane_in(witness.id, 200) == 1 and layout.lane_in(witness.id, 900) == 2  # one new lane

    witness.collapsed = True
    layout = make_layout(timeline)
    assert who.id not in layout.tops and layout.tops[murder.id] == 2 * LANE_HEIGHT + margin


# --- graph -----------------------------------------------------------------------------------

def test_collapsing_hides_the_boxes_and_their_arrows_go_to_the_group(qtbot):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    assert len(graph.items) == 6 and graph.items[witness.id].is_open()
    assert graph.items[murder.id].pos().y() == graph.y_of(2) == 231
    assert view.collapse_all_button.isEnabled() and not view.expand_all_button.isEnabled()

    changes = []
    graph.changed.connect(lambda: changes.append(1))
    graph.toggle_collapsed(witness)
    assert witness.collapsed and changes and set(graph.items) == {bad.id, witness.id, murder.id}
    assert not graph.items[witness.id].is_open()
    assert graph.items[murder.id].pos().y() == graph.y_of(2) == 2 * LANE_HEIGHT + 9
    ends = {(edge.source.node.title, edge.target.node.title) for edge in graph.edge_items}
    assert ends == {("Something bad", "Witness"), ("Witness", "Murder")}
    assert view.expand_all_button.isEnabled() and not view.collapse_all_button.isEnabled()

    graph.select_node(how.id)  # selecting a hidden box opens its group
    assert not witness.collapsed and graph.selected_node() is how


def test_clicking_the_border_button_toggles_the_group(qtbot):
    story, timeline, (_bad, witness, *_rest) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    item = graph.items[witness.id]
    point = graph.mapFromScene(item.mapToScene(item.chevron_rect().center()))
    QTest.mouseClick(graph.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    qtbot.waitUntil(lambda: witness.collapsed)
    assert len(graph.items) == 3
    item = graph.items[witness.id]
    point = graph.mapFromScene(item.mapToScene(item.chevron_rect().center()))  # ▸ on the collapsed box
    QTest.mouseClick(graph.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    qtbot.waitUntil(lambda: not witness.collapsed)


def test_an_open_group_is_only_a_border_and_its_boxes_share_its_colour(qtbot):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    item = graph.items[witness.id]
    inside = item.mapToScene(QPointF(item.width / 2, 100))  # within the border, below the title strip
    assert graph.item_at(inside) is None or graph.item_at(inside).node is not witness
    assert graph.item_at(item.mapToScene(QPointF(item.width / 2, 10))).node is witness  # the strip
    assert graph.color_of(who) == graph.color_of(how) == graph.group_color(witness)
    assert graph.color_of(bad) == graph.group_color(bad)


def test_a_selected_open_group_dims_what_is_not_in_it(qtbot):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    graph.select_node(witness.id)
    assert [graph.items[node.id].opacity() for node in (bad, witness, who, how, murder)] == [0.3, 1, 1, 1, 0.3]
    assert {edge.opacity() for edge in graph.edge_items} == {0.3}  # both arrows leave the group
    graph.select_node(bad.id)
    assert all(item.opacity() == 1 for item in graph.items.values())


def test_add_inside_turns_a_box_into_a_group(qtbot):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    graph.select_node(murder.id)
    assert view.add_inside_button.isEnabled() and not view.ungroup_button.isEnabled()
    node = view.add_inside()
    assert node.parent_id == murder.id and (node.start, node.end) == (6, 7)
    assert graph.selected_node() is murder and view.form.entity is murder  # the group stays selected
    assert timeline.is_group(murder) and graph.items[murder.id].is_open()
    graph.select_node(node.id)
    assert view.ungroup_button.isEnabled()  # the new box can be taken out again
    second = graph.add_inside(murder)
    assert (second.start, second.lane) == (6, 1)

    graph.select_node(murder.id)
    assert not view.form.start_spin.isEnabled() and "A group" in view.form.span_label.text()
    assert view.form.delete_button.text() == "Delete group"


def test_a_box_dragged_out_of_its_group_border_stays_in_and_the_group_grows(qtbot):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    item = graph.items[how.id]
    item.setPos(QPointF(graph.x_of(4), 600))  # straight down, below everything
    graph.node_item_released(item)
    assert (how.parent_id, how.lane, how.timed) == (witness.id, 2, True)  # a new lane of Witness
    qtbot.wait(1)
    item = graph.items[how.id]
    item.setPos(QPointF(graph.x_of(10), item.pos().y()))  # sideways, far past the border
    graph.node_item_released(item)
    assert how.parent_id == witness.id and not how.timed and (witness.start, witness.end) == (2, 12)
    qtbot.wait(1)
    assert graph.items[witness.id].width == pytest.approx(10 * graph.pixels_per_unit)

    item = graph.items[bad.id]  # a box of the timeline itself dropped on Witness's border stays out
    item.setPos(QPointF(graph.x_of(3), graph.items[who.id].pos().y()))
    graph.node_item_released(item)
    assert bad.parent_id is None and bad.lane == 0  # it would cover Witness on lane 1: back


def test_ungroup_takes_the_selected_boxes_out(qtbot):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    assert not view.ungroup_button.isEnabled()
    graph.select_node(how.id)
    assert view.ungroup_button.isEnabled()
    view.ungroup_button.click()
    assert how.parent_id is None and how.lane == 2 and witness.end == 4  # next to Witness: lane 1 + 1
    assert graph.selected_node() is how
    assert murder.lane == 2  # Murder (6-7) and How (4-6) share lane 2


def test_move_into_a_group_from_the_menu(qtbot):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    menu = graph.node_menu(graph.items[murder.id])
    move_into = next(action for action in menu.actions() if action.text() == "Move into").menu()
    [target] = move_into.actions()
    assert target.text() == "Witness"
    target.trigger()
    assert murder.parent_id == witness.id and witness.end == 7


def test_a_dragged_group_takes_its_boxes_along_and_keeps_its_time(qtbot):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    item = graph.items[witness.id]
    item.setPos(QPointF(graph.x_of(10), 200))  # sideways and down, below Murder (lanes as if Witness were shut)
    graph.node_item_moved(item)
    assert graph.items[who.id].pos() == QPointF(graph.x_of(10), 231)  # moved along: 97 + 134
    graph.node_item_released(item)
    assert (witness.lane, witness.start, who.lane, who.start) == (3, 2, 0, 2) and who.timed
    qtbot.wait(1)
    assert graph.items[who.id].pos() == QPointF(graph.x_of(2), 3 * LANE_HEIGHT + 24 + 9)


def test_grouping_and_dissolving_selected_boxes(qtbot):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    graph.items[bad.id].setSelected(True)
    graph.items[murder.id].setSelected(True)
    assert view.group_button.isEnabled()
    graph.items[who.id].setSelected(True)
    assert not view.group_button.isEnabled()  # Who is in another group
    graph.items[who.id].setSelected(False)
    view.group_button.click()
    group = graph.selected_node()
    assert group is not None and timeline.children(group.id) == [bad, murder]
    assert view.form.entity is group and (group.start, group.end) == (1, 7)
    assert group.lane == 0 and witness.lane == 1 and (bad.lane, murder.lane) == (0, 2)

    timeline.edges.append(TimelineEdge(group.id, witness.id))
    messages = []
    graph.message.connect(messages.append)
    graph.dissolve_group(group)
    assert group not in timeline.nodes and bad.lane == 0 and murder.lane == 2 and messages
    assert {node.id for node in graph.selected_nodes()} == {bad.id, murder.id}


def test_deleting_a_group_asks_first(qtbot, monkeypatch):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    answers = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: answers.pop())
    answers.append(QMessageBox.StandardButton.No)
    graph.delete_nodes([witness])
    assert witness in timeline.nodes
    answers.append(QMessageBox.StandardButton.Yes)
    graph.delete_nodes([witness, who])
    assert timeline.nodes == [bad, murder] and not answers
    graph.delete_nodes([bad])  # an ordinary box doesn't ask


def test_a_longer_box_in_a_group_grows_it(qtbot):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    graph.set_span(how, 4, 10)
    assert witness.end == 10 and graph.items[witness.id].width == pytest.approx(8 * graph.pixels_per_unit)
    graph.set_span(witness, 0, 1)  # a group's time is its boxes'
    assert witness.start == 2


def test_double_click_in_a_group_area_adds_a_box_to_it(qtbot):
    story, timeline, (bad, witness, *_rest) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    point = graph.mapFromScene(QPointF(graph.x_of(5.5), 100))  # Witness's first inner lane (88-152)
    QTest.mouseDClick(graph.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    node = timeline.nodes[-1]
    assert (node.parent_id, node.lane, node.start) == (witness.id, 0, 5)


def test_read_only_groups_still_open_and_close(qtbot):
    story, timeline, (_bad, witness, how, *_rest) = detective_story()
    view = make_view(qtbot, story)
    view.set_read_only(True)
    changes = []
    view.graph.changed.connect(lambda: changes.append(1))
    view.graph.toggle_collapsed(witness)
    assert witness.collapsed and not changes
    view.graph.select_node(how.id)
    for button in (view.add_inside_button, view.group_button, view.ungroup_button):
        assert not button.isEnabled()
    menu = view.graph.node_menu(view.graph.items[how.id])
    assert all(not action.isEnabled() for action in menu.actions()
               if action.text().startswith(("Add a box inside", "Group", "Ungroup", "Dissolve", "Move into")))


def test_add_box_with_a_group_selected_adds_into_it(qtbot):
    story, timeline, (bad, witness, who, where, how, murder) = detective_story()
    view = make_view(qtbot, story)
    graph = view.graph
    graph.select_node(witness.id)
    view.add_box_button.click()
    node = timeline.nodes[-1]
    assert node.parent_id == witness.id and witness.start <= node.start < witness.end
    assert graph.selected_node() is witness and witness.end == 6  # still selected; inside its time: no growth
    view.add_box_button.click()  # so a second box goes in too
    assert timeline.nodes[-1].parent_id == witness.id and graph.selected_node() is witness

    witness.collapsed = True
    graph.rebuild()
    graph.select_node(witness.id)
    view.add_box_button.click()
    assert timeline.nodes[-1].parent_id == witness.id and not witness.collapsed  # it opens to show it

    graph.select_node(murder.id)  # an ordinary box: the new box goes on the timeline itself
    view.add_box_button.click()
    assert timeline.nodes[-1].parent_id is None
