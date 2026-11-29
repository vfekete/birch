#!/usr/bin/env bash
# Generates runtime resources from assets/ when the source is newer.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

SOURCE_ICON="assets/Neon Geometric Birch Tree Book.png"
TARGET_ICON="src/birch/resources/icon.png"

if [ ! -s "$SOURCE_ICON" ]; then
    echo "Missing $SOURCE_ICON" >&2
    exit 1
fi
if [ ! -f "$TARGET_ICON" ] || [ "$SOURCE_ICON" -nt "$TARGET_ICON" ]; then
    convert "$SOURCE_ICON" -resize 256x256 "$TARGET_ICON"
    echo "generated $TARGET_ICON" >&2
fi
