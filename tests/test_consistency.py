import pytest

from birch.model import Character, Event, Place, Timeline, TimelineEdge, TimelineNode
from birch.model.story import Story
from birch.services import consistency
from birch.services.consistency import (
    BACKWARDS_ARROW,
    MISSING_CHAPTER,
    TOGETHER_TOO_EARLY,
    USED_WITHOUT_CHAPTER,
    Paragraph,
    analyse,
    chapter_times,
    find_mentions,
    first_meeting,
    knowledge,
    mention_pattern,
    names_of,
)
from birch.ui.editor.chapters_view import ChaptersView
from birch.ui.main_window import MainWindow

MANUSCRIPT = (
    "<h1>One</h1><p>Anna arrives in Brno. Mrs. Harker waves.</p>"
    "<h1>Two</h1><p>Anna and Ben talk about the café.</p>"
    "<h1>Three</h1><p>Annabel is someone else. Karlová sleeps.</p>"
)


def sample_story():
    anna = Character(name="Anna Karlová")
    ben = Character(name="Ben Hale")
    mina = Character(name="Mina Harker", aliases=["Mrs. Harker"])
    jonathan = Character(name="Jonathan Harker")
    brno = Place(name="Brno", aliases=["the café"])
    arrive = Event(title="Arrival", character_ids=[anna.id], chapters=["One"])
    talk = Event(title="Talk", character_ids=[anna.id, ben.id], chapters=["Three"])
    timeline = Timeline(name="Main")
    timeline.nodes = [TimelineNode(start=1, end=2, event_id=arrive.id),
                      TimelineNode(start=5, end=6, event_id=talk.id, lane=1)]
    story = Story(characters=[anna, ben, mina, jonathan], places=[brno], events=[arrive, talk],
                  timelines=[timeline])
    return story, timeline, (anna, ben, mina, jonathan, brno, arrive, talk)


def paragraphs():
    return [Paragraph(0, 10, "Anna arrives in Brno. Mrs. Harker waves."),
            Paragraph(1, 60, "Anna and Ben talk about the café."),
            Paragraph(2, 100, "Annabel is someone else. Karlová sleeps.")]


# --- the rules ------------------------------------------------------------------------------

def test_names_use_parts_aliases_and_skip_shared_parts():
    story, _timeline, (anna, ben, mina, jonathan, brno, *_rest) = sample_story()
    names = names_of(story)
    assert names["Anna"] == anna.id and names["Karlová"] == anna.id and names["Anna Karlová"] == anna.id
    assert names["Mrs. Harker"] == mina.id and names["the café"] == brno.id
    assert "Harker" not in names  # shared by Mina and Jonathan Harker


def test_mentions_are_whole_words_and_the_longest_wins():
    story, _timeline, (anna, _ben, mina, *_rest) = sample_story()
    names = names_of(story)
    pattern = mention_pattern(names)
    found = find_mentions("Annabel met Anna; Mrs. Harker too.", pattern, names)
    assert [(mention.entity_id, mention.start) for mention in found] == [(anna.id, 12), (mina.id, 18)]
    assert consistency.mention_at("Annabel met Anna.", 13, story) == anna.id
    assert consistency.mention_at("Annabel met Anna.", 3, story) is None


def test_chapter_times_carry_over():
    story, timeline, _items = sample_story()
    assert chapter_times(story, timeline, ["One", "Two", "Three"]) == [1, 1, 5]


def test_first_meeting_and_knowledge():
    story, timeline, (anna, ben, mina, _jonathan, _brno, arrive, talk) = sample_story()
    meeting = first_meeting(story, timeline, anna.id, ben.id)
    assert (meeting.event, meeting.time) == (talk, 5)
    assert first_meeting(story, timeline, anna.id, mina.id) is None
    timeline.nodes.append(TimelineNode(title="Before", start=0, end=1, character_ids=[anna.id, ben.id]))
    assert first_meeting(story, timeline, anna.id, ben.id).time == 0  # a box without an event counts too
    assert [event for event, _time in knowledge(story, timeline, anna.id, 2)] == [arrive]
    assert [event for event, _time in knowledge(story, timeline, anna.id, None)] == [arrive, talk]


