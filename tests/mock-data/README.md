# Mock data

Two stories for trying Birch out by hand and for `tests/test_mock_story.py`.

## dracula.birch

Bram Stoker's *Dracula* (1897, public domain; text from Project Gutenberg
eBook #345, without Gutenberg's licence header and footer), split into
Birch's parts:

- 27 chapters (about 160,000 words) with the diaries, letters, telegrams
  and newspaper cuttings as headings inside them, scene breaks and italics.
- 14 characters with relationships and “Also called” names (Mrs. Harker,
  Godalming, Professor), 19 places.
- Every dated entry (154) is an event: date, narrator, chapter, place, the
  characters it mentions, and the first sentences as notes.
- Timeline “As dated”: days from 3 May 1893 (the book gives no year; 1893
  fits), named lanes by narrator (Jonathan, Mina, Lucy, Seward, Van Helsing,
  Arthur, Quincey, others), arrows to each narrator's next entry in the
  same chapter. “By place”: the same boxes with lanes named by place, to
  try Compare with.
- The character and place descriptions are short summaries written for
  this file; places and characters are found by name, so a few are missed
  or approximate.

Make it again (downloads the text, or pass a local copy):

    uv run python scripts/make_dracula_story.py [pg345.txt]

## mock-story.birch

A Lorem Ipsum story that also covers what a real book doesn't:

- 24 chapters (two called “Interlude”), headings inside chapters, scene
  breaks, bold / italic / underline, one very long paragraph, and a few
  lines for the spellchecker (misspellings, an e-mail and a web address,
  curly apostrophes and quotes).
- 13 characters (one unnamed) with JPEG and transparent PNG pictures, free-
  text ages and dates, and 15 relationships (both ways, one way, several
  between the same two, one without a kind).
- Galleries: Anna Lorem (in disguise, as a child, one without a caption), Ben
  Ipsum (his card picture shared), Café Lorem and one inspiration.
- 9 places, 16 events (used and not, linked to chapters, one to a chapter
  that no longer exists), 8 inspirations (tags, links, pictures, two
  turned into a character and a place).
- 3 timeline variants: days with a calendar date, a duplicate to compare
  with, and one in years; arrows with and without labels, one going back in
  time.

Make it again (the text is the same each time, the ids are new):

    uv run python scripts/make_mock_story.py
