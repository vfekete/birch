#!/usr/bin/env bash
# Runs Birch from source with the startup splash in front of it.
# The splash and the app share a private socket (BIRCH_SPLASH_SOCKET).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

# uv is the only prerequisite: if it's missing, install it for this user (no root, no shell edits).
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
    echo "run.sh: 'uv' not found, installing it into ~/.local/bin" >&2
    installer="$(mktemp)"
    if command -v curl >/dev/null 2>&1; then
        curl -LsSf https://astral.sh/uv/install.sh -o "$installer"
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$installer" https://astral.sh/uv/install.sh
    else
        echo "run.sh: need curl or wget to install uv" >&2
        exit 1
    fi
    UV_NO_MODIFY_PATH=1 sh "$installer"; rm -f "$installer"
    command -v uv >/dev/null 2>&1 || { echo "run.sh: uv installation failed" >&2; exit 1; }
fi

./scripts/generate_resources.sh
uv sync --quiet  # also rebuilds a .venv whose Python is gone (e.g. copied from another machine)

run_app() {
    uv run --quiet python src/main.py "$@"
}

for argument in "$@"; do
    case "$argument" in
    -h | --help | --version)
        run_app "$@"
        exit $?
        ;;
    esac
done

# The splash is optional: without it (no compiler, no X display) the app still starts.
if make --quiet -C splash >&2 && [ -n "${DISPLAY:-}" ]; then
    socket_path="$(mktemp -u "${XDG_RUNTIME_DIR:-/tmp}/birch-splash-XXXXXXXX.sock")"
    export BIRCH_SPLASH_SOCKET="$socket_path"
    trap 'rm -f "$socket_path"' EXIT
    ./splash/birch-splash &
    splash_pid=$!
else
    echo "run.sh: starting without splash" >&2
    splash_pid=""
fi

app_status=0
run_app "$@" || app_status=$?

if [ -n "$splash_pid" ]; then
    wait "$splash_pid" 2>/dev/null || true
fi
exit "$app_status"
