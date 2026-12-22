# Changelog

Follows [semantic versioning](https://semver.org).

## 1.12.1 — Line breaks on the cards
- Cards keep the line breaks of the text they show (a character's Nature,
  a place's description…) instead of running it into one line, and end
  with … when there is more than fits.
- Cards are a little taller: about four lines of text instead of two.

## 1.12.0 — Framing card pictures
- Choosing a card picture (or **Use as card picture** in a gallery) opens a
  small window with the picture under a square: drag to move it, zoom with
  the wheel or the slider, or press **Whole picture** / **Fill the square**.
  The square never changes its proportions; Cancel changes nothing.
- **Adjust picture…** opens it again any time: the story keeps the whole
  picture and only remembers the frame (`picture_crop`).
- Card pictures are stored up to 1600 px a side (was 600), so zooming in
  stays sharp. Pictures added before keep their size.
- Gallery thumbnails show the whole picture in its own proportions instead
  of cutting it to a square.

## 1.11.0 — Groups on the boards
- Every board can group its cards, in groups you make and name yourself
  (nothing is predefined), each named and marked after what the board
  holds: **circles** of characters (a ring), **regions** of places (a map
  pin), **fields** of technology (a gear), **collections** of objects (a
  box), **threads** of events (a bead on a thread), **themes** of
  inspirations (a spark).
- A group has a name, an optional purpose (shown in its tooltip) and its
  own colour; each new one gets a colour no other group of that board has.
- A card can be in any number of groups. Its groups show as a band of
  their colours down its left edge and as marks with names at its bottom.
- The bar above the cards lists the groups with how many cards each has:
  click one to show only its cards, Ctrl+click to show several, "Show all"
  to see everything again; double-click or right-click to edit or delete
  it (its cards stay). Typing a group's name in Filter finds its cards.
- Put a card in or take it out: in its form (the row of chips with ✕ and
  "Add to…"), by right-clicking the card (tick its groups, or make a new
  one with it), or by dragging the card onto a group in the bar.
- Inspiration tags became themes: older stories open with one theme per
  tag, holding the inspirations that had it; the Tags field is gone.
- Stored in `entities.json` as `groups` (kind, name, purpose, colour,
  members); older files open as before.

## 1.10.0 — Timeline groups
- A timeline box can hold boxes: start with the big steps of the story,
  then break one down. Right-click a box → **Add a box inside** (or the
  **Add inside** button): it becomes a group, and its first box takes its
  whole time. Groups can hold groups.
- An expanded group has no box of its own: it is a border around its
  boxes, with a ▾ button and its title on the top edge; its boxes share
  its colour, and the lanes under it move down to make room. Click **▾/▸**
  (or right-click → Expand/Collapse, or **Expand all** / **Collapse all**)
  to fold it into one stacked box. Arrows to the boxes inside then point
  at the group.
- Selecting an expanded group dims every box and arrow that isn't in it.
- A group's time is always the one of its boxes (its from/to can't be
  typed); if it grows over another box, it moves down a lane. An emptied
  group is an ordinary box again and keeps its time.
- Dragging never changes what is in a group: a box dragged past its
  group's border stays in, and the group grows (a longer time, or a new
  lane at its bottom). A dragged group takes its boxes along and only
  changes lanes. **Ungroup** takes the selected boxes out of their group;
  right-click → **Move into** puts a box into a group next to it.
  **Group** puts the selected boxes (of the same group) in a new group;
  right-click → **Dissolve group** puts a group's boxes in its place.
  Double-click inside a group's border, or **Add box** / **Add inside**
  with a group selected, adds a box to it; the group stays selected, so
  you can keep adding. Deleting a group
  asks first, since its boxes go with it.
- Stored as `parent_id` and `collapsed` on each box in the `.birch` file;
  older files open as before.
- Every button, menu item and right-click item has a tooltip saying what
  it does, laid out on several short lines: a bold title (with its
  shortcut), the keys and gestures in bold, remarks in italics, why
  something can't be done in red. Menus show their items' tooltips.
