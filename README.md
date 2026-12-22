# Birch

An editor that helps you catch and hold a story: the manuscript next to
characters, places, technology, objects, events, inspirations and
timelines, all in one file.

## What's inside

- **Chapters**: the manuscript with a chapter list, search and replace, a
  minimap, page view (each chapter on a new page), spellcheck in several
  languages, translation of a selection, and export to PDF, ODT, DOCX and
  Markdown. Text is set like a printed book: justified paragraphs in
  EB Garamond, on a page size of your choice (Format → Page size: A5 by
  default, other European and US book and paper sizes).
- **Characters**: cards with a form, relationships, and a relationships
  graph.
- **Groups on every board**, made and named by you: circles of characters,
  regions of places, fields of technology, collections of objects, threads
  of events, themes of inspirations. A card can be in several; each group
  has its own colour and mark, and the bar above the cards filters by them.
- **Places, Technology, Objects, Events, Inspirations**: boards of cards
  with pictures (zoom and move them to choose the part the card shows)
  and galleries (events: without). Technology holds ideas
  for devices, machines and inventions, Objects special things (a sword,
  a pistol, a locket), whether or not the story uses them. Inspirations
  can be turned into a character, place, technology, object or event.
- **Timeline**: boxes placed in time on named lanes, “leads to” arrows,
  groups of boxes (start with the big events, break them down later;
  expand or collapse any group, groups nest), several variants to compare, and a chapters graph showing which chapter
  tells which event.
- **Notes** on passages of the text (Ctrl+Alt+M), linked to the boards.
- **Story check** (Ctrl+Shift+K): who is mentioned where, who met whom
  when, who knows what, and warnings. Rule-based, nothing leaves the
  computer (only Translate sends the text you select, after asking).
- **Zen mode** (View → Zen mode, Ctrl+Alt+Z): just the text, its toolbar,
  the menus and the status bar.
- **Status bar** that follows what's on screen: the chapter you're in and
  its words, the Story check's warnings, or how many characters, events,
  timeline boxes… a board holds.

Help → Keyboard shortcuts (F1) lists every shortcut and mouse gesture.
File → Open read-only… opens a story without any risk of changing it.

To look around with a real book: `./run.sh tests/mock-data/dracula.birch`
(see [tests/mock-data/README.md](tests/mock-data/README.md)).

## Running and building

- Run: `./run.sh`
- Preview the splash only: `./run-splash.sh` (click to close)
- Build a single-file binary: `./build.sh` → `dist/birch-X.Y.Z`. Started
  once, the binary installs itself for the current user (`~/.local/bin/birch`,
  applications menu, icon, `.birch` file type) unless the same or a newer
  version is installed; `birch --uninstall` removes it again.
- Tests: `uv run pytest`

The book font, EB Garamond, ships in `assets/fonts/` (SIL Open Font
License, see `assets/fonts/EBGaramond/OFL.txt`); Birch loads it for itself
at startup and never installs it.

See [docs/BUILD.md](docs/BUILD.md) for details, [docs/file-format.md](docs/file-format.md) for the story file format, and [ai/plan.md](ai/plan.md)
for the roadmap.
