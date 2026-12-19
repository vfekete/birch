"""Reads and writes .birch files: a ZIP of JSON and HTML (layout in docs/file-format.md)."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from birch import __version__
from birch.model.story import Story

FILE_EXTENSION = ".birch"
FORMAT_VERSION = 1

MANIFEST = "manifest.json"
MANUSCRIPT = "manuscript.html"
ENTITIES = "entities.json"
TIMELINES = "timelines.json"
DOCUMENT_SETTINGS = "document_settings.json"
REQUIRED_MEMBERS = (MANIFEST, MANUSCRIPT, ENTITIES, TIMELINES, DOCUMENT_SETTINGS)
PICTURES_FOLDER = "pictures/"
TRANSLATIONS_FOLDER = "translations/"  # translations/<language code>.html

# Format upgrades: version N -> function turning N's members (name -> text) into N+1's.
MIGRATIONS: dict[int, Callable[[dict[str, str]], dict[str, str]]] = {}


class BirchFileError(Exception):
    """A .birch file could not be read or written; the message is meant for the user."""


def backup_path(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_story(story: Story, path: str | os.PathLike, created: str | None = None) -> None:
    """Atomic save: temp file, fsync, keep the previous file as .bak, then rename."""
    path = Path(path)
    manifest = {
        "format": FORMAT_VERSION,
        "app_version": __version__,
        "title": story.title or path.stem,
        "created": created or story.document_settings.get("created") or now_iso(),
        "modified": now_iso(),
    }
    members = {
        MANIFEST: json.dumps(manifest, indent=2),
        MANUSCRIPT: story.manuscript_html,
        ENTITIES: json.dumps(story.entities_to_dict(), indent=2, ensure_ascii=False),
        TIMELINES: json.dumps(story.timelines_to_list(), indent=2, ensure_ascii=False),
        DOCUMENT_SETTINGS: json.dumps(story.document_settings, indent=2, ensure_ascii=False),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                with zipfile.ZipFile(handle, "w", zipfile.ZIP_DEFLATED) as archive:
                    for name, text in members.items():
                        archive.writestr(name, text.encode("utf-8"))
                    for code, html in story.translations.items():
                        archive.writestr(f"{TRANSLATIONS_FOLDER}{code}.html", html.encode("utf-8"))
                    for name, data in story.used_pictures().items():
                        # Images are compressed already.
                        archive.writestr(PICTURES_FOLDER + name, data, compress_type=zipfile.ZIP_STORED)
                handle.flush()
                os.fsync(handle.fileno())
            if path.exists():
                shutil.copy2(path, backup_path(path))
            os.replace(temporary_name, path)
        except BaseException:
            Path(temporary_name).unlink(missing_ok=True)
            raise
    except OSError as error:
        raise BirchFileError(f"Cannot save {path.name}: {error.strerror or error}") from error
    story.document_settings["created"] = manifest["created"]
    if not story.title:
        story.title = manifest["title"]


def read_members(path: Path) -> tuple[dict[str, str], list[str], dict[str, bytes]]:
    """Returns (member name -> text, names of required members that are missing, pictures)."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            if MANIFEST not in names:
                raise BirchFileError(f"{path.name} is not a Birch story (no {MANIFEST}).")
            present = [name for name in REQUIRED_MEMBERS if name in names]
            missing = [name for name in REQUIRED_MEMBERS if name not in names]
            pictures = {name.removeprefix(PICTURES_FOLDER): archive.read(name)
                        for name in names if name.startswith(PICTURES_FOLDER) and name != PICTURES_FOLDER}
            translations = sorted(name for name in names
                                  if name.startswith(TRANSLATIONS_FOLDER) and name.endswith(".html"))
            return {name: archive.read(name).decode("utf-8") for name in [*present, *translations]}, \
                missing, pictures
    except FileNotFoundError as error:
        raise BirchFileError(f"{path.name} does not exist.") from error
    except zipfile.BadZipFile as error:
        raise BirchFileError(f"{path.name} is damaged or not a Birch story.") from error
    except UnicodeDecodeError as error:
        raise BirchFileError(f"{path.name} contains unreadable text.") from error
    except OSError as error:
        raise BirchFileError(f"Cannot open {path.name}: {error.strerror or error}") from error


def load_story(path: str | os.PathLike) -> Story:
    path = Path(path)
    members, missing, pictures = read_members(path)
    try:
        manifest = json.loads(members[MANIFEST])
        version = int(manifest.get("format", 0))
    except (json.JSONDecodeError, TypeError, ValueError) as error:
        raise BirchFileError(f"{path.name} has a damaged manifest.") from error
    if version > FORMAT_VERSION:
        raise BirchFileError(
            f"{path.name} was saved by a newer Birch ({manifest.get('app_version', '?')}). Please update Birch."
        )
    if missing:
        raise BirchFileError(f"{path.name} is incomplete (missing {', '.join(missing)}).")
    while version < FORMAT_VERSION:
        if version not in MIGRATIONS:
            raise BirchFileError(f"{path.name} uses an unsupported file format ({version}).")
        members = MIGRATIONS[version](members)
        version += 1

    story = Story(title=manifest.get("title", ""), manuscript_html=members[MANUSCRIPT], pictures=pictures)
    try:
        story.load_entities(json.loads(members[ENTITIES]))
        story.load_timelines(json.loads(members[TIMELINES]))
        story.document_settings = json.loads(members[DOCUMENT_SETTINGS])
    except (json.JSONDecodeError, TypeError, AttributeError) as error:
        raise BirchFileError(f"{path.name} has damaged story data.") from error
    story.translations = {name.removeprefix(TRANSLATIONS_FOLDER).removesuffix(".html"): html
                          for name, html in members.items() if name.startswith(TRANSLATIONS_FOLDER)}
    story.document_settings.setdefault("created", manifest.get("created"))
    return story
