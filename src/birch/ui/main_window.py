"""Main window: section navigation on the left, the section's view in the centre."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QLocale, Qt, QTime, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QColor, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QStackedWidget,
    QWidget,
)

from birch import APP_AUTHOR, APP_NAME, __version__
from birch.document import StoryDocument
from birch.export import FORMATS, ExportError, format_by_key, with_extension
from birch.export.process import ExportProcess
from birch.export.writers import check_writable
from birch.ui.boards.characters_view import CharactersView
from birch.ui.boards.groups import style_of
from birch.ui.boards.events_board import EventsBoard
from birch.ui.boards.inspirations_board import InspirationsBoard
from birch.ui.boards.objects_board import ObjectsBoard
from birch.ui.boards.places_board import PlacesBoard
from birch.ui.boards.technology_board import TechnologyBoard
from birch.ui.timeline_view import TimelineView
from birch.model.story import Story
from birch.ui.editor.chapters_view import ChaptersView
from birch.ui.editor.story_check import current_timeline
from birch.ui.editor.pages import PAGE_FORMAT_SETTING, PAGE_FORMATS, page_format
from birch.storage.birch_file import FILE_EXTENSION, BirchFileError
from birch.settings import THEME_DARK, THEME_LIGHT, THEME_SYSTEM, Settings
from birch.ui.settings_dialog import SettingsDialog
from birch.ui.shortcuts_dialog import ShortcutsDialog
from birch.services.dictionaries import LANGUAGES, DictionaryDownload, Language, language
from birch.services.translate import MYMEMORY, SERVICE_HOSTS, Translator
from birch.ui.tasks import Waiter
from birch.ui.translate_popup import TranslationPopup
from birch.ui.tooltips import esc, kbd, note, set_tip, show_menu_tips
from birch.ui.theme import THEME_LABELS, apply_theme, is_dark

SECTION_LIST_SIDE_PADDING = 10
FILE_FILTER = f"Birch stories (*{FILE_EXTENSION})"
CURSOR_SETTING = "cursor_position"
ZOOM_SETTING = "zoom"
SPELLING_SETTING = "spelling_language"
PRIMARY_LANGUAGE_SETTING = "primary_language"


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    description: str
    planned_version: str


SECTIONS = (
    Section("chapters", "Chapters", "The manuscript: chapters, search, minimap.", "0.3.0"),
    Section("characters", "Characters", "Who they are and how they relate to each other.", "0.7.0"),
    Section("places", "Places", "Descriptions and the little details of every location.", "0.8.0"),
    Section("technologies", "Technology", "Ideas for devices, machines and inventions, used or not.", "1.5.0"),
    Section("objects", "Objects", "Special things — a sword, a pistol, a locket — used or not.", "1.6.0"),
    Section("events", "Events", "Ideas tied to 'some time during the story'.", "0.8.0"),
    Section("inspirations", "Inspirations", "Seemingly unrelated ideas to turn into story later.", "0.8.0"),
    Section("timeline", "Timeline", "What happens when and leads to what, in several variants.", "0.9.0"),
)


def plural(count: int, word: str, words: str = "") -> str:
    return f"{QLocale().toString(count)} {word if count == 1 else words or word + 's'}"


def section_status(key: str, story: Story) -> str:
    """One line about a board's contents (and its groups), for the status bar."""
    text = _contents_status(key, story)
    groups = story.groups_of_kind(key)
    if groups:
        style = style_of(key)
        text += f" · {plural(len(groups), style.noun, style.plural)}"
    return text


