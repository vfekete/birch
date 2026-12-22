"""Character pictures: scaled down before they go into the story, decoded once for the cards."""

from __future__ import annotations

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QPixmap

MAX_PICTURE_SIDE = 1600  # large enough to zoom into (see picture_frame)
CARD_PIXMAP_SIDE = 480  # what the cards keep decoded
MAX_ZOOM = 8.0
DEFAULT_CROP = (0.5, 0.5, 1.0)  # the middle of the picture, filling the square
MAX_GALLERY_SIDE = 1600  # gallery pictures are looked at large
JPEG_QUALITY = 88


def image_file_filter() -> str:
    formats = sorted({bytes(name).decode() for name in QImageReader.supportedImageFormats()})
    wanted = [name for name in formats if name in ("png", "jpg", "jpeg", "webp", "bmp", "gif")]
    return f"Images ({' '.join('*.' + name for name in wanted)})"


def encode_picture(image: QImage, max_side: int = MAX_PICTURE_SIDE) -> tuple[bytes, str]:
    """Returns (image bytes, extension); PNG keeps transparency, everything else becomes JPEG."""
    if max(image.width(), image.height()) > max_side:
        image = image.scaled(max_side, max_side, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    extension = "png" if image.hasAlphaChannel() else "jpg"
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, extension.upper() if extension == "png" else "JPEG", -1 if extension == "png" else JPEG_QUALITY)
    buffer.close()
    return bytes(data.data()), extension


def load_picture_file(path: str, max_side: int = MAX_PICTURE_SIDE) -> tuple[bytes, str] | None:
    """None when the file isn't a readable image."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)  # photos taken sideways
    image = reader.read()
    if image.isNull():
        return None
    return encode_picture(image, max_side)


def whole_zoom(size: QSize) -> float:
    """The zoom at which the whole picture fits into the square."""
    return min(size.width(), size.height()) / max(size.width(), size.height(), 1)


def clamp_crop(size: QSize, crop) -> list[float]:
    """Keeps the zoom in its limits and leaves no empty space the zoom doesn't need."""
    middle_x, middle_y, zoom = crop
    zoom = min(max(zoom, whole_zoom(size)), MAX_ZOOM)
    side = min(size.width(), size.height()) / zoom
    middles = []
    for middle, length in ((middle_x, size.width()), (middle_y, size.height())):
        half = side / 2 / length
        middles.append(0.5 if half >= 0.5 else min(max(middle, half), 1 - half))
    return [*middles, zoom]


def crop_rect(size: QSize, crop) -> QRectF:
    """The square a card shows, in picture pixels; it reaches outside the picture when zoomed out.

    `crop` is [middle x, middle y, zoom]: the middle in fractions of the width and height,
    zoom 1 = the shorter side fills the square. Empty = DEFAULT_CROP.
    """
    middle_x, middle_y, zoom = clamp_crop(size, crop or DEFAULT_CROP)
    side = min(size.width(), size.height()) / zoom
    return QRectF(middle_x * size.width() - side / 2, middle_y * size.height() - side / 2, side, side)


class PixmapCache:
    """Decoded pictures by name; names are unique per picture, so entries never go stale."""

    def __init__(self) -> None:
        self._pixmaps: dict[str, QPixmap] = {}
        self._framed: dict[tuple, QPixmap] = {}

    def get(self, name: str, pictures: dict[str, bytes]) -> QPixmap | None:
        if not name or name not in pictures:
            return None
        if name not in self._pixmaps:
            pixmap = QPixmap()
            pixmap.loadFromData(pictures[name])
            self._pixmaps[name] = pixmap
        return self._pixmaps[name]

    def framed(self, name: str, pictures: dict[str, bytes], crop: list[float]) -> QPixmap | None:
        """The square a card shows of its picture; what lies outside the picture is transparent."""
        if not name or name not in pictures:
            return None
        key = (name, *crop)
        if key not in self._framed:
            image = QImage.fromData(pictures[name])
            if not image.isNull():
                square = crop_rect(image.size(), crop).toAlignedRect()
                image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied).copy(square)
                if image.width() > CARD_PIXMAP_SIDE:
                    image = image.scaled(CARD_PIXMAP_SIDE, CARD_PIXMAP_SIDE, Qt.AspectRatioMode.IgnoreAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation)
            self._framed[key] = QPixmap.fromImage(image)
        return self._framed[key]

    def clear(self) -> None:
        self._pixmaps.clear()
        self._framed.clear()
