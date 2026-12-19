#!/usr/bin/env bash
# Runs Birch from source with the startup splash in front of it.
# The splash and the app share a private socket (BIRCH_SPLASH_SOCKET).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

source ./scripts/ensure_uv.sh  # installs uv if it is missing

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
