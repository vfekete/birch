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
While waiting for the app it "breathes" slightly. The logo's alpha comes
from `splash/logo.png` (see [6]). It's premultiplied once at start-up,
because a 32-bit ARGB visual under a compositor expects premultiplied
pixels. Without an ARGB visual, the logo is blended onto a dark grey square.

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

## src/birch/application.py (continued)

### [5] Why some Qt messages are filtered out

Some Qt platform messages show up during normal use and mean nothing for
the user. Moving through menus on Wayland prints these:

- `QWaylandTextInputv3::disableSurface … Trying to disable … but 0x0 is focused`:
  Qt's input-method support complains that a popup lost focus before it was
  registered.
- `This plugin supports grabbing the mouse only for popup windows`: QMenu
  asks for a mouse grab, which Wayland only allows for popups. The menus
  work anyway.

At startup, this one appears:

- `qt.qpa.services: Failed to register with host portal … already associated
  with an application ID`: the desktop portal already knows the app ID of
  the parent process's D-Bus connection (e.g. when started from VS Code's
  terminal).

`birch/qt_messages.py` installs a Qt message handler that drops only
messages containing these known fragments, and prints everything else. A
logging-category rule isn't precise enough: the mouse-grab message shares
the general `qt.qpa.wayland` category with useful warnings. `BIRCH_DEBUG=1`
skips the filter.

## scripts/make_transparent_logo.py

### [6] How the painted checkerboard is removed

The original logo was an opaque RGB image with a grey/white checkerboard
painted in where the transparency should be. Since 2026-11-29,
`assets/Neon Geometric Birch Tree Book.png` is the cleaned, really
transparent version produced by this script at full resolution. For a file
with real alpha, the script just scales it, and the steps below don't run.
They stay in case a logo like that comes back.

The art has a black sticker-style outline, so:

1. Pixels that are light (≥ 205) and neutral (channel spread ≤ 10) are
   checker candidates.
2. Candidates connected to the image border are background.
3. Enclosed candidate pockets (gaps between branches) are background if
   either:
   - they're large and contain plenty of both checker tones, or
   - their inner pixels follow the checker grid: square size and phase are
     read from the top row (19.6 px here), and the light/dark value must
     match the square at that position. Inside the gaps, the painted
     squares are darker than at the border (dark about 213–225 instead of
     about 233), hence the wide ranges. A pocket must hit some dark squares.
     The white birch trunk is light everywhere, so it never matches dark
     squares and is kept.
   Only inner pixels are scored, because a small pocket's rim is blended
   with the black outline.
4. Neutral pixels within 2 px of the background (scaled with resolution) are
   the anti-aliased black outline mixed with the checker. They become black
   with alpha `255 - lightness`, i.e. un-mixed as "black over white".

By default it works at 512 px. It works at full resolution when a larger
output is requested (about 2 s for 1254 px).

## src/birch/ui/editor/chapters.py

### [7] Why chapter operations rewrite every chapter

A chapter is the text from one Heading 1 block up to the next. Moving,
duplicating, deleting or pasting chapters is done by:

1. Taking every chapter as a text fragment plus its heading's block format.
2. Changing that Python list.
3. Replacing the whole span from the first heading to the end of the
   document with the new list, inside one `beginEditBlock`/`endEditBlock`.

This makes each operation a single undo step. Text before the first
chapter is never touched.

Two Qt details forced this design (both found by experiment):

- A fragment selected from the start of a block doesn't carry that block's
  format. A chapter moved as a plain fragment came back as a normal
  paragraph instead of a heading, so `write_chapters` stores and reapplies
  the heading's `QTextBlockFormat`. Character formats (bold, size) do
  survive inside the fragment.
- Moving one chapter by deleting and reinserting its range breaks at the
  document edges: the last chapter has no trailing paragraph separator,
  and the first may start at position 0. Rewriting the whole span avoids
  all those special cases.

Cost: about 65 ms for a 100,000-word manuscript with 30 chapters, measured
offscreen.

## src/birch/export/prepare.py, src/birch/export/writers.py

### [8] Why the export copy gets explicit heading sizes and the ODT a post-pass

