"""The mock-up stories in tests/mock-data (see its README) open in every view."""

from pathlib import Path

import pytest

from birch.storage.birch_file import load_story, save_story
from birch.ui.graph.timeline_graph import overlaps
from birch.ui.main_window import SECTIONS, MainWindow
from birch.ui.timeline_view import CHAPTERS_TAB

MOCK_STORY = Path(__file__).parent / "mock-data" / "mock-story.birch"
DRACULA = Path(__file__).parent / "mock-data" / "dracula.birch"


def test_mock_story_has_everything():
    story = load_story(MOCK_STORY)
    assert len(story.characters) >= 10 and len(story.places) >= 8 and len(story.events) >= 12
    assert len(story.inspirations) >= 8 and len(story.timelines) >= 3
    assert any(not item.mutual for item in story.relationships) and any(item.mutual for item in story.relationships)
    assert {name.rsplit(".", 1)[-1] for name in story.pictures} == {"jpg", "png"}
    assert any(item.promoted_to for item in story.inspirations)
    assert any(item.used for item in story.events) and any(not item.used for item in story.events)
    assert {timeline.unit for timeline in story.timelines} >= {"day", "year"}
    for timeline in story.timelines:
        for node in timeline.nodes:
            assert not any(other is not node and other.lane == node.lane and overlaps(node, other)
                           for other in timeline.nodes)


def test_dracula_is_split_into_every_part():
    story = load_story(DRACULA)
    assert story.title.startswith("Dracula")
    assert len(story.events) > 100 and all(event.used for event in story.events)
    timeline = story.timelines[0]
    assert timeline.start_date == "1893-05-03"
    assert {node.event_id for node in timeline.nodes} == {event.id for event in story.events}
    names = {character.name for character in story.characters}
    assert {"Jonathan Harker", "Mina Murray", "Count Dracula", "Abraham Van Helsing"} <= names
    first = story.events[0]
    assert first.title.startswith("3 May, Bistritz")
    assert story.place(first.place_id).name == "Bistritz"
    for item in story.timelines:
        for node in item.nodes:
            assert not any(other is not node and other.lane == node.lane and overlaps(node, other)
                           for other in item.nodes)


@pytest.mark.parametrize("path", [MOCK_STORY, DRACULA], ids=["mock", "dracula"])
def test_mock_story_round_trips(tmp_path, path):
    story = load_story(path)
    save_story(story, tmp_path / "copy.birch")
    again = load_story(tmp_path / "copy.birch")
    assert again.entities_to_dict() == story.entities_to_dict()
    assert again.timelines_to_list() == story.timelines_to_list()
    assert again.pictures == story.pictures


@pytest.fixture
def window(qtbot, settings):
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


@pytest.mark.parametrize("path, chapters, missing", [(MOCK_STORY, 24, True), (DRACULA, 27, False)],
                         ids=["mock", "dracula"])
def test_mock_story_opens_in_every_view(qtbot, window, path, chapters, missing):
    assert window.open_path(str(path))
    qtbot.waitUntil(lambda: not window._loading_story, timeout=20000)
    assert len(window.chapter_titles()) == chapters
    for section in SECTIONS:
        window.show_section(section.key)
    window.characters_view.show_graph()
    assert len(window.characters_view.graph.nodes) == len(window.document.story.characters)
    window.show_section("timeline")
    view = window.timeline_view
    for index in range(view.variant_combo.count()):
        view.variant_combo.setCurrentIndex(index)
        view.variant_combo.activated.emit(index)
        assert len(view.graph.items) == len(view.timeline.nodes)
    view.tabs.setCurrentIndex(CHAPTERS_TAB)
    assert any(box.kind == "missing" for box in view.chapters_graph.chapter_boxes) == missing
    assert not window.document.modified  # looking changes nothing
