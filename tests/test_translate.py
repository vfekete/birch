import json

import pytest
from PySide6.QtGui import QTextCursor

from birch.services import translate
from birch.services.translate import (
    LIBRETRANSLATE,
    MYMEMORY,
    TranslationError,
    Translator,
    parse_libretranslate,
    parse_mymemory,
    split_for_limit,
)
from birch.ui.main_window import MainWindow
from tests.helpers import FakeServer, json_answer


def mymemory_reply(text, status=200, details=""):
    return {"responseData": {"translatedText": text}, "responseStatus": status, "responseDetails": details}


# --- splitting and parsing --------------------------------------------------------------

def test_short_text_is_one_piece():
    assert split_for_limit("Hello there.") == ["Hello there."]


def test_long_text_splits_between_sentences_within_the_byte_limit():
    text = "Rieka tiekla pod ľadom. " * 40
    pieces = split_for_limit(text, 120)
    assert all(len(piece.encode("utf-8")) <= 120 for piece in pieces)
    assert all(piece.endswith(".") for piece in pieces)
    assert " ".join(pieces) == text.strip()


def test_endless_word_is_cut():
    pieces = split_for_limit("x" * 300, 120)
    assert "".join(pieces) == "x" * 300 and max(len(p) for p in pieces) <= 120


def test_parse_mymemory():
    assert parse_mymemory(json.dumps(mymemory_reply("Ahoj")).encode()) == "Ahoj"
    with pytest.raises(TranslationError, match="daily limit"):
        parse_mymemory(json.dumps(mymemory_reply(None, 429, "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE "
                                                            "TRANSLATIONS FOR TODAY")).encode())
    with pytest.raises(TranslationError):
        parse_mymemory(b"<html>")


def test_parse_libretranslate():
    assert parse_libretranslate(b'{"translatedText": "Ahoj"}') == "Ahoj"
    with pytest.raises(TranslationError, match="Invalid API key"):
        parse_libretranslate(b'{"error": "Invalid API key"}')


# --- against a local server ----------------------------------------------------------------

@pytest.fixture
def server():
    server = FakeServer()
    yield server
    server.close()


def run(translator, qtbot):
    results = []
    translator.finished.connect(lambda text: results.append(("ok", text)))
    translator.failed.connect(lambda message: results.append(("error", message)))
    translator.start()
    qtbot.waitUntil(lambda: bool(results), timeout=10_000)
    return results[0]


def test_mymemory_sends_only_the_text_and_languages(server, qtbot):
    server.routes["/get"] = lambda request: (200, json.dumps(mymemory_reply(
        request["query"]["q"][0].upper())).encode())
    text = "Prvá veta & druhá? " * 30
    translator = Translator(text, "sk", "en", MYMEMORY, mymemory_url=server.url + "/get")
    kind, result = run(translator, qtbot)
    assert kind == "ok"
    assert len(server.requests) == len(translator.pieces) > 1
    for request in server.requests:
        assert set(request["query"]) == {"q", "langpair"}  # no e-mail, no file names, nothing else
        assert request["query"]["langpair"] == ["sk|en"]
    assert result == " ".join(piece.upper() for piece in translator.pieces)


def test_libretranslate_posts_json_with_key(server, qtbot):
    server.routes["/translate"] = lambda request: (200, json.dumps(
        {"translatedText": "Hello"}).encode())
    translator = Translator("Ahoj", "sk", "en", LIBRETRANSLATE, server.url + "/", "secret")
    assert run(translator, qtbot) == ("ok", "Hello")
    body = json.loads(server.requests[0]["body"])
    assert body == {"q": "Ahoj", "source": "sk", "target": "en", "format": "text", "api_key": "secret"}


def test_libretranslate_needs_a_server(qtbot):
    translator = Translator("Ahoj", "sk", "en", LIBRETRANSLATE, "")
    messages = []
    translator.failed.connect(messages.append)
    translator.start()
    assert messages and "No LibreTranslate server" in messages[0]


def test_unreachable_service_fails_cleanly(qtbot):
    translator = Translator("Ahoj", "sk", "en", MYMEMORY, mymemory_url="http://127.0.0.1:9/get")
    kind, message = run(translator, qtbot)
    assert kind == "error" and "Could not reach" in message


def test_quota_message_reaches_the_writer(server, qtbot):
    server.routes["/get"] = json_answer(mymemory_reply(None, 429, "YOU USED ALL AVAILABLE FREE TRANSLATIONS"))
    kind, message = run(Translator("Ahoj", "sk", "en", MYMEMORY, mymemory_url=server.url + "/get"), qtbot)
    assert kind == "error" and "daily limit" in message


# --- the window ----------------------------------------------------------------------------

@pytest.fixture
def window(qtbot, settings):
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


def select(window, word):
    editor = window.manuscript_editor
    start = editor.toPlainText().index(word)
    cursor = QTextCursor(editor.document())
    cursor.setPosition(start)
    cursor.setPosition(start + len(word), QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)


def test_translate_asks_once_then_replaces(window, qtbot, server, monkeypatch, settings):
    server.routes["/get"] = json_answer(mymemory_reply("river"))
    monkeypatch.setattr(translate, "MYMEMORY_URL", server.url + "/get")
    monkeypatch.setattr(Translator.__init__, "__defaults__",
                        (MYMEMORY, "", "", None, server.url + "/get"))
    asked = []

    def confirm(service, characters):
        asked.append((service, characters))
        settings.translation_notice_accepted = True  # as if "Don't ask again" was ticked
        return True

    monkeypatch.setattr(window, "confirm_translation", confirm)
    window.manuscript_editor.setPlainText("The rieka ran.")
    select(window, "rieka")
    window.chapters_view.actions["translate"].trigger()
    popup = window.translation_popup
    qtbot.waitUntil(lambda: popup.result.toPlainText() == "river", timeout=10_000)
    assert asked == [(MYMEMORY, 5)]
    assert popup.replace_button.isEnabled()
    popup.replace_button.click()
    assert window.manuscript_editor.toPlainText() == "The river ran."
    select(window, "river")
    window.translate_selection()
    assert len(asked) == 1  # not again


def test_translation_declined_sends_nothing(window, server, monkeypatch):
    monkeypatch.setattr(window, "confirm_translation", lambda service, characters: False)
    window.manuscript_editor.setPlainText("Ahoj")
    select(window, "Ahoj")
    window.translate_selection()
    assert not hasattr(window, "translation_popup") and server.requests == []


def test_nothing_selected(window):
    window.manuscript_editor.setPlainText("Ahoj")
    window.translate_selection()
    assert "Select the text" in window.statusBar().currentMessage()
