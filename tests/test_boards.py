import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from birch.model import (Character, Event, GalleryPicture, Inspiration, Note, Place, StoryObject, Technology,
                         TimelineNode)
from birch.model.story import Story
from birch.storage.birch_file import load_story, save_story
from birch.ui.boards.entity_board import CARD_ROLE
from birch.ui.boards.events_board import SHOW_UNUSED, SHOW_USED, EventsBoard
from birch.ui.boards.fields import parse_tags
from birch.ui.boards.inspirations_board import InspirationsBoard, link_url
from birch.ui.boards.objects_board import ObjectsBoard
from birch.ui.boards.places_board import PlacesBoard
from birch.ui.boards.technology_board import TechnologyBoard
from birch.ui.main_window import MainWindow


def sample_story():
    cafe, flat = Place(name="Café Slavia", description="By the river"), Place(name="Flat")
    anna, ben = Character(name="Anna", birthplace_id=cafe.id), Character(name="Ben")
    cafe.character_ids = [anna.id]
    meeting = Event(title="Meeting", place_id=cafe.id, character_ids=[anna.id, ben.id])
    flood = Event(title="Flood", rough_time="spring", used=True)
    idea = Inspiration(title="Rain", notes="Blurred lights", link="example.com/rain", tags=["mood"])
    story = Story(characters=[anna, ben], places=[cafe, flat], events=[meeting, flood], inspirations=[idea])
    return story


def make_board(qtbot, board_type, story):
    board = board_type()
    qtbot.addWidget(board)
    board.resize(1000, 700)
    board.show()
    board.set_story(story)
    if board.card_list.count():
        board.card_list.setCurrentRow(0)  # as a click on the first card: the details show
    return board


def write_image(path):
    image = QImage(40, 30, QImage.Format.Format_RGB32)
    image.fill(QColor("teal"))
    image.save(str(path))
    return str(path)


# --- model -------------------------------------------------------------------------

def test_removing_a_place_unlinks_characters_and_events():
    story = sample_story()
    cafe = story.places[0]
    story.inspirations[0].promoted_to = cafe.id
    story.remove_place(cafe.id)
    assert story.characters[0].birthplace_id is None
    assert story.events[0].place_id is None
    assert story.inspirations[0].promoted_to == ""


def test_removing_an_event_unlinks_timeline_nodes():
    story = sample_story()
    meeting = story.events[0]
    story.timelines[0].nodes.append(TimelineNode(title="Meeting", event_id=meeting.id))
    story.remove_event(meeting.id)
    assert story.timelines[0].nodes[0].event_id is None
    assert [event.title for event in story.events] == ["Flood"]


def test_place_and_inspiration_pictures_are_saved(tmp_path):
    story = sample_story()
    story.places[0].picture = "cafe.jpg"
    story.inspirations[0].picture = "rain.png"
    story.pictures = {"cafe.jpg": b"jpeg", "rain.png": b"png", "orphan.png": b"x"}
    save_story(story, tmp_path / "s.birch")
    loaded = load_story(tmp_path / "s.birch")
    assert loaded.pictures == {"cafe.jpg": b"jpeg", "rain.png": b"png"}
    assert loaded.inspirations[0].tags == []  # tags became themes
    [theme] = loaded.groups_of_kind("inspirations")
    assert theme.name == "mood" and theme.member_ids == [loaded.inspirations[0].id]
    assert loaded.events[1].used is True


def test_tags_are_trimmed_and_unique():
    assert parse_tags(" mood, #Prague ,, MOOD, late  night ") == ["mood", "Prague", "late night"]


# --- places ------------------------------------------------------------------------------

def test_place_card_and_links(qtbot):
    story = sample_story()
    board = make_board(qtbot, PlacesBoard, story)
    card = board.card(story.places[0])
    assert card.subtitle == "1 character · 1 event · 1 born here"
    form = board.place_form
    text = form.links_label.text()
    assert story.characters[0].id in text and story.events[0].id in text
    opened = []
    board.open_requested.connect(opened.append)
    form.links_label.linkActivated.emit(story.events[0].id)
    assert opened == [story.events[0].id]


