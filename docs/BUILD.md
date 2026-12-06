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

### Self-install
Started, the binary installs itself for the current user (never system-wide):
`~/.local/bin/birch`, `~/.local/share/applications/birch.desktop`, the icon in
`~/.local/share/icons/hicolor/256x256/`, and the `.birch` file type in
`~/.local/share/mime/packages/birch.xml`. It does so only when nothing is
installed or the installed version (`X-AppVersion` in the desktop entry) is
lower. `birch --uninstall` removes these files; `BIRCH_NO_SYSTEM_INSTALL=1`
skips the install for one run; `BIRCH_DEBUG=1` prints what it did. Running
from source never installs. Details: `docs/comments-details.md` [15].

`scripts/test_self_install.sh dist/birch-X.Y.Z` checks all of this on a built
binary in a throwaway HOME (install, same/older/newer installed, settings
upgrade, GNOME file type via `gio`, `--uninstall`, opt-out).

### Settings upgrades
`~/.config/birch/birch.conf` carries `[meta] config_version`. When a release
changes what is stored, append a step to `MIGRATIONS` in
`src/birch/config_upgrade.py` (never edit a released step) and add a test to
`tests/test_config_upgrade.py`. The first start of the new version runs the
step once, after copying the file to `birch.conf.v<old>.bak`. Details: [16].

## Releasing a version
1. Bump `version` in `pyproject.toml` and `__version__` in `src/birch/__init__.py`.
2. Add a `CHANGELOG.md` entry.
3. `uv run pytest && ./build.sh`.
