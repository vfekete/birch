# Building and running

Nothing is installed system-wide. Python and all packages live in `.venv/`,
managed by `uv`.

## Requirements
- `uv`
- For the splash (optional; without it the app starts without one): `gcc`,
  `make`, X11 headers (`libx11-dev`, `libxinerama-dev`), ImageMagick, `xxd`.

## Run from source
```
./run.sh
```
This generates the resources, syncs the venv, builds the splash, and starts
the splash and the app together.

## Tests
```
uv run pytest
```
`tests/test_splash_binary.py` briefly shows the splash on screen. It's
skipped when there is no X display.

## Single-file binary
```
./build.sh
```
Output: `dist/birch-X.Y.Z`, one executable file with the splash bundled
inside. The version comes from `pyproject.toml` and must match `__version__`
in `src/birch/__init__.py`.

## Releasing a version
1. Bump `version` in `pyproject.toml` and `__version__` in `src/birch/__init__.py`.
2. Add a `CHANGELOG.md` entry.
3. `uv run pytest && ./build.sh`.