def run(steps):
    while True:
        try:
            next(steps)
        except StopIteration as stop:
            return stop.value


def test_analysis_counts_mentions_and_warns():
    story, timeline, (anna, ben, mina, _jonathan, brno, arrive, talk) = sample_story()
    timeline.edges = [TimelineEdge(timeline.nodes[1].id, timeline.nodes[0].id)]
    story.events.append(Event(title="Lost", chapters=["Gone"], used=True))
    result = run(analyse(story, timeline, ["One", "Two", "Three"], paragraphs()))
    assert result.mentions[0] == {anna.id: 1, brno.id: 1, mina.id: 1}
    assert result.mentions[2] == {anna.id: 1}  # “Karlová”, not “Annabel”
    kinds = [warning.kind for warning in result.warnings]
    assert kinds.count(TOGETHER_TOO_EARLY) == 1  # chapter Two is at time 1, they meet at 5
    together = result.warnings[kinds.index(TOGETHER_TOO_EARLY)]
    assert (together.chapter, together.position) == (1, 60) and "Talk" in together.message
    assert {MISSING_CHAPTER, USED_WITHOUT_CHAPTER, BACKWARDS_ARROW} <= set(kinds)


# --- the panel ----------------------------------------------------------------------------------

@pytest.fixture
def chapters_view(qtbot):
    view = ChaptersView()
    qtbot.addWidget(view)
    view.resize(1400, 800)
    view.show()
    view.editor.setHtml(MANUSCRIPT)
    view.refresh_chapters()
    return view


def test_panel_shows_chapter_knowledge_meetings_and_warnings(chapters_view):
    story, timeline, (anna, ben, *_rest) = sample_story()
    panel = chapters_view.story_check
    panel.set_story(story)
    chapters_view.actions["story_check"].trigger()
    assert panel.isVisible()
    panel.run_to_end()
    chapters_view.go_to_chapter(1)
    assert panel.chapter == 1
    assert "Two" in panel.chapter_label.text() and "Day 1" in panel.chapter_label.text()
    mentioned = [panel.mentions_list.item(row).text() for row in range(panel.mentions_list.count())]
    assert any(text.startswith("Anna Karlová") for text in mentioned)
    assert panel.tabs.tabText(3) == "Warnings (1)"

    opened, jumped = [], []
    panel.open_requested.connect(opened.append)
    panel.jump_requested.connect(jumped.append)
    panel._item_activated(panel.warnings_list.item(0))
    assert jumped and chapters_view.editor.textCursor().position() == jumped[0]

    panel.knower_combo.setCurrentIndex(panel.knower_combo.findData(anna.id))
    chapters_view.go_to_chapter(2)
    assert panel.knows_list.count() == 2  # Arrival and Talk by chapter Three (time 5)
    panel.first_combo.setCurrentIndex(panel.first_combo.findData(anna.id))
    panel.second_combo.setCurrentIndex(panel.second_combo.findData(ben.id))
    assert "Talk" in panel.meeting_label.text() and "Day 5" in panel.meeting_label.text()


def test_panel_rechecks_after_edits(chapters_view, qtbot):
    story, *_rest = sample_story()
    panel = chapters_view.story_check
    panel.set_story(story)
    chapters_view.show_story_check(True)
    panel.run_to_end()
    before = len(panel.analysis.warnings)
    chapters_view.editor.append("Anna and Ben again.")
    assert panel._refresh_timer.isActive()
    panel.refresh()
    panel.run_to_end()
    assert len(panel.analysis.warnings) == before  # same chapter and pair: reported once