The editor sizes headings with `QTextFormat.FontSizeAdjustment` (relative
to the base font, so zoom scales them). Qt's ODF writer
(`QTextDocumentWriter`, format `odf`) ignores that property, and it writes
every block as a plain `text:p`, heading or not. Found by experiment with
PySide6 6.12: an exported chapter heading came out as a bold paragraph in
body-text size, and LibreOffice's Navigator listed no headings.

So the export works on a copy of the document:

- Heading fragments get a real point size (`HEADING_SCALE` × the base
  font from Settings). The PDF, ODT and DOCX writers then all agree.
- After Qt writes the ODT, `content.xml` is rewritten: the n-th `text:p`
  belongs to the n-th block of the document (lists and table cells too),
  so heading blocks become `text:h` with `text:outline-level`. If the
  counts ever differ, the file is kept as Qt wrote it: correct text, just
  no outline.
- The ZIP is rewritten entry by entry with each entry's original
  `ZipInfo`, which keeps `mimetype` first and uncompressed, as ODF
  requires.

## src/birch/ui/editor/pages.py

### [9] Why the page view paginates by itself

The first page view (v0.5.0 as first delivered) let Qt paginate the
document (`QTextDocument.setPageSize(w, h)`). On a long manuscript every
keystroke then lagged: in paginated mode Qt's layout re-flows every page
after the edit and re-wraps each block that crosses a page edge (read in
`QTextDocumentLayoutPrivate::layoutBlock`). Measured with 3.6 million
words: 160-370 ms per key, growing with the text after the cursor. Zooming
also changed the font and the page together, and rounding made pages hold
different text at different zooms.

Now:

- The document is never paginated. In page view it's one continuous column
  as wide as a page's text area, laid out with the unzoomed font. Edits
  cost what they cost in the draft view (Qt only shifts the blocks below).
- `Paginator` cuts that column into pages at line tops: a block that
  doesn't reach the page bottom is skipped without looking at its lines,
  so all 9,000 pages of the test manuscript take 0.16 s. Breaks are
  computed only as far as the screen needs; the rest in 8 ms steps in the
  background. An edit drops the breaks from the page holding the edited
  block on (text above it didn't move). Qt sends `contentsChange` before
  it updates the layout, so the paginator only notes the position there
  and recomputes later.
- The page view draws each page's slice of the column with the painter
  scaled by the zoom. Zooming never re-lays out anything.
- The column is laid out against a 300 dpi paint device
  (`QAbstractTextDocumentLayout.setPaintDevice`), so line breaks use
  print metrics: at screen resolution hinted metrics made lines about 7 %
  shorter and taller, and the page view showed 16 % more pages than the
  PDF. At 300 dpi a 126-page test manuscript gives 126 pages in both. Only
  a manuscript too long for 300 dpi (see [12]) falls back to the screen's
  resolution.
- Fonts drawn this way have sub-pixel antialiasing turned off: scaled, it
  gives coloured fringes.

## src/birch/ui/editor/page_view.py

### [10] Why the page view forwards keys to a hidden editor

`QTextEdit` can only show one column of continuous text. Pages need a
custom view, but writing a second text editor (cursor movement, input
methods, undo grouping, clipboard, formats) would duplicate what Qt
already does.

So the page view only draws: it paints each page of the editor's own
document with `QAbstractTextDocumentLayout.draw`, translated to the page's
place and clipped to the page. All editing still happens in the
`ManuscriptEditor`, which stays in a `QStackedWidget` behind the page view:

- key, shortcut-override and input-method events are sent to the editor;
  it moves its cursor, edits the document and records undo as usual;
- mouse positions are mapped to a page, then to a document point, then to
  a position with `hitTest`, and set as the editor's cursor;
- the view repaints on `contentsChanged`, `cursorPositionChanged` and
  `selectionChanged`, and draws the caret and selection itself.

The hidden editor must not handle resizes in page view: `QTextEdit`'s
`resizeEvent` calls `relayoutDocument()`, which restarts the whole layout
and lays it out down to the editor's (hidden, possibly deep) scroll
position in one go.

Not supported in the page view: dragging selected text to move it, and
text being composed by an input method appears only when committed.

## src/birch/ui/tasks.py, src/birch/ui/editor/loading.py, src/birch/export/process.py

### [11] Long work without freezing the window

Measured on a 3.6-million-word manuscript, everything that touched the
whole text froze the window: parsing it (`setHtml`, 1.3 s), laying it out
(2.6 s), counting words after every keystroke (0.5 s), restoring the
cursor at the end (it forces the layout of all text above). Together the
window manager offered to kill Birch while a story opened.

Threads don't help here: the document belongs to the UI thread, and
PySide keeps Python's GIL during calls like `setHtml()` and `toHtml()` (a
`QTimer` on the UI thread stopped for the whole 1.3 s of a `setHtml()` in
a `QThread`). So:

