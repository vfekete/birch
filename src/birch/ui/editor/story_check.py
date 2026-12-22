"""Story check panel: mentions in the current chapter, who knows what, first meetings, warnings."""

from __future__ import annotations

import re

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from birch.ui.tooltips import esc, kbd, prose, set_tip, tip
from birch.model.story import Story
from birch.model.timeline import Timeline
from birch.services import consistency
from birch.services.consistency import Analysis, Paragraph
from birch.ui.editor.chapters import is_chapter_heading
from birch.ui.graph.time_axis import time_label
from birch.ui.tasks import Task

REFRESH_DELAY_MS = 2000  # after the last edit, while the panel is open
ID_ROLE = Qt.ItemDataRole.UserRole
POSITION_ROLE = Qt.ItemDataRole.UserRole + 1
NOTE_ROLE = Qt.ItemDataRole.UserRole + 2
THIS_CHAPTER, KNOWS, MEETINGS, WARNINGS = range(4)
RULES = consistency.__doc__.split("Rules (also shown in the Story check panel):", 1)[1].strip()


def current_timeline(story: Story) -> Timeline:
    wanted = story.document_settings.get(consistency.VARIANT_SETTING)
    return next((item for item in story.timelines if item.id == wanted), story.timelines[0])


def manuscript_paragraphs(document: QTextDocument):
    """Paragraphs with their chapter index, read lazily (a step of the analysis reads a few hundred)."""
    chapter = -1
    block = document.begin()
    while block.isValid():
        if is_chapter_heading(block):
            chapter += 1
        elif block.text().strip():
            yield Paragraph(chapter, block.position(), block.text())
        block = block.next()


def double_clicked_list() -> QListWidget:
    widget = QListWidget()
    widget.setWordWrap(True)
    widget.setAlternatingRowColors(True)
    return widget


