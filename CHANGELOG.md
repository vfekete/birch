# Changelog

Follows [semantic versioning](https://semver.org).

## 0.1.0 — Foundation
- Main window with sections: Chapters, Characters, Places, Events, Timeline,
  Inspirations (placeholders, plus a plain draft editor for Chapters).
- Theme: follow system (default), light or dark. Set it in View → Theme or
  in Settings; Ctrl+Shift+N toggles between light and dark.
- Settings dialog: theme, editor font and size. Window size and position
  are remembered.
- The section list opens at the width of the longest title.
- About dialog: version, author, and that it was co-authored with Claude.
- Startup splash: the tree grows out of the book on a transparent
  background (pure X11, bundled in the binary). `run-splash.sh` shows only
  the splash.
- `run.sh` to run from source, `build.sh` to build a single-file binary.
