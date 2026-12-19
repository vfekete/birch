from PySide6.QtGui import QFont

from birch.model import Story
from birch.storage.birch_file import load_story, save_story
from birch.ui.editor.chapters_view import ChaptersView
from birch.ui.editor.translations import flag, language_label


def test_flags():
    assert flag("sk") == "🇸🇰"
    assert flag("en") == "🇺🇸"
    assert language_label("es") == "🇪🇸 Spanish"


def test_translations_survive_save_and_load(tmp_path):
    story = Story(manuscript_html="<p>x</p>", translations={"en": "<p>english</p>", "es": "<p>español</p>"})
    save_story(story, tmp_path / "book.birch")
    assert load_story(tmp_path / "book.birch").translations == story.translations


def test_story_without_translations_loads_empty(tmp_path):
    save_story(Story(manuscript_html="<p>x</p>"), tmp_path / "book.birch")
    assert load_story(tmp_path / "book.birch").translations == {}


def chapters(count: int, line: str) -> str:
    return "".join(f"<h1>Chapter {n}</h1>" + f"<p>{line}</p>" * 60 for n in range(1, count + 1))


def make_view(qtbot):
    view = ChaptersView()
    qtbot.addWidget(view)
    view.editor.set_base_font(QFont("Serif", 12))
    view.resize(1200, 600)
    view.show()
    view.editor.setHtml(chapters(3, "alpha beta gamma"))
    view.refresh_chapters()
    return view


def test_single_editor_by_default(qtbot):
    view = make_view(qtbot)
    assert view.panes == []
    assert view.text_split.count() == 1
    assert not view._primary_flag_action.isVisible()


def test_add_and_remove_translation(qtbot):
    view = make_view(qtbot)
    view.primary_language = "sk"
    with qtbot.waitSignal(view.translations_changed):
        view.add_translation("en")
    view.add_translation("es")
    assert view.text_split.count() == 3
    assert [pane.code for pane in view.panes] == ["en", "es"]
    assert view._primary_flag_action.isVisible() and "Slovak" in view.primary_flag.text()
    view.add_translation("en")  # already there
    view.add_translation("sk")  # the original language
    assert len(view.panes) == 2
    view.remove_translation("en")
    assert [pane.code for pane in view.panes] == ["es"]
    assert view.translations().keys() == {"es"}


def test_scrolling_is_locked_by_chapter(qtbot):
    view = make_view(qtbot)
    view.primary_language = "sk"
    view.add_translation("en")
    pane = view.panes[0]
    # A translation with chapters of a different length.
    pane.editor.setHtml(chapters(3, "alpha beta gamma delta epsilon zeta eta theta"))
    chapter_two = view.chapter_index.starts[1]
    view.scroll_to_position(chapter_two)
    qtbot.waitUntil(lambda: pane.index.index_at(pane_top(pane)) == 1, timeout=2000)
    assert pane_top(pane) == pane.index.starts[1]
    pane.editor.verticalScrollBar().setValue(0)
    qtbot.waitUntil(lambda: view.first_visible_position() == 0, timeout=2000)


def pane_top(pane):
    from birch.ui.editor.translations import top_position
    return top_position(pane.editor)


def test_cancelling_the_second_question_changes_nothing(qtbot, monkeypatch):
    view = make_view(qtbot)
    answers = iter(["🇸🇰 Slovak", None])  # original language, then cancel
    monkeypatch.setattr("birch.ui.editor.chapters_view.QInputDialog.getItem",
                        lambda *a, **k: (lambda text: (text or "", text is not None))(next(answers)))
    view.ask_add_translation()
    assert view.primary_language == "" and view.panes == []
