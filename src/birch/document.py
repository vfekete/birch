"""The open story: its data, where it lives on disk and whether it has unsaved changes."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from birch.model.story import Story
from birch.storage.birch_file import FILE_EXTENSION, load_story, save_story


class StoryDocument(QObject):
    """Views push their content into `story` on `about_to_save`; load/new emit `story_replaced`."""

    story_replaced = Signal()
    modified_changed = Signal(bool)
    path_changed = Signal()
    about_to_save = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.story = Story()
        self.path: Path | None = None
        self.read_only = False  # opened read-only: Save is off, the file is never written
        self._modified = False

    @property
    def modified(self) -> bool:
        return self._modified

    def set_modified(self, modified: bool) -> None:
        if modified and self.read_only:
            return  # nothing to save, nothing to ask about
        if modified != self._modified:
            self._modified = modified
            self.modified_changed.emit(modified)

    @property
    def display_name(self) -> str:
        return self.path.name if self.path else "Untitled"

    def new(self) -> None:
        self.read_only = False
        self._replace(Story(), None)

    def open(self, path: str | Path, read_only: bool = False) -> None:
        """Raises BirchFileError; the current story is untouched on failure."""
        path = Path(path).resolve()
        story = load_story(path)
        self.read_only = read_only
        self._replace(story, path)

    def save(self, path: str | Path | None = None) -> Path:
        """Saves to path (Save As) or the current path. Raises BirchFileError or ValueError."""
        target = Path(path).resolve() if path else self.path
        if target is None:
            raise ValueError("no path to save to")
        if self.read_only and path is None:
            raise ValueError("the story is open read-only")
        if target.suffix != FILE_EXTENSION:
            target = target.with_name(target.name + FILE_EXTENSION)
        self.about_to_save.emit()
        save_story(self.story, target)
        if path is not None:
            self.read_only = False  # Save As: the copy (or the file, chosen on purpose) is editable
        if target != self.path:
            self.path = target
            self.path_changed.emit()
        else:
            self.path_changed.emit()  # the read-only state may have changed
        self.set_modified(False)
        return target

    def _replace(self, story: Story, path: Path | None) -> None:
        self.story = story
        self.path = path
        self.story_replaced.emit()
        self.path_changed.emit()
        self.set_modified(False)
