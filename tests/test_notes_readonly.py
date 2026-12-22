import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QGraphicsItem

from birch.model import Character, Event, Note, Timeline, TimelineNode
from birch.model.story import Story
from birch.services.consistency import NOTE_NOT_MET, NOTE_REMINDER, note_warnings
from birch.storage.birch_file import load_story, save_story
from birch.ui.editor.chapters_view import ChaptersView
from birch.ui.main_window import MainWindow

MANUSCRIPT = "<h1>One</h1><p>Anna walks to the river alone.</p><h1>Two</h1><p>Ben waits at the bridge.</p>"


def story_with_people():
    anna, ben = Character(name="Anna"), Character(name="Ben")
    meet = Event(title="They meet", character_ids=[anna.id, ben.id], chapters=["Two"])
    timeline = Timeline(nodes=[TimelineNode(start=5, end=6, event_id=meet.id)])
    story = Story(characters=[anna, ben], events=[meet], timelines=[timeline], manuscript_html=MANUSCRIPT)
    return story, anna, ben


@pytest.fixture
def view(qtbot):
    view = ChaptersView()
    qtbot.addWidget(view)
    view.resize(1200, 700)
    view.show()
    view.editor.setHtml(MANUSCRIPT)
    view.refresh_chapters()
    return view


def passage(view, text):
    start = view.document.find(text).selectionStart()
    return start, start + len(text)


# --- notes -----------------------------------------------------------------------------------

def test_notes_are_saved_and_unlinked(tmp_path):
    story, anna, ben = story_with_people()
    story.notes = [Note(title="Should meet", start=5, end=9, character_ids=[anna.id, ben.id], check=True)]
    save_story(story, tmp_path / "s.birch")
    loaded = load_story(tmp_path / "s.birch")
    assert (loaded.notes[0].title, loaded.notes[0].start, loaded.notes[0].check) == ("Should meet", 5, True)
    loaded.remove_character(loaded.characters[0].id)
    assert loaded.notes[0].character_ids == [loaded.characters[0].id]


def test_adding_a_note_marks_the_passage(view):
    story, anna, ben = story_with_people()
    view.notes_panel.set_story(story)
    view.select_range(*[passage(view, "walks")[0] + 1] * 2)
    assert view.note_range_at() == passage(view, "walks")  # no selection: the word at the cursor
    view.select_range(1, 1)  # inside the heading “One”
    assert view.note_range_at() == passage(view, "One")
    start, end = passage(view, "the river")
    view.select_range(start, end)
    assert view.actions["add_note"].isEnabled()
    view.actions["add_note"].trigger()
    note = story.notes[0]
    assert view.left_tabs.currentWidget() is view.notes_panel
    assert view.note_marks.range(note.id) == (start, end)
    assert note.color and not view.notes_panel.lost_label.isVisibleTo(view.notes_panel)
    assert view.notes_panel.go_button.isEnabled()
    QTest.keyClicks(view.notes_panel.title_edit, "Who is waiting")
    assert note.title == "Who is waiting"
    view.notes_panel.links.set_ticked(ben.id, True)
    assert note.character_ids == [ben.id]
    view.editor.grab()  # paints the highlight


def test_notes_follow_edits(view):
    story, *_people = story_with_people()
    view.notes_panel.set_story(story)
    start, end = passage(view, "river")
    view.select_range(start, end)
    view.add_note()
    note_id = story.notes[0].id
    cursor = QTextCursor(view.document)
    cursor.setPosition(start - 4)  # inside “the ”
    cursor.insertText("cold ")
    assert view.note_marks.range(note_id) == (start + 5, end + 5)
    view.note_marks.store_into(story.notes)
    assert (story.notes[0].start, story.notes[0].end) == (start + 5, end + 5)
    assert view.note_marks.note_at(start + 7) == note_id and view.note_marks.note_at(1) is None


