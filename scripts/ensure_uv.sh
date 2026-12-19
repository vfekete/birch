#!/usr/bin/env bash
# Sourced by run.sh and build.sh: makes sure `uv` is available, installing it for this user if not
# (no root, no shell profile edits).
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
    echo "'uv' not found, installing it into ~/.local/bin" >&2
    installer="$(mktemp)"
    if command -v curl >/dev/null 2>&1; then
        curl -LsSf https://astral.sh/uv/install.sh -o "$installer"
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$installer" https://astral.sh/uv/install.sh
    else
        echo "need curl or wget to install uv" >&2
        exit 1
    fi
    UV_NO_MODIFY_PATH=1 sh "$installer"; rm -f "$installer"
    command -v uv >/dev/null 2>&1 || { echo "uv installation failed" >&2; exit 1; }
fi
