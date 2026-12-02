import time

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QMenu, QMessageBox

from birch.paths import data_directory
from birch.services import dictionaries
from birch.services.dictionaries import DictionaryDownload, dictionary_directory, language
from birch.services.spellcheck import PersonalDictionary, SpellChecker, in_link
from birch.ui.editor import spelling as spelling_module
from birch.ui.editor.chapters_view import ChaptersView
from birch.ui.main_window import MainWindow
from tests.helpers import FakeServer

AFF = "SET UTF-8\nTRY esianrtolcdugmphbyfvkwzESIANRTOLCDUGMPHBYFVKWZ'\n"
WORDS = ["the", "river", "ran", "under", "ice", "and", "Anna", "listened", "for", "a", "long", "time", "don't",
         "chapter", "one"]


def write_dictionary(code="en_US"):
    base = dictionary_directory() / code
    base.with_suffix(".aff").write_text(AFF, encoding="utf-8")
    base.with_suffix(".dic").write_text(f"{len(WORDS)}\n" + "\n".join(WORDS) + "\n", encoding="utf-8")
    return base


@pytest.fixture
def checker():
    return SpellChecker.load(write_dictionary(), PersonalDictionary(data_directory() / "personal.txt"))


# --- the checker --------------------------------------------------------------------

def test_misspelled_spans(checker):
    text = "The rivr ran under the icee, and Anna listened."
    assert [text[s:s + n] for s, n in checker.misspelled(text)] == ["rivr", "icee"]


def test_apostrophes_numbers_and_links(checker):
    text = "Don’t write 42 words, mail anna@birch.org or see https://birch.org/x"
    assert [text[s:s + n] for s, n in checker.misspelled(text)] == ["write", "words", "mail", "or", "see"]
    assert in_link("a.b", 0, 1)


def test_personal_dictionary_persists(checker):
    assert not checker.is_correct("Birchwood")
    checker.personal.add("Birchwood")
    assert checker.is_correct("Birchwood")
    reloaded = PersonalDictionary(checker.personal.path)
    assert "Birchwood" in reloaded


def test_suggestions(checker):
    assert "river" in checker.suggestions("rivr")


# --- the editor side -------------------------------------------------------------------

@pytest.fixture
def view(qtbot):
    write_dictionary()
    view = ChaptersView()
    qtbot.addWidget(view)
    view.editor.set_base_font(QFont("Serif", 14))
    view.resize(900, 600)
    view.show()
    view.editor.setPlainText("The rivr ran under the ice.\nAnna listened for a lng time.")
    with qtbot.waitSignal(view.spelling.changed, timeout=5000):
        view.spelling.set_language("en_US")
    qtbot.waitUntil(lambda: view.spelling.active, timeout=5000)
    return view


def test_language_loads_in_the_background_and_reports(qtbot):
    write_dictionary()
    spelling = spelling_module.Spelling()
    with qtbot.waitSignal(spelling.status_changed, check_params_cb=lambda text: text == "Spelling: English (US)",
                          timeout=5000):
        spelling.set_language("en_US")
    assert spelling.active


def test_missing_dictionary_means_off(qtbot):
    spelling = spelling_module.Spelling()
    statuses = []
    spelling.status_changed.connect(statuses.append)
    spelling.set_language("sk_SK")
    assert not spelling.active and statuses == ["No sk_SK dictionary"]


def test_paragraphs_are_checked_when_asked_for_and_cached(view, qtbot):
    spelling = view.spelling
    text = "Anna rann for a lng time."
    assert spelling.spans(text) is None  # queued
    qtbot.waitUntil(lambda: spelling.spans(text) is not None, timeout=3000)
    assert [text[s:s + n] for s, n in spelling.spans(text)] == ["rann", "lng"]


def red_pixels(widget, rect: QRect | None = None) -> int:
    image = widget.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    area = rect or image.rect()
    count = 0
    for y in range(area.top(), area.bottom(), 1):
        for x in range(area.left(), area.right(), 2):
            color = QColor(image.pixel(x, y))
            if color.red() > 180 and color.green() < 110 and color.blue() < 120:
                count += 1
    return count


def test_misspelled_words_are_underlined_in_both_views(view, qtbot):
    qtbot.waitUntil(lambda: red_pixels(view.editor.viewport()) > 10, timeout=3000)
    view.set_page_options(page_view=True, scroll_by_page=False, side_by_side=True)
    view.run_pending_layout()
    qtbot.waitUntil(lambda: red_pixels(view.page_view.viewport()) > 10, timeout=3000)
    view.spelling.set_language("")
    qtbot.wait(50)
    assert red_pixels(view.page_view.viewport()) == 0


def test_misspelling_at(view):
    position = view.document.toPlainText().index("rivr") + 2
    found = view.spelling.misspelling_at(view.document, position)
    assert (found.word, found.length) == ("rivr", 4)
    assert view.spelling.misspelling_at(view.document, 1) is None


