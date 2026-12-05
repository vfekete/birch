"""Story checks: rule-based, offline, no AI. Who is mentioned where, who met whom when, who knows what.

Rules (also shown in the Story check panel):
- A mention is a character's or place's name, an alias, or a distinctive part of a character's
  name (“Harker”), as a whole word with the same capitals. The longest match wins, so an alias
  such as “Mrs. Harker” isn't counted as Jonathan Harker.
- An event's time is the earliest start of its boxes on the timeline variant being used.
- A chapter's story time is the latest time of the events linked to it; a chapter without
  linked events keeps the time of the chapter before it.
- Two characters first meet in the earliest event (or box) that has both of them.
- At a chapter, a character knows the events they take part in up to that chapter's story time.
- A note ticked “Check in the Story check” that links two or more characters: they should have met
  by the story time of the note's chapter. A ticked note without such a rule is listed as a reminder.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Generator, Iterable
from dataclasses import dataclass, field

from birch.model.entities import Event
from birch.model.story import Story
from birch.model.timeline import Timeline

VARIANT_SETTING = "timeline_variant"  # document setting: id of the timeline variant in use
NAME_PART_MIN_LENGTH = 3
NOT_NAME_PARTS = {"mr", "mrs", "miss", "ms", "dr", "sir", "lord", "lady", "the", "van", "von", "de", "da", "del",
                  "la", "le", "of", "hon", "st", "jr", "sr"}
STEP_PARAGRAPHS = 200  # paragraphs scanned per step of the analysis

TOGETHER_TOO_EARLY = "together-too-early"
MISSING_CHAPTER = "missing-chapter"
USED_WITHOUT_CHAPTER = "used-without-chapter"
BACKWARDS_ARROW = "backwards-arrow"
NOTE_NOT_MET = "note-not-met"
NOTE_REMINDER = "note-reminder"


@dataclass(frozen=True)
class Paragraph:
    chapter: int  # index of the chapter it's in; -1 before the first chapter
    position: int  # where it starts in the manuscript
    text: str


@dataclass(frozen=True)
class Mention:
    entity_id: str
    start: int  # in the paragraph's text
    end: int


@dataclass(frozen=True)
class Warning:
    kind: str
    message: str
    chapter: int | None = None
    position: int | None = None  # in the manuscript, for jumping there
    entity_id: str | None = None  # an event, character, … to open


@dataclass
class Analysis:
    mentions: list[Counter] = field(default_factory=list)  # per chapter: entity id -> mentions
    before_first_chapter: Counter = field(default_factory=Counter)
    warnings: list[Warning] = field(default_factory=list)


# --- names --------------------------------------------------------------------------------

def name_parts(name: str) -> list[str]:
    parts = []
    for word in name.split():
        word = word.strip(".,;:’'\"“”()")
        if len(word) >= NAME_PART_MIN_LENGTH and word[0].isupper() and word.lower() not in NOT_NAME_PARTS:
            parts.append(word)
    return parts


def names_of(story: Story) -> dict[str, str]:
    """Text to look for -> entity id. Name parts shared by two characters are left out."""
    names: dict[str, str] = {}
    part_owners: dict[str, set[str]] = {}
    for character in story.characters:
        for part in name_parts(character.name):
            part_owners.setdefault(part, set()).add(character.id)
    full_names = set()
    for entity in [*story.characters, *story.places]:
        for text in [entity.name, *entity.aliases]:
            text = " ".join(text.split())
            if text:
                names[text] = entity.id
                full_names.add(text)
    for part, owners in part_owners.items():
        if len(owners) == 1 and part not in full_names:
            names.setdefault(part, next(iter(owners)))
    return names


def mention_pattern(names: Iterable[str]) -> re.Pattern | None:
    ordered = sorted(set(names), key=len, reverse=True)  # the longest match wins
    if not ordered:
        return None
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(name) for name in ordered) + r")(?!\w)")


def find_mentions(text: str, pattern: re.Pattern | None, names: dict[str, str]) -> list[Mention]:
    if pattern is None:
        return []
    return [Mention(names[match.group(0)], match.start(), match.end()) for match in pattern.finditer(text)]


def mention_at(text: str, offset: int, story: Story) -> str | None:
    """The entity whose name covers offset in text (for “Open card” on a word)."""
    names = names_of(story)
    for mention in find_mentions(text, mention_pattern(names), names):
        if mention.start <= offset <= mention.end:
            return mention.entity_id
    return None


# --- time -----------------------------------------------------------------------------------

def event_times(timeline: Timeline) -> dict[str, float]:
    times: dict[str, float] = {}
    for node in timeline.nodes:
        if node.event_id and node.timed:
            times[node.event_id] = min(times.get(node.event_id, node.start), node.start)
    return times


def chapter_times(story: Story, timeline: Timeline, titles: list[str]) -> list[float | None]:
    """Story time of each chapter (see the module's rules)."""
    times = event_times(timeline)
    result: list[float | None] = []
    previous = None
    for title in titles:
        own = [times[event.id] for event in story.events if title in event.chapters and event.id in times]
        previous = max(own) if own else previous
        result.append(previous)
    return result


@dataclass(frozen=True)
class Meeting:
    title: str
    time: float | None
    event: Event | None  # None when only a timeline box has both


def first_meeting(story: Story, timeline: Timeline, first: str, second: str) -> Meeting | None:
    times = event_times(timeline)
    meetings = [Meeting(event.title, times.get(event.id), event) for event in story.events
                if first in event.character_ids and second in event.character_ids]
    for node in timeline.nodes:
        if first in node.character_ids and second in node.character_ids:
            event = story.event(node.event_id)
            meetings.append(Meeting(node.title or (event.title if event else ""),
                                    node.start if node.timed else None, event))
    timed = [meeting for meeting in meetings if meeting.time is not None]
    if timed:
        return min(timed, key=lambda meeting: meeting.time)
    return meetings[0] if meetings else None


def knowledge(story: Story, timeline: Timeline, character_id: str, until: float | None) -> list[tuple[Event, float]]:
    """Events the character takes part in, up to a time (all timed ones for None), in time order."""
    times = event_times(timeline)
    known = [(event, times[event.id]) for event in story.events
             if character_id in event.character_ids and event.id in times
             and (until is None or times[event.id] <= until)]
    return sorted(known, key=lambda item: item[1])


# --- the analysis ---------------------------------------------------------------------------

def analyse(story: Story, timeline: Timeline, titles: list[str], paragraphs: Iterable[Paragraph],
            time_label=str, note_places: dict[str, tuple[int, int]] | None = None,
            ) -> Generator[tuple[int, int] | None, None, Analysis]:
    """Steps for a Task; returns the Analysis. paragraphs may be a lazy generator.
    note_places: note id -> (chapter index, position) where its passage is now."""
    names = names_of(story)
    pattern = mention_pattern(names)
    characters = {character.id: character for character in story.characters}
    times = chapter_times(story, timeline, titles)
    analysis = Analysis(mentions=[Counter() for _ in titles])
    meetings: dict[frozenset, Meeting | None] = {}
    reported: set[tuple[int, frozenset]] = set()
    for count, paragraph in enumerate(paragraphs, start=1):
        found = find_mentions(paragraph.text, pattern, names)
        counter = analysis.mentions[paragraph.chapter] if 0 <= paragraph.chapter < len(titles) \
            else analysis.before_first_chapter
        counter.update(mention.entity_id for mention in found)
        people = sorted({mention.entity_id for mention in found if mention.entity_id in characters})
        chapter_time = times[paragraph.chapter] if 0 <= paragraph.chapter < len(times) else None
        if chapter_time is not None and len(people) > 1:
            for index, first in enumerate(people):
                for second in people[index + 1:]:
                    pair = frozenset((first, second))
                    if pair not in meetings:
                        meetings[pair] = first_meeting(story, timeline, first, second)
                    meeting = meetings[pair]
                    if (meeting is not None and meeting.time is not None and meeting.time > chapter_time
                            and (paragraph.chapter, pair) not in reported):
                        reported.add((paragraph.chapter, pair))
                        names_text = f"{characters[first].name} and {characters[second].name}"
                        analysis.warnings.append(Warning(
                            TOGETHER_TOO_EARLY,
                            f"{titles[paragraph.chapter]} names {names_text} together "
                            f"({time_label(chapter_time)}), but they first meet later: "
                            f"“{meeting.title}” ({time_label(meeting.time)}).",
                            paragraph.chapter, paragraph.position))
        if count % STEP_PARAGRAPHS == 0:
            yield (paragraph.position, 0)
    analysis.warnings.extend(note_warnings(story, timeline, titles, note_places or {}, time_label))
    analysis.warnings.extend(story_warnings(story, timeline, titles, time_label))
    return analysis


def note_warnings(story: Story, timeline: Timeline, titles: list[str], note_places: dict[str, tuple[int, int]],
                  time_label=str) -> list[Warning]:
    """Ticked notes: linked characters that haven't met by the note's chapter, or a reminder."""
    warnings = []
    times = chapter_times(story, timeline, titles)
    characters = {character.id: character for character in story.characters}
    for note in story.notes:
        if not note.check:
            continue
        chapter, position = note_places.get(note.id, (-1, note.start))
        where = titles[chapter] if 0 <= chapter < len(titles) else "before the first chapter"
        name = note.title or "Untitled note"
        people = [character_id for character_id in note.character_ids if character_id in characters]
        if len(people) < 2:
            excerpt = " ".join(note.text.split())[:120]
            warnings.append(Warning(NOTE_REMINDER, f"Note “{name}” ({where}): {excerpt or 'to check'}",
                                    chapter if chapter >= 0 else None, position))
            continue
        chapter_time = times[chapter] if 0 <= chapter < len(times) else None
        for index, first in enumerate(people):
            for second in people[index + 1:]:
                meeting = first_meeting(story, timeline, first, second)
                pair = f"{characters[first].name} and {characters[second].name}"
                if meeting is None:
                    problem = "but no event or timeline box has both of them yet"
                elif chapter_time is not None and meeting.time is not None and meeting.time > chapter_time:
                    problem = (f"but they first meet later: “{meeting.title}” ({time_label(meeting.time)}, "
                               f"this chapter is at {time_label(chapter_time)})")
                else:
                    continue
                warnings.append(Warning(NOTE_NOT_MET, f"Note “{name}” ({where}): {pair} should know each other "
                                        f"by now, {problem}.", chapter if chapter >= 0 else None, position))
    return warnings


def story_warnings(story: Story, timeline: Timeline, titles: list[str], time_label=str) -> list[Warning]:
    """Warnings that need no manuscript text."""
    warnings = []
    known = set(titles)
    for event in story.events:
        for title in event.chapters:
            if title not in known:
                warnings.append(Warning(MISSING_CHAPTER, f"“{event.title or 'Untitled'}” is linked to “{title}”, "
                                        "but no chapter has that title (renamed?).", entity_id=event.id))
        if event.used and not any(title in known for title in event.chapters):
            warnings.append(Warning(USED_WITHOUT_CHAPTER, f"“{event.title or 'Untitled'}” is marked as used, "
                                    "but no chapter is linked to it.", entity_id=event.id))
    for edge in timeline.edges:
        source, target = timeline.node(edge.from_id), timeline.node(edge.to_id)
        if source is not None and target is not None and source.timed and target.timed \
                and target.start < source.start:
            def title(node):
                event = story.event(node.event_id)
                return node.title or (event.title if event else "") or "Untitled"
            warnings.append(Warning(BACKWARDS_ARROW, f"On “{timeline.name}”, “{title(source)}” "
                                    f"({time_label(source.start)}) leads to “{title(target)}”, which starts "
                                    f"earlier ({time_label(target.start)}).",
                                    entity_id=target.event_id))
    return warnings