def test_cursor_in_a_passage_selects_its_note_and_menu_opens_it(view, monkeypatch):
    story, *_people = story_with_people()
    view.notes_panel.set_story(story)
    for text in ("the river", "the bridge"):
        view.select_range(*passage(view, text))
        view.add_note()
    first, second = story.notes
    view.left_tabs.setCurrentWidget(view.chapter_panel)
    view.select_range(passage(view, "river")[0] + 1, passage(view, "river")[0] + 1)
    assert view.notes_panel.note is first and view.note_marks.selected == first.id
    menus = []
    monkeypatch.setattr(view, "exec_menu", lambda menu, _position: menus.append(menu))
    view.show_context_menu(passage(view, "bridge")[0] + 1, None)
    action = next(item for item in menus[0].actions() if item.text().startswith("Open note"))
    action.trigger()
    assert view.left_tabs.currentWidget() is view.notes_panel and view.notes_panel.note is second
    view.notes_panel.delete_button.click()
    assert story.notes == [first] and second.id not in view.note_marks.cursors


def test_checked_notes_in_the_story_check():
    story, anna, ben = story_with_people()
    titles = ["One", "Two"]
    timeline = story.timelines[0]
    story.events.append(Event(title="Walk", character_ids=[anna.id], chapters=["One"]))
    timeline.nodes.append(TimelineNode(start=1, end=2, event_id=story.events[-1].id))
    early = Note(title="Should know", character_ids=[anna.id, ben.id], check=True)
    late = Note(title="Fine here", character_ids=[anna.id, ben.id], check=True)
    reminder = Note(title="Remember", text="The river matters", check=True)
    quiet = Note(title="Not checked", character_ids=[anna.id, ben.id])
    story.notes = [early, late, reminder, quiet]
    places = {early.id: (0, 10), late.id: (1, 40), reminder.id: (1, 50), quiet.id: (0, 12)}
    warnings = note_warnings(story, timeline, titles, places)
    assert [(warning.kind, warning.position) for warning in warnings] == [(NOTE_NOT_MET, 10), (NOTE_REMINDER, 50)]
    assert "Anna and Ben should know each other" in warnings[0].message
    assert "The river matters" in warnings[1].message


# --- the window -----------------------------------------------------------------------------------

@pytest.fixture
def window(qtbot, settings):
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


def open_story(qtbot, window, path, read_only=False):
    assert window.open_path(str(path), read_only=read_only)
    qtbot.waitUntil(lambda: not window._loading_story)


def test_notes_survive_save_and_reopen(qtbot, window, tmp_path):
    story, *_people = story_with_people()
    path = tmp_path / "s.birch"
    save_story(story, path)
    open_story(qtbot, window, path)
    view = window.chapters_view
    view.select_range(*passage(view, "the bridge"))
    view.add_note()
    assert window.document.modified
    cursor = QTextCursor(view.document)
    cursor.setPosition(4)
    cursor.insertText("Early ")
    window.save_story()
    open_story(qtbot, window, path)
    note = window.document.story.notes[0]
    assert window.chapters_view.passage_text(*window.chapters_view.note_marks.range(note.id)) == "the bridge"


def test_read_only_changes_nothing_and_never_writes(qtbot, window, tmp_path):
    story, *_people = story_with_people()
    path = tmp_path / "s.birch"
    save_story(story, path)
    before = path.read_bytes()
    open_story(qtbot, window, path, read_only=True)
    assert "[read-only]" in window.windowTitle() and window.read_only_action.isChecked()
    assert not window.save_action.isEnabled() and window.read_only_label.isVisibleTo(window)
    view = window.chapters_view
    text = view.document.toPlainText()
    view.editor.setFocus()
    QTest.keyClicks(view.editor, "typed")
    view.delete_chapter(0)
    view.new_chapter()
    view.replace_range(0, 3, "xyz")
    assert view.document.toPlainText() == text
    for key in ("bold", "paste", "new_chapter", "undo", "add_note"):
        assert not view.actions[key].isEnabled(), key
    view.select_range(*passage(view, "river"))
    assert not view.actions["add_note"].isEnabled() and not view.actions["cut"].isEnabled()
    assert view.actions["copy"].isEnabled()

    window.show_section("characters")
    board = window.characters_view.board
    assert not board.new_button.isEnabled()
    board.add_entity()
    assert len(window.document.story.characters) == 2
    board.card_list.setCurrentRow(0)
    form = board.character_form
    assert form.name_edit.isReadOnly() and not form.add_relationship_button.isEnabled()
    window.characters_view.show_graph()
    node = next(iter(window.characters_view.graph.nodes.values()))
    assert not node.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable
    window.show_section("timeline")
    graph = window.timeline_view.graph
    assert graph.add_node(3, 0) is None and len(graph.timeline.nodes) == 1
    assert not window.timeline_view.duplicate_button.isEnabled()

    window.autosave()
    assert not window.document.modified and path.read_bytes() == before


