import pytest

from birch.document import StoryDocument
from birch.storage.birch_file import BirchFileError


def test_save_adds_extension_and_clears_modified(qtbot, tmp_path):
    document = StoryDocument()
    document.story.manuscript_html = "<p>hi</p>"
    document.set_modified(True)
    with qtbot.waitSignal(document.path_changed):
        saved = document.save(tmp_path / "novel")
    assert saved.name == "novel.birch"
    assert document.display_name == "novel.birch"
    assert not document.modified


def test_save_without_path_is_an_error():
    with pytest.raises(ValueError):
        StoryDocument().save()


def test_about_to_save_lets_views_write_their_content(tmp_path):
    document = StoryDocument()
    document.about_to_save.connect(lambda: setattr(document.story, "manuscript_html", "<p>from view</p>"))
    path = document.save(tmp_path / "a.birch")
    reopened = StoryDocument()
    reopened.open(path)
    assert reopened.story.manuscript_html == "<p>from view</p>"


def test_failed_open_keeps_current_story(tmp_path):
    document = StoryDocument()
    document.story.title = "keep me"
    (tmp_path / "bad.birch").write_text("nope")
    with pytest.raises(BirchFileError):
        document.open(tmp_path / "bad.birch")
    assert document.story.title == "keep me"


def test_new_resets_everything(qtbot, tmp_path):
    document = StoryDocument()
    document.save(tmp_path / "a.birch")
    document.set_modified(True)
    with qtbot.waitSignal(document.story_replaced):
        document.new()
    assert document.path is None and not document.modified and document.display_name == "Untitled"
