from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from birch.model import Character, Event, Place, Relationship
from birch.model.story import Story
from birch.storage.birch_file import load_story, save_story
from birch.ui.boards.character_form import BOTH_WAYS, FROM_THIS, TO_THIS
from birch.ui.boards.characters_view import GRAPH_TAB, CharactersView
from birch.ui.boards.entity_board import elided_lines
from birch.ui.boards.pictures import MAX_PICTURE_SIDE
from birch.ui.graph.relationship_graph import POSITIONS_SETTING
from birch.ui.main_window import MainWindow


def sample_story():
    anna, ben, clara = Character(name="Anna", age="34"), Character(name="Ben"), Character(name="Clara")
    story = Story(characters=[anna, ben, clara])
    story.relationships = [Relationship(anna.id, ben.id, "friend"),
                           Relationship(ben.id, clara.id, "parent", mutual=False)]
    return story, anna, ben, clara


def make_view(qtbot, story=None):
    view = CharactersView()
    qtbot.addWidget(view)
    view.resize(1100, 700)
    view.show()
    view.set_story(story or Story())
    if view.board.card_list.count():
        view.board.card_list.setCurrentRow(0)  # as a click on the first card: the details show
    return view


def write_image(path, width, height, alpha=False):
    image = QImage(width, height, QImage.Format.Format_ARGB32 if alpha else QImage.Format.Format_RGB32)
    image.fill(QColor(10, 120, 200, 128 if alpha else 255))
    image.save(str(path))
    return str(path)


# --- model and file ----------------------------------------------------------

def test_removing_a_character_removes_every_reference():
    story, anna, ben, clara = sample_story()
    story.places = [Place(name="Brno", character_ids=[anna.id, ben.id])]
    story.events = [Event(title="Meeting", character_ids=[anna.id])]
    story.pictures = {"a.png": b"x"}
    anna.picture = "a.png"
    story.remove_character(anna.id)
    assert [item.name for item in story.characters] == ["Ben", "Clara"]
    assert [item.kind for item in story.relationships] == ["parent"]
    assert story.places[0].character_ids == [ben.id]
    assert story.events[0].character_ids == []
    assert story.used_pictures() == {}  # not saved any more


def test_pictures_round_trip_and_unused_ones_are_dropped(tmp_path):
    story, anna, _ben, _clara = sample_story()
    anna.picture = "anna.jpg"
    story.pictures = {"anna.jpg": b"\xff\xd8jpeg", "old.jpg": b"stale"}
    path = tmp_path / "story.birch"
    save_story(story, path)
    loaded = load_story(path)
    assert loaded.pictures == {"anna.jpg": b"\xff\xd8jpeg"}
    assert loaded.characters[0].picture == "anna.jpg"
    assert loaded.relationships[1].mutual is False


def test_long_card_text_ends_with_an_ellipsis(qtbot):
    from PySide6.QtGui import QFont
    lines = elided_lines("word " * 200, QFont(), 200, 2)
    assert len(lines) == 2
    assert lines[-1].endswith("…")
    assert elided_lines("short", QFont(), 200, 2) == ["short"]


# --- board ---------------------------------------------------------------------

def test_new_character_gets_a_card_and_the_cursor(qtbot):
    view = make_view(qtbot)
    changes = []
    view.changed.connect(lambda: changes.append(1))
    assert view.board.cards_stack.currentWidget() is view.board.empty_label
    view.board.new_button.click()
    assert len(view.story.characters) == 1
    assert view.board.card_list.count() == 1
    assert view.board.cards_stack.currentWidget() is view.board.card_list
    assert view.focusWidget() is view.board.character_form.name_edit
    QTest.keyClicks(view.board.character_form.name_edit, "Anna")
    assert view.story.characters[0].name == "Anna"
    assert view.board.card_list.item(0).text() == "Anna"
    assert changes


def test_form_shows_the_selected_card(qtbot):
    story, anna, ben, _clara = sample_story()
    view = make_view(qtbot, story)
    form = view.board.character_form
    assert form.name_edit.text() == "Anna"
    assert form.age_edit.text() == "34"
    view.board.select(ben.id)
    assert form.character is ben
    assert form.name_edit.text() == "Ben"
    assert len(form.relationship_rows) == 2