def test_add_and_ignore_clear_the_underline(view, qtbot):
    view.spelling.add_to_dictionary("rivr")
    view.spelling.ignore("lng")
    qtbot.wait(50)
    for word in ("rivr", "lng"):
        position = view.document.toPlainText().index(word)
        assert view.spelling.misspelling_at(view.document, position) is None


def test_suggestions_stream_in_and_stop(view, qtbot, monkeypatch):
    found, finished = [], []
    view.spelling.suggest("rivr", found.append, finished.append)
    qtbot.waitUntil(lambda: bool(finished), timeout=5000)
    assert "river" in found and finished == [True]

    def slow(word, limit=8, stop=None, seconds=10.0):
        yield "first"
        while not stop.is_set():
            time.sleep(0.01)
        yield "never"

    monkeypatch.setattr(view.spelling.checker, "iter_suggestions", slow)
    found.clear(), finished.clear()
    stop = view.spelling.suggest("rivr", found.append, finished.append)
    qtbot.waitUntil(lambda: found == ["first"], timeout=2000)
    stop()
    qtbot.wait(100)
    assert found == ["first"] and finished == []  # nothing delivered after stopping


def test_context_menu_offers_suggestions_and_replaces(view, qtbot, monkeypatch):
    shown = []

    def fake_exec(menu, _position):
        qtbot.waitUntil(lambda: any(a.text() == "river" for a in menu.actions()), timeout=5000)
        shown.append([a.text() for a in menu.actions() if a.text()])
        next(a for a in menu.actions() if a.text() == "river").trigger()

    monkeypatch.setattr(view, "exec_menu", fake_exec)
    monkeypatch.setattr(QMenu, "isVisible", lambda menu: True)
    position = view.document.toPlainText().index("rivr")
    view.show_context_menu(position + 1, QPoint(0, 0))
    assert view.document.toPlainText().startswith("The river ran")
    qtbot.wait(200)  # a suggestion thread finishing after the menu closed must not touch it
    assert "Add “rivr” to the dictionary" in shown[0] and "Ignore “rivr”" in shown[0]
    view.editor.undo()
    assert view.document.toPlainText().startswith("The rivr ran")


# --- dictionaries and the window ------------------------------------------------------------

@pytest.fixture
def server():
    server = FakeServer()
    yield server
    server.close()


def test_download_installs_both_files(server, qtbot):
    server.routes["/en/en_GB.aff"] = lambda request: (200, AFF.encode())
    server.routes["/en/en_GB.dic"] = lambda request: (200, b"1\ncolour\n")
    download = DictionaryDownload(language("en_GB"), server.url)
    with qtbot.waitSignal(download.finished, timeout=10_000):
        download.start()
    assert language("en_GB").installed()
    assert {request["path"] for request in server.requests} == {"/en/en_GB.aff", "/en/en_GB.dic"}


def test_failed_download_installs_nothing(server, qtbot):
    server.routes["/en/en_GB.aff"] = lambda request: (200, AFF.encode())
    download = DictionaryDownload(language("en_GB"), server.url)
    with qtbot.waitSignal(download.failed, timeout=10_000):
        download.start()
    assert not language("en_GB").installed()
    assert not list(dictionary_directory().glob("en_GB*"))


@pytest.fixture
def window(qtbot, settings):
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


def test_language_is_saved_with_the_story(window, qtbot, tmp_path, settings):
    write_dictionary()
    window.choose_spelling_language("en_US")
    qtbot.waitUntil(lambda: window.chapters_view.spelling.active, timeout=5000)
    assert window.document.modified and settings.spelling_language == "en_US"
    path = tmp_path / "s.birch"
    window.document.save(path)
    window.choose_spelling_language("")
    settings.spelling_language = ""
    window.open_path(str(path))
    window.chapters_view.run_pending_layout()
    qtbot.waitUntil(lambda: window.chapters_view.spelling.active, timeout=5000)
    assert window.chapters_view.spelling.code == "en_US"
    assert not window.document.modified


def test_choosing_a_missing_language_offers_a_download(window, qtbot, server, monkeypatch):
    server.routes["/sk_SK/sk_SK.aff"] = lambda request: (200, AFF.encode())
    server.routes["/sk_SK/sk_SK.dic"] = lambda request: (200, b"2\nrieka\nAnna\n")
    monkeypatch.setattr(dictionaries, "SOURCE_URL", server.url)
    monkeypatch.setattr(DictionaryDownload.__init__, "__defaults__", (server.url, None))
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: asked.append(args[1]) or
                        QMessageBox.StandardButton.Yes)
    window.choose_spelling_language("sk_SK")
    qtbot.waitUntil(lambda: window.chapters_view.spelling.active, timeout=10_000)
    assert asked == ["Download dictionary"]
    assert window.chapters_view.spelling.code == "sk_SK"


def test_spelling_menu_lists_languages(window):
    window._fill_spelling_menu()
    labels = [action.text() for action in window.spelling_menu.actions()]
    assert labels[0] == "Off" and "Slovak (download…)" in labels
    assert next(a for a in window.spelling_menu.actions() if a.text() == "Off").isChecked()
