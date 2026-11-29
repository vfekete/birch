"""Makes the logo's background transparent; writes an RGBA PNG.

Usage: make_transparent_logo.py SOURCE TARGET SIZE

Handles both a real alpha channel (used as is) and a checkerboard painted into
an opaque image (see docs/comments-details.md [6]).
"""

from __future__ import annotations

import sys
from collections import deque

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

WORKING_SIZE = 512
CHECKER_MIN_LIGHTNESS = 205  # darkest checker square is about 230
CHECKER_MAX_CHROMA = 10  # checker squares are neutral grey/white
CHECKER_LIGHT_SQUARE = 246
CHECKER_DARK_SQUARE = 240
MIN_ENCLOSED_POCKET = 120  # pixels at WORKING_SIZE; smaller light areas are artwork
MIN_TWO_TONE_SHARE = 0.15  # a checker pocket has plenty of both square colours
EDGE_RADIUS = 2


def has_real_alpha(image: QImage) -> bool:
    if not image.hasAlphaChannel():
        return False
    corner = image.pixelColor(0, 0)
    return corner.alpha() < 255


def neighbours(index: int, width: int, height: int):
    x, y = index % width, index // width
    if x > 0:
        yield index - 1
    if x < width - 1:
        yield index + 1
    if y > 0:
        yield index - width
    if y < height - 1:
        yield index + width


def checker_background_mask(pixels: list[tuple[int, int, int]], width: int, height: int) -> bytearray:
    """1 where the pixel belongs to the painted checkerboard."""
    candidate = bytearray(
        1 if min(rgb) >= CHECKER_MIN_LIGHTNESS and max(rgb) - min(rgb) <= CHECKER_MAX_CHROMA else 0
        for rgb in pixels
    )
    background = bytearray(len(pixels))
    visited = bytearray(len(pixels))

    def component(start: int) -> list[int]:
        members = [start]
        queue = deque([start])
        visited[start] = 1
        while queue:
            current = queue.popleft()
            for neighbour in neighbours(current, width, height):
                if candidate[neighbour] and not visited[neighbour]:
                    visited[neighbour] = 1
                    members.append(neighbour)
                    queue.append(neighbour)
        return members

    border = [i for i in range(width)] + [i + (height - 1) * width for i in range(width)]
    border += [y * width for y in range(height)] + [y * width + width - 1 for y in range(height)]
    for start in border:
        if candidate[start] and not visited[start]:
            for member in component(start):
                background[member] = 1

    for start in range(len(pixels)):
        if not candidate[start] or visited[start]:
            continue
        members = component(start)
        if len(members) < MIN_ENCLOSED_POCKET:
            continue
        light = sum(1 for m in members if min(pixels[m]) >= CHECKER_LIGHT_SQUARE)
        dark = sum(1 for m in members if min(pixels[m]) < CHECKER_DARK_SQUARE)
        if min(light, dark) >= MIN_TWO_TONE_SHARE * len(members):
            for member in members:
                background[member] = 1
    return background


def distance_to_background(background: bytearray, width: int, height: int, limit: int) -> list[int]:
    distance = [0 if background[i] else limit + 1 for i in range(len(background))]
    queue = deque(i for i in range(len(background)) if background[i])
    while queue:
        current = queue.popleft()
        if distance[current] >= limit:
            continue
        for neighbour in neighbours(current, width, height):
            if distance[neighbour] > distance[current] + 1:
                distance[neighbour] = distance[current] + 1
                queue.append(neighbour)
    return distance


def remove_checkerboard(image: QImage) -> QImage:
    width, height = image.width(), image.height()
    pixels = []
    for y in range(height):
        for x in range(width):
            color = image.pixelColor(x, y)
            pixels.append((color.red(), color.green(), color.blue()))

    background = checker_background_mask(pixels, width, height)
    distance = distance_to_background(background, width, height, EDGE_RADIUS)

    result = QImage(width, height, QImage.Format.Format_ARGB32)
    result.fill(Qt.GlobalColor.transparent)
    for index, (red, green, blue) in enumerate(pixels):
        if background[index]:
            continue
        x, y = index % width, index // width
        if distance[index] <= EDGE_RADIUS and max(red, green, blue) - min(red, green, blue) <= 24:
            # Anti-aliased black outline over white: un-mix it into translucent black.
            lightness = (red + green + blue) // 3
            result.setPixel(x, y, ((255 - lightness) << 24) & 0xFF000000)
            continue
        result.setPixel(x, y, 0xFF000000 | (red << 16) | (green << 8) | blue)
    return result


def make_transparent(source: QImage, size: int) -> QImage:
    working = source.scaled(WORKING_SIZE, WORKING_SIZE, Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
    if has_real_alpha(working):
        transparent = working.convertToFormat(QImage.Format.Format_ARGB32)
    else:
        transparent = remove_checkerboard(working.convertToFormat(QImage.Format.Format_RGB32))
    return transparent.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                              Qt.TransformationMode.SmoothTransformation)


def main() -> int:
    source_path, target_path, size = sys.argv[1], sys.argv[2], int(sys.argv[3])
    source = QImage(source_path)
    if source.isNull():
        print(f"cannot read {source_path}", file=sys.stderr)
        return 1
    return 0 if make_transparent(source, size).save(target_path) else 1


if __name__ == "__main__":
    sys.exit(main())