- `Task` runs a generator in slices of about 25 ms per event-loop turn. A
  task that finishes within its first slice is simply synchronous (small
  stories, tests); a longer one shows the `Waiter`, a window-modal
  progress dialog with Cancel, after 400 ms.
- Loading parses the HTML in chunks of whole paragraphs (Qt's `toHtml()`
  writes one paragraph per line) into scratch documents and appends them,
  then lays the text out in steps of 100,000 characters up to the saved
  cursor. Verified to give the same document as `setHtml()`; lists and
  tables don't survive this, so such manuscripts load in one go.
- Anything that changes the layout (zoom in the draft view, switching
  views, font, window width) first remembers the place on screen and
  scrolls to the top, because `QTextEdit` lays out everything down to its
  scroll position at once when the layout changes. Then it lays the text
  out in slices up to the place and goes back there; the rest is laid out
  in the background.
- Chapters are tracked edit by edit (`ChapterIndex`); word counts run as
  a task a moment after typing stops.
- Exports run in a separate Birch process (`--export-worker`): Qt's PDF and
  ODT writers are single calls, so only another process keeps the window
  responsive. Cancel kills it.

## src/birch/export/pdf_writer.py, src/birch/ui/editor/pages.py

### [12] Qt's layout stops at 8,388,608 pixels

