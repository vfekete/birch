"""Every button and action explains itself in a rich-text tooltip."""

from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QCalendarWidget,
    QComboBox,
    QLineEdit,
    QMenu,
    QMenuBar,
    QTabBar,
    QToolBar,
    QToolButton,
)

from birch.model import Timeline, TimelineEdge, TimelineNode
from birch.model.story import Story
from birch.ui.main_window import MainWindow
from birch.ui.settings_dialog import SettingsDialog
from birch.ui.shortcuts_dialog import ShortcutsDialog
from birch.ui.timeline_view import TimelineView
from birch.ui.tooltips import Menu, prose, tip


def qt_internal(widget) -> bool:
    """Buttons Qt puts inside its own widgets (tab scrolling, clear buttons, calendars)."""
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, (QTabBar, QLineEdit, QCalendarWidget, QAbstractSpinBox, QComboBox)):
            return True
        parent = parent.parentWidget()
    return widget.objectName().startswith("qt_")


def missing_tips(root) -> list[str]:
    missing = []
    for button in root.findChildren(QAbstractButton):
        if qt_internal(button) or (isinstance(button, QToolButton) and button.defaultAction() is not None):
            continue
        if not button.toolTip().startswith("<qt>"):
            missing.append(f"button {button.text()!r}")
    for action in root.findChildren(QAction):
        if action.isSeparator() or action.menu() is not None:
            continue
        if not action.text() and isinstance(action.parent(), (QLineEdit, QToolBar)):
            continue  # Qt's own: a line edit's clear button, a toolbar's overflow
        if not action.toolTip().startswith("<qt>"):
            missing.append(f"action {action.text()!r}")
    return missing


def menu_missing_tips(menu: QMenu) -> list[str]:
    missing = [] if menu.toolTipsVisible() else [f"menu {menu.title()!r} hides its tips"]
    for action in menu.actions():
        if action.isSeparator():
            continue
        if action.menu() is not None:
            missing += menu_missing_tips(action.menu())
        elif not action.toolTip().startswith("<qt>"):
            missing.append(f"menu item {action.text()!r}")
    return missing


def test_tips_are_rich_and_escape_what_the_user_typed():
    text = tip("Title", "a line", prose("<b>not bold</b> & more"), keys="Ctrl+G")
    assert text.startswith("<qt>") and "<b>Title</b>" in text and "Ctrl+G" in text
    assert "&lt;b&gt;not bold&lt;/b&gt; &amp; more" in text


def test_every_button_and_action_of_the_window_has_a_tip(qtbot, settings, tmp_path):
    window = MainWindow(settings)
    window.show()
    try:
        for key in window.boards:
            window.show_section(key)
        window.show_section("timeline")
        window.show_section("chapters")
        assert missing_tips(window) == []
        for menu_action in window.menuBar().actions():
            assert menu_missing_tips(menu_action.menu()) == []
    finally:
        window.document.set_modified(False)
        window.close()
        window.deleteLater()


def test_dialogs_have_tips(qtbot, settings):
    for dialog in (SettingsDialog(settings), ShortcutsDialog(QMenuBar())):
        qtbot.addWidget(dialog)
        assert missing_tips(dialog) == []


def test_timeline_menus_have_tips(qtbot):
    timeline = Timeline()
    group = TimelineNode(title="Group", lane=0)
    inner = TimelineNode(title="Inner <b>", start=1, end=2, parent_id=group.id)
    other = TimelineNode(title="Other", start=3, end=4, lane=1)
    timeline.nodes = [group, inner, other]
    timeline.edges = [TimelineEdge(inner.id, other.id)]
    view = TimelineView()
    qtbot.addWidget(view)
    view.show()
    view.set_story(Story(timelines=[timeline]))
    graph = view.graph
    for node in timeline.nodes:
        menu = graph.node_menu(graph.items[node.id])
        assert isinstance(menu, Menu) and menu_missing_tips(menu) == []
    assert menu_missing_tips(graph.lane_menu(0)) == []
    assert menu_missing_tips(graph.edge_menu(graph.edge_items[0])) == []
    assert "Inner &lt;b&gt;" in graph.items[inner.id].toolTip()


def test_relationship_and_chapter_graph_menus_have_tips(qtbot):
    from birch.model import Character, Event, Relationship
    from birch.ui.boards.characters_view import CharactersView
    from birch.ui.graph.chapters_graph import ChaptersGraph

    anna, ben = Character(name="Anna"), Character(name="Ben")
    story = Story(characters=[anna, ben], relationships=[Relationship(anna.id, ben.id, "friend")])
    view = CharactersView()
    qtbot.addWidget(view)
    view.show()
    view.set_story(story)
    graph = view.graph
    graph.rebuild()
    assert menu_missing_tips(graph.node_menu(graph.nodes[anna.id])) == []
    assert menu_missing_tips(graph.edge_menu(graph.edges[0])) == []

    event = Event(title="Arrive", chapters=["One", "Gone"])
    chapters = ChaptersGraph()
    qtbot.addWidget(chapters)
    chapters.show_story(Story(events=[event]), Timeline(), ["One"])
    for box in chapters.chapter_boxes + list(chapters.event_boxes.values()):
        assert menu_missing_tips(chapters.box_menu(box)) == []
