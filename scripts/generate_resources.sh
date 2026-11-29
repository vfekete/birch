#!/usr/bin/env bash
# Generates transparent logo images from assets/ when the source (or the script) is newer.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

SOURCE_LOGO="assets/Neon Geometric Birch Tree Book.png"
LOGO_SCRIPT="scripts/make_transparent_logo.py"

if [ ! -s "$SOURCE_LOGO" ]; then
    echo "Missing $SOURCE_LOGO" >&2
    exit 1
fi

generate() {
    local target="$1" size="$2"
    if [ ! -f "$target" ] || [ "$SOURCE_LOGO" -nt "$target" ] || [ "$LOGO_SCRIPT" -nt "$target" ]; then
        QT_QPA_PLATFORM=offscreen uv run --quiet python "$LOGO_SCRIPT" "$SOURCE_LOGO" "$target" "$size"
        echo "generated $target" >&2
    fi
}

generate src/birch/resources/icon.png 256
generate splash/logo.png 400