def test_place_form_ticks_characters(qtbot):
    story = sample_story()
    board = make_board(qtbot, PlacesBoard, story)
    board.place_form.characters_list.set_ticked(story.characters[1].id, True)
    assert story.places[0].character_ids == [story.characters[0].id, story.characters[1].id]
    QTest.keyClicks(board.place_form.name_edit, " Bar")
    assert story.places[0].name == "Café Slavia Bar"
    assert board.card_list.item(0).text() == "Café Slavia Bar"


def test_place_picture(qtbot, tmp_path):
    story = sample_story()
    board = make_board(qtbot, PlacesBoard, story)
    assert board.place_form.picture_field.set_picture_from_file(write_image(tmp_path / "cafe.png"))
    assert story.places[0].picture in story.pictures
    assert board.card(story.places[0]).pixmap is not None


def test_deleting_a_place_warns_about_links(qtbot, monkeypatch):
    story = sample_story()
    board = make_board(qtbot, PlacesBoard, story)
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda _parent, _title, text, *_args: asked.append(text) or QMessageBox.StandardButton.Yes)
    board.delete_button.click()
    assert "1 character born here and 1 event here" in asked[0]
    assert [place.name for place in story.places] == ["Flat"]
    assert story.characters[0].birthplace_id is None


# --- technology and objects --------------------------------------------------------------

IDEA_BOARDS = [(TechnologyBoard, Technology, "technologies", "technology_ids", "technology"),
               (ObjectsBoard, StoryObject, "objects", "object_ids", "object")]


@pytest.mark.parametrize("_board, entity_type, list_name, note_field, _noun", IDEA_BOARDS)
def test_ideas_are_saved_with_their_gallery(tmp_path, _board, entity_type, list_name, note_field, _noun):
    loom = entity_type(name="Memory loom", description="Weaves what you forgot", picture="loom.png",
                       gallery=[GalleryPicture(picture="loom-2.png", caption="Opened")])
    note = Note(title="Here", **{note_field: [loom.id]})
    story = Story(notes=[note], pictures={"loom.png": b"a", "loom-2.png": b"b", "orphan.png": b"c"},
                  **{list_name: [loom]})
    assert story.find(loom.id) == (list_name, loom)
    assert note.links() == [loom.id]
    save_story(story, tmp_path / "s.birch")
    loaded = load_story(tmp_path / "s.birch")
    assert getattr(loaded, list_name) == [loom]
    assert loaded.pictures == {"loom.png": b"a", "loom-2.png": b"b"}
    assert getattr(Story(), list_name) == []  # older files have none


@pytest.mark.parametrize("board_type, entity_type, list_name, note_field, noun", IDEA_BOARDS)
def test_idea_board_edits_and_deletes(qtbot, monkeypatch, board_type, entity_type, list_name, note_field, noun):
    loom = entity_type(name="Memory loom", description="Weaves what you forgot")
    note = Note(title="Here", **{note_field: [loom.id]})
    idea = Inspiration(title="Looms", promoted_to=loom.id)
    story = Story(notes=[note], inspirations=[idea], **{list_name: [loom, entity_type(name="Clock")]})
    board = make_board(qtbot, board_type, story)
    assert board.card(loom).subtitle == "1 note"
    assert board.card(loom).body == "Weaves what you forgot"
    assert idea.id in board.form_of_ideas.links_label.text()
    QTest.keyClicks(board.form_of_ideas.name_edit, "s")
    assert loom.name == "Memory looms"
    assert board.card_list.item(0).text() == "Memory looms"
    assert board.new_button.text() == "New"
    board.new_button.click()
    assert isinstance(getattr(story, list_name)[-1], entity_type)
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda _parent, _title, text, *_args: asked.append(text) or QMessageBox.StandardButton.Yes)
    board.card_list.setCurrentRow(0)
    board.delete_button.click()
    assert "1 note will no longer link to it" in asked[0]
    assert [item.name for item in getattr(story, list_name)] == ["Clock", ""]
    assert getattr(note, note_field) == [] and idea.promoted_to == ""


# --- events ------------------------------------------------------------------------------

