# The `.birch` file format

A story is one `.birch` file: a ZIP archive with five UTF-8 text members and,
optionally, a `pictures/` folder and `translations/`.
You can open it with any ZIP tool to look inside or rescue content.

| Member | Content |
| --- | --- |
| `manifest.json` | `format` (integer, currently `1`), `app_version`, `title`, `created`, `modified` (ISO 8601, UTC) |
| `manuscript.html` | the whole manuscript as Qt rich-text HTML (chapters are headings inside it) |
| `entities.json` | `characters`, `places`, `technologies`, `objects`, `events`, `inspirations`, `relationships`, `notes`: lists of objects with a stable `id` |
| `timelines.json` | list of timeline variants, each with `name`, `unit` (`hour`, `day`, `week`, `month`, `year`), `start_date` (ISO date of time 1, or `""`), `lane_names` (by lane number, `""` = unnamed), `nodes` (`title`, `start`, `end`, `lane`, `event_id`, `place_id`, `character_ids`, `notes`) and `edges` (`from_id`, `to_id`, `label`; “leads to”) |
| `document_settings.json` | per-story settings, e.g. `cursor_position`, `created`, `character_positions` (where each character sits in the relationships graph: id → `[x, y]`), `timeline_variant` (id of the variant shown), `page_format` (page size key: `a4`, `b5`, `royal`, `a5` (default), `demy`, `b_format`, `a6`, `letter`, `us_trade`, `digest`, `us_novel`, `mass_market`) |
| `translations/<code>.html` | optional: the whole manuscript in another language (two-letter code such as `en`), one member per translation; `document_settings.json` holds `primary_language`, the language of `manuscript.html`. Everything else in the story is shared |
| `pictures/<name>` | pictures of characters, places, technologies, objects and inspirations (JPEG, or PNG when transparent, scaled down to at most 1600 px a side; before 1.12 card pictures were at most 600 px), named by their `picture` field or a gallery entry; pictures nobody uses aren't written |

Entities refer to each other by `id` (for example `Place.character_ids`,
`Event.place_id`, `Relationship.from_id`/`to_id`). A relationship with
`mutual: false` goes one way: `from_id` is the `kind` of `to_id` (e.g. parent).
`gallery` (characters, places, technologies, objects, inspirations): a list of `{picture, caption, id}`, `picture` naming a file in `pictures/`.
`picture_crop` (next to every card `picture`): the square the card shows, `[middle x, middle y, zoom]`: the middle in
fractions of the width and height, zoom 1 = the shorter side fills the square, less = more of the picture; `[]` = the middle.
`Character.aliases` and `Place.aliases` are other names the text uses (for the Story check).
`Note.start`/`end` are character positions in the manuscript's plain text (the passage the note is on);
`Note.check` puts it into the Story check.
`Event.chapters` holds the titles of the chapters that tell the event (chapters
have no ids: they are headings in the manuscript).
`Inspiration.promoted_to` is the id of the character, place or event made
from it ("" when none).

## Compatibility rules
- Unknown fields are ignored and missing fields get their defaults, so small
  additions don't need a new `format` number.
- A breaking change increases `format` and adds a migration
  (`MIGRATIONS` in `src/birch/storage/birch_file.py`) that upgrades the
  previous version on load.
- A file with a higher `format` than the app knows is refused with a
  message asking to update Birch. It's never silently opened and rewritten.

## Saving
1. Everything is written to a temporary file next to the target and flushed
   to disk.
2. The previous version is copied to `<name>.birch.bak`.
3. The temporary file is renamed over the target, which is atomic on the
   same file system.

If anything fails, the original file is left untouched and no temporary
file is left behind.
