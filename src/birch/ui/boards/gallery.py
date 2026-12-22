"""Gallery of a character, place, technology, object or inspiration: several pictures with captions (in disguise, at night, …)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QIcon, QKeyEvent, QPainter, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from birch.ui.tooltips import esc, kbd, note, set_tip, tip
from birch.model.entities import GalleryPicture
from birch.model.serialization import new_id
from birch.model.story import Story
from birch.ui.boards.pictures import MAX_GALLERY_SIDE, PixmapCache, image_file_filter, load_picture_file
from birch.ui.boards.picture_frame import ask_crop

THUMBNAIL = 96
ID_ROLE = Qt.ItemDataRole.UserRole
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")


def fitted_thumbnail(pixmap: QPixmap, side: int) -> QPixmap:
    """The whole picture, as large as fits into a square (its proportions kept)."""
    scaled = pixmap.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    result = QPixmap(side, side)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.drawPixmap((side - scaled.width()) // 2, (side - scaled.height()) // 2, scaled)
    painter.end()
    return result


def caption_tip(caption: str) -> str:
    return tip(esc(caption) if caption else note("No caption"), f"{kbd('Double-click')} to look at it large")


class ThumbnailList(QListWidget):
    """Thumbnails in a row; image files dropped on it are added, Delete removes the selected one."""

    files_dropped = Signal(list)
    delete_pressed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setIconSize(QSize(THUMBNAIL, THUMBNAIL))
        self.setGridSize(QSize(THUMBNAIL + 16, THUMBNAIL + 34))
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setWrapping(True)
        self.setWordWrap(True)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setAcceptDrops(True)
        self.setMinimumHeight(THUMBNAIL + 46)
        self.setMaximumHeight(2 * (THUMBNAIL + 34) + 12)
        self.accepts_drops = True

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self.accepts_drops and image_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        self.dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        paths = image_paths(event.mimeData())
        if self.accepts_drops and paths:
            event.acceptProposedAction()
            self.files_dropped.emit(paths)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Delete:
            self.delete_pressed.emit()
        else:
            super().keyPressEvent(event)


def image_paths(mime) -> list[str]:
    if mime is None or not mime.hasUrls():
        return []
    return [url.toLocalFile() for url in mime.urls()
            if url.isLocalFile() and url.toLocalFile().lower().endswith(IMAGE_SUFFIXES)]


class GalleryField(QWidget):
    """Edits entity.gallery in place; `changed` after any edit (also when the card picture was set)."""

    changed = Signal()

    def __init__(self, pixmaps: PixmapCache, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pixmaps = pixmaps
        self.story = Story()
        self.entity = None
        self.read_only = False
        self.viewer: GalleryViewer | None = None

        self.list = ThumbnailList()
        set_tip(self.list, "Gallery", f"{kbd('Double-click')} a picture to look at it large",
                f"{kbd('Drop')} image files here to add them · {kbd('Delete')} removes one")
        self.list.currentRowChanged.connect(lambda _row: self._current_changed())
        self.list.itemDoubleClicked.connect(lambda _item: self.view_current())
        self.list.files_dropped.connect(self.add_files)
        self.list.delete_pressed.connect(self.remove_current)
        self.empty_label = QLabel("No pictures yet: Add pictures…, or drop image files here.")
        self.empty_label.setEnabled(False)
        self.empty_label.setWordWrap(True)
        self.caption_edit = QLineEdit()
        self.caption_edit.setPlaceholderText("What it shows, e.g. in disguise, as a child, at night")
        self.caption_edit.textEdited.connect(self._caption_edited)
        set_tip(self.caption_edit, "Caption", "What the selected picture shows.")

        self.add_button = QPushButton("Add pictures…")
        self.add_button.clicked.connect(self.choose_files)
        set_tip(self.add_button, "Add pictures", "Pick image files to add to the gallery.",
                note("They are stored inside the story file."))
        self.card_button = QPushButton("Use as card picture")
        set_tip(self.card_button, "Use as card picture", "Shows this picture on the card and at the top of the form.",
                "You choose which part of it.")
        self.card_button.clicked.connect(self.use_as_card_picture)
        self.view_button = QToolButton()
        self.view_button.setText("View")
        set_tip(self.view_button, "View", "Look at it large.", note("Double-clicking it does the same."))
        self.view_button.clicked.connect(self.view_current)
        self.earlier_button = QToolButton()
        self.earlier_button.setText("◀")
        set_tip(self.earlier_button, "Move earlier", "One place to the left in the gallery.")
        self.earlier_button.clicked.connect(lambda: self.move_current(-1))
        self.later_button = QToolButton()
        self.later_button.setText("▶")
        set_tip(self.later_button, "Move later", "One place to the right in the gallery.")
        self.later_button.clicked.connect(lambda: self.move_current(1))
        self.remove_button = QToolButton()
        self.remove_button.setText("✕")
        set_tip(self.remove_button, "Remove from the gallery", "The picture goes from this card.", keys="Delete")
        self.remove_button.clicked.connect(self.remove_current)

        buttons = QHBoxLayout()
        for widget in (self.add_button, self.card_button):
            buttons.addWidget(widget)
        buttons.addStretch()
        for widget in (self.view_button, self.earlier_button, self.later_button, self.remove_button):
            buttons.addWidget(widget)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("<b>Gallery</b>"))
        layout.addWidget(self.empty_label)
        layout.addWidget(self.list)
        layout.addWidget(self.caption_edit)
        layout.addLayout(buttons)

    # --- showing ------------------------------------------------------------------------------

    def show_entity(self, story: Story, entity) -> None:
        self.story = story
        self.entity = entity
        self.refresh()

    def refresh(self, select_row: int | None = None) -> None:
        row = self.list.currentRow() if select_row is None else select_row
        self.list.blockSignals(True)
        self.list.clear()
        for picture in (self.entity.gallery if self.entity is not None else []):
            item = QListWidgetItem(picture.caption or "")
            item.setData(ID_ROLE, picture.id)
            pixmap = self.pixmaps.get(picture.picture, self.story.pictures)
            if pixmap is not None and not pixmap.isNull():
                item.setIcon(QIcon(fitted_thumbnail(pixmap, THUMBNAIL)))
            item.setToolTip(caption_tip(picture.caption))
            self.list.addItem(item)
        self.list.blockSignals(False)
        has_pictures = self.list.count() > 0
        self.list.setVisible(has_pictures)
        self.empty_label.setVisible(not has_pictures)
        self.list.setCurrentRow(min(max(row, 0), self.list.count() - 1) if has_pictures else -1)
        self._current_changed()

    def current(self) -> GalleryPicture | None:
        item = self.list.currentItem()
        if item is None or self.entity is None:
            return None
        return next((picture for picture in self.entity.gallery if picture.id == item.data(ID_ROLE)), None)

    def _current_changed(self) -> None:
        picture = self.current()
        row, count = self.list.currentRow(), self.list.count()
        editable = not self.read_only and self.entity is not None
        self.add_button.setEnabled(editable)
        self.list.accepts_drops = editable
        self.caption_edit.setEnabled(picture is not None)
        self.caption_edit.setReadOnly(not editable)
        self.caption_edit.setText(picture.caption if picture else "")
        self.view_button.setEnabled(picture is not None)
        self.remove_button.setEnabled(editable and picture is not None)
        self.earlier_button.setEnabled(editable and row > 0)
        self.later_button.setEnabled(editable and 0 <= row < count - 1)
        self.card_button.setEnabled(editable and picture is not None and picture.picture != self.entity.picture)

    def set_read_only(self, read_only: bool) -> None:
        self.read_only = read_only
        self._current_changed()

    # --- editing -------------------------------------------------------------------------------

    def ask_picture_paths(self) -> list[str]:
        paths, _filter = QFileDialog.getOpenFileNames(self, "Add pictures to the gallery", "", image_file_filter())
        return paths

    def choose_files(self) -> None:
        if self.entity is not None and not self.read_only:
            self.add_files(self.ask_picture_paths())

    def add_files(self, paths: list[str]) -> int:
        """Adds the readable images; says which files weren't. Returns how many were added."""
        if self.entity is None or self.read_only or not paths:
            return 0
        unreadable = []
        for path in paths:
            loaded = load_picture_file(path, MAX_GALLERY_SIDE)
            if loaded is None:
                unreadable.append(Path(path).name)
                continue
            data, extension = loaded
            name = f"{self.entity.id}-{new_id()[:8]}.{extension}"
            self.story.pictures[name] = data
            self.entity.gallery.append(GalleryPicture(picture=name))
        added = len(paths) - len(unreadable)
        if added:
            self.refresh(select_row=len(self.entity.gallery) - 1)
            self.caption_edit.setFocus()
            self.changed.emit()
        if unreadable:
            QMessageBox.warning(self, "Gallery", "These files can't be read as pictures:\n" + "\n".join(unreadable))
        return added

    def remove_current(self) -> None:
        picture = self.current()
        if picture is None or self.read_only:
            return
        self.entity.gallery = [item for item in self.entity.gallery if item is not picture]
        self.refresh()
        self.changed.emit()

    def move_current(self, step: int) -> None:
        picture, row = self.current(), self.list.currentRow()
        target = row + step
        if picture is None or self.read_only or not 0 <= target < len(self.entity.gallery):
            return
        self.entity.gallery.insert(target, self.entity.gallery.pop(row))
        self.refresh(select_row=target)
        self.changed.emit()

    def ask_crop(self, pixmap: QPixmap) -> list[float] | None:  # its own method so tests can answer
        return ask_crop(pixmap, [], self.window())

    def use_as_card_picture(self) -> None:
        picture = self.current()
        if picture is None or self.read_only:
            return
        pixmap = self.pixmaps.get(picture.picture, self.story.pictures)
        crop: list[float] | None = []
        if pixmap is not None and not pixmap.isNull():
            crop = self.ask_crop(pixmap)
        if crop is None:
            return
        self.entity.picture = picture.picture  # shared: the image is stored once
        self.entity.picture_crop = crop
        self._current_changed()
        self.changed.emit()

    def _caption_edited(self, text: str) -> None:
        picture = self.current()
        if picture is None or self.read_only:
            return
        picture.caption = text
        item = self.list.currentItem()
        item.setText(text)
        item.setToolTip(caption_tip(text))
        self.changed.emit()

    def view_current(self) -> None:
        if self.current() is None:
            return
        if self.viewer is None:
            self.viewer = GalleryViewer(self.pixmaps, self.window())
        self.viewer.show_gallery(self.story, self.entity, self.list.currentRow())
        self.viewer.show()
        self.viewer.raise_()


