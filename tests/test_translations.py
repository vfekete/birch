from PySide6.QtGui import QFont

from birch.model import Story
from birch.storage.birch_file import load_story, save_story
from birch.ui.editor.chapters_view import ChaptersView
from birch.ui.editor.translations import flag, language_label, title_changes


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
    assert view.primary_header.isHidden()


def test_add_and_remove_translation(qtbot):
    view = make_view(qtbot)
    view.primary_language = "sk"
    with qtbot.waitSignal(view.translations_changed):
        view.add_translation("en")
    view.add_translation("es")
    assert view.text_split.count() == 3
    assert [pane.code for pane in view.panes] == ["en", "es"]
    assert not view.primary_header.isHidden() and "Slovak" in view.primary_header.label.text()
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


def test_title_changes():
    assert title_changes(["A", "B"], ["A", "B", "C"]) == [("insert", 2, "", "C")]
    assert title_changes(["A", "B"], ["A", "X", "B"]) == [("insert", 1, "", "X")]
    assert title_changes(["A", "B"], ["A", "Bo"]) == [("rename", 1, "B", "Bo")]
    assert title_changes(["A", "B", "C"], ["A", "C"]) == []  # deleting never touches translations
    assert title_changes(["A", "B", "C"], ["B", "C", "A"]) == []  # a moved chapter is not a new one


def pane_titles(pane):
    return pane.index.titles


def test_new_chapters_appear_in_translations_in_marks(qtbot):
    view = make_view(qtbot)
    view.primary_language = "sk"
    view.add_translation("en")
    view.add_translation("es")
    assert [pane_titles(pane) for pane in view.panes] == [["<<Chapter 1>>", "<<Chapter 2>>", "<<Chapter 3>>"]] * 2
    view.editor.moveCursor(view.editor.textCursor().MoveOperation.End)
    view.new_chapter()  # "Chapter 4", then the title is typed over
    assert pane_titles(view.panes[0])[-1] == "<<Chapter 4>>"
    block = view.editor.textCursor().block().previous()
    cursor = view.editor.textCursor()
    cursor.setPosition(block.position())
    cursor.movePosition(cursor.MoveOperation.EndOfBlock, cursor.MoveMode.KeepAnchor)
    cursor.insertText("Kapitola 24: Ahoj")
    for pane in view.panes:
        assert pane_titles(pane)[-1] == "<<Kapitola 24: Ahoj>>"
        assert len(pane.index) == 4


def test_translated_title_is_not_overwritten(qtbot):
    view = make_view(qtbot)
    view.primary_language = "sk"
    view.add_translation("en")
    pane = view.panes[0]
    cursor = pane.editor.textCursor()
    cursor.setPosition(pane.index.starts[0])
    cursor.movePosition(cursor.MoveOperation.EndOfBlock, cursor.MoveMode.KeepAnchor)
    cursor.insertText("Chapter one")
    primary = view.editor.textCursor()
    primary.setPosition(view.chapter_index.starts[0])
    primary.movePosition(primary.MoveOperation.EndOfBlock, primary.MoveMode.KeepAnchor)
    primary.insertText("Kapitola jedna")
    assert pane_titles(pane)[0] == "Chapter one"


def test_removing_empty_translation_asks_nothing(qtbot):
    view = make_view(qtbot)
    view.primary_language = "sk"
    view.editor.clear()
    view.refresh_chapters()
    view.add_translation("en")
    view.panes[0].header.remove_button.click()  # nothing in it: no question (dialogs fail the test)
    assert view.panes == []


def test_translation_with_only_marks_asks_too(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    view = make_view(qtbot)
    view.primary_language = "sk"
    view.add_translation("en")
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(1) or QMessageBox.StandardButton.No)
    view.panes[0].header.remove_button.click()
    assert asked and view.panes


def test_removing_written_translation_asks_first(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    view = make_view(qtbot)
    view.primary_language = "sk"
    view.add_translation("en")
    cursor = view.panes[0].editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    cursor.insertText("Hello")
    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: next(answers))
    view.panes[0].header.remove_button.click()
    assert len(view.panes) == 1
    view.panes[0].header.remove_button.click()
    assert view.panes == []
