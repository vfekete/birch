# Birch — implementation plan

Status: **reviewed 2026-11-29**. Source: `ai/instructions.md`. Answers to the
open questions are in section 7.

---

## 1. How work is delivered

- One milestone = one branch (`feature/vX.Y.0-<topic>`) = one minor version
  bump (semver, starts at `0.1.0`, `1.0.0` when all of `instructions.md` is done).
- At the end of a milestone: tests pass, `./run.sh` works, then I stop and
  you test. Merge only when you say "merge"; push only when you say
  "merge and push".
- Nothing is installed on the host: everything Python goes through `uv`
  (`.venv/` in the repo, Python version pinned via `uv`-managed Python).
  The C splash only needs `gcc`, `make`, `libx11-dev`, `libxinerama-dev`,
  `ImageMagick`, `xxd`. I checked: all of them are already on this machine.
- Comments follow `claude-blocks/how-to-write-comments.claude.md`: short
  inline comments, longer explanations in `docs/comments-details.md` with
  `[N]` markers.

## 2. Technology decisions

| Area | Choice | Why |
| --- | --- | --- |
| GUI | PySide6 **Widgets** (not QML) | `QTextEdit`/`QTextDocument` give a rich-text editor with undo/redo, clipboard, cursors and highlighting out of the box. `QGraphicsView` handles the boards and graphs (nodes, connectors, zoom, pan). |
| Python | 3.12 (uv-managed) | Supported by both PySide6 and Nuitka. System 3.14 is newer than some tools support well. |
| Project layout | `src/birch/` package, `tests/`, `splash/` (C), `assets/`, `docs/` | |
| Settings (OFU) | `QSettings` with a `Settings` wrapper class and a settings dialog | Works on every platform. |
| Document format | `.birch` = a ZIP file (see section 4) | One file to copy or back up. The contents stay readable (JSON and HTML). |
| Spellcheck | `spylls` (pure-Python Hunspell) + LibreOffice Hunspell dictionaries downloaded into the user data directory | `pyenchant` needs a system library, so it breaks the "nothing on the host" rule. |
| Translation | Pluggable backend. Default: MyMemory public API (free, no key, about 5k chars/day anonymously). Optional: LibreTranslate URL + key in settings. | See question Q4. |
| Splash | Port of yata's `x-loader` (C + Xlib + Xinerama, assets turned into C arrays at build time), new "tree growing from book" animation | The blueprint measured about 19 ms to first pixels, while a Qt-based splash takes seconds. |
| Packaging | `pyside6-deploy` (Nuitka onefile), `nuitka` + `patchelf` in uv group `build`, output `dist/birch-X.Y.Z` | Follows `python-single-app-instance.claude.md`. |
| Tests | `pytest` + `pytest-qt`, `QT_QPA_PLATFORM=offscreen` | Lets GUI tests run without a display. |

## 3. Architecture

```
src/birch/
  __init__.py          __version__ (build.sh checks it against pyproject.toml)
  main.py              entry point: splash connection, QApplication, MainWindow
  splash_client.py     socket protocol to the splash (starting / stage / running)
  settings.py          typed wrapper over QSettings + defaults
  model/               plain Python dataclasses, no Qt imports
    story.py           Story: chapters, characters, places, events, inspirations,
                       relationships, timelines
    entities.py        Character, Place, Event, Inspiration, Relationship
    timeline.py        Timeline (one variant), TimelineNode, TimelineEdge
  storage/
    birch_file.py      load/save .birch ZIP, atomic write, format versioning
    autosave.py
  ui/
    main_window.py     left nav (Chapters, Characters, Places, Events,
                       Timeline, Inspirations), central stacked views, menus
    editor/            chapter editor, chapter list, minimap, search panel,
                       spellcheck highlighter, translate popup
    boards/            shared EntityBoard (cards + detail form) used by
                       characters / places / events / inspirations
    graph/             QGraphicsView-based relationship graph + timeline graph
    settings_dialog.py
    theme.py           light / night palettes
  services/
    spellcheck.py, translate.py, dictionaries.py
splash/                C splash loader (Makefile, main.c, generate_assets.sh)
run.sh  build.sh  pyproject.toml  uv.lock  docs/
```