class StoryCheckPanel(QWidget):
    open_requested = Signal(str)  # an entity id
    note_requested = Signal(str)  # a note id
    jump_requested = Signal(int)  # a manuscript position
    status_changed = Signal(str)  # the summary the window shows in its status bar

    def __init__(self, document: QTextDocument, chapter_titles: Callable[[], list[str]],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.document = document
        self.chapter_titles = chapter_titles
        self.story = Story()
        self.analysis = Analysis()
        self.chapter = -1
        self.note_places: Callable[[], dict[str, tuple[int, int]]] = lambda: {}
        self._task: Task | None = None
        self._outdated = True
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(REFRESH_DELAY_MS)
        self._refresh_timer.timeout.connect(self.refresh)
        document.contentsChanged.connect(self.mark_outdated)

        self.refresh_button = QPushButton("Check again")
        rules = [item.replace("\n", " ") for item in re.split(r"\n- |^- ", RULES) if item.strip()]
        self.refresh_button.setToolTip(tip("Check again", "Looks at the whole story again.",
                                           "<br><b>How Birch checks</b> <i>(no AI, nothing leaves the computer)</i>:",
                                           *(prose("• " + " ".join(item.split())) for item in rules)))
        self.refresh_button.clicked.connect(self.refresh)
        self.status_text = ""

        self.chapter_label = QLabel()
        self.chapter_label.setWordWrap(True)
        self.mentions_list = double_clicked_list()
        set_tip(self.mentions_list, "Mentioned here", "Characters and places named in this chapter.",
                f"{kbd('Double-click')} to open the card")
        self.notes_list = double_clicked_list()
        set_tip(self.notes_list, "Notes", "Notes on passages of this chapter.", f"{kbd('Double-click')} to open one")
        self.told_list = double_clicked_list()
        set_tip(self.told_list, "Told here", "Events linked to this chapter.", f"{kbd('Double-click')} to open one")
        chapter_page = QWidget()
        chapter_layout = QVBoxLayout(chapter_page)
        chapter_layout.addWidget(self.chapter_label)
        chapter_layout.addWidget(QLabel("Mentioned here"))
        chapter_layout.addWidget(self.mentions_list, 2)
        chapter_layout.addWidget(QLabel("Notes here"))
        chapter_layout.addWidget(self.notes_list, 1)
        chapter_layout.addWidget(QLabel("Events this chapter tells"))
        chapter_layout.addWidget(self.told_list, 1)

        self.knower_combo = QComboBox()
        self.knower_combo.currentIndexChanged.connect(self.show_knowledge)
        self.knows_label = QLabel()
        self.knows_label.setWordWrap(True)
        self.knows_list = double_clicked_list()
        knows_page = QWidget()
        knows_layout = QVBoxLayout(knows_page)
        knows_layout.addWidget(self.knower_combo)
        knows_layout.addWidget(self.knows_label)
        knows_layout.addWidget(self.knows_list, 1)

        self.first_combo, self.second_combo = QComboBox(), QComboBox()
        for combo in (self.first_combo, self.second_combo):
            combo.currentIndexChanged.connect(self.show_meeting)
        self.meeting_label = QLabel()
        self.meeting_label.setWordWrap(True)
        self.meeting_label.setTextFormat(Qt.TextFormat.RichText)
        self.meeting_label.linkActivated.connect(self.open_requested)
        meetings_page = QWidget()
        meetings_layout = QVBoxLayout(meetings_page)
        meetings_layout.addWidget(QLabel("When did they first meet?"))
        meetings_layout.addWidget(self.first_combo)
        meetings_layout.addWidget(self.second_combo)
        meetings_layout.addWidget(self.meeting_label)
        meetings_layout.addStretch()

        self.warnings_list = double_clicked_list()
        set_tip(self.warnings_list, "Warnings", "What may not add up in the story.",
                f"{kbd('Double-click')} to go to the paragraph or open the event")
        warnings_page = QWidget()
        warnings_layout = QVBoxLayout(warnings_page)
        warnings_layout.addWidget(self.warnings_list)

        self.tabs = QTabWidget()
        self.tabs.addTab(chapter_page, "Chapter")
        self.tabs.addTab(knows_page, "Knows")
        self.tabs.addTab(meetings_page, "Meetings")
        self.tabs.addTab(warnings_page, "Warnings")
        for widget in (self.mentions_list, self.notes_list, self.told_list, self.knows_list, self.warnings_list):
            widget.itemDoubleClicked.connect(self._item_activated)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self.tabs, 1)
        footer = QHBoxLayout()
        footer.addStretch()
        footer.addWidget(self.refresh_button)
        layout.addLayout(footer)
        self.setMinimumWidth(260)

    # --- inputs ------------------------------------------------------------------------------

    @property
    def timeline(self) -> Timeline:
        return current_timeline(self.story)

    def set_story(self, story: Story) -> None:
        self.story = story
        self.mark_outdated()

    def mark_outdated(self) -> None:
        """The text or the boards changed; checked again soon if the panel is open."""
        self._outdated = True
        if self.isVisible():
            self._refresh_timer.start()

    def set_chapter(self, index: int) -> None:
        if index != self.chapter:
            self.chapter = index
            self.show_chapter()
            self.show_knowledge()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._outdated:
            self.refresh()

    # --- checking ------------------------------------------------------------------------------

    def refresh(self) -> None:
        if self._task is not None and self._task.running:
            self._task.cancel()
        self._refresh_timer.stop()
        self._outdated = False
        timeline = self.timeline
        steps = consistency.analyse(self.story, timeline, self.chapter_titles(),
                                    manuscript_paragraphs(self.document),
                                    time_label=lambda time: time_label(timeline, time),
                                    note_places=self.note_places())
        self._set_status("Checking…")
        self.refresh_button.setEnabled(False)
        self._task = Task(steps, self)
        self._task.finished.connect(self._checked)
        self._task.start()

    def run_to_end(self) -> None:
        if self._task is not None and self._task.running:
            self._task.run_to_end()

    def _checked(self, analysis: Analysis) -> None:
        self.analysis = analysis
        count = len(analysis.warnings)
        chapters = len(self.chapter_titles())
        self.refresh_button.setEnabled(True)
        self._set_status(f"{chapters} {'chapter' if chapters == 1 else 'chapters'} on “{self.timeline.name}”: "
                         f"{count} {'warning' if count == 1 else 'warnings'}")
        self.tabs.setTabText(WARNINGS, f"Warnings ({count})" if count else "Warnings")
        self._fill_people()
        self.show_chapter()
        self.show_knowledge()
        self.show_meeting()
        self.warnings_list.clear()
        for warning in analysis.warnings:
            item = QListWidgetItem(warning.message)
            item.setData(ID_ROLE, warning.entity_id)
            item.setData(POSITION_ROLE, warning.position)
            self.warnings_list.addItem(item)
        if not analysis.warnings:
            self.warnings_list.addItem(self._quiet_item("Nothing found."))

    def _set_status(self, text: str) -> None:
        self.status_text = text
        self.status_changed.emit(text)

    # --- showing --------------------------------------------------------------------------------

    def chapter_time(self) -> float | None:
        times = consistency.chapter_times(self.story, self.timeline, self.chapter_titles())
        return times[self.chapter] if 0 <= self.chapter < len(times) else None

    def show_chapter(self) -> None:
        titles = self.chapter_titles()
        self.mentions_list.clear()
        self.notes_list.clear()
        self.told_list.clear()
        if not 0 <= self.chapter < len(titles):
            self.chapter_label.setText("Put the cursor in a chapter.")
            return
        time = self.chapter_time()
        when = f" · story time: {time_label(self.timeline, time)}" if time is not None else ""
        self.chapter_label.setText(f"<b>{titles[self.chapter]}</b>{when}")
        counts = self.analysis.mentions[self.chapter] if self.chapter < len(self.analysis.mentions) else {}
        for entity_id, count in sorted(counts.items(), key=lambda item: -item[1]):
            key, entity = self.story.find(entity_id)
            if entity is None:
                continue
            kind = "character" if key == "characters" else "place"
            item = QListWidgetItem(f"{entity.name or 'Unnamed'}  ·  {kind}, {count}×")
            item.setData(ID_ROLE, entity_id)
            self.mentions_list.addItem(item)
        if not self.mentions_list.count():
            self.mentions_list.addItem(self._quiet_item("No character or place names found."))
        places = self.note_places()
        for note in sorted(self.story.notes, key=lambda item: places.get(item.id, (0, item.start))[1]):
            if places.get(note.id, (-2, 0))[0] == self.chapter:
                item = QListWidgetItem(f"{note.title or 'Untitled note'}{'  ✓' if note.check else ''}")
                item.setData(NOTE_ROLE, note.id)
                item.setToolTip(tip(esc(note.title or "Untitled note"),
                                    prose(note.text) if note.text.strip() else "<i>No text yet.</i>",
                                    f"{kbd('Double-click')} to open it"))
                self.notes_list.addItem(item)
        if not self.notes_list.count():
            self.notes_list.addItem(self._quiet_item("None (select text → Add note)."))
        times = consistency.event_times(self.timeline)
        for event in self.story.events:
            if titles[self.chapter] in event.chapters:
                when = f"{time_label(self.timeline, times[event.id])} — " if event.id in times else ""
                item = QListWidgetItem(f"{when}{event.title or 'Untitled'}")
                item.setData(ID_ROLE, event.id)
                self.told_list.addItem(item)
        if not self.told_list.count():
            self.told_list.addItem(self._quiet_item("None linked (Events board or Timeline → Chapters)."))

    def _fill_people(self) -> None:
        people = sorted(self.story.characters, key=lambda item: item.name.casefold())
        for combo in (self.knower_combo, self.first_combo, self.second_combo):
            current = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for character in people:
                combo.addItem(character.name or "Unnamed", character.id)
            index = combo.findData(current)
            combo.setCurrentIndex(index if index >= 0 else (1 if combo is self.second_combo and len(people) > 1 else 0))
            combo.blockSignals(False)
        self.knower_combo.setEnabled(bool(people))
        for combo in (self.first_combo, self.second_combo):
            combo.setEnabled(len(people) > 1)

    def show_knowledge(self) -> None:
        self.knows_list.clear()
        character_id = self.knower_combo.currentData()
        if character_id is None:
            self.knows_label.setText("No characters yet.")
            return
        titles = self.chapter_titles()
        time = self.chapter_time()
        name = self.knower_combo.currentText()
        if 0 <= self.chapter < len(titles) and time is not None:
            self.knows_label.setText(f"At {titles[self.chapter]} ({time_label(self.timeline, time)}), {name} "
                                     "has been part of:")
            known = consistency.knowledge(self.story, self.timeline, character_id, time)
        else:
            self.knows_label.setText(f"This chapter has no story time yet (link its events). Everything {name} "
                                     "is part of on the timeline:")
            known = consistency.knowledge(self.story, self.timeline, character_id, None)
        for event, event_time in known:
            item = QListWidgetItem(f"{time_label(self.timeline, event_time)} — {event.title or 'Untitled'}")
            item.setData(ID_ROLE, event.id)
            self.knows_list.addItem(item)
        if not known:
            self.knows_list.addItem(self._quiet_item("Nothing on the timeline yet."))

    def show_meeting(self) -> None:
        first, second = self.first_combo.currentData(), self.second_combo.currentData()
        if first is None or second is None or first == second:
            self.meeting_label.setText("Pick two characters.")
            return
        meeting = consistency.first_meeting(self.story, self.timeline, first, second)
        names = f"{self.first_combo.currentText()} and {self.second_combo.currentText()}"
        if meeting is None:
            self.meeting_label.setText(f"No event or timeline box has both {names}.")
            return
        title = meeting.title or "Untitled"
        link = f'<a href="{meeting.event.id}">{title}</a>' if meeting.event is not None else title
        when = f" on {time_label(self.timeline, meeting.time)}" if meeting.time is not None else \
            " (not on the timeline yet)"
        told = list(meeting.event.chapters) if meeting.event else []
        told_text = f"<br>Told in: {', '.join(told)}" if told else ""
        self.meeting_label.setText(f"{names} first meet in “{link}”{when}.{told_text}")

    def _quiet_item(self, text: str) -> QListWidgetItem:
        item = QListWidgetItem(text)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        return item

    def _item_activated(self, item: QListWidgetItem) -> None:
        if item.data(NOTE_ROLE):
            self.note_requested.emit(item.data(NOTE_ROLE))
            return
        position = item.data(POSITION_ROLE)
        if position is not None:
            self.jump_requested.emit(position)
        elif item.data(ID_ROLE):
            self.open_requested.emit(item.data(ID_ROLE))
