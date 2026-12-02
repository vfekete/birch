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

## src/birch/ui/editor/pages.py, src/birch/ui/editor/manuscript_editor.py

### [9] How page view works inside a plain QTextEdit

`QTextDocument` can lay itself out in pages: with `setPageSize(w, h)` every
page covers document y from `i * h` to `(i + 1) * h`, the root frame
margin (`setDocumentMargin`) is applied at the top and bottom of *every*
page, and no line crosses a page edge. The editor only has to draw the
pages behind the text.

Facts found by experiment (PySide6 6.12):

- `QTextEdit` resets the page size to `(viewport width, -1)` on every
  resize while it wraps at the widget width. In `FixedPixelWidth` mode it
  leaves the page size alone, so page view uses that mode with the page
  width, and sets the page size *after* the wrap mode.
- The page is centred with `setViewportMargins`; the strips beside it
  belong to the scroll area itself, not to the viewport, so they're painted
  from an event filter on the editor's own paint event.
- The gap between two pages is painted over the bottom margin of one page
  and the top margin of the next. Pages look `gap` shorter than they are,
  but no text ever sits there, and document coordinates stay simple.
- A heading that doesn't fit at the bottom of a page moves to the next
  page, but its top margin stays behind on the previous one. That's why
  the chapter ornament (painted in that margin) is skipped for chapters
  that begin on a new page.
- `QTextDocument.clone()` copies the root frame margins but not the value
  `setDocumentMargin()` compares against, so the export resets the root
  frame format directly.

## src/birch/ui/editor/page_grid.py

### [10] Why the page grid forwards keys to a hidden editor

`QTextEdit` can only show one column. Several pages side by side need a
custom view, but writing a second text editor (cursor movement, input
methods, undo grouping, clipboard, formats) would duplicate what Qt
already does.

So the grid only draws: it paints each page of the editor's own
paginated document with `QAbstractTextDocumentLayout.draw`, translated to
the page's place in the grid and clipped to the page. All editing still
happens in the `ManuscriptEditor`, which stays in a `QStackedWidget`
behind the grid:

- key, shortcut-override and input-method events are sent to the editor;
  it moves its cursor, edits the document and records undo as usual;
- mouse positions are mapped to a page, then to a document point, then to
  a position with `hitTest`, and set as the editor's cursor;
- the grid repaints on `contentsChanged`, `cursorPositionChanged` and
  `selectionChanged`, and draws the caret and selection itself.

Things the grid doesn't do: drag and drop of selected text, and the input
method popup is placed at the caret but composing text is drawn by the
editor's rules (not shown until committed).
