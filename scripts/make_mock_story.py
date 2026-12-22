"""Writes tests/mock-data/mock-story.birch: Lorem Ipsum filler that uses every part of Birch.

Run: uv run python scripts/make_mock_story.py [output path]
The manuscript is typed through the real editor, so headings, scene breaks and formatting are
exactly what Birch itself saves.
"""

from __future__ import annotations

import os
import random
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import QApplication  # noqa: E402

from birch.model import (  # noqa: E402
    Character,
    Event,
    GalleryPicture,
    Inspiration,
    Place,
    Relationship,
    Timeline,
    TimelineEdge,
    TimelineNode,
)
from birch.model.story import Story  # noqa: E402
from birch.storage.birch_file import save_story  # noqa: E402
from birch.ui.boards.pictures import encode_picture  # noqa: E402
from birch.ui.editor.manuscript_editor import ManuscriptEditor  # noqa: E402
from birch.ui.editor.ornaments import DIAMONDS  # noqa: E402
from birch.ui.graph.relationship_graph import POSITIONS_SETTING  # noqa: E402
from birch.ui.graph.timeline_graph import free_lane  # noqa: E402
from birch.ui.timeline_view import VARIANT_SETTING  # noqa: E402

OUTPUT = Path(__file__).resolve().parent.parent / "tests" / "mock-data" / "mock-story.birch"
CHAPTER_COUNT = 24
WORDS = ("lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore "
         "et dolore magna aliqua enim ad minim veniam quis nostrud exercitation ullamco laboris nisi aliquip "
         "ex ea commodo consequat duis aute irure in reprehenderit voluptate velit esse cillum fugiat nulla "
         "pariatur excepteur sint occaecat cupidatat non proident sunt culpa qui officia deserunt mollit anim "
         "id est laborum").split()
# Lines that exercise the spellchecker: misspellings, addresses, curly apostrophes.
SPELLING_LINES = (
    "Teh quick brwon fox jumpd over the lazzy dog, but nobody noticd.",
    "Write to lorem.ipsum@example.com or see https://example.com/lorem-ipsum-dolor for more.",
    "It’s Anna’s notebook, isn’t it? “Lorem,” she said, ‘ipsum.’",
)

rng = random.Random(1961)


def sentence(low: int = 6, high: int = 18) -> str:
    words = [rng.choice(WORDS) for _ in range(rng.randint(low, high))]
    return " ".join(words).capitalize() + rng.choice((".", ".", ".", "?", "!"))


def paragraph(low: int = 3, high: int = 8) -> str:
    return " ".join(sentence() for _ in range(rng.randint(low, high)))


def title(low: int = 1, high: int = 3) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(low, high))).title()


# --- manuscript -------------------------------------------------------------------------

def type_paragraph(editor: ManuscriptEditor, text: str) -> None:
    """A paragraph with a few bold, italic and underlined words."""
    cursor = editor.textCursor()
    cursor.insertBlock()
    normal = QTextCharFormat()
    normal.setFontWeight(QFont.Weight.Normal)
    for word_index, word in enumerate(text.split(" ")):
        styled = QTextCharFormat(normal)
        roll = rng.random()
        if roll < 0.02:
            styled.setFontWeight(QFont.Weight.Bold)
        elif roll < 0.04:
            styled.setFontItalic(True)
        elif roll < 0.05:
            styled.setFontUnderline(True)
        cursor.insertText(("" if word_index == 0 else " "), normal)
        cursor.insertText(word, styled)
    editor.setTextCursor(cursor)


def write_manuscript(chapter_titles: list[str]) -> str:
    editor = ManuscriptEditor()
    for index, chapter_title in enumerate(chapter_titles):
        editor.insert_chapter(chapter_title)
        cursor = editor.textCursor()
        cursor.insertText(paragraph())  # the empty paragraph insert_chapter left
        editor.setTextCursor(cursor)
        for section in range(rng.randint(1, 4)):
            if section:
                if rng.random() < 0.5:
                    editor.insert_scene_break(DIAMONDS)
                else:
                    type_paragraph(editor, title(2, 4))
                    editor.set_paragraph_level(rng.choice((2, 3)))  # headings inside a chapter
                    cursor = editor.textCursor()
                    cursor.insertBlock()
                    editor.setTextCursor(cursor)
                    editor.set_paragraph_level(0)
            for _ in range(rng.randint(4, 14)):
                type_paragraph(editor, paragraph())
        if index == 0:
            for line in SPELLING_LINES:
                type_paragraph(editor, line)
        if index == 1:
            type_paragraph(editor, " ".join(paragraph(30, 40) for _ in range(3)))  # one very long paragraph
    editor.moveCursor(QTextCursor.MoveOperation.End)
    return editor.toHtml()


# --- pictures -------------------------------------------------------------------------

