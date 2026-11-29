# Comment details

Source comments stay short. When a piece of code needs a longer "why", the
comment ends with a marker like `[N]` pointing to the entry with the same
number below. Numbers are global across the project and never reused.

---

## splash/main.c

### [1] Why the splash is plain C + Xlib and not Qt

The splash has to appear before Python and Qt finish loading. A splash
written with Qt would pay Qt's own start-up cost first, which is exactly the
delay it's meant to hide (the yata project measured 26–53 s for Qt-based
prototypes against about 19 ms for an Xlib one). So the splash links only
Xlib + Xinerama. The image is decoded to raw RGB at build time
(`generate_assets.sh` → `assets.h`), so no image library runs at start-up.

Animation: the book fades in, then the tree is revealed outward from the
trunk base, with the horizontal distance stretched so the trunk grows up
before the crown spreads sideways. A bright band marks the growing edge.
While waiting for the app it "breathes" slightly. Alpha is derived from
brightness: the artwork is neon on black, so the RGB values are already
premultiplied against black, which is what an ARGB visual with a compositor
expects. Without an ARGB visual the black background is simply shown.

It's X11 only. On Wayland it runs through XWayland. On systems without X11
the app starts without a splash.

## src/birch/splash_client.py

### [2] Why every splash call swallows errors

The splash is cosmetic. If it failed to build, crashed, or already timed
out, the app must still start normally. So connecting retries briefly and
then gives up, and sending ignores write errors and closes the socket. The
splash itself also exits on its own when the app disconnects or after
2 minutes, so a broken app can never leave it on screen.

## src/birch/application.py

### [3] Why `processEvents()` runs twice before "running"

`show()` only schedules the window. The first real paint happens a few event
loop iterations later. If "running" were sent right after `show()`, the
splash could fade out onto a blank, unpainted window. Two `processEvents()`
calls were enough in practice (same finding as in yata).

## build.sh

### [4] Why pyside6-deploy is called twice

`pyside6-deploy --init` writes `pysidedeploy.spec` without building. The
script then edits the spec: it sets our icon (the default is PySide's own)
and adds Nuitka `--include-data-files` arguments for the splash binary and
the runtime icon. Neither is visible to Nuitka's import scan. The second
call does the real build from the edited spec. The spec is passed with `-c`
in the entry point's directory (`src/`), because pyside6-deploy always
creates it there. Pointing `-c` anywhere else makes it regenerate a default
spec on every run.

The real build also passes `--no-install`. Since PySide6 6.12,
pyside6-deploy runs `python -m pip freeze` before building, even when Nuitka
and patchelf are already installed, and a uv-managed venv has no `pip`.
With `--no-install` it only checks that the packages exist (they come from
the uv `build` dependency group) and doesn't call pip.
