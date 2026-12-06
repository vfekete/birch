"""Versioned settings: upgrades a configuration written by an older Birch.

The settings file carries `meta/config_version` (its format, an integer) and
`meta/app_version` (the last Birch that ran with it). On start, every step
newer than the stored format runs once, in order, after a backup copy of the
file was made. A file from a newer Birch is left alone (see
docs/comments-details.md [16]).
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSettings

KEY_CONFIG_VERSION = "meta/config_version"
KEY_APP_VERSION = "meta/app_version"


def _v1_theme_and_book_font(store: QSettings) -> None:
    """1.8.0: drop keys older versions left behind."""
    # v0.1.0 stored a night-mode switch; the theme setting replaced it.
    night_mode = store.value("appearance/night_mode")
    if night_mode is not None:
        if store.value("appearance/theme") is None:
            store.setValue("appearance/theme", "dark" if str(night_mode).lower() == "true" else "light")
        store.remove("appearance/night_mode")
    # Before 1.3.0 the settings dialog stored its own default font, never picked by the user.
    if store.value("editor/font_family") == "Serif":
        store.remove("editor/font_family")


# Step N upgrades format N-1 to N. Append new steps; never change a released one.
MIGRATIONS: list[Callable[[QSettings], None]] = [
    _v1_theme_and_book_font,
]
CONFIG_VERSION = len(MIGRATIONS)


@dataclass(frozen=True)
class UpgradeResult:
    from_version: int
    to_version: int
    backup: Path | None = None

    @property
    def upgraded(self) -> bool:
        return self.to_version > self.from_version


def stored_config_version(store: QSettings) -> int:
    if store.value(KEY_CONFIG_VERSION) is None:
        # A file without the key predates versioning (format 0); an empty one is new.
        return 0 if store.allKeys() else CONFIG_VERSION
    try:
        return int(store.value(KEY_CONFIG_VERSION))
    except (TypeError, ValueError):
        return 0


def upgrade_settings(store: QSettings, app_version: str) -> UpgradeResult:
    current = stored_config_version(store)
    if current > CONFIG_VERSION:
        return UpgradeResult(current, current)  # written by a newer Birch: don't touch it
    backup = _backup(store, current) if current < CONFIG_VERSION else None
    for step in MIGRATIONS[current:]:
        step(store)
    store.setValue(KEY_CONFIG_VERSION, CONFIG_VERSION)
    store.setValue(KEY_APP_VERSION, app_version)
    store.sync()
    return UpgradeResult(current, CONFIG_VERSION, backup)


def _backup(store: QSettings, version: int) -> Path | None:
    store.sync()
    source = Path(store.fileName())
    if not source.is_file():
        return None
    target = source.with_name(f"{source.name}.v{version}.bak")
    try:
        shutil.copy2(source, target)
    except OSError:
        return None
    return target
