"""Typed access to user settings (the OFU options) stored via QSettings."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QObject, QSettings, Signal
from PySide6.QtGui import QFont

DEFAULT_FONT_FAMILY = "Serif"
DEFAULT_FONT_SIZE = 12

THEME_SYSTEM = "system"
THEME_LIGHT = "light"
THEME_DARK = "dark"
THEMES = (THEME_SYSTEM, THEME_LIGHT, THEME_DARK)

KEY_THEME = "appearance/theme"
KEY_FONT_FAMILY = "editor/font_family"
KEY_FONT_SIZE = "editor/font_size"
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
        size = self._store.value(KEY_FONT_SIZE, DEFAULT_FONT_SIZE, type=int)
        return QFont(family, size)

    @editor_font.setter
    def editor_font(self, font: QFont) -> None:
        self._store.setValue(KEY_FONT_FAMILY, font.family())
        self._store.setValue(KEY_FONT_SIZE, font.pointSize())
        self.changed.emit()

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