def test_save_as_makes_an_editable_copy(qtbot, window, tmp_path, monkeypatch):
    story, *_people = story_with_people()
    path = tmp_path / "s.birch"
    save_story(story, path)
    open_story(qtbot, window, path, read_only=True)
    copy = tmp_path / "copy.birch"
    monkeypatch.setattr(window, "ask_save_path", lambda: str(copy))
    window.save_action.trigger() if window.save_action.isEnabled() else window.save_story()
    assert copy.exists() and not window.document.read_only
    assert "[read-only]" not in window.windowTitle() and window.save_action.isEnabled()
    assert not window.chapters_view.editor.isReadOnly()


def test_read_only_switch_in_the_file_menu(qtbot, window):
    window.read_only_action.trigger()
    assert window.document.read_only and window.chapters_view.editor.isReadOnly()
    window.read_only_action.trigger()
    assert not window.document.read_only and not window.chapters_view.editor.isReadOnly()
    assert window.chapters_view.actions["bold"].isEnabled()
    window.boards["places"].new_button.click()
    assert len(window.document.story.places) == 1


# --- notes follow their text ------------------------------------------------------------------

THREE = ("<h1>One</h1><p>Anna walks to the river alone.</p><h1>Two</h1><p>Ben waits at the bridge.</p>"
         "<h1>Three</h1><p>Clara sleeps.</p>")


def noted(view, text):
    view.select_range(*passage(view, text))
    view.add_note()
    return view.notes_panel.note


def passage_of(view, note):
    return view.passage_text(*view.note_marks.range(note.id))


@pytest.fixture
def three(qtbot):
    view = ChaptersView()
    qtbot.addWidget(view)
    view.resize(1200, 700)
    view.show()
    view.editor.setHtml(THREE)
    view.refresh_chapters()
    story = Story()
    view.notes_panel.set_story(story)
    view.story_check.set_story(story)  # as the window does: both panels share the story
    return view


def test_notes_move_with_their_chapter(three):
    river, bridge = noted(three, "the river"), noted(three, "the bridge")
    three.move_chapter(0, 2)
    assert three.chapter_index.titles == ["Two", "Three", "One"]
    assert passage_of(three, river) == "the river" and passage_of(three, bridge) == "the bridge"
    three.duplicate_chapter(2)  # One again, at the end
    start = three.note_marks.range(river.id)[0]
    assert three.chapter_index.index_at(start) == 2  # stays with the original, not the copy


def test_cut_and_pasted_chapter_brings_its_notes(three):
    bridge = noted(three, "the bridge")
    three.cut_chapter(1)
    assert three.note_marks.is_lost(bridge.id)
    three.paste_chapters(1)  # after Three
    assert three.chapter_index.titles == ["One", "Three", "Two"]
    assert passage_of(three, bridge) == "the bridge"


def test_undoing_a_chapter_delete_brings_its_notes(three):
    bridge = noted(three, "the bridge")
    three.delete_chapter(1)
    assert three.note_marks.is_lost(bridge.id)
    three.document.undo()
    assert passage_of(three, bridge) == "the bridge"


def test_cut_and_paste_text_carries_the_note_but_copy_doesnt(three):
    river = noted(three, "river")
    three.select_range(*passage(three, "the river alone"))
    three.editor.cut()
    assert three.note_marks.is_lost(river.id)
    cursor = three.editor.textCursor()
    cursor.setPosition(passage(three, "sleeps")[1])
    three.editor.setTextCursor(cursor)
    three.editor.paste()
    assert passage_of(three, river) == "river"
    assert three.chapter_index.index_at(three.note_marks.range(river.id)[0]) == 2
    three.select_range(*passage(three, "the river"))
    three.editor.copy()
    three.select_range(1, 1)
    three.editor.paste()
    assert three.chapter_index.index_at(three.note_marks.range(river.id)[0]) == 2  # still the original