def test_filter_hides_cards_that_dont_match(qtbot):
    story, anna, _ben, clara = sample_story()
    clara.nature = "Loves sailing"
    view = make_view(qtbot, story)
    view.board.filter_edit.setText("sail")
    hidden = [view.board.card_list.item(row).isHidden() for row in range(3)]
    assert hidden == [True, True, False]
    view.board.filter_edit.setText("nobody")
    assert view.board.cards_stack.currentWidget() is view.board.empty_label
    assert "match" in view.board.empty_label.text()


def test_delete_asks_and_removes_relationships(qtbot, monkeypatch):
    story, anna, _ben, _clara = sample_story()
    view = make_view(qtbot, story)
    questions = []

    def answer(_parent, _title, text, *_args):
        questions.append(text)
        return QMessageBox.StandardButton.No if len(questions) == 1 else QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", answer)
    view.board.card_list.setFocus()
    QTest.keyClick(view.board.card_list, Qt.Key.Key_Delete)
    assert len(story.characters) == 3
    assert "relationship" in questions[0]
    view.board.delete_button.click()
    assert [item.name for item in story.characters] == ["Ben", "Clara"]
    assert len(story.relationships) == 1
    assert view.board.current_entity is None and not view.board.form_scroll.isVisible()  # nothing chosen yet


def test_insert_key_adds_a_character(qtbot):
    view = make_view(qtbot)
    view.board.card_list.setFocus()
    QTest.keyClick(view.board.card_list, Qt.Key.Key_Insert)
    assert len(view.story.characters) == 1


# --- form ---------------------------------------------------------------------

def test_birthplace_creates_or_reuses_a_place(qtbot):
    story, anna, ben, _clara = sample_story()
    view = make_view(qtbot, story)
    form = view.board.character_form
    form.birthplace_combo.setEditText("Brno")
    form.birthplace_combo.commit()
    assert [place.name for place in story.places] == ["Brno"]
    assert anna.birthplace_id == story.places[0].id
    assert "born in Brno" in view.board.card(anna).subtitle

    view.board.select(ben.id)
    form.birthplace_combo.setEditText("  brno ")
    form.birthplace_combo.commit()
    assert len(story.places) == 1
    assert ben.birthplace_id == anna.birthplace_id

    form.birthplace_combo.setEditText("")
    form.birthplace_combo.commit()
    assert ben.birthplace_id is None


