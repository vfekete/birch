"""Writes tests/mock-data/dracula.birch: Bram Stoker's Dracula (public domain) split into Birch's parts.

Run: uv run python scripts/make_dracula_story.py [pg345.txt] [output path]
Without a text file it downloads Project Gutenberg eBook #345. Gutenberg's licence header and
footer are left out: only the novel's public-domain text goes in.

- Manuscript: the 27 chapters, with the diaries, letters and telegrams as headings inside them.
- Every dated entry (“_3 May. Bistritz._--”) is an event: its date, narrator, chapter, place and
  the characters it mentions. The year isn't in the book; 1893 fits its weekdays and is used here.
- Timeline “As dated”: one lane per narrator, in days from 3 May 1893. “By place”: lanes by place.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from PySide6.QtGui import QTextCharFormat, QTextCursor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from birch.model import Character, Event, Inspiration, Place, Relationship, Timeline, TimelineEdge, TimelineNode  # noqa: E402,E501
from birch.model.story import Story  # noqa: E402
from birch.storage.birch_file import save_story  # noqa: E402
from birch.ui.editor.manuscript_editor import ManuscriptEditor, apply_paragraph_level, heading_char_format  # noqa: E402
from birch.ui.editor.ornaments import DIAMONDS  # noqa: E402
from birch.ui.graph.timeline_graph import free_lane  # noqa: E402
from birch.ui.timeline_view import VARIANT_SETTING  # noqa: E402

SOURCE_URL = "https://www.gutenberg.org/cache/epub/345/pg345.txt"
OUTPUT = Path(__file__).resolve().parent.parent / "tests" / "mock-data" / "dracula.birch"
YEAR = 1893
FIRST_DAY = date(YEAR, 5, 3)
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
DATE_PATTERN = re.compile(r"^“?_(\d{1,2})\s+(" + "|".join(MONTHS) + r")\b([^_]*)_")
CHAPTER_PATTERN = re.compile(r"^CHAPTER ([IVXL]+)\.?$")
SCENE_BREAK_PATTERN = re.compile(r"^\*(\s+\*)+$")
DOCUMENT_WORDS = ("letter", "telegram", "diary", "journal", "memorandum", "log", "cutting", "note", "report",
                  "phonograph", "continued", "account", "extract")

# --- the cast and the places (descriptions are short summaries written for this file) ------------


@dataclass
class Person:
    name: str
    keys: tuple[str, ...]  # words that mean this person is mentioned
    nature: str
    notes: str = ""
    age: str = ""
    birthplace: str = ""
    lane: int = -1  # narrators get a timeline lane


CAST = (
    Person("Jonathan Harker", ("Jonathan",), "Young English solicitor; methodical, keeps a shorthand journal; "
           "frightened but stubborn.", "Sent to Transylvania to settle the Count's purchase of Carfax.", lane=0),
    Person("Mina Murray", ("Mina", "Mrs. Harker", "Madam Mina"), "Assistant schoolmistress; practical, clever, "
           "learns shorthand and typewriting; gathers everyone's papers into one record.",
           "Engaged to, then married to, Jonathan.", lane=1),
    Person("Lucy Westenra", ("Lucy",), "Warm, lively, much admired; sleepwalks.", "Mina's closest friend.",
           lane=2),
    Person("John Seward", ("Seward",), "Doctor in charge of a lunatic asylum; keeps a phonograph diary.",
           "Proposes to Lucy; Van Helsing's former pupil.", age="29", lane=3),
    Person("Abraham Van Helsing", ("Van Helsing", "Professor"), "Dutch doctor, philosopher and scientist; "
           "open to what others won't believe.", birthplace="Amsterdam", lane=4),
    Person("Arthur Holmwood", ("Arthur", "Holmwood", "Godalming"), "Son of a lord, later Lord Godalming; "
           "Lucy's fiancé.", lane=5),
    Person("Quincey P. Morris", ("Quincey", "Morris"), "Texan adventurer, generous and brave.",
           "Proposes to Lucy, stays her friend.", birthplace="Texas", lane=6),
    Person("Count Dracula", ("Count", "Dracula"), "Ancient nobleman of Transylvania; buys houses in London.",
           birthplace="Transylvania"),
    Person("R. M. Renfield", ("Renfield",), "Patient in Seward's asylum; eats flies, spiders and birds; "
           "speaks of “the Master”."),
    Person("Mrs. Westenra", ("Mrs. Westenra",), "Lucy's mother; has a weak heart."),
    Person("Peter Hawkins", ("Hawkins",), "Jonathan's employer, an Exeter solicitor.", birthplace="Exeter"),
    Person("Mr. Swales", ("Swales",), "Very old Whitby sailor who talks with Mina and Lucy in the churchyard."),
    Person("Sister Agatha", ("Sister Agatha",), "Nun at the hospital in Buda-Pesth who nurses Jonathan."),
    Person("The three women", ("three women", "weird sisters"), "Three women Jonathan meets in the castle."),
)
OTHERS = "Others"  # newspapers, the ship's log, letters from minor characters
OTHERS_LANE = 7


@dataclass
class Site:
    name: str
    keys: tuple[str, ...]
    description: str
    found: int = 0  # how many entries mention it


SITES = (
    Site("Munich", ("Munich",), "Where Jonathan's journey east starts."),
    Site("Buda-Pesth", ("Buda-Pesth", "Buda Pesth", "Budapest"), "Where the West ends; later, the hospital."),
    Site("Klausenburgh", ("Klausenburgh",), "Overnight stop at the Hotel Royale."),
    Site("Bistritz", ("Bistritz",), "Town with the Golden Krone Hotel; the last before the Borgo Pass."),
    Site("Borgo Pass", ("Borgo Pass",), "Mountain pass where the Count's carriage waits."),
    Site("Castle Dracula", ("Castle", "castle"), "The Count's castle above a precipice in the Carpathians."),
    Site("Whitby", ("Whitby",), "Yorkshire harbour town with the ruined abbey and the churchyard on the cliff."),
    Site("Exeter", ("Exeter",), "Where Jonathan, Mina and Mr. Hawkins live."),
    Site("Hillingham", ("Hillingham",), "The Westenras' house near London."),
    Site("Purfleet asylum", ("asylum", "Purfleet"), "Dr. Seward's lunatic asylum, next to Carfax."),
    Site("Carfax", ("Carfax",), "Old estate at Purfleet with a chapel; the Count's first London house."),
    Site("Piccadilly", ("Piccadilly",), "The Count's house in the West End."),
    Site("Hampstead", ("Hampstead", "Kingstead"), "The heath and the churchyard with the Westenra tomb."),
    Site("Varna", ("Varna",), "Black Sea port where the hunters wait for a ship."),
    Site("Galatz", ("Galatz",), "Danube port where the box is unloaded."),
    Site("Amsterdam", ("Amsterdam",), "Van Helsing's home."),
    Site("Texas", ("Texas",), "Quincey's home."),
    Site("Transylvania", ("Transylvania",), "The land beyond the forest."),
    Site("London", ("London",), "The city the Count chooses."),
)

RELATIONSHIPS = (
    ("Jonathan Harker", "Mina Murray", "spouse", True, "Engaged at the start, married in Buda-Pesth."),
    ("Mina Murray", "Lucy Westenra", "best friend", True, "They write to each other and meet at Whitby."),
    ("Lucy Westenra", "Arthur Holmwood", "lover", True, "Engaged."),
    ("John Seward", "Lucy Westenra", "admirer", False, "Proposes; she refuses kindly."),
    ("Quincey P. Morris", "Lucy Westenra", "admirer", False, "Proposes; she refuses kindly."),
    ("John Seward", "Arthur Holmwood", "friend", True, ""),
    ("Quincey P. Morris", "Arthur Holmwood", "friend", True, ""),
    ("John Seward", "Quincey P. Morris", "friend", True, ""),
    ("Abraham Van Helsing", "John Seward", "mentor", False, "Seward was his pupil in Amsterdam."),
    ("Mrs. Westenra", "Lucy Westenra", "parent", False, ""),
    ("Peter Hawkins", "Jonathan Harker", "boss", False, "Sends him to Transylvania."),
    ("Count Dracula", "Jonathan Harker", "holds captive", False, ""),
    ("Count Dracula", "Lucy Westenra", "preys on", False, ""),
    ("Count Dracula", "Mina Murray", "preys on", False, ""),
    ("R. M. Renfield", "Count Dracula", "serves", False, "Calls him the Master."),
    ("John Seward", "R. M. Renfield", "doctor", False, ""),
    ("Abraham Van Helsing", "Count Dracula", "enemy", True, ""),
    ("The three women", "Jonathan Harker", "threaten", False, ""),
    ("Sister Agatha", "Jonathan Harker", "nurse", False, ""),
    ("Mr. Swales", "Mina Murray", "acquaintance", True, ""),
)

INSPIRATIONS = (
    ("Told in documents", "Diaries, letters, telegrams, a ship's log and newspaper cuttings, each from its "
     "writer's own knowledge. Could the boards show who knew what, when?", ["structure", "epistolary"], ""),
    ("Whitby Abbey", "The ruin above the town and the 199 steps to the churchyard.", ["place", "Yorkshire"],
     "https://en.wikipedia.org/wiki/Whitby_Abbey"),
    ("Vlad III", "The historical voivode the Count is said to descend from.", ["history"],
     "https://en.wikipedia.org/wiki/Vlad_the_Impaler"),
    ("New machines", "Shorthand, the typewriter, the phonograph, telegrams, trains: 1890s technology everywhere.",
     ["technology", "1890s"], ""),
    ("The Demeter's log", "The ship's last voyage told day by day by its captain.", ["structure", "sea"], ""),
)


# --- reading the text -----------------------------------------------------------------------

def download() -> str:
    folder = Path(tempfile.mkdtemp(prefix="dracula-"))
    target = folder / "pg345.txt"
    request = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "birch-test-fixture"})
    with urllib.request.urlopen(request, timeout=60) as response:
        target.write_bytes(response.read())
    return target.read_text(encoding="utf-8")


def novel_paragraphs(text: str) -> tuple[list[str], list[str], dict[str, str]]:
    """(preface paragraphs, novel paragraphs, chapter number -> title from the contents)."""
    lines = [line.rstrip() for line in text.replace("\r", "").split("\n")]
    contents = {}
    for line in lines:
        match = re.match(r"^CHAPTER ([IVXL]+)\. (.+)$", line.strip())
        if match:
            contents[match.group(1)] = match.group(2)
    starts = [index for index, line in enumerate(lines) if line.strip() == "CHAPTER I"]
    start = starts[-1]
    end = next(index for index, line in enumerate(lines) if line.strip() == "THE END")
    preface_start = next(index for index, line in enumerate(lines) if line.startswith("How these papers"))
    preface_end = next(index for index in range(preface_start, start) if lines[index].strip() == "DRACULA")
    return to_paragraphs(lines[preface_start:preface_end]), to_paragraphs(lines[start:end]), contents


def to_paragraphs(lines: list[str]) -> list[str]:
    paragraphs, current = [], []
    for line in lines + [""]:
        if line.strip():
            current.append(line.strip())
        elif current:
            paragraphs.append(" ".join(current).replace("--", "—"))
            current = []
    return paragraphs


def heading_text(text: str) -> str:
    """ALL CAPS headings in title case, keeping “Dr.” and possessives right."""
    words = []
    for word in text.strip(" .").split():
        lower = word.lower()
        words.append(lower if lower in ("of", "to", "from", "the", "by", "in", "and") and words else word.capitalize())
    result = " ".join(words).replace("’S", "’s")
    return re.sub(r"“(\w)", lambda match: "“" + match.group(1).upper(), result)


def is_document_heading(paragraph: str) -> bool:
    if paragraph.startswith("(") or not paragraph.startswith("_") or len(paragraph) > 140:
        return False
    if not re.fullmatch(r"_[^_]+_\.?", paragraph):
        return False
    return any(word in paragraph.lower() for word in DOCUMENT_WORDS)


def is_caps_heading(paragraph: str) -> bool:
    letters = [character for character in paragraph if character.isalpha()]
    return bool(letters) and len(paragraph) < 90 and paragraph == paragraph.upper() and not paragraph.startswith("“")


def person(name: str) -> Person:
    return next(item for item in CAST if item.name == name)


def narrator_of(heading: str, previous: str) -> str:
    lower = heading.lower()
    if any(word in lower for word in ("dailygraph", "gazette", "pall mall", "cutting", "demeter")):
        return OTHERS
    is_message = any(word in lower for word in ("letter", "telegram", "memorandum", "note"))
    sender = re.split(r"\bto\b", lower, maxsplit=1)[0] if is_message else lower
    sender = sender.replace("mrs. harker", "mina").replace("miss mina", "mina")
    if "harker’s journal" in sender and "jonathan" not in sender:
        return previous
    for item in CAST:
        if item.lane >= 0 and any(key.lower() in sender for key in item.keys + (item.name.split()[-1],)):
            return item.name
    return OTHERS if is_message else previous


@dataclass
class Entry:
    day: date
    extra: str
    narrator: str
    document: str
    chapter: str
    text: list[str] = field(default_factory=list)


# --- writing the manuscript ------------------------------------------------------------------

class Writer:
    """Types paragraphs into a real editor, so the manuscript is exactly what Birch saves."""

    def __init__(self) -> None:
        self.editor = ManuscriptEditor()
        self.fresh = True  # the current block is empty and can take the next paragraph

    def paragraph(self, text: str, level: int = 0) -> None:
        cursor = self.editor.textCursor()
        if not self.fresh:
            cursor.insertBlock()
        apply_paragraph_level(cursor, level)
        normal = heading_char_format(level)
        italic = QTextCharFormat(normal)
        italic.setFontItalic(True)
        for index, part in enumerate(text.split("_")):
            if part:
                cursor.insertText(part, italic if index % 2 else normal)
        self.editor.setTextCursor(cursor)
        self.fresh = False

    def chapter(self, title: str) -> None:
        self.editor.insert_chapter(title)
        self.fresh = True

    def scene_break(self) -> None:
        self.editor.insert_scene_break(DIAMONDS)
        self.fresh = True

    def html(self) -> str:
        self.editor.moveCursor(QTextCursor.MoveOperation.Start)
        return self.editor.toHtml()


def build_story(text: str) -> Story:
    preface, paragraphs, contents = novel_paragraphs(text)
    writer = Writer()
    for paragraph in preface:
        writer.paragraph(f"_{paragraph}_")
    entries: list[Entry] = []
    chapter_titles: list[str] = []
    chapter, document, narrator = "", "", "Jonathan Harker"
    for paragraph in paragraphs:
        chapter_match = CHAPTER_PATTERN.match(paragraph)
        if chapter_match:
            number = chapter_match.group(1)
            chapter = f"Chapter {number}: {contents.get(number, '')}".rstrip(": ")
            chapter_titles.append(chapter)
            writer.chapter(chapter)
            continue
        if SCENE_BREAK_PATTERN.match(paragraph):
            writer.scene_break()
            continue
        if is_caps_heading(paragraph) or is_document_heading(paragraph):
            document = heading_text(paragraph.strip("_. ")) if is_caps_heading(paragraph) else paragraph.strip("_. ")
            narrator = narrator_of(document, narrator)
            writer.paragraph(document, level=2)
            continue
        writer.paragraph(paragraph)
        date_match = DATE_PATTERN.match(paragraph)
        if date_match:
            day = date(YEAR, MONTHS.index(date_match.group(2)) + 1, int(date_match.group(1)))
            extra = date_match.group(3).strip(" .,")
            entries.append(Entry(day, extra, narrator, document, chapter, [paragraph]))
        elif entries and entries[-1].chapter == chapter:
            entries[-1].text.append(paragraph)

    story = Story(title="Dracula (Bram Stoker, 1897)", manuscript_html=writer.html())
    places = {site.name: Place(name=site.name, description=site.description, aliases=aliases(site.name, site.keys))
              for site in SITES}
    story.places = list(places.values())
    characters = {}
    for item in CAST:
        characters[item.name] = Character(name=item.name, age=item.age, nature=item.nature, notes=item.notes,
                                          birthplace_id=places[item.birthplace].id if item.birthplace else None,
                                          aliases=aliases(item.name, item.keys))
    story.characters = list(characters.values())
    story.relationships = [Relationship(characters[a].id, characters[b].id, kind, mutual, notes=notes)
                           for a, b, kind, mutual, notes in RELATIONSHIPS]

    story.events = [entry_event(entry, characters, places) for entry in entries]
    for event in story.events:
        for character_id in event.character_ids:
            for place in story.places:
                if place.id == event.place_id and character_id not in place.character_ids:
                    place.character_ids.append(character_id)

    inspirations = [Inspiration(title=title, notes=notes, tags=tags, link=link)
                    for title, notes, tags, link in INSPIRATIONS]
    inspirations[1].promoted_to = places["Whitby"].id
    story.inspirations = inspirations
    story.timelines = build_timelines(entries, story.events, story.places)
    story.document_settings[VARIANT_SETTING] = story.timelines[0].id
    story.document_settings["spelling_language"] = "en_GB"
    story.document_settings["source"] = f"Project Gutenberg eBook #345 ({SOURCE_URL}), public domain"
    return story


def aliases(name: str, keys: tuple[str, ...]) -> list[str]:
    """Search words that aren't already part of the name, as “Also called” (capitalised ones only)."""
    return [key for key in keys if key[0].isupper() and key not in name.split() and key != name]


