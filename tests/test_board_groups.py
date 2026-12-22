"""Groups on the boards: circles, regions, fields, collections, threads and themes the user makes."""

from PySide6.QtCore import QMimeData, QPointF, Qt
from PySide6.QtGui import QDropEvent

from birch.model import Character, Inspiration, Place
from birch.model.story import GROUP_COLORS, Story
from birch.storage.birch_file import load_story, save_story
from birch.ui.boards.characters_view import CharactersBoard
from birch.ui.boards.entity_board import CARD_ROLE
from birch.ui.boards.groups import ENTITY_MIME, GROUP_STYLES
from birch.ui.boards.places_board import PlacesBoard
from birch.ui.main_window import section_status

from tests.test_tooltips import menu_missing_tips, missing_tips


def cast():
    anna, ben, clara = Character(name="Anna"), Character(name="Ben"), Character(name="Clara")
    story = Story(characters=[anna, ben, clara])
    family = story.add_group("characters", "Family", "The Novaks", member_ids=[anna.id, ben.id])
    villains = story.add_group("characters", "Villains", member_ids=[clara.id])
    return story, (anna, ben, clara), (family, villains)


def make_board(qtbot, story):
    board = CharactersBoard()
    qtbot.addWidget(board)
    board.resize(1100, 700)
    board.show()
    board.set_story(story)
    return board


class Answer:
    """Stands in for the group dialog: what the user would type."""

    def __init__(self, name, purpose="", color="", add_card=True):
        self.values = name, purpose, color, add_card

    def __call__(self, dialog):
        name, purpose, color, add_card = self.values
        dialog.name_edit.setText(name)
        dialog.purpose_edit.setPlainText(purpose)
        if color:
            dialog.color = color
        if dialog.add_card_box is not None:
            dialog.add_card_box.setChecked(add_card)
        assert dialog.ok_button.isEnabled() == bool(name.strip())
        return bool(name.strip())


# --- model ---------------------------------------------------------------------------------------

def test_groups_are_saved_and_members_can_be_in_several(tmp_path):
    story, (anna, ben, clara), (family, villains) = cast()
    heroes = story.add_group("characters", "Heroes", member_ids=[anna.id])
    assert [group.name for group in story.groups_of(anna.id)] == ["Family", "Heroes"]
    assert len({family.color, villains.color, heroes.color}) == 3  # each its own colour
    assert family.color == GROUP_COLORS[0]
    story.add_group("places", "Prague")
    assert story.groups_of_kind("places")[0].color == GROUP_COLORS[0]  # colours count per board

    save_story(story, tmp_path / "groups.birch")
    loaded = load_story(tmp_path / "groups.birch")
    assert [(group.kind, group.name, group.purpose) for group in loaded.groups] == [
        ("characters", "Family", "The Novaks"), ("characters", "Villains", ""), ("characters", "Heroes", ""),
        ("places", "Prague", "")]
    assert loaded.groups[0].member_ids == [anna.id, ben.id]


def test_removing_a_card_or_a_group(qtbot):
    story, (anna, ben, clara), (family, villains) = cast()
    story.remove_character(anna.id)
    assert family.member_ids == [ben.id]
    story.remove_group(villains.id)
    assert story.groups == [family] and story.characters[-1] is clara  # the members stay


def test_old_tags_become_themes():
    rain, snow = Inspiration(title="Rain", tags=["mood", "winter"]), Inspiration(title="Snow", tags=["Winter"])
    story = Story(inspirations=[rain, snow])
    story.load_entities(story.entities_to_dict())
    themes = story.groups_of_kind("inspirations")
    assert [(theme.name, len(theme.member_ids)) for theme in themes] == [("mood", 1), ("winter", 2)]
    assert story.inspirations[0].tags == []


# --- the bar, the cards and the form ----------------------------------------------------------

def test_each_board_has_its_own_kind_of_group():
    assert {kind: style.noun for kind, style in GROUP_STYLES.items()} == {
        "characters": "circle", "places": "region", "technologies": "field", "objects": "collection",
        "events": "thread", "inspirations": "theme"}
    assert len({style.shape for style in GROUP_STYLES.values()}) == 6  # a mark of its own meaning


def test_cards_show_their_groups_and_the_bar_filters_them(qtbot):
    story, (anna, ben, clara), (family, villains) = cast()
    board = make_board(qtbot, story)
    assert [chip.text() for chip in board.group_bar.chips.values()] == ["Family  2", "Villains  1"]
    marks = board.card_list.item(0).data(CARD_ROLE).marks
    assert marks == [("ring", family.color, "Family")]
    assert section_status("characters", story) == "3 characters · 0 relationships · 2 circles"

    board.group_bar.chips[villains.id].clicked_with.emit(villains.id, False)
    shown = [board.card_list.item(row).text() for row in range(3) if not board.card_list.item(row).isHidden()]
    assert shown == ["Clara"]
    board.group_bar.chips[family.id].clicked_with.emit(family.id, True)  # Ctrl+click: one more
    assert sum(not board.card_list.item(row).isHidden() for row in range(3)) == 3
    board.group_bar.show_all()
    board.filter_edit.setText("famil")  # a group's name finds its cards
    assert [board.card_list.item(row).isHidden() for row in range(3)] == [False, False, True]
    board.filter_edit.clear()

    board.group_bar.chips[villains.id].clicked_with.emit(villains.id, False)
    board.select(anna.id)  # a card the filter hides: everything shows again
    assert not board.group_bar.shown and board.current_entity is anna