- The details panel (the form on the right of the boards and of the
  Timeline) shows only while something is selected: click a card or a
  box to see it; a click on the empty space (or Esc in the cards) hides it
  again. Nothing is selected when a board opens or after a delete.
- The lines of help text above the Timeline, Chapters and Relationships
  graphs are gone; what they said is in the tooltips of the tabs, buttons
  and boxes.

## 1.9.0 — Translations
- Chapters → toolbar button 🌐＋ adds a translation: another editor opens
  to the right of the original, headed by its flag (the original's flag
  shows in the toolbar). Add as many as you like; ✕ removes one.
- Scrolling is locked by chapter: moving in any text puts the others at the
  same relative place of the same chapter, whatever their lengths.
- Only the manuscript is translated; characters, places, timelines and notes
  stay shared. Stored as `translations/<code>.html` in the `.birch` file
  (no format change; older files open as before).

## 1.8.0 — Installs itself, versioned settings
- The packaged binary installs itself for the current user on its first
  start: it copies itself to `~/.local/bin/birch` and adds Birch to the
  applications menu with its icon, and `.birch` files open in Birch (with
  the Birch icon in the file manager). If the same or a newer version is
  installed already, nothing is changed. No root needed; running from
  source never installs anything. `birch --uninstall` removes it again
  (settings and dictionaries stay); `BIRCH_NO_SYSTEM_INSTALL=1` runs a
  binary without installing it.
- Settings are versioned (`[meta] config_version`, `app_version`). The
  first start of a newer Birch upgrades older settings once, after
  saving a copy next to them (`birch.conf.v0.bak`). Settings written by a
  newer Birch are left as they are. First step: the old `night_mode`
  switch becomes the theme, and the unpicked pre-1.3 “Serif” font is
  dropped (the book font is the default again).

## 1.7.1 — Board polish
- The boards' add button says just **New**, the filter field just
  **Filter…** (the section already names what is there); an empty board
  says “Click “New” to add a new entry.”
- With nothing selected, the details panel — on the boards and on the
  Timeline — shows “Details / Nothing selected…” in its middle.
- Timeline: **Delete** removes the selected box. Boxes can be dragged
  anywhere; one moved sideways stays where it is dropped but loses its
  time (dashed outline, empty from/to) until a time is typed. Story check
  and the Chapters tab leave boxes without a time out.
- Timeline boxes selected together (Ctrl+click) act together: dropped,
  each settles inside its lane; if one would land on another box, they
  all go back. Delete (key, right-click menu) removes all of them; the
  details panel says how many are selected.
- Fixed: Enter on an empty line had to be pressed twice. Qt 6.12's Enter
  only cleared the paragraph formatting of an empty paragraph that had
  any (all loaded paragraphs do); the editor now always starts a new
  paragraph itself. Shift+Enter still breaks the line inside one.
- Stored as `timed` on timeline boxes; older stories open with all boxes
  timed.

## 1.7.0 — Zen mode
- **View → Zen mode** (Ctrl+Alt+Z): only the manuscript with its toolbar,
  the menus and the status bar. The section list, the Chapters / Notes /
  Story check column and the minimap step aside.
- Find, Replace, notes, the Story check or a jump to another section
  leave Zen mode by themselves, since they need what it hides.

## 1.6.1 — Timeline last
- Timeline is the last section, after Inspirations: the boards come first,
  then the view that ties their events together in time.

## 1.6.0 — Objects
- New section **Objects**, after Technology: special things — a sword,
  a pistol, a locket — with a name, a description, a card picture and a
  gallery. Nothing has to end up in the story.
- Notes can link to objects (own heading in the Notes tab), an
  inspiration can be turned into an object, the status bar counts them.
- The inspiration form's “Turn into a new …” buttons sit in a grid: in
  one row, five of them made the form wider than its panel.
- Stored as `objects` in `entities.json`; older stories open with none.

## 1.5.0 — Technology
- New section **Technology**, after Places: a board of ideas for devices,
  machines, methods and inventions. Each has a name, a description, a
  card picture and a gallery. Nothing has to end up in the story.
