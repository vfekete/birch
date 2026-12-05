import pytest
from PySide6.QtWidgets import QMessageBox

from birch.storage.birch_file import load_story
from birch.ui.main_window import MainWindow


@pytest.fixture
def window(qtbot, settings):
    # Closed here, not via qtbot.addWidget: pytest-qt would close it while still modified.
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


def type_text(window, text):
    window.manuscript_editor.textCursor().insertText(text)


def test_typing_marks_story_modified(window):
    assert not window.isWindowModified()
    type_text(window, "Once upon a time")
    assert window.document.modified and window.isWindowModified()
    assert window.windowTitle() == "Untitled[*]"


def test_save_as_then_reopen(window, tmp_path, monkeypatch, qtbot, settings):
    target = tmp_path / "tale.birch"
    monkeypatch.setattr(window, "ask_save_path", lambda: str(target))
    type_text(window, "Once upon a time")
    assert window.save_story()
    assert not window.document.modified
    assert window.windowTitle() == "tale.birch[*]"
    assert "Once upon a time" in load_story(target).manuscript_html
    assert settings.recent_files[0] == str(target.resolve())

    window.new_story()
    assert window.manuscript_editor.toPlainText() == ""
    assert window.open_path(str(target))
    assert window.manuscript_editor.toPlainText() == "Once upon a time"
    assert not window.document.modified


def test_cursor_position_restored(window, tmp_path, monkeypatch):
    target = tmp_path / "c.birch"
    monkeypatch.setattr(window, "ask_save_path", lambda: str(target))
    type_text(window, "abcdef")
    cursor = window.manuscript_editor.textCursor()
    cursor.setPosition(3)
    window.manuscript_editor.setTextCursor(cursor)
    window.save_story()
    window.new_story()
    window.open_path(str(target))
    assert window.manuscript_editor.textCursor().position() == 3


@pytest.mark.parametrize(
    "answer, expect_saved, expect_new",
    [
        (QMessageBox.StandardButton.Save, True, True),
        (QMessageBox.StandardButton.Discard, False, True),
        (QMessageBox.StandardButton.Cancel, False, False),
    ],
)
def test_unsaved_changes_prompt(window, tmp_path, monkeypatch, answer, expect_saved, expect_new):
    target = tmp_path / "p.birch"
    monkeypatch.setattr(window, "ask_save_path", lambda: str(target))
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: answer)
    type_text(window, "draft")
    window.new_story()
    assert target.exists() == expect_saved
    assert (window.manuscript_editor.toPlainText() == "") == expect_new


def test_close_with_cancel_keeps_window_open(window, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Cancel)
    type_text(window, "draft")
    window.close()
    assert window.isVisible()


def test_open_error_is_reported_and_missing_recent_removed(window, tmp_path, monkeypatch, settings):
    errors = []
    monkeypatch.setattr(QMessageBox, "critical", lambda parent, title, text: errors.append(text))
    missing = tmp_path / "gone.birch"
    settings.add_recent_file(str(missing))
    assert not window.open_path(str(missing))
    assert "does not exist" in errors[0]
    assert str(missing) not in settings.recent_files


def test_autosave_saves_only_named_modified_stories(window, tmp_path, monkeypatch):
    type_text(window, "untitled draft")
    window.autosave()
    assert window.document.modified

    target = tmp_path / "auto.birch"
    monkeypatch.setattr(window, "ask_save_path", lambda: str(target))
    window.save_story()
    type_text(window, " more")
    window.autosave()
    assert not window.document.modified
    assert "more" in load_story(target).manuscript_html


def test_autosave_off_does_nothing(window, tmp_path, monkeypatch, settings):
    target = tmp_path / "off.birch"
    monkeypatch.setattr(window, "ask_save_path", lambda: str(target))
    window.save_story()
    settings.autosave_enabled = False
    assert not window.autosave_timer.isActive()
    type_text(window, "x")
    window.autosave()
    assert window.document.modified