Found with the 3.6-million-word test manuscript: Qt can't place text
lower than 2^23 = 8,388,608 units in one document. Beyond that,
positions break (the last block's top came back as 0), and a printed PDF
simply ends in blank pages: at 1200 dpi after 660 pages, at 300 dpi
after 2,637, at 96 dpi after 8,241, always about 8.7 million printer dots.

- The PDF is printed page by page, like `QTextDocument.print()` does it
  internally, but in parts: a manuscript over about 600,000 characters
  (at 12 pt) is split, preferably where a chapter starts, and each part is
  laid out on its own. Between parts there is a page break. A normal novel
  is a single part.
- The page view uses 300 dpi only when the whole manuscript fits under the
  limit at that resolution (estimated from its length), else the screen's.
- The draft view can't avoid it: a manuscript of millions of words at a
  high zoom or in a narrow window is taller than the limit. Birch says so
  in the status bar instead of drawing the end in the wrong place.
  Showing such texts completely would need one document per chapter.

## src/birch/ui/editor/spelling.py, src/birch/services/spellcheck.py

### [13] Spellchecking that never blocks typing

spylls (pure-Python Hunspell) measured on this machine: the Slovak
dictionary takes 1.4 s to load, a lookup up to 0.8 ms, suggestions about
1.5 s per word; English is roughly ten times faster. Checking a whole
manuscript of millions of words would take many minutes, so:

- Only what is painted gets checked. The draft editor and the page view
  ask `Spelling.spans(paragraph text)` while painting; an unknown paragraph
  is queued and checked in 15 ms slices, then the views repaint. Results
  are cached by paragraph text (and per word), so an edit just makes a new
  text, and scrolling back costs nothing.
- The underlines are painted over the text, not set as formats: Qt's
  `QSyntaxHighlighter` re-highlights every paragraph when it starts, and
  formats would change the document's layout.
- Loading a dictionary and finding suggestions run in Python threads.
  Unlike the Qt calls in [11], spylls is Python code, so a thread can
  share the GIL. Three things were needed to make that true in practice
  (each found by sampling the UI thread with `faulthandler` while opening
  a 3.6-million-word story with the Slovak dictionary):
  - *Convoy effect*: the UI thread gives up the GIL in every Qt call and
    then waits up to the switch interval (5 ms) to get it back while the
    loader runs. Thousands of short calls (the paginator asks Qt where
    each paragraph is) added up to a 1 s freeze. spylls' line reader now
    sleeps for 0 s every 200 lines, and the switch interval is 1 ms while
    spylls works in a thread.
  - *Garbage collection*: a dictionary is hundreds of thousands of objects;
    every full collection walked them again (up to 170 ms, growing).
    Collection is paused while a dictionary loads, and the loaded objects
    are frozen (`gc.freeze()`); before loading another language they are
    unfrozen so the old one can be freed.
  - `emit` from a thread whose receiver was deleted (window closed during
    a suggestion) raises; it's caught, since nobody needs the answer.
- Measuring this, note that `QTest.qWait()` keeps the GIL: a Python
  thread makes no progress inside it. The application's own event loop,
  `QEventLoop.exec()` and `QMenu.exec()` release it.

## src/birch/ui/main_window.py

### [14] Status bar separators
Qt style sheets paint `border-left: 1px solid …` on a QLabel only if the
label's whole border already has a style: `border-left` alone draws nothing.
So the segments set `border: 0 solid <colour>` and then widen the left side.
The colour is mixed from the palette in Python (30 % text on the window
colour) rather than `palette(mid)`, and re-set after every theme change,
because style sheets don't follow palette changes on their own.

## src/birch/system_install.py

### [15] How the packaged binary installs itself
Only the packaged binary installs (`__compiled__` is set by Nuitka);
running from source, the tests and `BIRCH_NO_SYSTEM_INSTALL=1` never do.
Everything goes under the user's home, following XDG: the binary to
`~/.local/bin/birch`, `birch.desktop` to `$XDG_DATA_HOME/applications`,
the 256 px icon as `apps/birch.png` and `mimetypes/application-x-birch.png`
in `icons/hicolor`, and `mime/packages/birch.xml` (glob `*.birch`).
- The installed version is the `X-AppVersion` key of the desktop entry,
  counted only while the binary it starts exists. So a removed binary or
  entry means "not installed" and the next start installs again; there's
  no separate state file that could disagree with what is really there.
- Installs when nothing is installed or the installed version is lower
  (numeric compare, `1.10 > 1.9`). Equal or newer: nothing is written,
  so starting an old binary from Downloads never downgrades the menu.
- The running file is found through the onefile parent process
  (`NUITKA_ONEFILE_PARENT` → `/proc/<pid>/exe`), because inside the app
  `sys.executable` is the unpacked copy in a temporary folder.
  `__compiled__.original_argv0` is the fallback.
- Every file is written to a temporary name and renamed into place. A
  running old Birch keeps its own (now unlinked) file, and an interrupted
  copy never leaves a half binary behind. The desktop entry is written
  last, because it is what marks the install complete.
- `update-desktop-database`, `update-mime-database` and
  `gtk-update-icon-cache` run detached (reaped by a thread), so the start
  doesn't wait for them; if a tool is missing, its step is skipped — GNOME
  also notices the new files on its own, just later.
- Copying the ~50 MB binary takes about 15 ms (copy_file_range) and happens while the
  splash is up, before Qt loads.

## src/birch/config_upgrade.py

### [16] Versioned settings and upgrade steps
`meta/config_version` is the format of the settings file, an integer
that grows only when a release needs a step. It's separate from the app
version: most releases don't change the settings, and a step is tied to
the format change, not to a release number. `meta/app_version` only
records which Birch wrote the file last.
- `MIGRATIONS[n-1]` turns format n-1 into n. Released steps never change;
  new ones are appended, so `CONFIG_VERSION = len(MIGRATIONS)`.
- A file without the key predates versioning and is format 0; an empty
  store (first start ever) gets the current format with no step.
- Before any step runs, the file is copied to `birch.conf.v<old>.bak`,
  once per upgrade.
- A format higher than this Birch knows came from a newer Birch: the file
  is not touched at all (not even the version keys), so going back to an
  older binary for a while doesn't break the newer one's settings.
- Runs in `run_application`, after the organisation/application names
  are set (they decide the file path) and before anything reads a
  setting. Tests never call it on the real file; they pass their own
  QSettings.
