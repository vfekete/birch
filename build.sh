#!/usr/bin/env bash
# Packages Birch into one executable file: dist/birch-X.Y.Z (pyside6-deploy + Nuitka onefile).
# The splash binary is bundled inside and started by the app itself.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

VERSION=$(grep -m1 '^version = ' pyproject.toml | sed -E 's/^version = "(.*)"$/\1/')
APP_VERSION=$(grep -m1 '^__version__ = ' src/birch/__init__.py | sed -E 's/^__version__ = "(.*)"$/\1/')
if [ -z "$VERSION" ]; then
    echo "Cannot read version from pyproject.toml" >&2
    exit 1
fi
if [ "$VERSION" != "$APP_VERSION" ]; then
    echo "Version mismatch: pyproject.toml $VERSION vs src/birch/__init__.py $APP_VERSION" >&2
    exit 1
fi
NAME="birch-$VERSION"
ROOT="$(pwd)"
ICON="$ROOT/src/birch/resources/icon.png"
SPEC="src/pysidedeploy.spec"

source ./scripts/ensure_uv.sh  # installs uv if it is missing
./scripts/generate_resources.sh
if [ ! -s "$ICON" ]; then
    echo "Missing $ICON" >&2
    exit 1
fi
make -C splash
uv sync --quiet --group build

rm -rf src/deployment "$SPEC" "src/$NAME.bin" src/*.dist src/*.build src/*.onefile-build

# Two calls: --init writes the spec, we add extra Nuitka args, then the real build (see docs/comments-details.md [4]).
# --mode onefile: one executable file (pyside6-deploy 6.12 defaults to a standalone folder).
uv run --group build pyside6-deploy --init -f --mode onefile --name "$NAME" -c "$SPEC" src/main.py
grep -q "^mode = onefile" "$SPEC" || { echo "$SPEC is not in onefile mode" >&2; exit 1; }
# Nuitka notes that a Linux onefile binary can't carry this icon; the app sets its window icon itself.
sed -i -E "s|^icon = .*|icon = ${ICON}|" "$SPEC"
EXTRA_ARGS="--include-data-files=${ROOT}/splash/birch-splash=birch-splash"
EXTRA_ARGS+=" --include-data-files=${ICON}=birch/resources/icon.png"
EXTRA_ARGS+=" --include-data-dir=${ROOT}/assets/fonts=birch/fonts"  # loaded at startup, never installed
sed -i -E "s|^extra_args = (.*)|extra_args = \1 ${EXTRA_ARGS}|" "$SPEC"

# --no-install: deps come from the uv "build" group; pyside6-deploy would call pip, which uv venvs lack.
# pyside6-deploy also notes it found no Qt project file (src/*.pyproject): none is needed, all is passed here.
uv run --group build pyside6-deploy -c "$SPEC" -f --no-install --mode onefile --name "$NAME" src/main.py

mkdir -p dist
mv "src/$NAME.bin" "dist/$NAME"
chmod +x "dist/$NAME"
rm -rf src/deployment "$SPEC" src/*.dist src/*.build src/*.onefile-build

echo "Built dist/$NAME"
