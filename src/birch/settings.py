"""Typed access to user settings (the OFU options) stored via QSettings."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QObject, QSettings, Signal
from PySide6.QtGui import QFont

from birch.fonts import BOOK_FONT_FAMILY
from birch.ui.editor.ornaments import DEFAULT_DELIMITER_STYLE, DELIMITER_STYLES

DEFAULT_FONT_FAMILY = BOOK_FONT_FAMILY
OLD_DEFAULT_FONT_FAMILIES = ("Serif",)  # the default before 1.3.0: stored by the dialog, never picked
DEFAULT_FONT_SIZE = 12
DEFAULT_AUTOSAVE_MINUTES = 2
MAX_RECENT_FILES = 10

THEME_SYSTEM = "system"
THEME_LIGHT = "light"
THEME_DARK = "dark"
THEMES = (THEME_SYSTEM, THEME_LIGHT, THEME_DARK)

KEY_THEME = "appearance/theme"
KEY_FONT_FAMILY = "editor/font_family"
KEY_FONT_SIZE = "editor/font_size"
KEY_DELIMITER_STYLE = "editor/chapter_delimiter"
KEY_PAGE_VIEW = "editor/page_view"
KEY_SCROLL_BY_PAGE = "editor/scroll_by_page"
KEY_PAGES_SIDE_BY_SIDE = "editor/pages_side_by_side"
KEY_SPELLING_LANGUAGE = "spelling/language"
KEY_TRANSLATE_SERVICE = "translate/service"
KEY_TRANSLATE_SERVER = "translate/server_url"
KEY_TRANSLATE_KEY = "translate/api_key"
KEY_TRANSLATE_TARGET = "translate/target"
KEY_TRANSLATE_NOTICE = "translate/notice_accepted"
KEY_AUTOSAVE_ENABLED = "files/autosave_enabled"
KEY_AUTOSAVE_MINUTES = "files/autosave_minutes"
KEY_RECENT_FILES = "files/recent"
KEY_LAST_DIRECTORY = "files/last_directory"
KEY_LAST_EXPORT_DIRECTORY = "files/last_export_directory"
KEY_WINDOW_GEOMETRY = "window/geometry"
KEY_WINDOW_STATE = "window/state"


class Settings(QObject):
    changed = Signal()

    def __init__(self, store: QSettings | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._store = store if store is not None else QSettings()

    @property
    def theme(self) -> str:
        theme = self._store.value(KEY_THEME, THEME_SYSTEM, type=str)
        return theme if theme in THEMES else THEME_SYSTEM

    @theme.setter
    def theme(self, theme: str) -> None:
        if theme not in THEMES:
            raise ValueError(f"unknown theme: {theme}")
        self._set(KEY_THEME, theme)

    @property
    def editor_font(self) -> QFont:
        family = self._store.value(KEY_FONT_FAMILY, DEFAULT_FONT_FAMILY, type=str)
        if family in OLD_DEFAULT_FONT_FAMILIES:
            family = DEFAULT_FONT_FAMILY
        size = self._store.value(KEY_FONT_SIZE, DEFAULT_FONT_SIZE, type=int)
        return QFont(family, size)

    @editor_font.setter
    def editor_font(self, font: QFont) -> None:
        self._store.setValue(KEY_FONT_FAMILY, font.family())
        self._store.setValue(KEY_FONT_SIZE, font.pointSize())
        self.changed.emit()

    @property
    def delimiter_style(self) -> str:
        style = self._store.value(KEY_DELIMITER_STYLE, DEFAULT_DELIMITER_STYLE, type=str)
        return style if style in DELIMITER_STYLES else DEFAULT_DELIMITER_STYLE

    @delimiter_style.setter
    def delimiter_style(self, style: str) -> None:
        if style not in DELIMITER_STYLES:
            raise ValueError(f"unknown delimiter style: {style}")
        self._set(KEY_DELIMITER_STYLE, style)

    @property
    def page_view(self) -> bool:
        """Pages with margins instead of one endless draft column."""
        return self._store.value(KEY_PAGE_VIEW, False, type=bool)

    @page_view.setter
    def page_view(self, enabled: bool) -> None:
        self._set(KEY_PAGE_VIEW, bool(enabled))

    @property
    def scroll_by_page(self) -> bool:
        """Wheel and PgUp/PgDn jump a whole page instead of scrolling smoothly."""
        return self._store.value(KEY_SCROLL_BY_PAGE, False, type=bool)

    @scroll_by_page.setter
    def scroll_by_page(self, enabled: bool) -> None:
        self._set(KEY_SCROLL_BY_PAGE, bool(enabled))

    @property
    def pages_side_by_side(self) -> bool:
        """In page view, zoomed out so far that several pages fit: show them side by side."""
        return self._store.value(KEY_PAGES_SIDE_BY_SIDE, True, type=bool)

    @pages_side_by_side.setter
    def pages_side_by_side(self, enabled: bool) -> None:
        self._set(KEY_PAGES_SIDE_BY_SIDE, bool(enabled))

    @property
    def spelling_language(self) -> str:
        """Spelling language for new stories: the one picked last ("" = off)."""
        return self._store.value(KEY_SPELLING_LANGUAGE, "", type=str)

    @spelling_language.setter
    def spelling_language(self, code: str) -> None:
        self._store.setValue(KEY_SPELLING_LANGUAGE, code)

    @property
    def translate_service(self) -> str:
        from birch.services.translate import MYMEMORY, SERVICES

        service = self._store.value(KEY_TRANSLATE_SERVICE, MYMEMORY, type=str)
        return service if service in SERVICES else MYMEMORY

    @translate_service.setter
    def translate_service(self, service: str) -> None:
        self._set(KEY_TRANSLATE_SERVICE, service)

    @property
    def translate_server_url(self) -> str:
        return self._store.value(KEY_TRANSLATE_SERVER, "", type=str)

    @translate_server_url.setter
    def translate_server_url(self, url: str) -> None:
        self._set(KEY_TRANSLATE_SERVER, url.strip())

    @property
    def translate_api_key(self) -> str:
        return self._store.value(KEY_TRANSLATE_KEY, "", type=str)

    @translate_api_key.setter
    def translate_api_key(self, key: str) -> None:
        self._set(KEY_TRANSLATE_KEY, key.strip())

    @property
    def translate_target(self) -> str:
        return self._store.value(KEY_TRANSLATE_TARGET, "en", type=str)

    @translate_target.setter
    def translate_target(self, code: str) -> None:
        self._set(KEY_TRANSLATE_TARGET, code)

    @property
    def translation_notice_accepted(self) -> bool:
        return self._store.value(KEY_TRANSLATE_NOTICE, False, type=bool)

    @translation_notice_accepted.setter
    def translation_notice_accepted(self, accepted: bool) -> None:
        self._store.setValue(KEY_TRANSLATE_NOTICE, bool(accepted))

    @property
    def autosave_enabled(self) -> bool:
        return self._store.value(KEY_AUTOSAVE_ENABLED, True, type=bool)

    @autosave_enabled.setter
    def autosave_enabled(self, enabled: bool) -> None:
        self._set(KEY_AUTOSAVE_ENABLED, bool(enabled))

    @property
    def autosave_minutes(self) -> int:
        return max(1, self._store.value(KEY_AUTOSAVE_MINUTES, DEFAULT_AUTOSAVE_MINUTES, type=int))

    @autosave_minutes.setter
    def autosave_minutes(self, minutes: int) -> None:
        self._set(KEY_AUTOSAVE_MINUTES, max(1, int(minutes)))

    @property
    def recent_files(self) -> list[str]:
        value = self._store.value(KEY_RECENT_FILES, [])
        if isinstance(value, str):  # QSettings returns a lone item as a plain string
            value = [value]
        return [str(item) for item in value or []]

    def add_recent_file(self, path: str) -> None:
        files = [path] + [item for item in self.recent_files if item != path]
        self._store.setValue(KEY_RECENT_FILES, files[:MAX_RECENT_FILES])

    def remove_recent_file(self, path: str) -> None:
        self._store.setValue(KEY_RECENT_FILES, [item for item in self.recent_files if item != path])

    def clear_recent_files(self) -> None:
        self._store.setValue(KEY_RECENT_FILES, [])

    @property
    def last_directory(self) -> str:
        return self._store.value(KEY_LAST_DIRECTORY, "", type=str)

    @last_directory.setter
    def last_directory(self, directory: str) -> None:
        self._store.setValue(KEY_LAST_DIRECTORY, directory)

    @property
    def last_export_directory(self) -> str:
        return self._store.value(KEY_LAST_EXPORT_DIRECTORY, "", type=str)

    @last_export_directory.setter
    def last_export_directory(self, directory: str) -> None:
        self._store.setValue(KEY_LAST_EXPORT_DIRECTORY, directory)

    def window_geometry(self) -> QByteArray | None:
        return self._store.value(KEY_WINDOW_GEOMETRY, None)

    def window_state(self) -> QByteArray | None:
        return self._store.value(KEY_WINDOW_STATE, None)

    def save_window(self, geometry: QByteArray, state: QByteArray) -> None:
        self._store.setValue(KEY_WINDOW_GEOMETRY, geometry)
        self._store.setValue(KEY_WINDOW_STATE, state)

    def sync(self) -> None:
        self._store.sync()

    def _set(self, key: str, value: object) -> None:
        if self._store.value(key) == value:
            return
        self._store.setValue(key, value)
        self.changed.emit()
