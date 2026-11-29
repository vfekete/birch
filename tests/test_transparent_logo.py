import sys
from pathlib import Path

from PySide6.QtGui import QColor, QImage

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from make_transparent_logo import make_transparent  # noqa: E402

SQUARE = 20


def painted_checker_logo() -> QImage:
    """Opaque image: checkerboard, black-outlined white disc with a pink centre."""
    image = QImage(200, 200, QImage.Format.Format_RGB32)
    for y in range(200):
        for x in range(200):
            light = ((x // SQUARE) + (y // SQUARE)) % 2 == 0
            color = QColor(254, 254, 254) if light else QColor(233, 233, 233)
            distance = ((x - 100) ** 2 + (y - 100) ** 2) ** 0.5
            if distance < 30:
                color = QColor(230, 40, 200)
            elif distance < 55:
                color = QColor(250, 250, 250)
            elif distance < 60:
                color = QColor(0, 0, 0)
            image.setPixelColor(x, y, color)
    return image


def test_checkerboard_becomes_transparent_and_art_stays():
    result = make_transparent(painted_checker_logo(), 200)
    assert result.pixelColor(5, 5).alpha() == 0
    assert result.pixelColor(195, 150).alpha() == 0
    centre = result.pixelColor(100, 100)
    assert centre.alpha() == 255 and centre.red() > 200 and centre.green() < 80
    white_ring = result.pixelColor(100, 100 + 45)
    assert white_ring.alpha() == 255 and white_ring.red() > 240


def test_real_alpha_is_kept():
    image = QImage(64, 64, QImage.Format.Format_ARGB32)
    image.fill(QColor(0, 0, 0, 0))
    image.setPixelColor(32, 32, QColor(255, 0, 0, 255))
    result = make_transparent(image, 64)
    assert result.pixelColor(0, 0).alpha() == 0
