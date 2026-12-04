"""Character pictures: scaled down before they go into the story, decoded once for the cards."""

from __future__ import annotations

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage, QImageReader, QPixmap

MAX_PICTURE_SIDE = 600
JPEG_QUALITY = 88


def image_file_filter() -> str:
    formats = sorted({bytes(name).decode() for name in QImageReader.supportedImageFormats()})
    wanted = [name for name in formats if name in ("png", "jpg", "jpeg", "webp", "bmp", "gif")]
    return f"Images ({' '.join('*.' + name for name in wanted)})"


def encode_picture(image: QImage) -> tuple[bytes, str]:
    """Returns (image bytes, extension); PNG keeps transparency, everything else becomes JPEG."""
    if max(image.width(), image.height()) > MAX_PICTURE_SIDE:
        image = image.scaled(MAX_PICTURE_SIDE, MAX_PICTURE_SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    extension = "png" if image.hasAlphaChannel() else "jpg"
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, extension.upper() if extension == "png" else "JPEG", -1 if extension == "png" else JPEG_QUALITY)
    buffer.close()
    return bytes(data.data()), extension


def load_picture_file(path: str) -> tuple[bytes, str] | None:
    """None when the file isn't a readable image."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)  # photos taken sideways
    image = reader.read()
    if image.isNull():
        return None
    return encode_picture(image)


class PixmapCache:
    """Decoded pictures by name; names are unique per picture, so entries never go stale."""

    def __init__(self) -> None:
        self._pixmaps: dict[str, QPixmap] = {}

    def get(self, name: str, pictures: dict[str, bytes]) -> QPixmap | None:
        if not name or name not in pictures:
            return None
        if name not in self._pixmaps:
            pixmap = QPixmap()
            pixmap.loadFromData(pictures[name])
            self._pixmaps[name] = pixmap
        return self._pixmaps[name]

    def clear(self) -> None:
        self._pixmaps.clear()
