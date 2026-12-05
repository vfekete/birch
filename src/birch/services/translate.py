"""Translating a selection with a public service: MyMemory (default) or a LibreTranslate server.

Only the text the writer selected and asked to translate is sent, nothing
else: no file names, no user details. MyMemory accepts at most 500 bytes per
request, so longer text goes in several requests, split between sentences.
"""

from __future__ import annotations

import json
import re

from PySide6.QtCore import QByteArray, QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from birch import APP_NAME, __version__

MYMEMORY = "mymemory"
LIBRETRANSLATE = "libretranslate"
SERVICES = (MYMEMORY, LIBRETRANSLATE)
SERVICE_LABELS = {MYMEMORY: "MyMemory (free, no account)", LIBRETRANSLATE: "LibreTranslate server"}
SERVICE_HOSTS = {MYMEMORY: "mymemory.translated.net"}
MYMEMORY_URL = "https://api.mymemory.translated.net/get"
MYMEMORY_LIMIT_BYTES = 450  # the service allows 500; keep room for escaping differences
TIMEOUT_MS = 20_000
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")

TRANSLATION_LANGUAGES = {
    "en": "English", "sk": "Slovak", "cs": "Czech", "de": "German", "fr": "French", "es": "Spanish",
    "it": "Italian", "pl": "Polish", "hu": "Hungarian", "uk": "Ukrainian", "pt": "Portuguese", "nl": "Dutch",
}


def split_for_limit(text: str, limit_bytes: int = MYMEMORY_LIMIT_BYTES) -> list[str]:
    """Pieces of at most limit_bytes in UTF-8, cut between sentences, else between words."""
    pieces: list[str] = []
    current = ""
    for sentence in SENTENCE_END.split(text.strip()):
        for part in _cut(sentence, limit_bytes):
            candidate = f"{current} {part}" if current else part
            if len(candidate.encode("utf-8")) <= limit_bytes:
                current = candidate
            else:
                pieces.append(current)
                current = part
    if current:
        pieces.append(current)
    return pieces


def _cut(sentence: str, limit_bytes: int) -> list[str]:
    """A sentence too long on its own, cut between words (or anywhere, for one endless word)."""
    if len(sentence.encode("utf-8")) <= limit_bytes:
        return [sentence]
    parts, current = [], ""
    for word in sentence.split(" "):
        candidate = f"{current} {word}" if current else word
        if len(candidate.encode("utf-8")) <= limit_bytes:
            current = candidate
            continue
        if current:
            parts.append(current)
        while len(word.encode("utf-8")) > limit_bytes:
            cut = len(word.encode("utf-8")[:limit_bytes].decode("utf-8", "ignore"))
            parts.append(word[:cut])
            word = word[cut:]
        current = word
    if current:
        parts.append(current)
    return parts


def mymemory_url(base: str, text: str, source: str, target: str) -> QUrl:
    def encoded(value: str) -> str:
        return bytes(QUrl.toPercentEncoding(value)).decode("ascii")

    url = QUrl(base)
    url.setQuery(f"q={encoded(text)}&langpair={encoded(f'{source}|{target}')}", QUrl.ParsingMode.StrictMode)
    return url


class TranslationError(Exception):
    pass


def parse_mymemory(data: bytes) -> str:
    try:
        reply = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise TranslationError("MyMemory sent an answer Birch couldn't read.") from error
    status = reply.get("responseStatus")
    details = reply.get("responseDetails") or ""
    text = (reply.get("responseData") or {}).get("translatedText")
    if str(status) != "200" or text is None:
        if "QUOTA" in details.upper() or "FREE TRANSLATIONS" in details.upper():
            raise TranslationError("MyMemory's free daily limit is used up. Try again tomorrow, or set up a "
                                   "LibreTranslate server in Settings.")
        raise TranslationError(f"MyMemory could not translate this: {details or status}")
    return text


def parse_libretranslate(data: bytes) -> str:
    try:
        reply = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise TranslationError("The LibreTranslate server sent an answer Birch couldn't read.") from error
    if "translatedText" not in reply:
        raise TranslationError(f"The LibreTranslate server could not translate this: {reply.get('error', reply)}")
    return reply["translatedText"]


class Translator(QObject):
    """One translation at a time; same signals as birch.ui.tasks.Task (for the Waiter)."""

    progressed = Signal(int, int)
    finished = Signal(object)  # the translated text
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, text: str, source: str, target: str, service: str = MYMEMORY,
                 server_url: str = "", api_key: str = "", parent: QObject | None = None,
                 mymemory_url: str = MYMEMORY_URL) -> None:
        super().__init__(parent)
        self.service = service
        self.source, self.target = source, target
        self.server_url = server_url.rstrip("/")
        self.api_key = api_key
        self.mymemory_url = mymemory_url
        self.pieces = split_for_limit(text) if service == MYMEMORY else [text]
        self.results: list[str] = []
        self.running = False
        self._network = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None

    def start(self) -> Translator:
        if self.service == LIBRETRANSLATE and not self.server_url:
            self.failed.emit("No LibreTranslate server is set. Add its address in Settings.")
            return self
        self.running = True
        self._send()
        return self

    def cancel(self) -> None:
        if not self.running:
            return
        self.running = False
        if self._reply is not None:
            self._reply.abort()
        self.cancelled.emit()

    def _request(self, url: QUrl) -> QNetworkRequest:
        request = QNetworkRequest(url)
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, f"{APP_NAME}/{__version__}")
        request.setTransferTimeout(TIMEOUT_MS)
        return request

    def _send(self) -> None:
        piece = self.pieces[len(self.results)]
        if self.service == MYMEMORY:
            self._reply = self._network.get(self._request(mymemory_url(self.mymemory_url, piece, self.source,
                                                                       self.target)))
        else:
            request = self._request(QUrl(f"{self.server_url}/translate"))
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
            body = {"q": piece, "source": self.source, "target": self.target, "format": "text"}
            if self.api_key:
                body["api_key"] = self.api_key
            self._reply = self._network.post(request, QByteArray(json.dumps(body).encode("utf-8")))
        self._reply.finished.connect(self._reply_finished)

    def _reply_finished(self) -> None:
        reply, self._reply = self._reply, None
        reply.deleteLater()
        if not self.running:
            return
        data = bytes(reply.readAll())
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError and not data:
                raise TranslationError(f"Could not reach the translation service: {reply.errorString()}")
            parse = parse_mymemory if self.service == MYMEMORY else parse_libretranslate
            self.results.append(parse(data))
        except TranslationError as error:
            self.running = False
            self.failed.emit(str(error))
            return
        self.progressed.emit(len(self.results), len(self.pieces))
        if len(self.results) < len(self.pieces):
            self._send()
            return
        self.running = False
        self.finished.emit(" ".join(self.results))
