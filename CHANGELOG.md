# Changelog

Follows [semantic versioning](https://semver.org).

## 0.1.0 — Foundation
- Main window with sections: Chapters, Characters, Places, Events, Timeline,
  Inspirations (placeholders, plus a plain draft editor for Chapters).
- Theme: follow system (default), light or dark, in View → Theme;
  Ctrl+Shift+N toggles between light and dark.
- Settings dialog: editor font and size. Window size and position
  are remembered.
- The section list opens at the width of the longest title.
- About dialog: version, author, and that it was co-authored with Claude.
- `assets/` logo replaced with a really transparent version (painted
  checkerboard removed).
- Known-harmless Qt/Wayland console messages are filtered out
  (`BIRCH_DEBUG=1` shows everything).
- Startup splash: the tree grows out of the book on a transparent
  background (pure X11, bundled in the binary). `run-splash.sh` shows only
  the splash.
- `run.sh` to run from source, `build.sh` to build a single-file binary.