Rules: `model/` and `storage/` don't import Qt, so they're easy to test. The
UI talks to the model through a small `StoryController` that emits Qt
signals, which keeps the views (editor, boards, timeline) in sync.

### Chapters inside the editor
The whole manuscript is **one `QTextDocument`**. Every chapter starts with a
"Heading 1" block. The chapter list is built from these headings. Clicking a
chapter scrolls to its heading. Chapter operations (cut, copy, duplicate,
delete, drag to reorder) work on the text range between two headings, so
they share the normal undo/redo stack. This is what makes "continuous
scrolling" and "select across chapters" work naturally.

## 4. `.birch` file format (v1)

```
story.birch (zip)
  manifest.json        {"format": 1, "app_version": "0.2.0", "title": ..., "created": ..., "modified": ...}
  manuscript.html      Qt rich-text HTML of the whole manuscript
  entities.json        characters, places, events, inspirations, relationships (stable UUIDs)
  timelines.json       timeline variants: nodes (time, lane, size, entity refs) + edges
  document_settings.json  per-document settings (spellcheck language, last cursor, zoom, …)
```
- Saving writes a temporary file, then `os.replace` (atomic), and keeps
  `story.birch.bak` from the previous save.
- `format` is bumped on breaking changes, and the loader migrates older
  versions forward.

## 5. Milestones

### v0.1.0 — Foundation
- `pyproject.toml`, uv venv, package skeleton, `__version__`.
- Main window shell: navigation sidebar, placeholder views, menus
  (File/Edit/View/Tools/Help), About dialog, app icon (from
  `assets/Neon Geometric Birch Tree Book.png`, resized at build time).
- Settings dialog skeleton + night mode (dark palette) + favourite font.
- **Splash**: C loader, animation "book appears → trunk grows up from the
  book (bottom-to-top reveal with a glowing edge) → crown fades in", fade out
  on `running`. Timeout of 2 min, closes right away if the app disconnects,
  skipped for `--help`/`--version`. In the packaged binary it's bundled
  inside it and started by the app itself.
- `run.sh` (builds the splash with `make`, starts splash + app over a private
  socket), `build.sh` (version check, icon check, pyside6-deploy → `dist/`,
  cleanup), `.gitignore`, `docs/comments-details.md`, `docs/BUILD.md`.
- Tests: model smoke test, main window opens offscreen, splash protocol
  client never raises when the splash is missing.
- Verification: run `dist/birch-0.1.0` directly and kill the app before
  `running` to check that the splash exits.

### v0.2.0 — Story model and file format
- Dataclasses from section 3, `.birch` load/save, New/Open/Save/Save As/Recent,
  "unsaved changes" prompt, autosave (OFU: on/off + interval), title-bar
  dirty marker.
- Tests: round-trip save/load, atomic save, corrupt-file error message.

### v0.3.0 — Chapter editor (core)
- Rich-text editor (no pictures for now): undo/redo,
  select/copy/cut/paste/duplicate/delete, basic formatting (bold, italic,
  underline, heading levels).
- Chapter delimiters: an ornament drawn between chapters, style chosen in
  settings (OFU): three diamonds `◆ ◆ ◆`, horizontal line, asterism `⁂`,
  none. Also an insertable scene break inside a chapter, using the same
  styles.
- Zoom in/out (Ctrl+wheel, Ctrl +/-), chapter list panel with
  click-to-scroll, chapter operations from the list (move up/down, drag,
  duplicate, delete, cut/paste).
- Context search: search panel listing every hit with the text around it
  and its chapter. Clicking a hit jumps to it. Plus find/replace.
- Minimap (text "bird's-eye view") on the right: scaled-down render of the
  document, viewport rectangle, click or drag to scroll.
- Favourite font and night mode applied to the editor.

