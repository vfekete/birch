import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from birch.model import Character, Event, GalleryPicture, Inspiration, Note, Place, Technology, TimelineNode
from birch.model.story import Story
from birch.storage.birch_file import load_story, save_story
from birch.ui.boards.events_board import SHOW_UNUSED, SHOW_USED, EventsBoard
from birch.ui.boards.fields import parse_tags
from birch.ui.boards.inspirations_board import InspirationsBoard, link_url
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
    assert loaded.inspirations[0].tags == ["mood"]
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


# --- technology ---------------------------------------------------------------------------

def test_technology_is_saved_with_its_gallery(tmp_path):
    loom = Technology(name="Memory loom", description="Weaves what you forgot", picture="loom.png",
                      gallery=[GalleryPicture(picture="loom-2.png", caption="Opened")])
    note = Note(title="Here", technology_ids=[loom.id])
    story = Story(technologies=[loom], notes=[note],
                  pictures={"loom.png": b"a", "loom-2.png": b"b", "orphan.png": b"c"})
    assert story.find(loom.id) == ("technologies", loom)
    assert note.links() == [loom.id]
    save_story(story, tmp_path / "s.birch")
    loaded = load_story(tmp_path / "s.birch")
    assert loaded.technologies == [loom]
    assert loaded.pictures == {"loom.png": b"a", "loom-2.png": b"b"}
    assert Story().technologies == []  # files from before 1.5 have none


def test_technology_board_edits_and_deletes(qtbot, monkeypatch):
    loom = Technology(name="Memory loom", description="Weaves what you forgot")
    note = Note(title="Here", technology_ids=[loom.id])
    idea = Inspiration(title="Looms", promoted_to=loom.id)
    story = Story(technologies=[loom, Technology(name="Clock")], notes=[note], inspirations=[idea])
    board = make_board(qtbot, TechnologyBoard, story)
    assert board.card(loom).subtitle == "1 note"
    assert board.card(loom).body == "Weaves what you forgot"
    assert idea.id in board.technology_form.links_label.text()
    QTest.keyClicks(board.technology_form.name_edit, "s")
    assert loom.name == "Memory looms"
    assert board.card_list.item(0).text() == "Memory looms"
    assert board.new_button.text() == "New technology"
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda _parent, _title, text, *_args: asked.append(text) or QMessageBox.StandardButton.Yes)
    board.card_list.setCurrentRow(0)
    board.delete_button.click()
    assert "1 note will no longer link to it" in asked[0]
    assert [item.name for item in story.technologies] == ["Clock"]
    assert note.technology_ids == [] and idea.promoted_to == ""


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

def test_inspiration_tags_and_link(qtbot, monkeypatch):
    story = sample_story()
    board = make_board(qtbot, InspirationsBoard, story)
    form = board.inspiration_form
    assert form.tags_field.text() == "mood"
    form.tags_field.setText("mood, winter")
    form.tags_field.textEdited.emit("mood, winter")
    assert story.inspirations[0].tags == ["mood", "winter"]
    assert board.card(story.inspirations[0]).subtitle == "#mood #winter"
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    form.open_link_button.click()
    assert opened == [QUrl("http://example.com/rain")]
    assert link_url("  ").isEmpty()
    board.filter_edit.setText("#winter")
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
    window.boards["inspirations"].promote("character")
    assert window.section_stack.currentWidget() is window.characters_view
    assert window.characters_view.board.current_entity is story.characters[-1]
    assert window.document.modified

    window.show_section("inspirations")
    window.boards["inspirations"].promote("technology")
    assert window.section_stack.currentWidget() is window.boards["technologies"]
    assert window.boards["technologies"].current_entity is story.technologies[-1]
    assert window.context_label.text() == "1 technology"


def test_boards_show_edits_made_on_other_boards(qtbot, window):
    story = sample_story()
    window.document.story = story
    window.document.story_replaced.emit()
    qtbot.waitUntil(lambda: not window._loading_story)
    window.show_section("characters")
    form = window.characters_view.board.character_form
    form.birthplace_combo.setEditText("Vienna")
    form.birthplace_combo.commit()
    window.show_section("places")
    names = [window.boards["places"].card_list.item(row).text() for row in range(3)]
    assert names == ["Café Slavia", "Flat", "Vienna"]
    window.show_section("events")
    checklist = window.boards["events"].event_form.characters_list
    assert checklist.count() == 2