- Notes can link to technology (the Notes tab lists it under its own
  heading), and an inspiration can be turned into a technology.
- The status bar counts them: “3 technologies”.
- Stories saved by 1.5 keep technology in `entities.json` under
  `technologies`; older stories open as before, with none.

## 1.4.1 — Centred pages
- Fixed: with “pages side by side” on a wide window, a story shorter than
  a row of pages (a new one, for example) sat on the left instead of in
  the middle. There are never more columns than pages now.

## 1.4.0 — Status bar
- The status bar is split into sections and its first one follows what's
  on screen:
  - Chapters: “Chapter 5 of 27: Letters · 3,577 words”; with the Notes
    tab, how many notes (and how many the Story check looks at); with the
    Story check tab, its summary (“27 chapters on “Main”: 1 warning”).
  - Characters: characters and relationships; Places: places; Events:
    events, how many are on the timeline and how many no chapter tells;
    Timeline: the variant, its boxes, lanes, links and unit;
    Inspirations: how many there are and how many became story.
  - Read-only, spelling language (Chapters only), pages and words follow.
    Messages (“Saved …”) still show for a few seconds in the first section.
- Story check: the summary moved to the status bar, “Check again” to the
  bottom of the panel (disabled while checking; its tooltip explains how
  Birch checks). The ? and ✕ buttons are gone — the tab bar already does
  what ✕ did.
- Switching the timeline variant re-runs the Story check.
- Chapters layout: the toolbar sits right above the text (and minimap);
  the Chapters / Notes / Story check tabs start at the top, level with the
  section list.
- The toolbar is shorter so it fits beside the left column: B, I, U (drawn
  bold, italic, underlined) and − / + for zoom. Menus keep the full names.
  Fixed: B, I and U turned back into “Bold”, “Italic”, “Underline” as soon
  as the cursor moved.

## 1.3.0 — Book layout
- Paragraphs are justified: every line but a paragraph's last is stretched
  to the full width, as in printed books, in the editor and in every
  export. Headings stay left; centred scene breaks stay centred.
- EB Garamond, a free revival of the Garamond type publishers have set
  novels in for centuries, comes with Birch (`assets/fonts/`, SIL Open
  Font License) and is the default font. Birch loads it for itself; it is
  not installed on the computer. Any other font can still be picked in
  Settings.
- Format → Page size: A4, B5, Royal, A5, Demy, B-format paperback, A6
  pocket, and the US Letter, Trade (6 × 9 in), Digest, Novel (5 × 8 in)
  and Mass-market paperback. Each has margins that suit it. A5 is the
  default. The size is kept in the story and used by the page view and
  the PDF, ODT and DOCX exports (which used to be A4 or Letter).
- Fixed: a story kept the font it was saved with (and the zoom of that
  moment in exports and pasted chapters) instead of following Settings.

## 1.2.0 — Galleries
- Characters, places and inspirations have a gallery: several pictures,
  each with a caption (in disguise, as a child, at night, …).
  - Add pictures… (several at once) or drop image files on the gallery;
    they're kept at up to 1600 px, so they're worth looking at.
  - Click a thumbnail to edit its caption; ◀ ▶ reorder, ✕ (or Delete)
    removes, “Use as card picture” puts it on the card.
  - Double-click (or View) shows it large, with Previous / Next (← →).
  - Turning an inspiration into a character or place takes its gallery
    along. In read-only mode the gallery can be looked at, not changed.
- A picture can be both the card picture and in the gallery (stored once);
  pictures nothing shows any more are left out when the story is saved.