def test_picture_is_scaled_stored_and_removed(qtbot, tmp_path):
    story, anna, _ben, _clara = sample_story()
    view = make_view(qtbot, story)
    form = view.board.character_form
    assert form.picture_field.set_picture_from_file(write_image(tmp_path / "big.png", 2000, 1000))
    assert anna.picture.endswith(".jpg")
    image = QImage.fromData(story.pictures[anna.picture])
    assert (image.width(), image.height()) == (MAX_PICTURE_SIDE, MAX_PICTURE_SIDE // 2)
    assert view.board.card(anna).pixmap is not None

    first = anna.picture
    assert form.picture_field.set_picture_from_file(write_image(tmp_path / "clear.png", 50, 50, alpha=True))
    assert anna.picture.endswith(".png")
    assert first not in story.used_pictures()

    form.picture_field.remove_button.click()
    assert anna.picture == ""
    assert story.used_pictures() == {}  # not saved any more


def test_unreadable_picture_is_reported(qtbot, tmp_path, monkeypatch):
    story, anna, _ben, _clara = sample_story()
    view = make_view(qtbot, story)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    bad = tmp_path / "notes.png"
    bad.write_text("not an image")
    assert not view.board.character_form.picture_field.set_picture_from_file(str(bad))
    assert warnings and anna.picture == ""


def test_relationship_rows_edit_direction_kind_and_other(qtbot):
    story, anna, ben, clara = sample_story()
    view = make_view(qtbot, story)
    form = view.board.character_form
    row = form.relationship_rows[0]
    relationship = row.relationship
    assert row.direction_combo.currentText() == "Anna ↔ Ben"

    row.direction_combo.setCurrentIndex(TO_THIS)
    assert (relationship.from_id, relationship.to_id, relationship.mutual) == (ben.id, anna.id, False)
    row.direction_combo.setCurrentIndex(BOTH_WAYS)
    assert relationship.mutual

    row.kind_combo.setEditText("mentor")
    assert relationship.kind == "mentor"
    assert row.direction_combo.currentIndex() == FROM_THIS  # mentor is one-way
    assert (relationship.from_id, relationship.to_id) == (anna.id, ben.id)

    row.other_combo.setCurrentIndex(row.other_combo.findData(clara.id))
    assert relationship.to_id == clara.id
    assert row.direction_combo.currentText() == "Anna → Clara"

    form.name_edit.setText("Anne")
    form.name_edit.textEdited.emit("Anne")
    assert row.direction_combo.currentText() == "Anne → Clara"


def test_add_relationship_prefers_someone_new_and_remove_deletes_it(qtbot):
    story, anna, ben, clara = sample_story()
    view = make_view(qtbot, story)
    form = view.board.character_form
    form.add_relationship_button.click()
    assert story.relationships[-1].to_id == clara.id  # Anna already knows Ben
    assert len(form.relationship_rows) == 2
    form.relationship_rows[0].remove_button.click()
    assert len(story.relationships) == 2
    assert story.relationships_of(anna.id)[0].to_id == clara.id


def test_add_relationship_needs_another_character(qtbot):
    view = make_view(qtbot, Story(characters=[Character(name="Alone")]))
    assert not view.board.character_form.add_relationship_button.isEnabled()


# --- graph ---------------------------------------------------------------------

def test_graph_draws_characters_and_relationships(qtbot):
    story, anna, ben, _clara = sample_story()
    story.relationships.append(Relationship(anna.id, ben.id, "rival"))
    view = make_view(qtbot, story)
    graph = view.graph
    assert set(graph.nodes) == {item.id for item in story.characters}
    assert len(graph.edges) == 3
    offsets = [edge.offset for edge in graph.edges if {edge.source.character.id, edge.target.character.id}
               == {anna.id, ben.id}]
    assert len(set(offsets)) == 2  # side by side, not on top of each other
    one_way = next(edge for edge in graph.edges if edge.relationship.kind == "parent")
    assert not one_way.arrow.isEmpty()
    assert set(story.document_settings[POSITIONS_SETTING]) == set(graph.nodes)


def test_graph_follows_form_edits_when_shown(qtbot):
    story, anna, _ben, _clara = sample_story()
    view = make_view(qtbot, story)
    view.board.character_form.name_edit.setText("Annabel")
    view.board.character_form.name_edit.textEdited.emit("Annabel")
    view.board.new_button.click()
    view.show_graph()
    assert view.graph.nodes[anna.id].card.title == "Annabel"
    assert len(view.graph.nodes) == 4
    assert view.graph.nodes[anna.id].isSelected() is False  # the new one is selected
    new = story.characters[-1]
    assert view.graph.nodes[new.id].isSelected()


def test_moving_a_node_is_remembered(qtbot):
    story, anna, _ben, _clara = sample_story()
    view = make_view(qtbot, story)
    changes = []
    view.changed.connect(lambda: changes.append(1))
    node = view.graph.nodes[anna.id]
    node.setPos(QPointF(500, -300))
    view.graph.node_released(node)
    assert story.document_settings[POSITIONS_SETTING][anna.id] == [500, -300]
    assert changes
    view.graph.rebuild()
    assert view.graph.nodes[anna.id].pos() == QPointF(500, -300)


def test_shift_drag_connects_two_characters_and_label_is_typed(qtbot):
    story, anna, _ben, clara = sample_story()
    view = make_view(qtbot, story)
    view.show_graph()
    graph = view.graph
    graph.resetTransform()
    graph.centerOn(0, 0)
    start = graph.mapFromScene(graph.nodes[anna.id].pos())
    end = graph.mapFromScene(graph.nodes[clara.id].pos())
    viewport = graph.viewport()
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, start)
    QTest.mouseMove(viewport, (start + end) / 2)
    QTest.mouseMove(viewport, end)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, end)
    added = story.relationships[-1]
    assert (added.from_id, added.to_id) == (anna.id, clara.id)
    assert graph.nodes[anna.id].pos() == QPointF(*story.document_settings[POSITIONS_SETTING][anna.id])
    label = graph.edge_for(added).label
    assert label.is_editing()
    label.setPlainText("cousin")
    label.finish_editing(keep=True)
    assert added.kind == "cousin"
    view.tabs.setCurrentIndex(0)
    assert any(row.relationship is added for row in view.board.character_form.relationship_rows)