class GalleryViewer(QDialog):
    """A gallery picture large, with its caption; Previous / Next (also ← →)."""

    def __init__(self, pixmaps: PixmapCache, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pixmaps = pixmaps
        self.story = Story()
        self.entity = None
        self.index = 0
        self.resize(900, 720)
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumSize(200, 200)
        self.caption_label = QLabel()
        self.caption_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption_label.setWordWrap(True)
        self.previous_button = QPushButton("◀ Previous")
        self.previous_button.clicked.connect(lambda: self.go(-1))
        set_tip(self.previous_button, "Previous picture", keys="Left")
        self.next_button = QPushButton("Next ▶")
        self.next_button.clicked.connect(lambda: self.go(1))
        set_tip(self.next_button, "Next picture", keys="Right")
        self.counter_label = QLabel()
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        set_tip(close, "Close", "Back to the card.", keys="Esc")
        buttons = QHBoxLayout()
        buttons.addWidget(self.previous_button)
        buttons.addStretch()
        buttons.addWidget(self.counter_label)
        buttons.addStretch()
        buttons.addWidget(self.next_button)
        buttons.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(self.image_label, 1)
        layout.addWidget(self.caption_label)
        layout.addLayout(buttons)

    def show_gallery(self, story: Story, entity, index: int) -> None:
        self.story, self.entity = story, entity
        self.index = index
        self._show()

    def go(self, step: int) -> None:
        target = self.index + step
        if self.entity is not None and 0 <= target < len(self.entity.gallery):
            self.index = target
            self._show()

    def _show(self) -> None:
        gallery = self.entity.gallery if self.entity is not None else []
        if not gallery:
            self.close()
            return
        self.index = min(self.index, len(gallery) - 1)
        picture = gallery[self.index]
        name = getattr(self.entity, "name", "") or getattr(self.entity, "title", "") or "Unnamed"
        self.setWindowTitle(f"{name} — gallery")
        self.caption_label.setText(f"<b>{picture.caption}</b>" if picture.caption else "<i>No caption</i>")
        self.counter_label.setText(f"{self.index + 1} / {len(gallery)}")
        self.previous_button.setEnabled(self.index > 0)
        self.next_button.setEnabled(self.index < len(gallery) - 1)
        self._scale_picture()

    def _scale_picture(self) -> None:
        if self.entity is None or not self.entity.gallery:
            return
        pixmap = self.pixmaps.get(self.entity.gallery[self.index].picture, self.story.pictures)
        if pixmap is None or pixmap.isNull():
            self.image_label.setText("This picture can't be shown.")
            return
        size = self.image_label.size()
        scaled = pixmap.scaled(size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.image_label.setPixmap(scaled)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._scale_picture()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Left:
            self.go(-1)
        elif event.key() == Qt.Key.Key_Right:
            self.go(1)
        else:
            super().keyPressEvent(event)