## 1.1.0 — Notes on passages, read-only
- Notes on the manuscript: select some text, then Edit → Add note
  (Ctrl+Alt+M) or right-click → Add note; without a selection the note is
  on the word under the cursor (or the one right-clicked).
  - Every note has its own colour. A small dot in that colour marks where
    its passage starts (several notes on the same words get dots side by
    side); the text itself keeps its background. Hovering a dot underlines
    the whole passage with a dashed line in the note's colour (only while
    the mouse is on it); clicking the dot opens the note.
  - A Notes tab beside Chapters lists every note in text order with its
    chapter and words; the note has a title, your text, links to
    characters, places, events and inspirations, Go to passage and Delete.
  - Putting the cursor in a noted passage shows its note; right-click it →
    Open note.
  - Notes stay on their words while you write before or inside them, and
    move with their chapter when chapters are moved, duplicated (the note
    stays with the original), cut and pasted, or deleted and brought back
    with Undo. Cut and paste of text carries its notes along; copy and paste
    doesn't move them. They are saved with the story (not inside the
    manuscript text, so exports don't change).
  - The Notes tab: each note with its colour dot, title and the start of its
    passage; a filter (title, text, passage, linked names), the Delete key
    (asks first when the note has a title or text), and a tooltip with the
    note's text and links. A note whose passage was removed says so, and
    its Go to passage is off.
  - Story check → Chapter: the notes in this chapter; double-click opens one.
  - “Check in the Story check”: a ticked note with two or more characters
    warns when they haven't met by that chapter's story time (“Anna and Ben
    should know each other by now…”); a ticked note without characters is
    listed as a reminder until you untick it.
- Read-only: File → Open read-only…, or tick File → Read-only for the open
  story. Nothing can be changed (text, chapters, formatting, notes, boards,
  graphs, timeline), Save and autosave are off and the file is never
  written; “Read-only” shows in the title and the status bar. Save As
  makes an editable copy. Everything can still be read, searched, copied,
  exported and checked.
- The Story check's first tab is now called “Chapter”.
- Controls that can't do anything at the moment are off: Zoom in/out at
  the limits and Reset zoom at 100 %, the timeline's Fit (no boxes), −/+
  (zoom limits) and Compare with (one variant), Arrange and Fit on an empty
  relationships graph, Fit on an empty chapters graph, and the Story
  check's character pickers without characters.

## 1.0.0 — Polish
- Help → Keyboard shortcuts (F1): every shortcut from the menus and every
  mouse gesture (graphs, timeline, boards), with a filter. A test makes
  sure no two actions share a shortcut.
- Performance pass on a 3.6-million-word manuscript; the longest pause of
  the window for everyday actions is now about 0.15 s (opening, page
  view), except Save (about 0.4 s for the whole text).
  - Typing right after the text width changed (window resized, panel
    opened) used to freeze the window for up to 2 s while the text was
    laid out again; the keys now wait and are typed as soon as it's done.
  - The Story check is now a tab beside the chapter list, so opening it no
    longer changes the width of the text (which re-wrapped everything).
- Anything selected now gets a highlighted background, not just a border:
  cards, characters in the relationships graph, timeline boxes (filled
  with the highlight colour), chapters and events in the chapters graph,
  and the labels of selected lines.
- Timeline: changing “Time in” (days, years, …) keeps every box on its
  date and converts the numbers. It used to reinterpret them, so day 109
  (19 August 1893) became year 109 (2001). A selected box is scrolled
  clear of the lane names.
- README: what Birch does and how to try it with the Dracula story.
- Packaging checked on a clean home folder.

## 0.10.0 — Story check
- Story check panel beside the manuscript (toolbar “Story check”, View
  menu, Ctrl+Shift+K). Rule-based: no AI, nothing leaves the computer;
  the “?” button explains the rules.
  - This chapter: the characters and places it names (how often) and the
    events linked to it, with the chapter's story time. Double-click to
    open a card.
  - Knows: what a character has been part of up to this chapter's story
    time.
  - Meetings: when two characters first meet (the earliest event or
    timeline box that has both), and which chapter tells it.
  - Warnings: two characters named together in a chapter before the
    timeline lets them meet; events linked to a chapter title that no
    longer exists; events marked used that no chapter tells; arrows that
    go back in time. Double-click to go to the paragraph or open the event.
  - Checked again two seconds after you stop typing, when the boards
    change, and with Check again; on 3.6 million words it takes about a
    second, in small steps, so typing never waits.