def entry_event(entry: Entry, characters: dict[str, Character], places: dict[str, Place]) -> Event:
    body = " ".join(entry.text)
    mentioned = [item.name for item in CAST if any(key in body for key in item.keys)]
    if entry.narrator in characters and entry.narrator not in mentioned:
        mentioned.insert(0, entry.narrator)
    place = None
    for site in SITES:  # the place written in the entry's date line wins
        if any(key in entry.extra for key in site.keys):
            place = site.name
            break
    if place is None:
        counts = Counter({site.name: sum(body.count(key) for key in site.keys) for site in SITES})
        counts = +counts
        place = counts.most_common(1)[0][0] if counts else None
    when = f"{entry.day.day} {MONTHS[entry.day.month - 1]}"
    title = f"{when}{', ' + entry.extra if entry.extra else ''} — {entry.document or entry.narrator}"
    sentences = re.split(r"(?<=[.!?])\s+", body.split("—", 1)[-1].replace("_", ""))
    return Event(title=title, rough_time=f"{when} {YEAR}" + (f", {entry.extra}" if entry.extra else ""),
                 place_id=places[place].id if place else None,
                 character_ids=[characters[name].id for name in mentioned if name in characters],
                 notes=" ".join(sentences[:3])[:600], used=True, chapters=[entry.chapter])