def picture(width: int, height: int, hue: int, transparent: bool = False) -> tuple[bytes, str]:
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent if transparent else QColor.fromHsl(hue, 90, 60))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(QPointF(0, 0), QPointF(width, height))
    gradient.setColorAt(0, QColor.fromHsl(hue, 160, 170, 230))
    gradient.setColorAt(1, QColor.fromHsl((hue + 60) % 360, 160, 90, 230))
    painter.setBrush(gradient)
    painter.setPen(Qt.PenStyle.NoPen)
    for _ in range(6):
        size = rng.randint(width // 6, width // 2)
        painter.drawEllipse(QRectF(rng.randint(0, width - size), rng.randint(0, height - size), size, size))
    painter.end()
    if not transparent:
        image = image.convertToFormat(QImage.Format.Format_RGB32)  # saved as JPEG
    return encode_picture(image)


def attach(story: Story, entity, data: tuple[bytes, str]) -> None:
    content, extension = data
    entity.picture = f"{entity.id}-mock.{extension}"
    story.pictures[entity.picture] = content


# --- boards --------------------------------------------------------------------------------

def build_story() -> Story:
    chapter_titles = [f"Chapter {index + 1}: {title()}" for index in range(CHAPTER_COUNT)]
    chapter_titles[5] = "Interlude"
    chapter_titles[12] = "Interlude"  # two chapters with the same title
    story = Story(title="Lorem Ipsum — a Birch mock-up")
    story.manuscript_html = write_manuscript(chapter_titles)

    places = [Place(name=name, description=paragraph(1, 3), details=paragraph(2, 5)) for name in (
        "Café Lorem", "Ipsum Station", "Dolor Bridge", "The Amet Library", "Consectetur Flat", "Elit Harbour",
        "Tempor Hills", "Magna Square")]
    places.append(Place(name="Empty place"))  # every field empty except the name
    story.places = places
    for index in (0, 2, 5):
        attach(story, places[index], picture(900, 600, index * 40))

    character_names = ("Anna Lorem", "Ben Ipsum", "Clara Dolor", "Dmitri Amet", "Eva Consectetur", "Felix Elit",
                       "Greta Tempor", "Hugo Magna", "Ines Aliqua", "Jonáš Veniam", "Kateřina Nostrud", "Leo")
    ages = ("34", "late fifties", "12", "", "around 40", "71", "19", "", "28", "unknown", "45", "6")
    births = ("12 May 1961", "the winter of the flood", "1999", "", "", "1920", "", "", "spring", "", "", "")
    characters = []
    for index, name in enumerate(character_names):
        character = Character(name=name, age=ages[index], birth_date=births[index],
                              birthplace_id=places[index % 6].id if index % 3 != 2 else None,
                              nature=paragraph(1, 2) if index % 4 != 3 else "", notes=paragraph(2, 6))
        characters.append(character)
    for caption, hue in (("in disguise", 20), ("as a child", 160), ("", 260)):  # one without a caption
        data, extension = picture(1200, 900, hue)
        name = f"{characters[0].id}-{hue}.{extension}"
        story.pictures[name] = data
        characters[0].gallery.append(GalleryPicture(picture=name, caption=caption))
    characters[1].gallery.append(GalleryPicture(picture=characters[1].picture, caption="the card picture, shared"))
    characters[0].aliases = ["Annie", "Miss Lorem"]
    characters[3].aliases = ["the Russian"]
    places[0].aliases = ["the café"]
    characters.append(Character())  # an unnamed character
    story.characters = characters
    for index in (0, 1, 4, 7):
        attach(story, characters[index], picture(1600, 1200, index * 30))
    attach(story, characters[2], picture(400, 400, 200, transparent=True))  # PNG with transparency
    for place in places[:6]:
        place.character_ids = [character.id for character in rng.sample(characters[:12], rng.randint(1, 4))]

    relationship_specs = (
        (0, 1, "friend", True), (0, 1, "rival", True), (1, 2, "parent", False), (1, 6, "parent", False),
        (2, 6, "sibling", True), (3, 0, "enemy", True), (4, 3, "mentor", False), (5, 4, "boss", False),
        (7, 8, "lover", True), (8, 9, "spouse", True), (9, 10, "colleague", True), (10, 0, "admirer", False),
        (11, 7, "", True), (6, 11, "keeps a secret from", False), (2, 3, "cousin", True),
    )
    story.relationships = [Relationship(characters[a].id, characters[b].id, kind, mutual, notes=sentence())
                           for a, b, kind, mutual in relationship_specs]
    # Hand-placed graph positions for some; the others get a free spot when the graph opens.
    story.document_settings[POSITIONS_SETTING] = {
        characters[index].id: [index % 4 * 220.0, index // 4 * 140.0] for index in range(8)}

    events = []
    for index in range(16):
        event = Event(title=title(2, 5), rough_time=rng.choice(("after the funeral", "spring 1962", "chapter 3",
                                                                "years before", "", "the same night")),
                      place_id=rng.choice(places[:8]).id if index % 5 else None,
                      character_ids=[character.id for character in rng.sample(characters[:12], rng.randint(0, 4))],
                      notes=paragraph(1, 5) if index % 6 else "", used=index % 3 == 0,
                      chapters=rng.sample(chapter_titles, rng.randint(0, 2)))
        events.append(event)
    events[3].chapters.append("Chapter 99: A Renamed Chapter")  # a link to a chapter that no longer exists
    events[4].chapters = ["Interlude"]
    story.events = events

    inspirations = []
    links = ("https://example.com/lorem", "example.org/ipsum", "/tmp/lorem-ipsum.txt", "", "", "", "", "")
    for index in range(8):
        inspiration = Inspiration(title=title(2, 4), notes=paragraph(1, 4),
                                  tags=rng.sample(["mood", "Prague", "winter", "dialogue", "plot twist", "colour"],
                                                  rng.randint(0, 3)),
                                  link=links[index])
        inspirations.append(inspiration)
    for index in (0, 3):
        attach(story, inspirations[index], picture(800, 800, 300 - index * 50))
    for owner, caption, hue in ((places[0], "at night", 220), (places[0], "from the river", 90),
                                (inspirations[0], "the tram, rain", 300)):
        data, extension = picture(1000, 700, hue)
        name = f"{owner.id}-{hue}.{extension}"
        story.pictures[name] = data
        owner.gallery.append(GalleryPicture(picture=name, caption=caption))
    inspirations[1].promoted_to = characters[11].id
    inspirations[2].promoted_to = places[7].id
    story.inspirations = inspirations

    story.timelines = build_timelines(events, characters, places)
    story.document_settings[VARIANT_SETTING] = story.timelines[0].id
    story.document_settings["spelling_language"] = "en_US"
    story.document_settings["zoom"] = 110
    story.document_settings["cursor_position"] = 2000
    return story


def build_timelines(events: list[Event], characters: list[Character], places: list[Place]) -> list[Timeline]:
    main = Timeline(name="Main", unit="day", start_date="1961-05-12")
    nodes = []
    start = 1.0
    for index, event in enumerate(events[:12]):
        length = rng.choice((0.5, 1, 1, 2, 3))
        node = TimelineNode(start=start, end=start + length, lane=index % 3, event_id=event.id,
                            character_ids=list(event.character_ids), place_id=event.place_id,
                            notes=sentence() if index % 2 else "")
        nodes.append(node)
        start += rng.choice((0.5, 1, 2))
    nodes.append(TimelineNode(title="Backstory: " + title(), start=-30, end=-25, lane=1, notes=paragraph(1, 2)))
    nodes.append(TimelineNode(title="A long storm", start=3, end=11, lane=4, place_id=places[6].id))
    nodes.append(TimelineNode(title="Hour-long talk", start=6.25, end=6.3, lane=5))
    main.nodes = nodes
    main.lane_names = ["Anna", "Ben", "", "Clara and the others", "Weather"]  # lane 2 unnamed
    main.edges = [TimelineEdge(nodes[index].id, nodes[index + 1].id, rng.choice(("", "", "leads to", "causes")))
                  for index in range(0, 11, 2)]
    main.edges.append(TimelineEdge(nodes[10].id, nodes[12].id, "remembers"))  # goes back in time

    flashback = main.duplicate("Flashback first")
    flashback.nodes[0].lane = 3
    flashback.nodes[2].start, flashback.nodes[2].end = 20, 22
    flashback.nodes = [node for node in flashback.nodes if node.title != "A long storm"]
    flashback.nodes.append(TimelineNode(title="Only in this variant", start=8, end=10, lane=6))

    years = Timeline(name="Generations", unit="year")
    years.nodes = [TimelineNode(title=f"{character.name or 'Unnamed'} is born", start=1900 + index * 7,
                                end=1901 + index * 7, lane=index % 4)
                   for index, character in enumerate(characters[:10])]
    years.edges = [TimelineEdge(years.nodes[0].id, years.nodes[3].id, "raises")]
    timelines = [main, flashback, years]
    for timeline in timelines:
        for node in timeline.nodes:  # like Birch: a box never covers another on its lane
            node.lane = free_lane(timeline, node, node.lane)
    return timelines


def main() -> None:
    application = QApplication.instance() or QApplication(sys.argv[:1])
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else OUTPUT
    output.parent.mkdir(parents=True, exist_ok=True)
    story = build_story()
    story.tags_to_groups()  # inspiration tags are themes (groups) since 1.11
    save_story(story, output)
    backup = output.with_name(output.name + ".bak")
    backup.unlink(missing_ok=True)  # save_story keeps the previous file; not wanted here
    plain = QTextDocument()
    plain.setHtml(story.manuscript_html)
    words = len(plain.toPlainText().split())
    print(f"Wrote {output} ({output.stat().st_size // 1024} KiB, about {words:,} words, "
          f"{len(story.characters)} characters, {len(story.places)} places, {len(story.events)} events, "
          f"{len(story.inspirations)} inspirations, {len(story.timelines)} timeline variants)")
    del application


if __name__ == "__main__":
    main()
