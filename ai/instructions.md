# Terminology
OFU - Optional for user (usually something resides in settings)

# Rules
- if you don't know, do not halucinate, ask
- test what you created
- code should be human readable (variable names)
- don't write comments with lengthy explanations, keep them compact. If you
  think some part of the code needs to be explained do it in some other, separate
  file
- use semantic versioning
- make changes on separate branch, let me test them first. When I say it can be
  merged, merge it. When I say it can be merged and pushed, push it too.
- never install anything on host PC, always use `uv` and virtual environment
- create 2 scripts: `run.sh` which will run the application for me to test and
  `build.sh` which creates single application (AppImage?) out of the scripts
- read directory `/home/fekete/code/ater/ai/claude-blocks` to familiarize
  yourself with various already explored procedures
- Application will be slow to load, create splash screen (you will learn how
  from `claude-blocks` directory).
- Application icon is `Neon Geometric Birch Tree Book.png` in directory `assets`
- Create splash screen out of (tree growing from book?)
- Any file of instructions for you starting with 'wip-' is work in progress. Do not read it nor take into account, unless instructed so.

# Goal
- Advanced text editor to help manage notes about the story of any type fictional
  and documentary
- Not just another text editor
- Offers unique UI elements and design which is adjusted to help with various
  story aspects (relationship of characters, character list, places description,
  timeline of the story, story evolution as graph / chapters)

# Motivation: Why do I need "another" text editor?
- Because usual text editors are just text editors
- I need something that can help me catch and hold the story. To make it
  believable and for that there cannot be logical mistakes or unbelievable
  twists. For example the book `Snow Crash` where on of the main villans - Raven
  rides a bike with nuclear warhead attached to his heart. That is plain retarded
  and extremely hard to believe. Or if an author loses track of who met whom
  and when so it raises questions like "Hold on, how could he know that when
  they didn't met a that time?"
- To help cope with relationships in any level of the story I need various
  presentations of the story, not only chapter based
- Writing a story is a little investigation. I'm not gathering evidence I
  create it and for that I need more than just chapters.

# UI/UX vision: How parts of motivation could be presented to user
## Chapters
 - Ordinary text editor with
    - zoom in / zoom out
    - when scrolling single page continuous or jumping (OFU)
    - when zooming out too much either there is single page or multiple pages (OFU)
    - context search
    - list of chapters, when clicked, main editor scrolls to chapter start
    - autosave (OFU)
    - redo / undo
    - select / unselect / copy / cut / paste (duplicate) / delete of text selections including
      chapters
    - scrolling on minimap (like code minimap but for text) (also called document
      outline / Bird's-eye View / Preview scroll bar / Thumbnail scrollbar)
    - various languages spellchecker with underlining invalid / unknown words
    - selection translators (use publicly free of charge available translation
      service)
    - save / load document in some custom format (special metadata needs to be
      stored too)
    - ability to set favorite font
    - night mode (black / dark background and light text)
 - Characters board
    - characters and their descriptions (age, place of born, nature, some info
      about them,...)
    - relationship with other characters
 - Story timeline(s) graph
    - what happens when and leads to what (many possible scenarios)
    - timeline at the bottom, rectangles with connectors. Graph goes from left
      to right. New rectangles can be added anywhere as long as their spread
      (what happened when and where) remains untouched. Several possible variaties
      of the graph.
 - Places board
    - same as for characters but places (description of coffee shop where
      the spy had a meeting), those little details
 - Events board
    - often I have an idea related to 'some time during the story' where some
      characters talk about something and want to add my notes to it even though
      it will at the end wont be used in the story
 - Inspirations board (seemingly unrelated ideas which I might turn into
   part of the story or character description)

# Basic UX/UI properties
- generic properties UI / UX

# Technology
- PySide6 + Python
- Multiplatform