def test_the_form_adds_and_removes_groups(qtbot):
    story, (anna, ben, clara), (family, villains) = cast()
    board = make_board(qtbot, story)
    changes = []
    board.changed.connect(lambda: changes.append(1))
    board.select(anna.id)
    field = board.groups_field
    assert board.form.fields.labelForField(field).text() == "Circles"
    board.set_in_group(villains.id, anna.id, True)
    assert anna.id in villains.member_ids and changes
    assert [mark[2] for mark in board.card_list.item(0).data(CARD_ROLE).marks] == ["Family", "Villains"]
    board.set_in_group(family.id, anna.id, False)
    assert family.member_ids == [ben.id]
    assert missing_tips(field) == []


def test_new_edit_and_delete_a_group(qtbot, monkeypatch):
    story, (anna, ben, clara), (family, villains) = cast()
    board = make_board(qtbot, story)
    board.select(clara.id)
    monkeypatch.setattr(board, "run_dialog", Answer("Heroes", "Those who win", "#123456"))
    heroes = board.new_group()
    assert (heroes.name, heroes.purpose, heroes.color, heroes.member_ids) == ("Heroes", "Those who win", "#123456",
                                                                             [clara.id])
    monkeypatch.setattr(board, "run_dialog", Answer("   "))
    assert board.new_group() is None  # a group needs a name
    monkeypatch.setattr(board, "run_dialog", Answer("Good guys", add_card=False))
    board.edit_group(heroes.id)
    assert heroes.name == "Good guys" and heroes.member_ids == [clara.id]

    board.delete_group(heroes.id)
    assert story.group(heroes.id) is None and story.characters[2] is clara
    assert heroes.id not in board.group_bar.chips


def test_card_menu_ticks_groups(qtbot):
    story, (anna, ben, clara), (family, villains) = cast()
    board = make_board(qtbot, story)
    menu = board.card_menu(board.card_list.item(2))
    assert menu_missing_tips(menu) == []
    ticks = {action.text(): action.isChecked() for action in menu.actions() if action.isCheckable()}
    assert ticks == {"Family": False, "Villains": True}
    next(action for action in menu.actions() if action.text() == "Family").trigger()
    assert clara.id in family.member_ids
    assert menu_missing_tips(board.card_menu(None)) == []
    assert menu_missing_tips(board.group_bar.group_menu(family.id)) == []


def test_a_card_dropped_on_a_chip_joins_the_group(qtbot):
    story, (anna, ben, clara), (family, villains) = cast()
    board = make_board(qtbot, story)
    mime = board.card_list.mimeData([board.card_list.item(2)])
    assert bytes(mime.data(ENTITY_MIME)).decode() == f"characters:{clara.id}"
    chip = board.group_bar.chips[family.id]
    drop = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                      Qt.KeyboardModifier.NoModifier)
    chip.dropEvent(drop)
    assert clara.id in family.member_ids
    other = QMimeData()
    other.setData(ENTITY_MIME, f"places:{clara.id}".encode())  # a card of another board doesn't
    assert chip._entity(other) is None


def test_read_only_groups_can_be_looked_at_only(qtbot):
    story, (anna, ben, clara), (family, villains) = cast()
    board = make_board(qtbot, story)
    board.set_read_only(True)
    board.select(anna.id)
    assert not board.group_bar.new_button.isEnabled()
    board.set_in_group(villains.id, anna.id, True)
    assert anna.id not in villains.member_ids
    board.group_bar.chips[family.id].clicked_with.emit(family.id, False)  # filtering still works
    assert board.card_list.item(2).isHidden()
    menu = board.card_menu(board.card_list.item(0))
    assert not any(action.isEnabled() for action in menu.actions() if action.isCheckable())


def test_places_have_regions(qtbot):
    cafe, flat = Place(name="Café"), Place(name="Flat")
    story = Story(places=[cafe, flat])
    prague = story.add_group("places", "Prague", member_ids=[cafe.id, flat.id])
    board = PlacesBoard()
    qtbot.addWidget(board)
    board.show()
    board.set_story(story)
    assert board.group_bar.new_button.text() == "+ New region"
    assert board.card_list.item(1).data(CARD_ROLE).marks == [("pin", prague.color, "Prague")]