def test_event_form_edits_place_characters_and_used(qtbot):
    story = sample_story()
    board = make_board(qtbot, EventsBoard, story)
    form = board.event_form
    meeting = story.events[0]
    assert form.place_combo_box.currentText() == "Café Slavia"
    form.place_combo_box.setEditText("Station")
    form.place_combo_box.commit()
    assert story.place(meeting.place_id).name == "Station"
    assert len(story.places) == 3
    form.characters_list.set_ticked(story.characters[1].id, False)
    assert meeting.character_ids == [story.characters[0].id]
    form.used_box.setChecked(True)
    assert meeting.used
    assert board.card(meeting).subtitle.startswith("✓ used")


def test_events_filter_by_used(qtbot):
    story = sample_story()
    board = make_board(qtbot, EventsBoard, story)
    board.show_combo.setCurrentIndex(SHOW_UNUSED)
    assert [board.card_list.item(row).isHidden() for row in range(2)] == [False, True]
    board.show_combo.setCurrentIndex(SHOW_USED)
    assert [board.card_list.item(row).isHidden() for row in range(2)] == [True, False]
    board.select(story.events[1].id)
    board.event_form.used_box.setChecked(False)  # leaves the “used” list
    assert board.card_list.item(1).isHidden()
    board.new_button.click()
    assert board.show_combo.currentIndex() == 0
    assert not board.card_list.item(2).isHidden()


def test_event_search_finds_place_and_character_names(qtbot):
    story = sample_story()
    board = make_board(qtbot, EventsBoard, story)
    board.filter_edit.setText("ben")
    assert [board.card_list.item(row).isHidden() for row in range(2)] == [False, True]
    board.filter_edit.setText("slavia")
    assert [board.card_list.item(row).isHidden() for row in range(2)] == [False, True]


# --- inspirations --------------------------------------------------------------------

def test_inspiration_themes_and_link(qtbot, monkeypatch):
    story = sample_story()
    story.tags_to_groups()
    board = make_board(qtbot, InspirationsBoard, story)
    form = board.inspiration_form
    assert [chip.text() for chip in board.group_bar.chips.values()] == ["mood  1"]
    winter = story.add_group("inspirations", "winter", member_ids=[story.inspirations[0].id])
    board.refresh()
    assert [mark[2] for mark in board.card_list.item(0).data(CARD_ROLE).marks] == ["mood", "winter"]
    assert winter.color != story.groups[0].color  # each its own colour
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    form.open_link_button.click()
    assert opened == [QUrl("http://example.com/rain")]
    assert link_url("  ").isEmpty()
    board.filter_edit.setText("winter")  # a theme's name finds its cards
    assert not board.card_list.item(0).isHidden()


def test_promote_inspiration_to_each_kind(qtbot, tmp_path):
    story = sample_story()
    board = make_board(qtbot, InspirationsBoard, story)
    idea = story.inspirations[0]
    board.inspiration_form.picture_field.set_picture_from_file(write_image(tmp_path / "rain.png"))
    opened = []
    board.open_requested.connect(opened.append)

    board.inspiration_form.promote_buttons["character"].click()
    character = story.characters[-1]
    assert (character.name, character.notes) == ("Rain", "Blurred lights\n\nexample.com/rain")
    assert character.picture and character.picture != idea.picture
    assert story.pictures[character.picture] == story.pictures[idea.picture]
    assert idea.promoted_to == character.id and opened == [character.id]
    assert "→ Rain" in board.card(idea).subtitle
    assert character.id in board.inspiration_form.promoted_label.text()

    place = board.promote("place")
    assert story.places[-1] is place and place.description.startswith("Blurred")
    technology = board.promote("technology")
    assert story.technologies[-1] is technology and technology.name == "Rain"
    assert technology.description.startswith("Blurred") and technology.gallery == []
    sword = board.promote("object")
    assert story.objects[-1] is sword and isinstance(sword, StoryObject) and sword.name == "Rain"
    event = board.promote("event")
    assert story.events[-1] is event and event.title == "Rain"
    story.remove_character(character.id)
    assert character.picture not in story.used_pictures() and idea.picture in story.used_pictures()


# --- main window -----------------------------------------------------------------------

