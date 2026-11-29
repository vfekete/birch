#!/usr/bin/env bash
# Shows only the startup splash. Click it or press a key to close it.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

make --quiet -C splash
unset BIRCH_SPLASH_SOCKET
exec ./splash/birch-splash