- Names are found as whole words: the full name, distinctive parts of it
  (“Harker”; a part two characters share is skipped) and “Also called”
  names, a new field for characters and places (“the Count”,
  “Mrs. Harker”). The longest match wins.
- Right-click a character's or place's name in the text: Open card.

## 0.9.0 — Timeline
- Timeline section with two tabs: Timeline and Chapters.
- Timeline: boxes placed in time (left to right) on lanes, with the time
  axis pinned to the bottom of the view.
  - Double-click empty space (or Add box) to add a box there; it takes the
    first free lane, so boxes never cover each other.
  - Dragging moves a box only up or down between lanes: its time span stays.
    Change the time in the form beside the graph (from / to); if it would
    then cover another box, it moves down a lane.
  - Shift+drag from one box to another draws a “leads to” arrow, with an
    optional label (double-click to type it). Arrows that go back in time
    are red. Right-click a box for Edit / Open event card / Leads to /
    Delete, right-click an arrow for Label / Delete.
  - The form: title, time, linked event (Open its card, or make a New event
    from the box), place, characters, notes.
  - Time in hours, days, weeks, months or years; tick “from” and pick a
    date to see calendar dates instead of “Day 3”. Ctrl+wheel or −/+ zoom
    the time axis, Fit shows every box.
- Lane names: a column at the left of the timeline names each lane (e.g.
  one lane per character). Double-click a name to type it (Enter keeps it,
  Escape doesn't); right-click for Name this lane / Insert a lane above /
  Remove this lane (only when empty). Each variant has its own names.
- The time axis spaces its labels by their width, so calendar dates don't
  run into each other.
- Variants: Duplicate, New, Delete, rename by typing in the Variant box.
  Each variant has its own boxes, arrows and time unit. “Compare with”
  shows where another variant differs as dashed outlines (grey: placed
  elsewhere here, red: missing here).
- Chapters tab: chapters in reading order on top, events in timeline order
  below, a line for every chapter that tells an event. Crossing lines show
  where the story is told out of order. Shift+drag between a chapter and
  an event to link them, right-click a line to remove it, double-click a
  chapter to go to it in the manuscript, double-click an event to open its
  card.
- Events are linked to chapters by title (also in the event's form:
  Chapters). After renaming a chapter, its links show as a red “missing
  chapter”; right-click it to link them to another chapter.
- Every chapter starts on a new page: in page view and in PDF, ODT and
  DOCX exports (Markdown has no pages). On paper the page break separates
  the chapters, so the chapter delimiter (◆ ◆ ◆, …) is now drawn only in
  the draft view and no longer written into exports.
- The chapters graph runs top to bottom (chapters left, events right), so
  long books stay readable; Fit and Ctrl+wheel zoom it.
- Test stories in `tests/mock-data`: Bram Stoker's *Dracula* split into
  chapters, characters, places, 154 dated events and a calendar timeline
  (`scripts/make_dracula_story.py`), and a Lorem Ipsum story that uses
  every part of Birch (`scripts/make_mock_story.py`).

## 0.8.0 — Places, Events and Inspirations boards
- Three new boards, each with cards, a filter and a form beside them, like
  the Characters board.
- Places: name, description, the little details, an optional picture and
  the characters linked to the place (tick boxes). The form also lists who
  was born there and which events happen there; click a name to open it.
  Places typed as a character's birthplace or an event's place appear
  here.
- Events (ideas for “some time during the story”): title, when (free text,
  e.g. “after the funeral”), place (pick or type a new one), characters
  involved, notes, and “Used in the story”. Show all, only not used yet,
  or only used events. The filter also finds the place and character
  names.
- Inspirations: title, tags (comma-separated; filter with “#tag” or the
  word), a link with Open (in your browser or file viewer), notes and an
  optional picture. “Turn into a character / place / event” makes a new one
  from it (title, notes and link, and a copy of the picture) and opens it;
  the inspiration stays and shows what it became.
- Deleting a place or event removes it from the characters, events and
  timeline entries that pointed at it (the question says how many).
- Switching to a board shows edits made on the others (new places, renamed
  characters).

## 0.7.0 — Characters board
- Characters section with two tabs: Cards and Relationships.
- Cards: one card per character with picture (or coloured initials), name,
  age, birth date and place, and the start of their nature. New character,
  Delete (asks first; their relationships go too), Insert/Delete keys in
  the card list, and a filter that searches names, nature and notes.
- The form beside the cards: name, age, born, birthplace, nature, notes and
  an optional picture (scaled to at most 600 px and kept inside the
  `.birch` file). Age and date are free text, so “late twenties” or “the
  winter of the flood” work too.
- Birthplace: pick a place or type a new one; a new name is added to the
  story's places (shown on the Places board in 0.8.0).
- Relationships in the form: kind (friend, enemy, sibling, parent, mentor,
  … or your own word), the other character, the direction (“Anna ↔ Ben”
  both ways, “Anna → Ben”, “Ben → Anna”) and notes. One-way kinds such as
  parent or mentor switch to one way on their own.
- Relationships graph: characters as cards, relationships as labelled
  lines, arrows when one-way, several relationships between the same two
  side by side. Drag to move (positions are saved with the story),
  Shift+drag from one character to another to connect them and type the
  kind right there, double-click a label to rename it (Enter keeps it,
  Escape doesn't), right-click a line for Both ways / Reverse / Delete,
  right-click a character for Open card / Connect to, double-click a
  character to open its card, wheel to zoom, drag the background to pan,
  Arrange in a circle, Fit to window.
- Board edits mark the story as changed and are saved with it; there is no
  undo for them yet.
- Outside the Chapters section, the manuscript's menu actions and shortcuts
  (Ctrl+B, Ctrl+V, …) are off, so they can't change the hidden manuscript.

## 0.6.0 — Spellcheck and translation
- Spellchecking with a red wavy underline, in the draft view and in page
  view. Tools → Spelling language: English (US, UK), Slovak, Czech,
  German, French, Spanish, or Off. The language is saved with the story;
  new stories start with the one picked last.
- A missing dictionary is downloaded on request (asks first, a few MB,
  from the LibreOffice dictionary collection) into Birch's own data
  folder, with progress and Cancel.
- Right-click a marked word: suggestions, each shown in the menu the
  moment it's found (the right one usually comes first, within a second,
  also in Slovak; finding all can take a few seconds), "Add to the
  dictionary" (your personal word list, kept for all languages) and
  "Ignore" (until Birch closes). Closing the menu stops the search.
- Words in e-mail and web addresses aren't marked; curly apostrophes are
  understood.
- Only the paragraphs on screen are checked, a little at a time, so long
  manuscripts stay responsive (tested with 3.6 million words in Slovak).
- Translate selection (Edit menu, right-click, Ctrl+Shift+T): a window
  with the translation, Copy and Replace selection, and the languages to
  change. Uses MyMemory (free, no account) or your own LibreTranslate
  server (Settings → Translate with, server address, API key, translate
  into). Only the selected text is sent; the first time Birch says where
  it goes and asks. Long selections are sent in pieces of at most 500
  bytes (MyMemory's limit). The free MyMemory limit is about 5,000
  characters a day; Birch says when it's used up.
- Status bar: the spelling language; "1 page" / "1 word" in singular.
- New text is always typed in the paragraph style shown in the toolbar:
  normal text stays normal (also after Select all, Delete starting in a
  chapter heading, which used to type large and bold), heading text stays
  heading-sized. Bold, italic and underline chosen on purpose carry on.
- Opening a long story pauses the window less (at most about 0.2 s with
  3.6 million words, also in page view).
- New dependency: `spylls`.

## 0.5.0 — Page layout
- Page view (View → Page view, toolbar "Page view", Ctrl+Shift+P): the
  manuscript on A4 pages (Letter in US locales) with 25 mm margins, gaps
  between pages and page numbers. The draft view (one endless column) is
  still the default. Remembered between sessions.
- Pages break where the PDF export breaks them (the text is laid out with
  print metrics), and zooming only scales the pages: a page holds the same
  text at every zoom.
- Zoomed out in page view, as many pages as fit are shown side by side;
  you can keep writing there (click, Shift+click or drag to select,
  double-click selects a word; typing, shortcuts and undo as usual).
  Settings → Zoomed out can turn this off ("One column of pages").
- Settings → Scrolling: smooth (default) or page by page. Page by page
  makes one wheel notch or PgUp/PgDn jump to the next page (a row of pages
  when side by side; a screenful in the draft view), with the cursor
  keeping its place on the screen.
- Status bar: the number of pages in page view ("about …" while still
  counting), and word and page counts with the thousands separator of
  your language (1,234,567 / 1 234 567 / 1'234'567).
- Long manuscripts (tested with 3.6 million words) stay responsive:
  opening, re-laying out after zoom or a window resize, switching views,
  counting words and pages all work in small steps in the background. A
  progress window with Cancel appears when something takes longer than a
  moment. Cancelling an opening story leaves an empty new story.
- Exports run in a separate process with a progress window and Cancel;
  the window stays usable meanwhile.
- PDF export of very long manuscripts no longer ends in blank pages (it is
  printed in parts of a few hundred pages, with a page break between
  parts). Chapter headings in exports now have the same size as in the
  editor.
- Zoom now goes down to 25 %. When the cursor is on screen, zooming and
  switching views keep it on screen.
- A chapter that starts on a new page gets no delimiter ornament above it.
- Switching views, zooming, changing the font or resizing the window no
  longer marks the story as changed (and leaves nothing to undo).
- Known limit: Qt can't show a single document taller than about 8.4
  million pixels. A manuscript of several million words in the draft view
  at a high zoom or in a narrow window hits it; Birch then says so in the
  status bar.

## 0.4.0 — Export
- File → Export: PDF, OpenDocument text (`.odt`), Word document (`.docx`)
  and Markdown. Only the manuscript is exported; the story file itself is
  not changed or saved.
- Chapter delimiters from Settings are written between chapters as centred
  text (the line style as `———`); scene breaks get some space around them.
- Headings stay headings (Word/LibreOffice outline, Markdown `#`), with
  bold, italic, underline, centred paragraphs and line breaks kept. The
  font is the editor font from Settings, without the zoom.
- PDF: A4 (Letter in US locales), 25 mm margins, page numbers, the story
  title in the document properties.
- The export dialog suggests the story's name and remembers the last
  export folder.
- New dependency: `python-docx`.

## 0.3.0 — Chapter editor
- Rich-text manuscript editor with a toolbar and Edit / Format menus: undo,
  redo, cut, copy, paste, duplicate, delete, select all; bold, italic,
  underline; paragraph styles (normal text, chapter heading, heading 2
  and 3). Pictures are dropped when pasting.
- Chapters: every "Chapter heading" starts one. New chapter inserts
  "Chapter N" with a paragraph to type in.
- Chapter list: click to jump; reorder by drag and drop or ▲ ▼; duplicate,
  delete, and cut, copy or paste whole chapters (right-click). Each is one
  undo step. The tooltip shows the chapter's word count.
- Chapter delimiter drawn between chapters, chosen in Settings: three
  diamonds, line, asterism, stars or none. Scene breaks are centred text
  lines in the same style.
- Context search (Ctrl+F): every hit listed with its chapter and the
  surrounding text; click to jump. Match case, whole words, Replace and
  Replace all (Ctrl+H).
- Minimap next to the editor: click to jump, drag the highlighted box to
  scroll.
- Zoom (Ctrl+wheel, Ctrl+plus, Ctrl+minus, Ctrl+0), 50–300 %, remembered per
  story. Word count in the status bar.

Shortcuts: Ctrl+Shift+Enter new chapter · Ctrl+Alt+Enter scene break ·
Ctrl+Alt+0/1/2/3 normal text / chapter heading / heading 2 / heading 3 ·
Ctrl+B/I/U · Ctrl+D duplicate · Esc clears the selection or closes search.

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