@pytest.fixture
def window(qtbot, settings):
    # Closed here, not via qtbot.addWidget: pytest-qt would close it while still modified.
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


def test_links_and_promotion_open_other_boards(qtbot, window):
    story = sample_story()
    window.document.story = story
    window.document.story_replaced.emit()
    qtbot.waitUntil(lambda: not window._loading_story)

    window.show_section("places")
    window.boards["places"].place_form.links_label.linkActivated.emit(story.events[0].id)
    assert window.section_stack.currentWidget() is window.boards["events"]
    assert window.boards["events"].current_entity is story.events[0]

    window.show_section("inspirations")
    window.boards["inspirations"].card_list.setCurrentRow(0)  # a click on the inspiration
    window.boards["inspirations"].promote("character")
    assert window.section_stack.currentWidget() is window.characters_view
    assert window.characters_view.board.current_entity is story.characters[-1]
    assert window.document.modified

    window.show_section("inspirations")
    window.boards["inspirations"].promote("technology")
    assert window.section_stack.currentWidget() is window.boards["technologies"]
    assert window.boards["technologies"].current_entity is story.technologies[-1]
    assert window.context_label.text() == "1 technology"
    window.show_section("inspirations")
    window.boards["inspirations"].promote("object")
    assert window.section_stack.currentWidget() is window.boards["objects"]
    assert window.context_label.text() == "1 object"


def test_boards_show_edits_made_on_other_boards(qtbot, window):
    story = sample_story()
    window.document.story = story
    window.document.story_replaced.emit()
    qtbot.waitUntil(lambda: not window._loading_story)
    window.show_section("characters")
    window.characters_view.board.card_list.setCurrentRow(0)
    form = window.characters_view.board.character_form
    form.birthplace_combo.setEditText("Vienna")
    form.birthplace_combo.commit()
    window.show_section("places")
    names = [window.boards["places"].card_list.item(row).text() for row in range(3)]
    assert names == ["Café Slavia", "Flat", "Vienna"]
    window.show_section("events")
    window.boards["events"].card_list.setCurrentRow(0)
    checklist = window.boards["events"].event_form.characters_list
    assert checklist.count() == 2


def test_details_show_only_while_a_card_is_selected(qtbot):
    from PySide6.QtCore import QPoint, Qt

    story = sample_story()
    board = PlacesBoard()
    qtbot.addWidget(board)
    board.resize(1000, 700)
    board.show()
    board.set_story(story)
    assert board.current_entity is None and not board.form_scroll.isVisible()  # nothing clicked yet
    item = board.card_list.item(0)
    QTest.mouseClick(board.card_list.viewport(), Qt.MouseButton.LeftButton,
                     pos=board.card_list.visualItemRect(item).center())
    assert board.current_entity is story.places[0] and board.form_scroll.isVisible()
    empty = board.card_list.viewport().rect().bottomRight() - QPoint(5, 5)  # no card down there
    QTest.mouseClick(board.card_list.viewport(), Qt.MouseButton.LeftButton, pos=empty)
    assert board.current_entity is None and not board.form_scroll.isVisible()

    board.card_list.setCurrentRow(1)
    board.card_list.setFocus()
    QTest.keyClick(board.card_list, Qt.Key.Key_Escape)
    assert board.current_entity is None and not board.form_scroll.isVisible()
    board.add_entity()  # a new card is selected, so its details show
    assert board.form_scroll.isVisible()


def test_timeline_details_show_only_for_one_selected_box(qtbot):
    from birch.model import Timeline, TimelineNode
    from birch.ui.timeline_view import TimelineView

    first, second = TimelineNode(title="One", start=1, end=2), TimelineNode(title="Two", start=3, end=4)
    view = TimelineView()
    qtbot.addWidget(view)
    view.show()
    view.set_story(Story(timelines=[Timeline(nodes=[first, second])]))
    panel = view.form.panel
    assert not panel.isVisible()
    view.graph.select_node(first.id)
    assert panel.isVisible()
    view.graph.items[second.id].setSelected(True)
    assert not panel.isVisible()  # two boxes: no single box's details
    view.graph.scene().clearSelection()  # what a click on the empty timeline does
    assert not panel.isVisible()