def test_notes_list_filter_delete_key_and_story_check(three, monkeypatch):
    river, bridge = noted(three, "the river"), noted(three, "the bridge")
    river.title, bridge.title = "Water", "Waiting"
    three.notes_panel.refresh()
    three.notes_panel.filter_edit.setText("bridge")
    assert [three.notes_panel.list.item(row).isHidden() for row in range(2)] == [True, False]
    three.notes_panel.filter_edit.clear()
    three.story_check.set_chapter(-1)
    three.story_check.set_chapter(1)
    assert three.story_check.notes_list.item(0).text() == "Waiting"
    opened = []
    three.story_check.note_requested.connect(opened.append)
    three.story_check._item_activated(three.story_check.notes_list.item(0))
    assert opened == [bridge.id] and three.notes_panel.note is bridge
    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QMessageBox, "question", lambda *args: next(answers))
    QTest.keyClick(three.notes_panel.list, Qt.Key.Key_Delete)
    assert bridge in three.notes_panel.story.notes
    QTest.keyClick(three.notes_panel.list, Qt.Key.Key_Delete)
    assert three.notes_panel.story.notes == [river]


# --- markers, colours and disabled controls ---------------------------------------------------

def test_every_note_gets_its_own_colour_and_a_marker(three):
    from birch.ui.editor.note_marks import give_colors
    river, same, bridge = noted(three, "the river"), noted(three, "the river alone"), noted(three, "the bridge")
    assert len({river.color, same.color, bridge.color}) == 3
    markers = dict((note_id, rect) for rect, note_id in three.note_marks.markers())
    assert markers[river.id].top() == markers[same.id].top()  # same start: side by side
    assert markers[river.id].left() != markers[same.id].left()
    old = [Note(), Note(color=river.color)]
    give_colors(old)
    assert old[0].color and old[0].color != river.color


def test_hovering_a_marker_underlines_and_clicking_opens_the_note(three):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    river, _second_marker = noted(three, "the river"), noted(three, "the bridge")
    three.left_tabs.setCurrentWidget(three.chapter_panel)
    rect = dict((note_id, rect) for rect, note_id in three.note_marks.markers())[river.id]
    editor = three.editor
    point = QPointF(rect.center().x() - editor.horizontalScrollBar().value(),
                    rect.center().y() - editor.verticalScrollBar().value())
    move = QMouseEvent(QEvent.Type.MouseMove, point, point, Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                       Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(editor.viewport(), move)
    assert three.note_marks.hovered == river.id
    QTest.mouseClick(editor.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
    assert three.left_tabs.currentWidget() is three.notes_panel and three.notes_panel.note is river
    editor.grab()  # paints markers and the dashed underline


def test_go_to_passage_is_off_when_the_passage_is_gone(three):
    bridge = noted(three, "the bridge")
    assert three.notes_panel.go_button.isEnabled()
    three.select_range(*passage(three, "waits at the bridge."))
    three.editor.textCursor().removeSelectedText()
    three.notes_panel.refresh()
    assert three.note_marks.is_lost(bridge.id)
    assert not three.notes_panel.go_button.isEnabled() and three.notes_panel.lost_label.isVisibleTo(three)


def test_right_click_adds_a_note_on_the_clicked_word(three, monkeypatch):
    menus = []
    monkeypatch.setattr(three, "exec_menu", lambda menu, _position: menus.append(menu))
    three.show_context_menu(passage(three, "sleeps")[0] + 2, None)
    action = next(item for item in menus[0].actions() if item.text() == "Add &note…")
    assert action.isEnabled()
    action.trigger()
    note = three.notes_panel.story.notes[0]
    assert three.passage_text(*three.note_marks.range(note.id)) == "sleeps"


def test_controls_that_cannot_act_are_off(three):
    actions = three.actions
    assert not actions["zoom_reset"].isEnabled() and actions["zoom_in"].isEnabled()
    three.editor.set_zoom(300)
    assert not actions["zoom_in"].isEnabled() and actions["zoom_reset"].isEnabled()
    three.editor.set_zoom(25)
    assert not actions["zoom_out"].isEnabled()


def test_only_hovering_underlines(three, monkeypatch):
    from birch.ui.editor import note_marks
    river = noted(three, "the river")
    underlined = []
    monkeypatch.setattr(note_marks, "_underline_range", lambda _painter, _document, _clip, start, end:
                        underlined.append((start, end)))
    three.select_range(passage(three, "river")[0] + 1, passage(three, "river")[0] + 1)
    assert three.note_marks.selected == river.id  # the cursor in the passage selects the note…
    three.editor.grab()
    assert underlined == []  # …but doesn't underline it
    three.note_marks.hover(river.id)
    three.editor.grab()
    assert underlined and underlined[-1] == three.note_marks.range(river.id)