### v0.4.0 — Export
- PDF: Qt's `QPdfWriter` (no extra dependency).
- ODT: Qt's `QTextDocumentWriter` in `odf` format (no extra dependency).
- DOCX: `python-docx` (pure Python, installed into the venv). It walks the
  `QTextDocument` and maps headings, paragraphs, bold/italic/underline and
  chapter delimiters.
- Markdown: `QTextDocument.toMarkdown()`, with delimiters written as
  centred text lines.
- Exports the manuscript only (the boards are not included). Tests open each
  exported file and check headings and text.

### v0.5.0 — Page layout modes
- Scrolling mode (OFU): continuous vs. page jumping (PgUp/PgDn and wheel
  move by a full page).
- Paged view: pages with margins and gaps (paginated `QTextDocument`). At
  low zoom (OFU): one column or several pages side by side.
- **Risk**: `QTextEdit` has no built-in multi-page-per-row view, so this
  needs a custom view that draws page by page. That's the hardest UI piece
  of the editor, and I've kept it separate on purpose so it doesn't hold up
  the rest.

### v0.6.0 — Spellcheck and translation
- Language picker (per document), on-demand dictionary download, red wavy
  underline, right-click suggestions, "add to personal dictionary".
- Spellcheck runs block by block with caching, so it never blocks typing.
- Select text → "Translate" → popup with the result (source/target language
  in settings). Only text you explicitly select is ever sent. A short notice
  appears on first use.

### v0.7.0 — Characters board
- Card grid + detail form: name, age/birth date, birthplace (link to a
  Place), nature/traits, free notes, picture (optional).
- Relationships: typed, directional or mutual (friend, enemy, parent, …),
  edited in the form and shown as an interactive graph (nodes = characters,
  edges = relationship labels).

### v0.8.0 — Places, Events, Inspirations boards
- Same `EntityBoard` component with different fields:
  - Places: name, description, details, characters linked to the place.
  - Events: free-floating ideas tied to "some time in the story": rough
    time, characters involved, place, notes, "used / not used" flag.
  - Inspirations: free notes, tags, link/image, "promote to"
    character/place/event.

### v0.9.0 — Story timeline graph(s)
- Time axis at the bottom, graph goes left to right. Rectangles (events,
  linked to Event/Character/Place entities) joined by "leads to" connectors.
- Each rectangle keeps its time span. New nodes can go anywhere, and
  others move only up/down between lanes, never along the time axis.
- Several timeline variants per story (duplicate a variant, switch, compare).
- Story evolution as a chapters graph: chapters as nodes, which events each
  chapter covers.

### v0.10.0 — Consistency helpers
- Rule-based only: no AI, and nothing leaves the computer.
- Link text passages to entities (e.g. a character mention → Character).
- Queries such as "when did A first meet B" and "what does A know at this
  chapter", plus warnings when the text references a meeting that the
  timeline places later.

### v1.0.0 — Polish
- Keyboard shortcuts overview, performance pass
  on large manuscripts, packaging check on a clean `HOME`.

## 6. Multiplatform notes
- The Python app is cross-platform. `build.sh` builds for Linux (the
  platform it runs on). Windows/macOS builds would need the same
  pyside6-deploy step on those systems.
- The splash is X11 only (it works through XWayland, which this machine
  uses). On Windows/macOS, or when X11 isn't available, the app just starts
  without a splash.

## 7. Answered questions

1. Text formatting: **rich text** (HTML), no pictures for now, configurable
   chapter delimiters (diamonds, line, …).
2. Chapter model: one continuous document with heading markers. The file
   and data are the same either way.
3. Spellcheck: **English + Slovak** first, others downloadable.
4. Translation: **MyMemory default, LibreTranslate optional**. This is the
   only feature that sends text off the computer, and only text you select.
5. Splash: trunk grows from the book, then the crown fades in.
6. Consistency helpers: **yes**, rule-based only, no AI, fully offline.
7. Stop for testing after **every** milestone.
8. File extension `.birch`.
9. Added: export to **PDF, ODT, DOCX, Markdown** (milestone v0.4.0).