def test_right_click_on_a_name_opens_its_card(chapters_view, monkeypatch):
    story, _timeline, (anna, *_rest) = sample_story()
    chapters_view.story_check.set_story(story)
    menus = []
    monkeypatch.setattr(chapters_view, "exec_menu", lambda menu, _position: menus.append(menu))
    opened = []
    chapters_view.open_requested.connect(opened.append)
    position = chapters_view.document.find("Anna").position() - 2
    chapters_view.show_context_menu(position, None)
    action = next(action for action in menus[0].actions() if action.text().startswith("Open card"))
    assert action.text() == "Open card: Anna Karlová"
    action.trigger()
    assert opened == [anna.id]


# --- main window ---------------------------------------------------------------------------------

@pytest.fixture
def window(qtbot, settings):
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


def test_story_check_in_the_window(qtbot, window):
    story, _timeline, (anna, *_rest) = sample_story()
    story.manuscript_html = MANUSCRIPT
    window.document.story = story
    window.document.story_replaced.emit()
    qtbot.waitUntil(lambda: not window._loading_story)
    panel = window.chapters_view.story_check
    assert panel.story is story
    window.chapters_view.actions["story_check"].trigger()
    panel.run_to_end()
    panel.open_requested.emit(anna.id)
    assert window.section_stack.currentWidget() is window.characters_view
    window.show_section("characters")
    window.characters_view.board.character_form.aliases_edit.setText("Annie")
    window.characters_view.board.character_form.aliases_edit.textEdited.emit("Annie")
    assert anna.aliases == ["Annie"]
    assert panel._outdated  # checked again once it's visible
    window.show_section("chapters")
    assert not panel._outdated


def test_story_check_keeps_the_text_width(chapters_view):
    """Opening it must not re-wrap the manuscript (seconds for a very long one)."""
    width = chapters_view.editor.viewport().width()
    chapters_view.actions["story_check"].trigger()
    assert chapters_view.story_check.isVisible()
    assert chapters_view.editor.viewport().width() == width
    chapters_view.actions["story_check"].trigger()
    assert not chapters_view.actions["story_check"].isChecked()
    assert chapters_view.left_tabs.currentWidget() is chapters_view.chapter_panel


def test_story_check_has_only_check_again_below_its_tabs(chapters_view):
    from PySide6.QtWidgets import QToolButton
    panel = chapters_view.story_check
    assert not [button for button in panel.findChildren(QToolButton) if button.parent() is panel]
    layout = panel.layout()
    assert layout.itemAt(0).widget() is panel.tabs
    assert layout.itemAt(layout.count() - 1).layout().indexOf(panel.refresh_button) >= 0


def test_status_bar_follows_the_section(qtbot, window):
    story, timeline, _people = sample_story()
    story.manuscript_html = MANUSCRIPT
    window.document.story = story
    window.document.story_replaced.emit()
    qtbot.waitUntil(lambda: not window._loading_story)
    view = window.chapters_view
    view.go_to_chapter(1)
    assert window.context_label.text().startswith("Chapter 2 of 3: Two")
    assert window.spelling_label.isVisible() == bool(window.spelling_label.text())
    view.actions["story_check"].trigger()
    view.story_check.run_to_end()
    warnings = len(view.story_check.analysis.warnings)
    assert window.context_label.text() == (
        f"3 chapters on “Main”: {warnings} {'warning' if warnings == 1 else 'warnings'}")
    assert not view.story_check.refresh_button.isHidden() and view.story_check.refresh_button.isEnabled()
    window.show_section("characters")
    assert window.context_label.text() == "4 characters · 0 relationships"
    assert not window.spelling_label.isVisible()
    window.show_section("events")
    assert window.context_label.text() == "2 events · 2 on the timeline · 0 told in no chapter"
    window.show_section("timeline")
    assert window.context_label.text().startswith("“Main” · 2 boxes on 2 lanes")
    window.show_section("places")
    assert window.context_label.text() == "1 place"
    window.statusBar().showMessage("Saved", 1000)
    assert window.statusBar().currentMessage() == "Saved"