def time_of(entry: Entry) -> tuple[float, float]:
    start = (entry.day - FIRST_DAY).days + 1
    later = any(word in entry.extra.lower() for word in ("evening", "night", "later", "midnight", "p. m."))
    return (start + 0.5, start + 1) if later else (start, start + (0.5 if entry.extra else 1))


def build_timelines(entries: list[Entry], events: list[Event], places: list[Place]) -> list[Timeline]:
    by_date = Timeline(name="As dated", unit="day", start_date=FIRST_DAY.isoformat())
    last_of_narrator: dict[str, tuple[TimelineNode, str]] = {}  # narrator -> (box, chapter)
    for entry, event in zip(entries, events):
        start, end = time_of(entry)
        narrator_lane = person(entry.narrator).lane if entry.narrator != OTHERS else OTHERS_LANE
        lane = narrator_lane * 2
        node = TimelineNode(start=start, end=end, lane=lane, event_id=event.id, place_id=event.place_id,
                            character_ids=list(event.character_ids))
        node.lane = free_lane(by_date, node, lane)
        by_date.nodes.append(node)
        previous, previous_chapter = last_of_narrator.get(entry.narrator, (None, ""))
        if previous is not None and previous.start <= node.start and previous_chapter == entry.chapter:
            by_date.edges.append(TimelineEdge(previous.id, node.id))  # the narrator's next entry
        last_of_narrator[entry.narrator] = (node, entry.chapter)

    for item in CAST:
        if item.lane >= 0:
            by_date.set_lane_name(item.lane * 2, item.name)
    by_date.set_lane_name(OTHERS_LANE * 2, "Newspapers, log, other letters")

    by_place = by_date.duplicate("By place")
    by_place.lane_names = []
    lanes = {place.id: index * 2 for index, place in enumerate(places)}
    for place in places:
        by_place.set_lane_name(lanes[place.id], place.name)
    by_place.set_lane_name(len(places) * 2, "No place")
    for node in sorted(by_place.nodes, key=lambda item: item.start):
        node.lane = -1  # out of the way while placing
    for node in sorted(by_place.nodes, key=lambda item: item.start):
        node.lane = free_lane(by_place, node, lanes.get(node.place_id, len(places) * 2))
    return [by_date, by_place]


def main() -> None:
    application = QApplication.instance() or QApplication(sys.argv[:1])
    text = Path(sys.argv[1]).read_text(encoding="utf-8") if len(sys.argv) > 1 else download()
    output = Path(sys.argv[2]) if len(sys.argv) > 2 else OUTPUT
    output.parent.mkdir(parents=True, exist_ok=True)
    story = build_story(text)
    story.tags_to_groups()  # inspiration tags are themes (groups) since 1.11
    save_story(story, output)
    output.with_name(output.name + ".bak").unlink(missing_ok=True)
    print(f"Wrote {output} ({output.stat().st_size // 1024} KiB): {len(story.characters)} characters, "
          f"{len(story.places)} places, {len(story.events)} dated entries as events, "
          f"{len(story.timelines[0].nodes)} timeline boxes, {len(story.timelines[0].edges)} arrows")
    del application


if __name__ == "__main__":
    main()
