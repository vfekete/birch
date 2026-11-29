# Changelog

Follows [semantic versioning](https://semver.org).

## 0.2.0 — Story file
- Stories are saved as one `.birch` file (a ZIP of JSON and HTML, see
  `docs/file-format.md`). Saving is atomic, and the previous version is
  kept as `.birch.bak`.
- File menu: New, Open, Open Recent (last 10, with Clear list), Save,
  Save As. Opening a file from the command line: `./run.sh story.birch`.
- Asks to save unsaved changes before New, Open or closing. The title bar
  shows the file name with a `*` while there are unsaved changes.
- Autosave (Settings): on by default, every 2 minutes, only for stories
  that were saved at least once.
- The cursor position is remembered per story.
- Data model for characters, places, events, inspirations, relationships
  and timelines (their boards come in later versions).
- Clear error messages for damaged, incomplete or newer-version files.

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
