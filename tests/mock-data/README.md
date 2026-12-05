# Mock data

`mock-story.birch` is a Lorem Ipsum story that uses every part of Birch, for
trying things out by hand and for `tests/test_mock_story.py`:

- 24 chapters (two called “Interlude”), headings inside chapters, scene
  breaks, bold / italic / underline, one very long paragraph, and a few
  lines for the spellchecker (misspellings, an e-mail and a web address,
  curly apostrophes and quotes).
- 13 characters (one unnamed) with JPEG and transparent PNG pictures, free-
  text ages and dates, and 15 relationships (both ways, one way, several
  between the same two, one without a kind).
- 9 places, 16 events (used and not, linked to chapters, one to a chapter
  that no longer exists), 8 inspirations (tags, links, pictures, two
  turned into a character and a place).
- 3 timeline variants: days with a calendar date, a duplicate to compare
  with, and one in years; arrows with and without labels, one going back in
  time.

Make it again (the text is the same each time, the ids are new):

    uv run python scripts/make_mock_story.py
