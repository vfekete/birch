"""Hunspell dictionaries: which languages are offered, where they live, and downloading them.

Dictionaries come from LibreOffice's dictionary repository and are stored in
Birch's data folder (birch.paths), never system-wide. Downloading happens
only when the writer picks a language that isn't installed yet and agrees.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from birch import APP_NAME, __version__
from birch.paths import data_directory

SOURCE_URL = "https://raw.githubusercontent.com/LibreOffice/dictionaries/master"
TIMEOUT_MS = 60_000
EXTENSIONS = (".aff", ".dic")


@dataclass(frozen=True)
class Language:
    code: str  # file name in our folder, e.g. "sk_SK"
    name: str
    remote: str  # path in the repository without extension
    translation_code: str  # two letters, for the translation services

    def base_path(self) -> Path:
        return dictionary_directory() / self.code

    def installed(self) -> bool:
        return all(self.base_path().with_suffix(ext).is_file() for ext in EXTENSIONS)


LANGUAGES = (
    Language("en_US", "English (US)", "en/en_US", "en"),
    Language("en_GB", "English (UK)", "en/en_GB", "en"),
    Language("sk_SK", "Slovak", "sk_SK/sk_SK", "sk"),
    Language("cs_CZ", "Czech", "cs_CZ/cs_CZ", "cs"),
    Language("de_DE", "German", "de/de_DE_frami", "de"),
    Language("fr_FR", "French", "fr_FR/dictionaries/fr", "fr"),
    Language("es_ES", "Spanish", "es/es_ES", "es"),
)


def language(code: str) -> Language | None:
    return next((item for item in LANGUAGES if item.code == code), None)


def dictionary_directory() -> Path:
    path = data_directory() / "dictionaries"
    path.mkdir(parents=True, exist_ok=True)
    return path


class DictionaryDownload(QObject):
    """Downloads one language's .aff and .dic; same signals as birch.ui.tasks.Task (for the Waiter)."""

    progressed = Signal(int, int)
    finished = Signal(object)  # the Language
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, item: Language, source_url: str = SOURCE_URL, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.language = item
        self.source_url = source_url.rstrip("/")
        self.running = False
        self._network = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None
        self._pending = list(EXTENSIONS)
        self._received: dict[str, bytes] = {}

    def start(self) -> DictionaryDownload:
        self.running = True
        self._next()
        return self

    def cancel(self) -> None:
        if not self.running:
            return
        self.running = False
        if self._reply is not None:
            self._reply.abort()
        self.cancelled.emit()

    def _next(self) -> None:
        extension = self._pending[0]
        request = QNetworkRequest(QUrl(f"{self.source_url}/{self.language.remote}{extension}"))
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, f"{APP_NAME}/{__version__}")
        request.setTransferTimeout(TIMEOUT_MS)
        self._reply = self._network.get(request)
        self._reply.downloadProgress.connect(self._progress)
        self._reply.finished.connect(self._reply_finished)

    def _progress(self, received: int, total: int) -> None:
        done_files = len(EXTENSIONS) - len(self._pending)
        fraction = received / total if total > 0 else 0.0
        self.progressed.emit(int((done_files + fraction) * 1000), len(EXTENSIONS) * 1000)

    def _reply_finished(self) -> None:
        reply, self._reply = self._reply, None
        reply.deleteLater()
        if not self.running:
            return
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self.running = False
            self.failed.emit(f"Could not download the {self.language.name} dictionary: {reply.errorString()}")
            return
        self._received[self._pending.pop(0)] = bytes(reply.readAll())
        if self._pending:
            self._next()
            return
        self.running = False
        try:
            self._install()
        except OSError as error:
            self.failed.emit(f"Could not save the {self.language.name} dictionary: {error.strerror or error}")
            return
        self.finished.emit(self.language)

    def _install(self) -> None:
        """Both files land together or not at all."""
        base = self.language.base_path()
        temporary = []
        for extension, data in self._received.items():
            path = base.with_suffix(extension + ".part")
            path.write_bytes(data)
            temporary.append((path, base.with_suffix(extension)))
        for path, final in temporary:
            path.replace(final)