def _contents_status(key: str, story: Story) -> str:
    if key == "characters":
        return f"{plural(len(story.characters), 'character')} · {plural(len(story.relationships), 'relationship')}"
    if key == "places":
        return plural(len(story.places), "place")
    if key == "technologies":
        return plural(len(story.technologies), "technology", "technologies")
    if key == "objects":
        return plural(len(story.objects), "object")
    if key == "events":
        timed = {node.event_id for timeline in story.timelines for node in timeline.nodes}
        on_timeline = sum(1 for event in story.events if event.id in timed)
        untold = sum(1 for event in story.events if not event.chapters)
        text = plural(len(story.events), "event")
        if story.events:
            text += f" · {on_timeline} on the timeline · {untold} told in no chapter"
        return text
    if key == "timeline":
        timeline = current_timeline(story)
        lanes = len({node.lane for node in timeline.children(None)})
        variants = f" (1 of {len(story.timelines)} variants)" if len(story.timelines) > 1 else ""
        return (f"“{timeline.name}”{variants} · {plural(len(timeline.nodes), 'box', 'boxes')} on "
                f"{plural(lanes, 'lane')} · {plural(len(timeline.edges), 'link')} · in {timeline.unit}s")
    if key == "inspirations":
        promoted = sum(1 for item in story.inspirations if item.promoted_to)
        text = plural(len(story.inspirations), "inspiration")
        return f"{text} · {promoted} turned into story" if promoted else text
    return ""


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, document: StoryDocument | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.document = document or StoryDocument(self)
        self.resize(1200, 800)

        self.boards: dict[str, QWidget] = {}  # section key (= the story's list name) -> board
        self.section_list = QListWidget()
        self.section_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._style_section_list()
        self.section_stack = QStackedWidget()
        for section in SECTIONS:
            item = QListWidgetItem(section.title)
            item.setData(Qt.ItemDataRole.UserRole, section.key)
            self.section_list.addItem(item)
            self.section_stack.addWidget(self._create_view(section))
        self.section_list.currentRowChanged.connect(self._show_section)

        self.splitter = QSplitter()
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.section_list)
        self.splitter.addWidget(self.section_stack)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.setCentralWidget(self.splitter)

        self._create_menus()
        self.section_list.setCurrentRow(0)
        # Sections, left to right: what the current view is about (hidden while a message shows),
        # then read-only, spelling language (Chapters only), pages and words of the whole story.
        self.context_label = self._status_segment(first=True)
        self.statusBar().addWidget(self.context_label, 1)
        self.chapters_view.status_changed.connect(self._chapters_status_changed)
        self.read_only_label = self._status_segment("<b>Read-only</b>")
        set_tip(self.read_only_label, "Read-only", f"{kbd('File → Read-only')} to edit again;",
                f"{kbd('Save As')} makes an editable copy.")
        self.read_only_label.hide()
        self.statusBar().addPermanentWidget(self.read_only_label)
        self.spelling_label = self._status_segment()
        self.statusBar().addPermanentWidget(self.spelling_label)
        self.chapters_view.spelling.status_changed.connect(self._show_spelling)
        self.page_count_label = self._status_segment()
        self.statusBar().addPermanentWidget(self.page_count_label)
        self.word_count_label = self._status_segment()
        self.statusBar().addPermanentWidget(self.word_count_label)
        self.chapters_view.word_count_changed.connect(self._show_word_count)
        self.chapters_view.page_count_changed.connect(self._show_page_count)
        self.chapters_view.refresh_chapters()

        self._loading_story = False
        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self.autosave)
        self._connect_document()

        settings.changed.connect(self.apply_settings)
        self.apply_settings()
        self._restore_window()
        self.fit_section_list()
        self._load_story_into_views()
        self._update_title()

        application = QApplication.instance()
        if application is not None:
            application.styleHints().colorSchemeChanged.connect(self._system_scheme_changed)

    def _style_section_list(self) -> None:
        # Re-set after every theme change: style sheets don't follow palette changes on their own.
        self.section_list.setStyleSheet(
            f"QListWidget::item {{ padding: 6px {SECTION_LIST_SIDE_PADDING}px; }}"
        )
        palette = QApplication.palette()
        text, window = palette.color(QPalette.ColorRole.WindowText), palette.color(QPalette.ColorRole.Window)
        line = QColor(*(round(0.3 * a + 0.7 * b) for a, b in zip(text.getRgb()[:3], window.getRgb()[:3])))
        self.statusBar().setStyleSheet(
            "QStatusBar::item { border: none; }"
            # A border on one side only shows once the whole border has a style (see [14]).
            f"QStatusBar QLabel {{ padding: 0 8px; border: 0 solid {line.name()}; border-left-width: 1px; }}"
            "QStatusBar QLabel[first=\"true\"] { border-left: none; padding-left: 2px; }"
        )

    def _status_segment(self, text: str = "", first: bool = False) -> QLabel:
        label = QLabel(text)
        label.setProperty("first", first)
        return label

    def _update_status(self) -> None:
        """The status bar's first section follows the view on screen."""
        widget = self.section_stack.currentWidget()
        in_chapters = widget is self.chapters_view
        if in_chapters:
            text = self.chapters_view.status_text()
            self.context_label.setToolTip(
                self.chapters_view.story_check.refresh_button.toolTip()
                if self.chapters_view.left_tabs.currentWidget() is self.chapters_view.story_check else "")
        else:
            key = SECTIONS[self.section_stack.currentIndex()].key
            text = section_status(key, self.document.story)
            self.context_label.setToolTip("")
        self.context_label.setText(text)
        self.spelling_label.setVisible(in_chapters and bool(self.spelling_label.text()))

    def _chapters_status_changed(self, _text: str) -> None:
        if self.section_stack.currentWidget() is self.chapters_view:
            self._update_status()

    def section_list_width(self) -> int:
        """Longest section title + padding on both sides."""
        metrics = self.section_list.fontMetrics()
        longest = max(metrics.horizontalAdvance(self.section_list.item(row).text())
                      for row in range(self.section_list.count()))
        item_width = max(longest + 2 * SECTION_LIST_SIDE_PADDING, self.section_list.sizeHintForColumn(0))
        return item_width + 2 * self.section_list.frameWidth() + 2

    def fit_section_list(self) -> None:
        width = self.section_list_width()
        self.section_list.setMinimumWidth(width)
        self.splitter.setSizes([width, max(self.width() - width, width)])

    def _create_view(self, section: Section) -> QWidget:
        if section.key == "chapters":
            self.chapters_view = ChaptersView()
            self.manuscript_editor = self.chapters_view.editor
            self.manuscript_editor.setPlaceholderText(
                "Start writing. Ctrl+Shift+Enter starts a new chapter."
            )
            self.chapters_view.message.connect(lambda text: self.statusBar().showMessage(text, 4000))
            self.chapters_view.open_requested.connect(self.open_entity)
            self.chapters_view.notes_changed.connect(self._board_changed)
            self.chapters_view.translations_changed.connect(self._translations_changed)
            return self.chapters_view
        board_types = {"characters": CharactersView, "places": PlacesBoard, "technologies": TechnologyBoard,
                       "objects": ObjectsBoard,
                       "events": EventsBoard,
                       "inspirations": InspirationsBoard}
        if section.key in board_types:
            board = board_types[section.key]()
            board.changed.connect(self._board_changed)
            board.open_requested.connect(self.open_entity)
            self.boards[section.key] = board
            if section.key == "characters":
                self.characters_view = board
            if section.key == "events":
                board.form.chapter_titles = self.chapter_titles
            return board
        if section.key == "timeline":
            self.timeline_view = TimelineView()
            self.timeline_view.chapter_titles = self.chapter_titles
            self.timeline_view.changed.connect(self._board_changed)
            self.timeline_view.variant_changed.connect(lambda: self.chapters_view.story_check.mark_outdated())
            self.timeline_view.variant_changed.connect(lambda: self._update_status())
            self.timeline_view.open_requested.connect(self.open_entity)
            self.timeline_view.chapter_activated.connect(self.go_to_chapter)
            self.timeline_view.message.connect(lambda text: self.statusBar().showMessage(text, 5000))
            return self.timeline_view
        raise ValueError(f"no view for section {section.key}")

    def _show_section(self, row: int) -> None:
        self.section_stack.setCurrentIndex(row)
        widget = self.section_stack.currentWidget()
        if widget in self.boards.values() or widget is self.timeline_view:
            widget.refresh()  # other boards may have added places or renamed characters
        # The manuscript's actions (Ctrl+B, Ctrl+V, …) mustn't act on a hidden editor.
        self.chapter_actions.setEnabled(self.section_stack.currentWidget() is self.chapters_view)
        if widget is not self.chapters_view and hasattr(self, "zen_action"):
            self.zen_action.setChecked(False)  # a board was asked for (a link, the timeline): show it whole
        if hasattr(self, "context_label"):  # the first section is shown while the window is built
            self._update_status()

    def set_zen(self, zen: bool) -> None:
        """Zen mode: the manuscript alone, without the section list, the chapter column and the minimap.
        Menus, the editor's toolbar and the status bar stay."""
        if zen:
            self.show_section("chapters")
        self.section_list.setVisible(not zen)
        self.chapters_view.set_zen(zen)
        self.zen_action.setChecked(zen)
        if zen:
            self.chapters_view.focus_text()
            self.statusBar().showMessage("Zen mode: View → Zen mode or Ctrl+Alt+Z to leave", 4000)

    def show_section(self, key: str) -> None:
        self.section_list.setCurrentRow(next(index for index, item in enumerate(SECTIONS) if item.key == key))

    def chapter_titles(self) -> list[str]:
        return list(self.chapters_view.chapter_index.titles)

    def go_to_chapter(self, index: int) -> None:
        self.show_section("chapters")
        self.chapters_view.go_to_chapter(index)

    def open_entity(self, entity_id: str) -> None:
        """Shows a character, place, event or inspiration on its board."""
        key, _entity = self.document.story.find(entity_id)
        if key in self.boards:
            self.show_section(key)
            self.boards[key].open_entity(entity_id)

    def _create_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        self.new_action = self._add_action(file_menu, "&New", QKeySequence.StandardKey.New, self.new_story)
        self.open_action = self._add_action(file_menu, "&Open…", QKeySequence.StandardKey.Open, self.open_story)
        self.open_read_only_action = self._add_action(file_menu, "Open &read-only…", QKeySequence(),
                                                      lambda: self.open_story(read_only=True))
        self.recent_menu = file_menu.addMenu("Open &Recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        file_menu.addSeparator()
        self.save_action = self._add_action(file_menu, "&Save", QKeySequence.StandardKey.Save, self.save_story)
        self.save_as_action = self._add_action(
            file_menu, "Save &As…", QKeySequence.StandardKey.SaveAs, self.save_story_as
        )
        self.read_only_action = QAction("Read-&only", self, checkable=True)
        self.read_only_action.triggered.connect(self.set_read_only)
        file_menu.addAction(self.read_only_action)
        file_menu.addSeparator()
        self.export_menu = file_menu.addMenu("&Export")
        self.export_actions: dict[str, QAction] = {}
        for export_format in FORMATS:
            action = self.export_menu.addAction(f"{export_format.label} ({export_format.extension})…")
            action.triggered.connect(lambda _checked=False, key=export_format.key: self.export_story(key))
            self.export_actions[export_format.key] = action
        file_menu.addSeparator()
        quit_action = QAction("&Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        actions = self.chapters_view.actions
        self.chapter_actions = QActionGroup(self)
        self.chapter_actions.setExclusionPolicy(QActionGroup.ExclusionPolicy.None_)
        for action in actions.values():
            self.chapter_actions.addAction(action)
        edit_menu = self.menuBar().addMenu("&Edit")
        for key in ("undo", "redo", None, "cut", "copy", "paste", "duplicate", "delete", "select_all",
                    None, "find", "replace", None, "add_note", "translate"):
            edit_menu.addSeparator() if key is None else edit_menu.addAction(actions[key])
        self.chapters_view.translate_requested.connect(self.translate_selection)
        format_menu = self.menuBar().addMenu("F&ormat")
        for key in ("bold", "italic", "underline", None, "style_0", "style_1", "style_2", "style_3",
                    None, "new_chapter", "scene_break"):
            format_menu.addSeparator() if key is None else format_menu.addAction(actions[key])
        format_menu.addSeparator()
        self._create_page_format_menu(format_menu.addMenu("&Page size"))

        view_menu = self.menuBar().addMenu("&View")
        for key in ("zoom_in", "zoom_out", "zoom_reset", None, "page_view", "story_check"):
            view_menu.addSeparator() if key is None else view_menu.addAction(actions[key])
        self.chapters_view.page_view_toggled.connect(self._set_page_view)
        self.zen_action = QAction("&Zen mode", self, checkable=True)
        self.zen_action.setShortcut("Ctrl+Alt+Z")
        self.zen_action.toggled.connect(self.set_zen)
        view_menu.addAction(self.zen_action)
        self.chapters_view.zen_exit_requested.connect(lambda: self.zen_action.setChecked(False))
        view_menu.addSeparator()
        theme_menu = view_menu.addMenu("&Theme")
        self.theme_actions: dict[str, QAction] = {}
        theme_group = QActionGroup(self)
        for theme in (THEME_SYSTEM, THEME_LIGHT, THEME_DARK):
            action = QAction(THEME_LABELS[theme], self, checkable=True)
            action.triggered.connect(lambda _checked, chosen=theme: self._set_theme(chosen))
            theme_group.addAction(action)
            theme_menu.addAction(action)
            self.theme_actions[theme] = action
        self.toggle_night_action = QAction("Toggle &night mode", self)
        self.toggle_night_action.setShortcut("Ctrl+Shift+N")
        self.toggle_night_action.triggered.connect(self.toggle_night_mode)
        view_menu.addAction(self.toggle_night_action)

        tools_menu = self.menuBar().addMenu("&Tools")
        self.spelling_menu = tools_menu.addMenu("Spelling &language")
        self.spelling_menu.aboutToShow.connect(self._fill_spelling_menu)
        tools_menu.addSeparator()
        settings_action = QAction("&Settings…", self)
        settings_action.setShortcut(QKeySequence.StandardKey.Preferences)
        settings_action.triggered.connect(self.open_settings)
        tools_menu.addAction(settings_action)

        help_menu = self.menuBar().addMenu("&Help")
        self.shortcuts_action = self._add_action(help_menu, "&Keyboard shortcuts…", QKeySequence.StandardKey.HelpContents,
                                                 self.show_shortcuts)
        self.shortcuts_dialog: ShortcutsDialog | None = None
        about_action = QAction(f"&About {APP_NAME}", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)

        set_tip(self.new_action, "New story", "Starts an empty story.",
                note("You are asked to save the current one first if it has changes."))
        set_tip(self.open_action, "Open a story", f"Opens a {FILE_EXTENSION} file.")
        set_tip(self.open_read_only_action, "Open a story read-only",
                "Look at a story without any risk of changing it:",
                "nothing can be edited and the file is never written.")
        self.recent_menu.menuAction().setToolTip("Stories you opened lately")
        set_tip(self.save_action, "Save", "Writes the story to its file.",
                note("A new story asks where to save it."))
        set_tip(self.save_as_action, "Save as", "Writes the story to another file and goes on there.",
                note("From a read-only story this makes an editable copy."))
        set_tip(self.read_only_action, "Read-only",
                "Nothing can be changed and the file is never written.",
                f"{kbd('Save As')} makes an editable copy.")
        for export_format in FORMATS:
            set_tip(self.export_actions[export_format.key], f"Export as {export_format.label}",
                    f"Writes the manuscript to a {export_format.extension} file.",
                    note("Only the text: boards, notes and timelines stay in the story."))
        set_tip(quit_action, f"Quit {APP_NAME}", note("Asks to save unsaved changes first."))
        set_tip(self.zen_action, "Zen mode", "Only the text, its toolbar, the menus and the status bar.",
                "The same shortcut leaves it, and so do Find, notes and the Story check.")
        theme_tips = {THEME_SYSTEM: "Light or dark, as your desktop is set",
                      THEME_LIGHT: "Always light", THEME_DARK: "Always dark, easy on the eyes at night"}
        for theme, action in self.theme_actions.items():
            set_tip(action, f"Theme: {THEME_LABELS[theme]}", theme_tips[theme])
        set_tip(self.toggle_night_action, "Toggle night mode", "Switches between the light and the dark theme.")
        set_tip(settings_action, "Settings", "Editor font, chapter delimiters, scrolling, page view,",
                "the translation service and automatic saving.")
        set_tip(self.shortcuts_action, "Keyboard shortcuts", "Every shortcut of Birch on one page.")
        set_tip(about_action, f"About {APP_NAME}", "Version, author and licence.")
        self.spelling_menu.menuAction().setToolTip("The language the manuscript is spell-checked in")
        show_menu_tips(self.menuBar())

    def _create_page_format_menu(self, menu) -> None:
        """Paper or book size of the story: page view, PDF, ODT and DOCX use it."""
        self.page_format_menu = menu
        self.page_format_actions: dict[str, QAction] = {}
        group = QActionGroup(self)
        region = None
        for paper in PAGE_FORMATS:
            if paper.region != region:
                region = paper.region
                menu.addSection(region)
            action = QAction(paper.label, self, checkable=True)
            set_tip(action, f"Page size: {esc(paper.label)}", "Used by the page view and by PDF, ODT and DOCX export.",
                    note("Saved with the story."))
            action.triggered.connect(lambda _checked=False, key=paper.key: self.choose_page_format(key))
            group.addAction(action)
            menu.addAction(action)
            self.page_format_actions[paper.key] = action
        self.page_format_actions[page_format().key].setChecked(True)

    def choose_page_format(self, key: str) -> None:
        story = self.document.story
        if self.document.read_only or page_format(story.document_settings.get(PAGE_FORMAT_SETTING)).key == key:
            return
        story.document_settings[PAGE_FORMAT_SETTING] = key
        self.page_format_actions[key].setChecked(True)
        self.chapters_view.set_page_format(key)
        self.document.set_modified(True)
        self.statusBar().showMessage(f"Page size: {page_format(key).label}", 4000)

    def _add_action(self, menu, text: str, shortcut, slot) -> QAction:
        action = QAction(text, self)
        action.setShortcut(shortcut)
        action.triggered.connect(slot)
        menu.addAction(action)
        return action

    # --- document ---------------------------------------------------------

    def _connect_document(self) -> None:
        self.manuscript_editor.document().modificationChanged.connect(self._editor_modification_changed)
        self.document.modified_changed.connect(self._document_modified_changed)
        self.document.story_replaced.connect(self._load_story_into_views)
        self.document.path_changed.connect(self._update_title)
        self.document.about_to_save.connect(self._store_views_into_story)

    def _board_changed(self) -> None:
        # Loading a story into the boards emits nothing, so every signal here is a user's edit.
        self.document.set_modified(True)
        self.chapters_view.story_check.mark_outdated()
        self._update_status()

    def _translations_changed(self) -> None:
        if not self._loading_story:
            self.document.set_modified(True)

    def _editor_modification_changed(self, modified: bool) -> None:
        if modified and not self._loading_story:
            self.document.set_modified(True)

    def _document_modified_changed(self, modified: bool) -> None:
        self.setWindowModified(modified)
        if not modified:
            self.manuscript_editor.document().setModified(False)

    def _load_story_into_views(self) -> None:
        story = self.document.story
        self._loading_story = True
        for board in self.boards.values():
            board.set_story(story)
        self.timeline_view.set_story(story)
        self.chapters_view.story_check.set_story(story)
        zoom = story.document_settings.get(ZOOM_SETTING, 100)
        position = story.document_settings.get(CURSOR_SETTING, 0)
        paper = page_format(story.document_settings.get(PAGE_FORMAT_SETTING))
        self.page_format_actions[paper.key].setChecked(True)
        self.chapters_view.load_manuscript(
            story.manuscript_html, zoom if isinstance(zoom, int) else 100,
            position if isinstance(position, int) else 0,
            on_finished=self._story_loaded, on_cancelled=self._story_load_cancelled, page_format_key=paper.key)

    def _story_loaded(self) -> None:
        self.chapters_view.notes_panel.set_story(self.document.story)  # positions need the loaded text
        language = self.document.story.document_settings.get(PRIMARY_LANGUAGE_SETTING, "")
        self.chapters_view.set_translations(language if isinstance(language, str) else "",
                                            self.document.story.translations)
        code = self.document.story.document_settings.get(SPELLING_SETTING, self.settings.spelling_language)
        self.chapters_view.spelling.set_language(code if isinstance(code, str) else "")
        self.manuscript_editor.document().setModified(False)
        self._loading_story = False
        self._update_status()

    def _story_load_cancelled(self) -> None:
        self._loading_story = False
        name = self.document.display_name
        self.document.new()
        self.statusBar().showMessage(f"Opening {name} was cancelled", 5000)

    def _show_spelling(self, text: str) -> None:
        self.spelling_label.setText(text)
        self.spelling_label.setVisible(bool(text) and self.section_stack.currentWidget() is self.chapters_view)

    def _show_word_count(self, words: int) -> None:
        if words < 0:
            self.word_count_label.setText("counting words…")
        else:
            self.word_count_label.setText(f"{QLocale().toString(words)} {'word' if words == 1 else 'words'}")

    def _show_page_count(self, pages: int, final: bool) -> None:
        text = f"{QLocale().toString(pages)} {'page' if pages == 1 else 'pages'}"
        self.page_count_label.setText(text if final else f"about {text}…")

    def _store_views_into_story(self) -> None:
        story = self.document.story
        story.manuscript_html = self.manuscript_editor.toHtml()
        self.chapters_view.note_marks.store_into(story.notes)
        story.document_settings[CURSOR_SETTING] = self.manuscript_editor.textCursor().position()
        story.document_settings[ZOOM_SETTING] = self.manuscript_editor.zoom_percent
        story.document_settings[SPELLING_SETTING] = self.chapters_view.spelling.code
        story.translations = self.chapters_view.translations()
        story.document_settings[PRIMARY_LANGUAGE_SETTING] = self.chapters_view.primary_language

    def _update_title(self) -> None:
        read_only = self.document.read_only
        self.setWindowTitle(f"{self.document.display_name}{' [read-only]' if read_only else ''}[*]")
        self.setWindowModified(self.document.modified)
        self._apply_read_only()

    def set_read_only(self, read_only: bool) -> None:
        """File → Read-only. Switching it on with unsaved changes asks about them first."""
        if read_only and not self.maybe_save():
            self.read_only_action.setChecked(False)
            return
        self.document.read_only = read_only
        self._update_title()
        self.statusBar().showMessage("Read-only: nothing can be changed" if read_only
                                     else "You can edit the story again", 4000)

    def _apply_read_only(self) -> None:
        read_only = self.document.read_only
        self.read_only_action.setChecked(read_only)
        self.save_action.setEnabled(not read_only)
        self.page_format_menu.setEnabled(not read_only)
        self.read_only_label.setVisible(read_only)
        self.chapters_view.set_read_only(read_only)
        self.characters_view.set_read_only(read_only)
        for key in ("places", "technologies", "objects", "events", "inspirations"):
            self.boards[key].set_read_only(read_only)
        self.timeline_view.set_read_only(read_only)

    def maybe_save(self) -> bool:
        """Asks about unsaved changes. False means the user cancelled."""
        if not self.document.modified:
            return True
        answer = QMessageBox.question(
            self,
            "Unsaved changes",
            f"Save changes to {self.document.display_name}?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Save:
            return self.save_story()
        return answer == QMessageBox.StandardButton.Discard

    def new_story(self) -> None:
        if self.maybe_save():
            self.document.new()
            self.statusBar().showMessage("New story", 3000)

    def open_story(self, read_only: bool = False) -> None:
        if not self.maybe_save():
            return
        path = self.ask_open_path()
        if path:
            self.open_path(path, read_only=read_only)

    def open_path(self, path: str, read_only: bool = False) -> bool:
        """Opens without asking about unsaved changes; the caller does that."""
        try:
            self.document.open(path, read_only=read_only)
        except BirchFileError as error:
            QMessageBox.critical(self, "Cannot open story", str(error))
            if not Path(path).exists():
                self.settings.remove_recent_file(str(Path(path).resolve()))
            return False
        self._remember_path()
        self.statusBar().showMessage(f"Opened {self.document.display_name}"
                                     f"{' read-only' if read_only else ''}", 3000)
        return True

    def save_story(self) -> bool:
        if self.document.path is None or self.document.read_only:
            return self.save_story_as()
        return self._save_to(None)

    def save_story_as(self) -> bool:
        path = self.ask_save_path()
        return self._save_to(path) if path else False

    def _save_to(self, path: str | None) -> bool:
        try:
            self.document.save(path)
        except BirchFileError as error:
            QMessageBox.critical(self, "Cannot save story", str(error))
            return False
        self._remember_path()
        self.statusBar().showMessage(f"Saved {self.document.display_name}", 3000)
        return True

    def autosave(self) -> None:
        if self.document.read_only:
            return
        if not (self.settings.autosave_enabled and self.document.modified and self.document.path):
            return
        try:
            self.document.save()
        except BirchFileError as error:
            self.statusBar().showMessage(f"Autosave failed: {error}")
            return
        self.statusBar().showMessage(f"Autosaved at {QTime.currentTime().toString('HH:mm')}", 5000)

    def _remember_path(self) -> None:
        if self.document.path:
            self.settings.add_recent_file(str(self.document.path))
            self.settings.last_directory = str(self.document.path.parent)

    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        recent = self.settings.recent_files
        for path in recent:
            action = self.recent_menu.addAction(path)
            set_tip(action, "Open this story", esc(path))
            action.triggered.connect(lambda _checked=False, chosen=path: self._open_recent(chosen))
        if not recent:
            self.recent_menu.addAction("No recent stories").setEnabled(False)
        self.recent_menu.addSeparator()
        clear = self.recent_menu.addAction("Clear list")
        set_tip(clear, "Clear the list", "Forgets the recent stories; the files stay where they are.")
        clear.setEnabled(bool(recent))
        clear.triggered.connect(self.settings.clear_recent_files)

    def _open_recent(self, path: str) -> None:
        if self.maybe_save():
            self.open_path(path)

    def export_story(self, key: str) -> bool:
        """Exports the manuscript (not the boards) in the background; the story itself stays as it is.
        False if nothing was started (cancelled dialog, unwritable target)."""
        path = self.ask_export_path(key)
        if not path:
            return False
        export_format = format_by_key(key)
        target = with_extension(path, export_format).resolve()
        try:
            check_writable(target)
        except ExportError as error:
            QMessageBox.critical(self, "Cannot export", str(error))
            return False
        font = self.settings.editor_font
        self.export_job = ExportProcess(
            self.manuscript_editor.toHtml(), key, target, font.family(), font.pointSizeF(),
            self.story_title(),
            self.manuscript_editor.document().defaultStyleSheet(), self,
            page_format=page_format(self.document.story.document_settings.get(PAGE_FORMAT_SETTING)).key)
        self.export_job.finished.connect(self._export_finished)
        self.export_job.failed.connect(lambda message: QMessageBox.critical(self, "Cannot export", message))
        self.export_job.cancelled.connect(lambda: self.statusBar().showMessage("Export cancelled", 4000))
        waiter = Waiter(self, f"Exporting {export_format.label}…", self.export_job)
        self.export_job.start()
        waiter.arm()
        self.statusBar().showMessage(f"Exporting to {target}…")
        return True

    def _export_finished(self, written: Path) -> None:
        self.settings.last_export_directory = str(written.parent)
        self.statusBar().showMessage(f"Exported to {written}", 5000)

    def story_title(self) -> str:
        if self.document.story.title:
            return self.document.story.title
        return self.document.path.stem if self.document.path else "Untitled"

    def ask_export_path(self, key: str) -> str:
        export_format = format_by_key(key)
        directory = self.settings.last_export_directory or self.settings.last_directory
        start = str(Path(directory) / f"{self.story_title()}{export_format.extension}")
        path, _ = QFileDialog.getSaveFileName(
            self, f"Export as {export_format.label}", start, export_format.file_filter
        )
        return path

    def ask_open_path(self) -> str:
        path, _ = QFileDialog.getOpenFileName(self, "Open story", self.settings.last_directory, FILE_FILTER)
        return path

    def ask_save_path(self) -> str:
        start = str(self.document.path) if self.document.path else self.settings.last_directory
        path, _ = QFileDialog.getSaveFileName(self, "Save story", start, FILE_FILTER)
        return path

    # --- spelling -------------------------------------------------------------

    def _fill_spelling_menu(self) -> None:
        self.spelling_menu.clear()
        group = QActionGroup(self.spelling_menu)
        current = self.chapters_view.spelling.code
        choices = [("", "Off")] + [(item.code, item.name if item.installed() else f"{item.name} (download…)")
                                   for item in LANGUAGES]
        for code, label in choices:
            action = self.spelling_menu.addAction(label)
            if not code:
                set_tip(action, "Spelling off", "No red underlines in the manuscript.")
            elif label.endswith("(download…)"):
                set_tip(action, f"Spell-check in {esc(label.removesuffix(' (download…)'))}",
                        "Downloads the dictionary first (LibreOffice dictionaries).",
                        note("Saved with the story, and the default for new stories."))
            else:
                set_tip(action, f"Spell-check in {esc(label)}", note("Saved with the story, and the default for new stories."))
            action.setCheckable(True)
            action.setChecked(code == current)
            group.addAction(action)
            action.triggered.connect(lambda _checked=False, chosen=code: self.choose_spelling_language(chosen))

    def choose_spelling_language(self, code: str) -> None:
        """For this story (saved with it) and as the default for new stories."""
        item = language(code) if code else None
        if item is not None and not item.installed():
            self._download_dictionary(item)
            return
        self.chapters_view.spelling.set_language(code)
        self.settings.spelling_language = code
        self.document.story.document_settings[SPELLING_SETTING] = code
        self.document.set_modified(True)

    def _download_dictionary(self, item: Language) -> None:
        answer = QMessageBox.question(
            self, "Download dictionary",
            f"The {item.name} dictionary isn't installed yet. Download it (a few MB) from the LibreOffice "
            "dictionary collection on GitHub?\n\nIt is stored in Birch's own data folder.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.dictionary_download = DictionaryDownload(item, parent=self)
        self.dictionary_download.finished.connect(lambda done: self.choose_spelling_language(done.code))
        self.dictionary_download.failed.connect(
            lambda message: QMessageBox.critical(self, "Download failed", message))
        waiter = Waiter(self, f"Downloading the {item.name} dictionary…", self.dictionary_download)
        self.dictionary_download.start()
        waiter.arm()

    # --- translation ---------------------------------------------------------------

    def translate_selection(self) -> None:
        cursor = self.manuscript_editor.textCursor()
        text = cursor.selectedText().replace("\u2029", "\n").replace("\u2028", "\n").strip()
        if not text:
            self.statusBar().showMessage("Select the text to translate first.", 4000)
            return
        service = self.settings.translate_service
        if not self.settings.translation_notice_accepted and not self.confirm_translation(service, len(text)):
            return
        spelling = language(self.chapters_view.spelling.code)
        source = spelling.translation_code if spelling is not None else "en"
        target = self.settings.translate_target
        if target == source:
            target = "sk" if source == "en" else "en"

        def make_translator(text: str, source: str, target: str) -> Translator:
            return Translator(text, source, target, service, self.settings.translate_server_url,
                              self.settings.translate_api_key)

        name = "MyMemory" if service == MYMEMORY else "your LibreTranslate server"
        self.translation_popup = TranslationPopup(text, cursor, source, target, make_translator, name, self,
                                                  read_only=self.document.read_only)
        self.translation_popup.show()

    def confirm_translation(self, service: str, characters: int) -> bool:
        """Once, before the first translation: what leaves the computer and where it goes."""
        where = (f"MyMemory ({SERVICE_HOSTS[MYMEMORY]})" if service == MYMEMORY
                 else f"your LibreTranslate server ({self.settings.translate_server_url or 'not set yet'})")
        box = QMessageBox(QMessageBox.Icon.Information, "Translate selection",
                          f"To translate, Birch sends the selected text ({characters} characters) to {where}. "
                          "Nothing else leaves your computer: not the rest of the story, not its name, "
                          "not who you are.\n\nContinue?",
                          QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel, self)
        remember = QCheckBox("Don't ask again")
        set_tip(remember, "Don't ask again", "Translate from now on without this question.",
                note("Tools → Settings changes the translation service."))
        box.setCheckBox(remember)
        if box.exec() != QMessageBox.StandardButton.Ok:
            return False
        if remember.isChecked():
            self.settings.translation_notice_accepted = True
        return True

    # --- settings ---------------------------------------------------------

    def apply_settings(self) -> None:
        theme = self.settings.theme
        application = QApplication.instance()
        if application is not None:
            apply_theme(application, theme)
        self._style_section_list()
        self.theme_actions[theme].setChecked(True)
        self.manuscript_editor.set_base_font(self.settings.editor_font)
        self.chapters_view.set_delimiter_style(self.settings.delimiter_style)
        self.chapters_view.set_page_options(
            self.settings.page_view, self.settings.scroll_by_page, self.settings.pages_side_by_side)
        self.page_count_label.setVisible(self.settings.page_view)
        if self.settings.autosave_enabled:
            self.autosave_timer.start(self.settings.autosave_minutes * 60 * 1000)
        else:
            self.autosave_timer.stop()

    def _set_page_view(self, enabled: bool) -> None:
        self.settings.page_view = enabled

    def _set_theme(self, theme: str) -> None:
        self.settings.theme = theme

    def is_dark_now(self) -> bool:
        theme = self.settings.theme
        if theme == THEME_SYSTEM:
            return is_dark(QApplication.instance())
        return theme == THEME_DARK

    def toggle_night_mode(self) -> None:
        self.settings.theme = THEME_LIGHT if self.is_dark_now() else THEME_DARK

    def _system_scheme_changed(self) -> None:
        if self.settings.theme == THEME_SYSTEM:
            apply_theme(QApplication.instance(), THEME_SYSTEM)
            self._style_section_list()

    def open_settings(self) -> None:
        SettingsDialog(self.settings, self).exec()

    def show_shortcuts(self) -> None:
        if self.shortcuts_dialog is None:
            self.shortcuts_dialog = ShortcutsDialog(self.menuBar(), self)
        self.shortcuts_dialog.show()
        self.shortcuts_dialog.raise_()
        self.shortcuts_dialog.filter_edit.setFocus()

    def show_about(self) -> None:
        about = QMessageBox(self)
        about.setWindowTitle(f"About {APP_NAME}")
        about.setIconPixmap(self.windowIcon().pixmap(96, 96))
        about.setText(
            f"<h3>{APP_NAME}</h3>"
            f"<p>Version {__version__}</p>"
            "<p>An editor that helps you catch and hold a story: manuscript, characters, "
            "places, events and timelines in one file.</p>"
            f"<p>Author: {APP_AUTHOR}<br>"
            "Co-authored with Claude (Anthropic), an AI assistant.</p>"
            "<p>MIT License</p>"
        )
        about.exec()

    def _restore_window(self) -> None:
        geometry = self.settings.window_geometry()
        if geometry:
            self.restoreGeometry(geometry)
        state = self.settings.window_state()
        if state:
            self.restoreState(state)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self.maybe_save():
            event.ignore()
            return
        self.settings.save_window(self.saveGeometry(), self.saveState())
        self.settings.sync()
        super().closeEvent(event)