def test_escape_keeps_the_old_label(qtbot):
    story, *_ = sample_story()
    view = make_view(qtbot, story)
    view.show_graph()
    label = view.graph.edges[0].label
    label.start_editing()
    label.setPlainText("nemesis")
    label.finish_editing(keep=False)
    assert story.relationships[0].kind == "friend"
    assert label.toPlainText() == "friend"


def test_edge_menu_changes_direction_and_deletes(qtbot):
    story, anna, ben, _clara = sample_story()
    view = make_view(qtbot, story)
    view.show_graph()
    graph = view.graph
    edge = graph.edge_for(story.relationships[0])
    actions = {action.text(): action for action in graph.edge_menu(edge).actions() if action.text()}
    actions["Both ways"].toggle()
    friend = story.relationships[0]
    assert friend.mutual is False
    assert not graph.edge_for(friend).arrow.isEmpty()
    actions = {action.text(): action for action in graph.edge_menu(graph.edge_for(friend)).actions()}
    actions["Reverse direction"].trigger()
    assert (friend.from_id, friend.to_id) == (ben.id, anna.id)
    actions["Delete relationship"].trigger()
    assert friend not in story.relationships
    assert len(graph.edges) == 1


def test_node_menu_connects_and_opens_card(qtbot):
    story, anna, _ben, clara = sample_story()
    view = make_view(qtbot, story)
    view.show_graph()
    menu = view.graph.node_menu(view.graph.nodes[clara.id])
    connect = next(action.menu() for action in menu.actions() if action.text() == "Connect to")
    next(action for action in connect.actions() if action.text() == "Anna").trigger()
    assert (story.relationships[-1].from_id, story.relationships[-1].to_id) == (clara.id, anna.id)
    next(action for action in menu.actions() if action.text() == "Open card").trigger()
    assert view.tabs.currentIndex() == 0
    assert view.board.current_entity is clara


def test_arrange_in_circle_and_deleted_positions(qtbot, monkeypatch):
    story, anna, _ben, _clara = sample_story()
    view = make_view(qtbot, story)
    view.graph.arrange_in_circle()
    positions = story.document_settings[POSITIONS_SETTING]
    assert len({tuple(point) for point in positions.values()}) == 3
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    view.board.delete_current()
    assert anna.id not in positions
    view.tabs.setCurrentIndex(GRAPH_TAB)
    assert anna.id not in view.graph.nodes


# --- main window ------------------------------------------------------------------

def test_manuscript_actions_are_off_outside_chapters(qtbot, settings):
    window = MainWindow(settings)
    qtbot.addWidget(window)
    window.show()
    bold = window.chapters_view.actions["bold"]
    assert bold.isEnabled()
    window.show_section("characters")
    assert not bold.isEnabled()
    assert not window.chapters_view.actions["undo"].isEnabled()
    window.show_section("chapters")
    assert bold.isEnabled()


def test_board_edits_are_saved_with_the_story(qtbot, settings, tmp_path, monkeypatch):
    window = MainWindow(settings)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: not window._loading_story)
    window.show_section("characters")
    board = window.characters_view.board
    board.new_button.click()
    QTest.keyClicks(board.character_form.name_edit, "Anna")
    assert window.document.modified
    board.new_button.click()
    QTest.keyClicks(board.character_form.name_edit, "Ben")
    board.character_form.add_relationship_button.click()

    path = tmp_path / "story.birch"
    window.document.save(path)
    assert not window.document.modified
    window.document.new()
    assert board.card_list.count() == 0
    window.open_path(str(path))
    qtbot.waitUntil(lambda: not window._loading_story)
    assert [board.card_list.item(row).text() for row in range(board.card_list.count())] == ["Anna", "Ben"]
    assert len(window.document.story.relationships) == 1
    assert not window.document.modified
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Discard)
