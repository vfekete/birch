"""The Chapters section: chapter list + search on the left; toolbar over the draft editor or page view, minimap."""

from __future__ import annotations

from PySide6.QtCore import QLocale, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeyEvent, QKeySequence, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QInputDialog,
    QMessageBox,
    QTabWidget,
    QComboBox,
    QHBoxLayout,
    QMenu,
    QSplitter,
    QStackedWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from birch.ui.editor import chapters
from birch.ui.tooltips import describe_standard_menu, esc, note as italic, set_tip
from birch.ui.editor.chapter_index import ChapterIndex, count_words, word_count_steps
from birch.ui.editor.chapter_panel import ChapterPanel
from birch.ui.editor.loading import load_steps, loading_plan, without_body_font
from birch.ui.editor.manuscript_editor import ZOOM_MAX, ZOOM_MIN, ManuscriptEditor
from birch.ui.editor.minimap import EditorSource, Minimap, PageViewSource
from birch.ui.editor.ornaments import DEFAULT_DELIMITER_STYLE
from birch.ui.editor.page_view import PageView
from birch.ui.editor.pages import (
    QT_LAYOUT_LIMIT, PageFormat, frame_inset, layout_device, layout_dpi_for, page_format, page_geometry,
)
from birch.services.consistency import mention_at
from birch.ui.editor.search_panel import SearchPanel
from birch.ui.editor.note_marks import NoteMarks
from birch.ui.editor.notes_panel import NotesPanel
from birch.ui.editor.story_check import StoryCheckPanel
from birch.ui.editor.translations import (
    LanguageHeader, TranslationPane, insert_placeholder_chapter, language_label, language_name, map_position,
    rename_placeholder_chapter, title_changes,
)
from birch.services.dictionaries import language as dictionary_language
from birch.services.translate import TRANSLATION_LANGUAGES
from birch.ui.editor.spelling import Spelling
from birch.ui.tasks import Steps, Task, run_with_waiter

__all__ = ["ChaptersView", "count_words"]

WORD_COUNT_DELAY_MS = 500
LAYOUT_STEP_CHARS = 100_000
PENDING_SCROLL_MS = 1000
LOAD_SHARE_CHUNKED = 900  # of 1000: reading in chunks, layout included
LOAD_SHARE_IN_ONE_GO = 300  # of 1000: one setHtml() call; laying out follows
PARAGRAPH_STYLES = (("Normal text", 0), ("Chapter heading", 1), ("Heading 2", 2), ("Heading 3", 3))

ACTION_TIPS = {  # key: tooltip title, then its lines (the shortcut is added from the action)
    "undo": ("Undo", "Takes back the last change."),
    "redo": ("Redo", "Does again what Undo took back."),
    "cut": ("Cut", "Moves the selected text to the clipboard."),
    "copy": ("Copy", "Copies the selected text to the clipboard."),
    "paste": ("Paste", "Puts the clipboard's text at the cursor."),
    "duplicate": ("Duplicate", "Copies the selection, or the current paragraph, right after itself."),
    "delete": ("Delete", "Removes the selected text."),
    "select_all": ("Select all", "Selects the whole manuscript."),
    "find": ("Find", "Searches the manuscript; the results list every chapter they are in."),
    "replace": ("Replace", "Finds text and replaces it, one by one or all at once."),
    "bold": ("Bold", "Bold text from here, or for the selection."),
    "italic": ("Italic", "Italic text from here, or for the selection."),
    "underline": ("Underline", "Underlined text from here, or for the selection."),
    "style_0": ("Normal text", "Makes the paragraph ordinary body text."),
    "style_1": ("Chapter heading", "Makes the paragraph a chapter title:",
                "a new chapter starts here (it is listed on the left)."),
    "style_2": ("Heading 2", "A heading inside a chapter (a part or a section)."),
    "style_3": ("Heading 3", "A smaller heading inside a chapter."),
    "add_translation": ("Add a translation", "Write this book in another language,",
                        "in an editor beside the original.",
                        "<i>Scrolling stays in step chapter by chapter.</i>"),
    "new_chapter": ("New chapter", "Starts a chapter after the current one,", "with a heading to type its title."),
    "scene_break": ("Scene break", "Inserts a centred ornament between two scenes."),
    "zoom_in": ("Zoom in", "Bigger text on screen.", "<i>Printing and export are not affected.</i>"),
    "zoom_out": ("Zoom out", "Smaller text on screen.", "<i>Printing and export are not affected.</i>"),
    "zoom_reset": ("Reset zoom", "Back to 100 %."),
    "translate": ("Translate the selection", "Shows the selected text in another language.",
                  "<i>Only the selected text is sent to the translation service.</i>"),
    "page_view": ("Page view", "Shows the text on pages with margins, as it will be printed.",
                  "<i>Zoom out to see several pages side by side.</i>"),
    "add_note": ("Add a note", "A note on the selected text: a title, your thoughts,",
                 "and links to characters, places and other cards."),
    "story_check": ("Story check", "Who is mentioned where, who met whom when,",
                    "who knows what, and warnings.",
                    "<i>Rule-based and offline: nothing leaves the computer.</i>"),
}


def layout_steps(document: QTextDocument, until: int) -> Steps:
    """Makes Qt lay the document out up to position until, a slice at a time (it would do it in one go
    the moment something asks where a later line is)."""
    layout = document.documentLayout()
    until = min(until, document.characterCount() - 1)
    position = 0
    while position < until:
        position = min(until, position + LAYOUT_STEP_CHARS)
        layout.blockBoundingRect(document.findBlock(position))
        yield (position, until)


class ChaptersView(QWidget):
    word_count_changed = Signal(int)
    page_count_changed = Signal(int, bool)  # pages, final (False while still counting)
    page_view_toggled = Signal(bool)  # the window stores it in Settings
    translate_requested = Signal()  # the window asks about privacy and shows the result
    message = Signal(str)
    status_changed = Signal(str)  # what the window's status bar shows for this view (see status_text)
    open_requested = Signal(str)  # a character, place or event to show on its board
    notes_changed = Signal()  # a note was added, edited or deleted
    zen_exit_requested = Signal()  # something must show in the left column, which Zen mode hides
    translations_changed = Signal()  # a translation was added, removed or edited

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.read_only = False  # see set_read_only
        self.editor = ManuscriptEditor()
        self.document = self.editor.document()
        self.primary_language = ""  # code of the language the manuscript is written in ("" until asked)
        self.panes: list[TranslationPane] = []
        self._syncing = False
        self.delimiter_style = DEFAULT_DELIMITER_STYLE
        self.chapter_index = ChapterIndex(self.document, self)
        self.chapter_counts: list[int] = []  # words before chapter 1, then per chapter
        self.chapter_panel = ChapterPanel()
        self.search_panel = SearchPanel(self.document, self.chapter_index)
        self.search_panel.hide()
        self.page_format: PageFormat = page_format()  # the story's paper size (set_page_format)
        self.page_view = PageView(self.editor, page_geometry(self.logicalDpiY(), self.page_format))
        self._layout_device = None
        self.page_view.zoom_requested.connect(self.zoom_by)
        self.editor.zoom_requested.connect(self.zoom_by)
        self._editor_source = EditorSource(self.editor, self)
        self._page_source = PageViewSource(self.page_view, self)
        self.minimap = Minimap(self._editor_source)
        self.text_stack = QStackedWidget()  # the draft editor, or the page view
        self.text_stack.addWidget(self.editor)
        self.text_stack.addWidget(self.page_view)

        self.actions: dict[str, QAction] = {}
        self._create_actions()
        self.toolbar = self._create_toolbar()

        # The Story check shares the chapter list's column: opening it must not change the text's
        # width, which would re-wrap the whole manuscript (seconds for a very long one).
        self.story_check = StoryCheckPanel(self.document, lambda: list(self.chapter_index.titles))
        self.story_check.note_places = self.note_places
        self.note_marks = NoteMarks(self.document, self)
        self.notes_panel = NotesPanel(self.note_marks, self.chapter_title_at, self.passage_text)
        self.left_tabs = QTabWidget()
        self.left_tabs.setDocumentMode(True)
        self.left_tabs.addTab(self.chapter_panel, "Chapters")
        self.left_tabs.addTab(self.notes_panel, "Notes")
        self.left_tabs.addTab(self.story_check, "Story check")
        self.left_tabs.currentChanged.connect(
            lambda index: self.actions["story_check"].setChecked(self.left_tabs.widget(index) is self.story_check))
        left = QSplitter(Qt.Orientation.Vertical)
        left.addWidget(self.left_tabs)
        left.addWidget(self.search_panel)
        left.setChildrenCollapsible(False)
        self.left_column = left
        self.zen = False  # see set_zen

        # The toolbar sits right above the text it works on; the left column's tabs start at the
        # top, level with the window's section list.
        text_row = QHBoxLayout()
        text_row.setContentsMargins(0, 0, 0, 0)
        text_row.setSpacing(2)
        self.text_split = QSplitter()  # the primary text, then one pane per translation
        self.text_split.setChildrenCollapsible(False)
        self.primary_header = LanguageHeader("", removable=False)  # shown once there are translations
        self.primary_header.hide()
        original = QWidget()
        original_layout = QVBoxLayout(original)
        original_layout.setContentsMargins(0, 0, 0, 0)
        original_layout.setSpacing(0)
        original_layout.addWidget(self.primary_header)
        original_layout.addWidget(self.text_stack)
        self.text_split.addWidget(original)
        self._known_titles: list[str] = []  # the original's chapters as last seen (see _titles_changed)
        self._loading = False
        text_row.addWidget(self.text_split)
        text_row.addWidget(self.minimap)
        editor_area = QWidget()
        editor_layout = QVBoxLayout(editor_area)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(0)
        editor_layout.addWidget(self.toolbar)
        editor_layout.addLayout(text_row, 1)

        self.splitter = QSplitter()
        self.splitter.addWidget(left)
        self.splitter.addWidget(editor_area)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([300, 800])

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.splitter)

        self._word_count_timer = QTimer(self)
        self._word_count_timer.setSingleShot(True)
        self._word_count_timer.setInterval(WORD_COUNT_DELAY_MS)
        self._word_count_timer.timeout.connect(self.start_word_count)
        self._word_count_task: Task | None = None
        self._status_chapter = -2  # the chapter the status bar last showed
        self._layout_task: Task | None = None
        self._rest_layout_task: Task | None = None
        self._replacing_layout = False
        self._pending_scroll: int | None = None
        self._pending_scroll_timer = QTimer(self)
        self._pending_scroll_timer.setSingleShot(True)
        self._pending_scroll_timer.setInterval(PENDING_SCROLL_MS)
        self._pending_scroll_timer.timeout.connect(lambda: setattr(self, "_pending_scroll", None))
        self.editor.verticalScrollBar().rangeChanged.connect(self._range_changed)
        self._anchor: tuple[int, float] | None = None  # (position, pixels above the view top)
        self.document.contentsChanged.connect(self._word_count_timer.start)
        self.chapter_index.changed.connect(self._chapters_changed)
        self.editor.cursorPositionChanged.connect(self._update_current_chapter)
        self.editor.cursorPositionChanged.connect(self._update_format_state)
        self.editor.before_long_jump = self._before_long_jump
        self._held_keys: list[QKeyEvent] = []
        self.editor.hold_key = self._hold_key_while_laying_out
        self.spelling = Spelling(self)
        self.editor.spelling = self.spelling
        self.editor.context_menu_hook = self.show_context_menu
        self.spelling.changed.connect(self.editor.viewport().update)
        self.spelling.changed.connect(self.page_view.viewport().update)
        self.editor.copyAvailable.connect(self.actions["translate"].setEnabled)
        self.editor.layout_about_to_change.connect(self._layout_about_to_change)
        self.editor.layout_changed.connect(self._layout_changed)
        self.editor.zoom_changed.connect(lambda percent: [pane.editor.set_zoom(percent) for pane in self.panes])
        self.editor.layout_changed.connect(lambda: [pane.editor.set_base_font(self.editor.base_font)
                                                    for pane in self.panes])
        self.chapter_index.changed.connect(self._titles_changed)
        self.editor.verticalScrollBar().valueChanged.connect(self._primary_scrolled)
        self.page_view.verticalScrollBar().valueChanged.connect(self._primary_scrolled)
        QApplication.instance().focusChanged.connect(lambda *_: self._refresh_edit_actions())
        self.page_view.paginator.changed.connect(self._pages_changed)
        self.document.undoAvailable.connect(self.actions["undo"].setEnabled)
        self.document.redoAvailable.connect(self.actions["redo"].setEnabled)
        self.editor.copyAvailable.connect(lambda available: self.actions["cut"].setEnabled(
            available and not self.read_only))
        self.editor.copyAvailable.connect(self.actions["copy"].setEnabled)

        panel = self.chapter_panel
        panel.chapter_activated.connect(self.go_to_chapter)
        panel.move_requested.connect(self.move_chapter)
        panel.duplicate_requested.connect(self.duplicate_chapter)
        panel.delete_requested.connect(self.delete_chapter)
        panel.cut_requested.connect(self.cut_chapter)
        panel.copy_requested.connect(self.copy_chapter)
        panel.paste_requested.connect(self.paste_chapters)
        panel.new_chapter_requested.connect(self.new_chapter)
        self.search_panel.hit_activated.connect(self.select_range)
        self.search_panel.closed.connect(self.focus_text)
        self.story_check.status_changed.connect(self._emit_status)
        self.left_tabs.currentChanged.connect(self._emit_status)
        self.notes_panel.changed.connect(self._emit_status)
        self.editor.note_marks = self.note_marks
        self.editor.note_clicked = self.open_note
        self.note_marks.changed.connect(self.editor.viewport().update)
        self.note_marks.changed.connect(self.page_view.viewport().update)
        self.notes_panel.jump_requested.connect(self.select_range)
        self.notes_panel.changed.connect(self.notes_changed)
        self.notes_panel.changed.connect(self.story_check.mark_outdated)
        self.notes_panel.changed.connect(self.story_check.show_chapter)
        self.story_check.note_requested.connect(self.open_note)
        self._chapter_count = 0
        self.chapter_index.changed.connect(self._bring_back_notes_after_undo)
        self.editor.cursorPositionChanged.connect(self._select_note_at_cursor)
        self.editor.cursorPositionChanged.connect(self._update_add_note)
        self.story_check.open_requested.connect(self.open_requested)
        self.story_check.jump_requested.connect(lambda position: self.select_range(position, position))
        self.refresh_chapters()

    # --- actions ----------------------------------------------------------

    def _action(self, key: str, text: str, slot, shortcut=None, checkable: bool = False,
                tooltip: str = "") -> QAction:
        action = QAction(text, self)
        if shortcut is not None:
            action.setShortcut(shortcut)
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        action.setCheckable(checkable)
        title, *lines = ACTION_TIPS.get(key, (tooltip or text.replace("&", "").rstrip("…"),))
        set_tip(action, title, *lines)
        action.triggered.connect(slot)
        self.actions[key] = action
        return action

    def _create_actions(self) -> None:
        editor = self.editor
        keys = QKeySequence.StandardKey
        self._action("undo", "&Undo", self._on_focused("undo"), keys.Undo).setEnabled(False)
        self._action("redo", "&Redo", self._on_focused("redo"), keys.Redo).setEnabled(False)
        self._action("cut", "Cu&t", self._on_focused("cut"), keys.Cut).setEnabled(False)
        self._action("copy", "&Copy", self._on_focused("copy"), keys.Copy).setEnabled(False)
        self._action("paste", "&Paste", self._on_focused("paste"), keys.Paste)
        self._action("duplicate", "D&uplicate", self._on_focused("duplicate"), "Ctrl+D",
                     tooltip="Duplicate the selection or the current paragraph")
        self._action("delete", "&Delete", self._on_focused("delete_selection"))
        self._action("select_all", "Select &All", self._on_focused("selectAll"), keys.SelectAll)
        self._action("find", "&Find…", lambda: self.open_search(), keys.Find)
        self._action("replace", "&Replace…", lambda: self.open_search(replace=True), "Ctrl+H")
        self._action("bold", "&Bold", self._on_focused("toggle_bold"), keys.Bold, checkable=True)
        self._action("italic", "&Italic", self._on_focused("toggle_italic"), keys.Italic, checkable=True)
        self._action("underline", "&Underline", self._on_focused("toggle_underline"), keys.Underline, checkable=True)
        for text, level in PARAGRAPH_STYLES:
            self._action(f"style_{level}", text, lambda _c=False, lv=level: self.set_paragraph_level(lv),
                         f"Ctrl+Alt+{level}")
        self._action("add_translation", "Add &translation…", self.ask_add_translation,
                     tooltip="Write this book in another language beside the original")
        self._action("new_chapter", "New &chapter", self.new_chapter, "Ctrl+Shift+Return")
        self._action("scene_break", "Scene &break", self.insert_scene_break, "Ctrl+Alt+Return")
        self._action("zoom_in", "Zoom &in", lambda: self.zoom_by(1), keys.ZoomIn)
        self._action("zoom_out", "Zoom &out", lambda: self.zoom_by(-1), keys.ZoomOut)
        self._action("zoom_reset", "&Reset zoom", editor.reset_zoom, "Ctrl+0")
        self._action("translate", "&Translate selection…", lambda: self.translate_requested.emit(),
                     "Ctrl+Shift+T", tooltip="Translate the selected text (sends only that text)").setEnabled(False)
        self._action("page_view", "&Page view", lambda checked: self.page_view_toggled.emit(checked),
                     "Ctrl+Shift+P", checkable=True,
                     tooltip="Show pages with margins (Ctrl+Shift+P); zoom out to see several side by side")
        self._action("add_note", "Add &note…", self.add_note, "Ctrl+Alt+M",
                     tooltip="Note on the selected text: a title, your thoughts, links to the boards "
                             "(Ctrl+Alt+M)").setEnabled(False)
        self._action("story_check", "Story &check", self.show_story_check, "Ctrl+Shift+K", checkable=True,
                     tooltip="Who is mentioned where, who met whom when, who knows what, and warnings "
                             "(Ctrl+Shift+K); rule-based and offline")

    def _create_toolbar(self) -> QToolBar:
        toolbar = QToolBar()
        toolbar.setMovable(False)
        for key in ("undo", "redo"):
            toolbar.addAction(self.actions[key])
        toolbar.addSeparator()
        self.style_combo = QComboBox()
        set_tip(self.style_combo, "Paragraph style", "Normal text, a chapter heading or a smaller heading.",
                keys="Ctrl+Alt+0…3")
        for text, level in PARAGRAPH_STYLES:
            self.style_combo.addItem(text, level)
        self.style_combo.activated.connect(
            lambda index: self.set_paragraph_level(self.style_combo.itemData(index)))
        toolbar.addWidget(self.style_combo)
        # Short toolbar labels go into iconText: a button's own setText is overwritten each time its
        # action changes (enabled, checked), and the menus keep the full names.
        for key, label in (("bold", "B"), ("italic", "I"), ("underline", "U"), ("zoom_out", "−"), ("zoom_in", "+")):
            self.actions[key].setIconText(label)
        for key in ("bold", "italic", "underline"):
            toolbar.addAction(self.actions[key])
            button = toolbar.widgetForAction(self.actions[key])
            font = button.font()
            font.setBold(key == "bold")
            font.setItalic(key == "italic")
            font.setUnderline(key == "underline")
            button.setFont(font)
        toolbar.addSeparator()
        toolbar.addAction(self.actions["new_chapter"])
        toolbar.addAction(self.actions["scene_break"])
        toolbar.addSeparator()
        toolbar.addAction(self.actions["find"])
        toolbar.addSeparator()
        toolbar.addAction(self.actions["zoom_out"])
        toolbar.addAction(self.actions["zoom_reset"])
        toolbar.addAction(self.actions["zoom_in"])
        toolbar.addAction(self.actions["page_view"])
        toolbar.addSeparator()
        toolbar.addAction(self.actions["story_check"])
        toolbar.addSeparator()
        toolbar.addAction(self.actions["add_translation"])
        self.actions["add_translation"].setIconText("Translation")
        self.editor.zoom_changed.connect(
            lambda percent: self.actions["zoom_reset"].setText(f"{percent} %"))
        self.editor.zoom_changed.connect(self._update_zoom_actions)
        self._update_zoom_actions(self.editor.zoom_percent)
        self.actions["zoom_reset"].setText("100 %")
        self.editor.zoom_changed.connect(lambda percent: set_tip(
            self.actions["zoom_reset"], "Zoom", f"The text is at {percent} %; click to go back to 100 %."))
        self.actions["zoom_reset"].setProperty("overview_name", "Reset zoom")  # see shortcuts_dialog
        return toolbar

    def _update_format_state(self) -> None:
        editor = self.editor
        self.actions["bold"].setChecked(editor.fontWeight() > 500)
        self.actions["italic"].setChecked(editor.fontItalic())
        self.actions["underline"].setChecked(editor.fontUnderline())
        index = self.style_combo.findData(editor.paragraph_level())
        self.style_combo.setCurrentIndex(max(index, 0))

    # --- settings ---------------------------------------------------------

    def set_delimiter_style(self, style: str) -> None:
        self.delimiter_style = style
        self.editor.delimiter_style = style
        self.editor.viewport().update()
        self.page_view.viewport().update()

    def set_page_options(self, page_view: bool, scroll_by_page: bool, side_by_side: bool) -> None:
        self.editor.scroll_by_page = scroll_by_page
        self.actions["page_view"].setChecked(page_view)
        if side_by_side != self.page_view.side_by_side:
            top = self.page_view.first_visible_page()
            self.page_view.side_by_side = side_by_side
            if self.page_view_shown:
                self.page_view.scroll_to_page(top)
        if page_view == self.page_view_shown:
            return
        self._remember_place()
        had_focus = self.text_stack.currentWidget().hasFocus()
        self.page_view.paginator.set_enabled(page_view)
        self.text_stack.setCurrentWidget(self.page_view if page_view else self.editor)
        self.minimap.set_source(self._page_source if page_view else self._editor_source)
        self._apply_text_layout(self.document.characterCount())
        if had_focus:
            self.focus_text()

    def set_page_format(self, key: str | None) -> None:
        """The story's paper size; the page view lays the text out again at the new width."""
        paper = page_format(key)
        if paper == self.page_format:
            return
        self.page_format = paper
        if self.page_view_shown:
            self._remember_place()
            self._apply_text_layout(self.document.characterCount())
        else:
            self.page_view.page_geometry = page_geometry(self.page_view.page_geometry.dpi, paper)

    def _apply_text_layout(self, expected_characters: int) -> None:
        """Page view: lay the text out at print resolution if it fits (else at the screen's), page wide.
        Draft view: the editor's own layout. Either way Qt starts laying out again (see _layout_changed)."""
        if self.page_view_shown:
            dpi = layout_dpi_for(expected_characters, self.editor.base_font.pointSizeF(), self.logicalDpiY(),
                                 self.page_format)
            geometry = page_geometry(dpi, self.page_format)
            self._layout_device = layout_device(dpi)  # kept alive here; the layout only points to it
            self.document.documentLayout().setPaintDevice(self._layout_device)
            self.page_view.page_geometry = geometry
            self.page_view.paginator.text_height = geometry.text_height
            inset = frame_inset(self._layout_device)
            self.page_view.inset = inset
            # A new device needs a fresh layout even at the same width.
            self.editor.set_reference_width(geometry.text_width + 2 * inset, force=True)
            for pane in self.panes:
                self._apply_pane_layout(pane)
        else:
            self.document.documentLayout().setPaintDevice(None)
            self._layout_device = None
            self.editor.set_reference_width(None)
            for pane in self.panes:
                self._apply_pane_layout(pane)

    def _apply_pane_layout(self, pane: TranslationPane) -> None:
        """A translation shows pages exactly when the original does, on the same page."""
        document, shown = pane.editor.document(), self.page_view_shown
        pane.page_view.paginator.set_enabled(shown)
        pane.stack.setCurrentWidget(pane.page_view if shown else pane.editor)
        if shown:
            geometry = self.page_view.page_geometry
            document.documentLayout().setPaintDevice(self._layout_device)
            pane.page_view.page_geometry = geometry
            pane.page_view.paginator.text_height = geometry.text_height
            pane.page_view.inset = self.page_view.inset
            pane.editor.set_reference_width(geometry.text_width + 2 * self.page_view.inset, force=True)
        else:
            document.documentLayout().setPaintDevice(None)
            pane.editor.set_reference_width(None)
        pane.page_view.paginator.reset()

    # --- zoom and layout ----------------------------------------------------

    @property
    def page_view_shown(self) -> bool:
        return self.text_stack.currentWidget() is self.page_view

    def _update_zoom_actions(self, percent: int) -> None:
        self.actions["zoom_in"].setEnabled(percent < ZOOM_MAX)
        self.actions["zoom_out"].setEnabled(percent > ZOOM_MIN)
        self.actions["zoom_reset"].setEnabled(percent != 100)

    def zoom_by(self, step: int) -> None:
        if step > 0:
            self.editor.zoom_in()
        else:
            self.editor.zoom_out()

    def _remember_place(self) -> None:
        """Remembers what to keep on screen through a re-layout: the cursor if it's visible,
        else the text at the top. Stored as (position, its line's distance from the view top)."""
        if self._anchor is not None:
            return
        cursor_position = self.editor.textCursor().position()
        if self.page_view_shown:
            visible = self.page_view.cursor_rect()
            on_screen = visible.bottom() >= 0 and visible.top() <= self.page_view.viewport().height()
            self._anchor = (cursor_position if on_screen else self.first_visible_position(), 0.0)
            return
        # Compare positions first: cursorRect() of a cursor far below would lay all that text out.
        top = self.editor.verticalScrollBar().value()
        bottom = top + self.editor.viewport().height()
        layout = self.document.documentLayout()
        first = layout.hitTest(QPointF(0, top), Qt.HitTestAccuracy.FuzzyHit)
        last = layout.hitTest(QPointF(self.editor.viewport().width(), bottom), Qt.HitTestAccuracy.FuzzyHit)
        if first <= cursor_position <= last:
            self._anchor = (cursor_position, float(self.editor.cursorRect().top()))
        else:
            position = self.first_visible_position()
            self._anchor = (position, self._line_top(position) - self.editor.verticalScrollBar().value())

    def _line_top(self, position: int) -> float:
        block = self.document.findBlock(position)
        top = self.document.documentLayout().blockBoundingRect(block).top()
        line = block.layout().lineForTextPosition(position - block.position())
        return top + (line.y() if line.isValid() else 0.0)

    def _layout_about_to_change(self) -> None:
        self._remember_place()
        # QTextEdit lays the text out down to its scroll position the moment the layout changes,
        # all at once. At the top that's nothing; the place is restored in slices afterwards.
        self.editor.verticalScrollBar().setValue(0)
        self.page_view.verticalScrollBar().setValue(0)

    def _layout_changed(self) -> None:
        """Lays the text out again up to the remembered place in slices, then goes back there."""
        anchor = self._anchor or (0, 0.0)
        if self._layout_task is not None and self._layout_task.running:
            self._replacing_layout = True  # a newer layout replaces it: keep the remembered place
            self._layout_task.cancel()
            self._replacing_layout = False
        if self.page_view_shown:
            self.page_view.paginator.reset()
            self.page_view.verticalScrollBar().setValue(0)
        else:
            self.editor.verticalScrollBar().setValue(0)  # painting further down would lay out everything at once
        if self._rest_layout_task is not None and self._rest_layout_task.running:
            self._rest_layout_task.cancel()
        self._layout_task = run_with_waiter(
            self.window(), "Laying out the manuscript…", self._place_steps(anchor[0]),
            on_finished=lambda _result: self._return_to(anchor), on_cancelled=self._forget_place)

    def _place_steps(self, position: int) -> Steps:
        """Everything needed to show position, in slices: the layout down to it, and in page view
        the page breaks down to it."""
        for done, total in layout_steps(self.document, position + 1):
            yield (done, total * 2 if self.page_view_shown else total)
        if self.page_view_shown:
            total = max(1, self.document.characterCount())
            target = self._line_top(min(position, total - 1))
            for done, all_y in self.page_view.paginator.extend_steps(target):
                yield (total + done * total // all_y, total * 2)

    def _lay_out_the_rest(self) -> None:
        """Lays out the text below the remembered place in the background, so jumping there later
        (Ctrl+End, the minimap) doesn't have to do it all at once."""
        if self._rest_layout_task is not None and self._rest_layout_task.running:
            self._rest_layout_task.cancel()
        self._rest_layout_task = Task(layout_steps(self.document, self.document.characterCount()), self,
                                      slice_ms=10)
        self._rest_layout_task.finished.connect(self._check_layout_limit)
        self._rest_layout_task.start()

    def _check_layout_limit(self, _result=None) -> None:
        """Qt can't show text lower than about 8.4 million pixels in one document; say so instead of
        silently drawing the end in the wrong place."""
        if self.document.documentLayout().documentSize().height() >= QT_LAYOUT_LIMIT * 0.99:
            self.message.emit("This manuscript is too long to show completely at this zoom and width. "
                              "Zoom out, widen the window, or use page view.")

    def _before_long_jump(self, event: QKeyEvent) -> bool:
        """Ctrl+End while the end isn't laid out yet: lay it out in slices behind the waiter first."""
        if self._rest_layout_task is None or not self._rest_layout_task.running:
            return False
        self._rest_layout_task.cancel()
        key = QKeyEvent(event.type(), event.key(), event.modifiers(), event.text())
        self._layout_task = run_with_waiter(
            self.window(), "Laying out the manuscript…", layout_steps(self.document, self.document.characterCount()),
            on_finished=lambda _result: QApplication.sendEvent(self.editor, key))
        return True

    def _hold_key_while_laying_out(self, event: QKeyEvent) -> bool:
        """While the text is laid out again after a width change, an edit would make Qt finish the
        layout at once (seconds for a long manuscript). Keep the keys and type them afterwards."""
        if self._layout_task is None or not self._layout_task.running:
            return False
        self._held_keys.append(QKeyEvent(event.type(), event.key(), event.modifiers(), event.text(),
                                         event.isAutoRepeat(), event.count()))
        return True

    def _type_held_keys(self) -> None:
        keys, self._held_keys = self._held_keys, []
        for key in keys:
            QApplication.sendEvent(self.editor, key)

    def _return_to(self, anchor: tuple[int, float]) -> None:
        QTimer.singleShot(0, self._type_held_keys)  # after the place is restored
        self._anchor = None
        self._lay_out_the_rest()
        position, screen_y = anchor
        if self.page_view_shown:
            self.page_view.scroll_to_position(position)
            if position == self.editor.textCursor().position():
                self.page_view.ensure_cursor_visible()
            return
        self._scroll_draft_to(int(self._line_top(position) - screen_y))

    def _scroll_draft_to(self, target: int) -> None:
        """QTextEdit updates its scroll range from a timer after a layout, so setValue may clip to the
        old range. Try again whenever the range grows, for a moment; never invent a range ourselves."""
        bar = self.editor.verticalScrollBar()
        bar.setValue(target)
        self._pending_scroll = target if bar.value() != target else None
        if self._pending_scroll is not None:
            self._pending_scroll_timer.start()

    def _range_changed(self) -> None:
        if self._pending_scroll is None:
            return
        bar = self.editor.verticalScrollBar()
        bar.setValue(self._pending_scroll)
        if bar.value() == self._pending_scroll:
            self._pending_scroll = None

    def _forget_place(self) -> None:
        if not self._replacing_layout:
            self._anchor = None
            self._type_held_keys()

    def run_pending_layout(self) -> None:
        """Finishes a running relayout at once (tests, loading)."""
        if self._layout_task is not None and self._layout_task.running:
            self._layout_task.run_to_end()

    # --- loading ---------------------------------------------------------------

    def load_manuscript(self, html: str, zoom: int, cursor_position: int,
                        on_finished=None, on_cancelled=None, page_format_key: str | None = None) -> Task:
        """Replaces the text in slices behind a waiter, then puts the cursor back where it was saved."""
        self.page_format = page_format(page_format_key)
        html = without_body_font(html)
        for task in (self._layout_task, self._rest_layout_task, self._word_count_task):
            if task is not None and task.running:
                task.cancel()
        self._loading = True  # translations must not mirror a whole story being loaded
        self.text_stack.setEnabled(False)
        self.minimap.setEnabled(False)
        self.word_count_changed.emit(-1)  # counting
        self.editor.clear()  # so the zoom below doesn't lay out the old story again
        self.editor.set_zoom(zoom)
        if self.page_view_shown:
            self._apply_text_layout(len(html) // 2)  # roughly the text without the markup
        self.run_pending_layout()

        def finished(_result) -> None:
            self._loading = False
            self._known_titles = list(self.chapter_index.titles)
            self.document.clearUndoRedoStacks()
            cursor = self.editor.textCursor()
            cursor.setPosition(min(max(cursor_position, 0), self.document.characterCount() - 1))
            self.editor.setTextCursor(cursor)
            self.text_stack.setEnabled(True)
            self.minimap.setEnabled(True)
            self.scroll_to_position(cursor.position())
            self.ensure_cursor_visible()
            self._chapters_changed()
            self._lay_out_the_rest()
            if on_finished is not None:
                on_finished()

        def cancelled() -> None:
            self._loading = False
            self._known_titles = list(self.chapter_index.titles)
            self.text_stack.setEnabled(True)
            self.minimap.setEnabled(True)
            self.chapter_index.paused = False
            self.chapter_index.rebuild()
            if on_cancelled is not None:
                on_cancelled()

        return run_with_waiter(self.window(), "Opening the story…", self._load_steps(html, cursor_position),
                               on_finished=finished, on_cancelled=cancelled)

    def _load_steps(self, html: str, cursor_position: int) -> Steps:
        """Progress 0-1000. Appending in chunks lays the text out on the way, so reading takes most of
        the time there; after one setHtml() call the layout up to the cursor is the bigger part."""
        plan = loading_plan(html)
        reading = LOAD_SHARE_CHUNKED if plan is not None else LOAD_SHARE_IN_ONE_GO
        self.chapter_index.pause()  # it would rescan everything after some of the chunks
        for done, total in filter(None, load_steps(self.document, html, plan)):
            yield (done * reading // max(1, total), 1000)
        yield from ((reading, 1000) for _ in self.chapter_index.rebuild_steps())
        self.editor.normalize_headings()
        yield (reading, 1000)
        for done, total in self._place_steps(cursor_position):
            yield (reading + done * (1000 - reading) // max(1, total), 1000)
        yield (1000, 1000)

    def _pages_changed(self) -> None:
        paginator = self.page_view.paginator
        self.page_count_changed.emit(paginator.estimated_page_count(), paginator.complete)

    # --- what is on screen --------------------------------------------------

    def focus_text(self) -> None:
        self.text_stack.currentWidget().setFocus()

    def first_visible_position(self) -> int:
        """Document position at the top of whatever shows the text."""
        if self.page_view_shown:
            return self.page_view.first_visible_position()
        y = self.editor.verticalScrollBar().value()
        position = self.document.documentLayout().hitTest(QPointF(1, y + 1), Qt.HitTestAccuracy.FuzzyHit)
        return max(0, position)

    def scroll_to_position(self, position: int) -> None:
        """Puts the block holding position at the top (its page in page view)."""
        cursor = QTextCursor(self.document)
        cursor.setPosition(min(max(position, 0), self.document.characterCount() - 1))
        if self.page_view_shown:
            self.page_view.scroll_to_position(cursor.position())
            return
        block = cursor.block()
        block_top = self.document.documentLayout().blockBoundingRect(block).top()
        self.editor.verticalScrollBar().setValue(int(block_top - block.blockFormat().topMargin()))

    def ensure_cursor_visible(self) -> None:
        if self.page_view_shown:
            self.page_view.ensure_cursor_visible()
        else:
            self.editor.ensureCursorVisible()

    # --- paragraph and chapter editing -----------------------------------

    def set_paragraph_level(self, level: int) -> None:
        if self.read_only:
            return
        self.editor.set_paragraph_level(level)
        self._update_format_state()
        self.focus_text()

    def new_chapter(self) -> None:
        if self.read_only:
            return
        count = len(self.chapter_index)
        self.editor.insert_chapter(f"Chapter {count + 1}")
        self.focus_text()

    def insert_scene_break(self) -> None:
        if self.read_only:
            return
        self.editor.insert_scene_break(self.delimiter_style)
        self.focus_text()

    # --- chapter list and word counts -------------------------------------

    def refresh_chapters(self) -> None:
        """Updates the chapter list and counts words right away (normally both happen on their own)."""
        self._chapters_changed()
        self.start_word_count()
        if self._word_count_task is not None:
            self._word_count_task.run_to_end()

    def _chapters_changed(self) -> None:
        index = self.chapter_index
        counts = self.chapter_counts[1:] if len(self.chapter_counts) == len(index) + 1 else []
        current = index.index_at(self.editor.textCursor().position())
        self.chapter_panel.set_chapters(index.titles, counts, current)
        self._emit_status()

    def status_text(self) -> str:
        """A one-line summary of the left column's current tab, for the window's status bar."""
        tab = self.left_tabs.currentWidget()
        if tab is self.story_check:
            return self.story_check.status_text
        if tab is self.notes_panel:
            notes = self.story_check.story.notes
            checked = sum(1 for note in notes if note.check)
            text = f"{len(notes)} {'note' if len(notes) == 1 else 'notes'}"
            return f"{text} · {checked} checked in the Story check" if checked else text
        titles = self.chapter_index.titles
        if not titles:
            return "No chapters yet"
        current = self.chapter_index.index_at(self.editor.textCursor().position())
        if not 0 <= current < len(titles):
            return f"{len(titles)} {'chapter' if len(titles) == 1 else 'chapters'}"
        text = f"Chapter {current + 1} of {len(titles)}: {titles[current] or 'Untitled'}"
        counts = self.chapter_counts[1:] if len(self.chapter_counts) == len(titles) + 1 else []
        if counts:
            text += f" · {QLocale().toString(counts[current])} {'word' if counts[current] == 1 else 'words'}"
        return text

    def _emit_status(self, *_args) -> None:
        self.status_changed.emit(self.status_text())

    def _update_current_chapter(self) -> None:
        current = self.chapter_index.index_at(self.editor.textCursor().position())
        if current != self._status_chapter:
            self._status_chapter = current
            self._emit_status()
        self.story_check.set_chapter(current)
        if current != self.chapter_panel.list.currentRow():
            self.chapter_panel.list.blockSignals(True)
            self.chapter_panel.list.setCurrentRow(current)
            self.chapter_panel.list.blockSignals(False)

    def start_word_count(self) -> None:
        """Counts words in the background; a newer count replaces one still running."""
        if self._word_count_task is not None and self._word_count_task.running:
            self._word_count_task.cancel()
        steps = word_count_steps(self.document, self.chapter_index.ranges())
        self._word_count_task = Task(steps, self)
        self._word_count_task.finished.connect(self._word_count_finished)
        self._word_count_task.start()

    def _word_count_finished(self, result: tuple[int, list[int]]) -> None:
        total, self.chapter_counts = result
        self._chapters_changed()
        self.word_count_changed.emit(total)

    def go_to_chapter(self, index: int) -> None:
        starts = self.chapter_index.starts
        if not 0 <= index < len(starts):
            return
        cursor = QTextCursor(self.document)
        cursor.setPosition(starts[index])
        self.editor.setTextCursor(cursor)
        self.scroll_to_position(starts[index])
        self.chapter_panel.list.setCurrentRow(index)
        self.focus_text()

    def _after_chapter_change(self, select: int, text: str) -> None:
        self._chapters_changed()
        self.notes_panel.refresh()  # new order, or a passage gone with its chapter
        self.go_to_chapter(select)
        self.message.emit(text)

    def move_chapter(self, source: int, target: int) -> None:
        if self.read_only:
            return
        kept = self.note_marks.keep()
        chapters.move_chapter(self.document, source, target)
        self.note_marks.restore(kept)
        self._after_chapter_change(target, "Chapter moved (Ctrl+Z to undo)")

    def duplicate_chapter(self, index: int) -> None:
        if self.read_only:
            return
        kept = self.note_marks.keep()
        chapters.duplicate_chapter(self.document, index)
        self.note_marks.restore(kept)
        self._after_chapter_change(index + 1, "Chapter duplicated")

    def delete_chapter(self, index: int) -> None:
        if self.read_only:
            return
        kept = self.note_marks.keep()
        chapters.delete_chapter(self.document, index)
        self.note_marks.restore(kept)  # its notes are parked: pasting the chapter brings them back
        remaining = len(self.chapter_index)
        self._after_chapter_change(min(index, remaining - 1), "Chapter deleted (Ctrl+Z to undo)")

    def copy_chapter(self, index: int) -> None:
        QApplication.clipboard().setMimeData(chapters.chapters_to_mime(self.document, [index]))
        self.message.emit("Chapter copied")

    def cut_chapter(self, index: int) -> None:
        if self.read_only:
            return
        self.copy_chapter(index)
        self.delete_chapter(index)
        self.message.emit("Chapter cut (Ctrl+Z to undo)")

    def paste_chapters(self, after_index: int) -> None:
        if self.read_only:
            return
        contents = chapters.chapters_from_mime(QApplication.clipboard().mimeData())
        if not contents:
            self.message.emit("The clipboard holds no chapters. Copy a chapter from the list first.")
            return
        if after_index < 0:
            after_index = len(self.chapter_index) - 1
        kept = self.note_marks.keep()
        chapters.insert_chapters(self.document, after_index, contents)
        self.note_marks.restore(kept)
        self.note_marks.attach_parked_chapters()
        self._after_chapter_change(after_index + 1, f"Pasted {len(contents)} chapter(s)")

    # --- search -----------------------------------------------------------

    def open_search(self, replace: bool = False) -> None:
        self._need_left_column()
        selected = self.editor.textCursor().selectedText()
        self.search_panel.open_panel(selected if " " not in selected else "", focus_replace=replace)

    # --- read-only ------------------------------------------------------------

    EDITING_ACTIONS = ("undo", "redo", "cut", "paste", "duplicate", "delete", "replace", "bold", "italic",
                       "underline", "add_translation", "style_0", "style_1", "style_2", "style_3", "new_chapter", "scene_break",
                       "add_note")

    def set_read_only(self, read_only: bool) -> None:
        """Nothing in the manuscript can change: typing, formatting, chapter operations, replacing."""
        self.read_only = read_only
        self.editor.setReadOnly(read_only)
        self.editor.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
            if read_only else Qt.TextInteractionFlag.TextEditorInteraction)
        cursor = self.editor.textCursor()
        for key in self.EDITING_ACTIONS:
            action = self.actions[key]
            if read_only:
                action.setEnabled(False)
            elif key == "undo":
                action.setEnabled(self.document.isUndoAvailable())
            elif key == "redo":
                action.setEnabled(self.document.isRedoAvailable())
            elif key == "cut":
                action.setEnabled(cursor.hasSelection())
            elif key == "add_note":
                action.setEnabled(self.note_range_at() is not None)
            else:
                action.setEnabled(True)
        self.style_combo.setEnabled(not read_only)
        for pane in self.panes:
            pane.set_read_only(read_only)
        self.chapter_panel.set_read_only(read_only)
        self.search_panel.set_read_only(read_only)
        self.notes_panel.set_read_only(read_only)

    # --- translations ------------------------------------------------------------

    def _focused_editor(self) -> ManuscriptEditor:
        focus = QApplication.focusWidget()
        return next((pane.editor for pane in self.panes if focus in (pane.editor, pane.page_view)), self.editor)

    def _on_focused(self, method: str):
        return lambda *_: getattr(self._focused_editor(), method)()

    def _refresh_edit_actions(self, *_args) -> None:
        """Undo, redo, cut and copy follow the text being edited; the primary's own signals keep them
        right while it has focus."""
        editor = self._focused_editor()
        if editor is self.editor or not self.panes:
            return
        editable = not self.read_only
        self.actions["undo"].setEnabled(editable and editor.document().isUndoAvailable())
        self.actions["redo"].setEnabled(editable and editor.document().isRedoAvailable())
        self.actions["cut"].setEnabled(editable and editor.textCursor().hasSelection())
        self.actions["copy"].setEnabled(editor.textCursor().hasSelection())

    def translations(self) -> dict[str, str]:
        return {pane.code: pane.editor.toHtml() for pane in self.panes}

    def set_translations(self, primary_language: str, html_by_code: dict[str, str]) -> None:
        """Shows exactly these translations (a story was loaded)."""
        for pane in list(self.panes):
            self._drop_pane(pane)
        self.primary_language = primary_language if html_by_code else ""
        for code, html in html_by_code.items():
            self._add_pane(code, html)
        self._update_primary_flag()

    def add_translation(self, code: str) -> None:
        if code and code not in self.translations() and code != self.primary_language:
            pane = self._add_pane(code, "")
            for number, title in enumerate(self.chapter_index.titles):
                insert_placeholder_chapter(pane, number, title)
            self._update_primary_flag()
            self.translations_changed.emit()

    def remove_translation(self, code: str) -> None:
        pane = next((item for item in self.panes if item.code == code), None)
        if pane is not None:
            self._drop_pane(pane)
            self._update_primary_flag()
            self.translations_changed.emit()

    def ask_add_translation(self) -> None:
        """Nothing changes unless every question is answered."""
        original = self.primary_language
        if not original:
            guess = dictionary_language(self.spelling.code)
            codes = list(TRANSLATION_LANGUAGES)
            start = codes.index(guess.translation_code) if guess and guess.translation_code in codes else 0
            original = self._ask_language("Original language", "The manuscript is written in:", codes, start)
            if original is None:
                return
        used = {original, *(pane.code for pane in self.panes)}
        codes = [code for code in TRANSLATION_LANGUAGES if code not in used]
        choice = self._ask_language("Add translation", "Translate the book into:", codes, 0)
        if choice is None:
            return
        self.primary_language = original
        self.add_translation(choice)

    def _ask_language(self, title: str, label: str, codes: list[str], start: int) -> str | None:
        labels = [language_label(code) for code in codes]
        text, accepted = QInputDialog.getItem(self, title, label, labels, start, False)
        return codes[labels.index(text)] if accepted else None

    def _add_pane(self, code: str, html: str) -> TranslationPane:
        pane = TranslationPane(code, html)
        pane.editor.set_base_font(self.editor.base_font)
        pane.editor.set_zoom(self.editor.zoom_percent)
        pane.set_read_only(self.read_only)
        pane.changed.connect(self.translations_changed)
        pane.remove_requested.connect(self._confirm_remove)
        for bar in (pane.editor.verticalScrollBar(), pane.page_view.verticalScrollBar()):
            bar.valueChanged.connect(lambda _v, pane=pane: self._pane_scrolled(pane))
        pane.page_view.zoom_requested.connect(self.zoom_by)
        document = pane.editor.document()
        document.undoAvailable.connect(self._refresh_edit_actions)
        document.redoAvailable.connect(self._refresh_edit_actions)
        pane.editor.copyAvailable.connect(self._refresh_edit_actions)
        self.panes.append(pane)
        self._apply_pane_layout(pane)
        self.text_split.addWidget(pane)
        self.text_split.setSizes([1000] * self.text_split.count())
        self._sync(self.first_visible_position(), self.chapter_index, None)
        return pane

    def _titles_changed(self) -> None:
        """A chapter written in the original appears in every translation as `<<title>>`, which follows
        the title while it is typed."""
        if self._loading:
            return
        old, self._known_titles = self._known_titles, list(self.chapter_index.titles)
        if old == self._known_titles or self.read_only:
            return
        for kind, number, old_title, new_title in title_changes(old, self._known_titles):
            for pane in self.panes:
                if kind == "insert":
                    insert_placeholder_chapter(pane, number, new_title)
                else:
                    rename_placeholder_chapter(pane, number, old_title, new_title)

    def _drop_pane(self, pane: TranslationPane) -> None:
        self.panes.remove(pane)
        pane.setParent(None)
        pane.deleteLater()
        self.focus_text()

    def _confirm_remove(self, code: str) -> None:
        pane = next((item for item in self.panes if item.code == code), None)
        if pane is not None and pane.has_content():
            answer = QMessageBox.question(
                self, "Remove translation",
                f"The {language_name(code)} translation has text in it, which will be lost.\n\nRemove it anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.remove_translation(code)

    def _update_primary_flag(self) -> None:
        self.primary_header.setVisible(bool(self.panes))
        self.primary_header.set_code(self.primary_language)

    def _primary_scrolled(self) -> None:
        if self.panes and not self._syncing:
            self._sync(self.first_visible_position(), self.chapter_index, None)

    def _pane_scrolled(self, pane: TranslationPane) -> None:
        if not self._syncing:
            self._sync(pane.top_position(), pane.index, pane)

    def _sync(self, position: int, index, origin: TranslationPane | None) -> None:
        """Scrolls every other text to the same place of the same chapter."""
        self._syncing = True
        try:
            if origin is not None:
                self.scroll_to_position(map_position(position, index, self.chapter_index))
            for pane in self.panes:
                if pane is not origin:
                    pane.scroll_to_position(map_position(position, index, pane.index))
        finally:
            self._syncing = False

    # --- notes ----------------------------------------------------------------

    def _bring_back_notes_after_undo(self) -> None:
        """Undoing a chapter delete brings the chapter back; its parked notes go with it. Only when the
        number of chapters changes, so typing never pays for it."""
        count = len(self.chapter_index)
        if count != self._chapter_count:
            self._chapter_count = count
            if self.note_marks.parked:
                self.note_marks.attach_parked_chapters()

    def chapter_title_at(self, position: int) -> str:
        index = self.chapter_index.index_at(position)
        titles = self.chapter_index.titles
        return titles[index] if 0 <= index < len(titles) else "Before the first chapter"

    def passage_text(self, start: int, end: int) -> str:
        cursor = QTextCursor(self.document)
        cursor.setPosition(min(start, self.document.characterCount() - 1))
        cursor.setPosition(min(end, self.document.characterCount() - 1), QTextCursor.MoveMode.KeepAnchor)
        return cursor.selectedText().replace("\u2029", " ")

    def note_places(self) -> dict[str, tuple[int, int]]:
        """Note id -> (chapter index, position) for the Story check."""
        places = {}
        for note_id in self.note_marks.cursors:
            start, _end = self.note_marks.range(note_id)
            places[note_id] = (self.chapter_index.index_at(start), start)
        return places

    def note_range_at(self, position: int | None = None) -> tuple[int, int] | None:
        """What a new note would be on: the selection, else the word at position (or at the cursor)."""
        cursor = self.editor.textCursor()
        if cursor.hasSelection() and (position is None or cursor.selectionStart() <= position <= cursor.selectionEnd()):
            return cursor.selectionStart(), cursor.selectionEnd()
        word = QTextCursor(self.document)
        word.setPosition(cursor.position() if position is None else position)
        word.select(QTextCursor.SelectionType.WordUnderCursor)
        return (word.selectionStart(), word.selectionEnd()) if word.selectedText().strip() else None

    def _update_add_note(self) -> None:
        self.actions["add_note"].setEnabled(not self.read_only and self.note_range_at() is not None)

    def add_note(self, position: int | None = None) -> None:
        if isinstance(position, bool):  # the action's “checked” argument, not a position
            position = None
        found = None if self.read_only else self.note_range_at(position)
        if found is None:
            return
        self._need_left_column()
        self.left_tabs.setCurrentWidget(self.notes_panel)
        self.notes_panel.add_note(*found)

    def open_note(self, note_id: str) -> None:
        self._need_left_column()
        self.left_tabs.setCurrentWidget(self.notes_panel)
        self.notes_panel.select_note(note_id)

    def _select_note_at_cursor(self) -> None:
        note_id = self.note_marks.note_at(self.editor.textCursor().position())
        if note_id is not None:
            self.notes_panel.select_note(note_id)

    # --- Zen mode -----------------------------------------------------------

    def set_zen(self, zen: bool) -> None:
        """Zen mode: only the toolbar and the text; the left column and the minimap step aside."""
        self.zen = zen
        self.left_column.setVisible(not zen)
        self.minimap.setVisible(not zen)

    def _need_left_column(self) -> None:
        """Search, notes and the Story check live in the left column: they bring it back."""
        if self.zen:
            self.zen_exit_requested.emit()

    def show_story_check(self, shown: bool) -> None:
        if shown:
            self._need_left_column()
        self.left_tabs.setCurrentWidget(self.story_check if shown else self.chapter_panel)
        if shown:
            self.story_check.set_chapter(self.chapter_index.index_at(self.editor.textCursor().position()))
        else:
            self.focus_text()

    def select_range(self, start: int, end: int) -> None:
        cursor = QTextCursor(self.document)
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)
        self.ensure_cursor_visible()

    # --- right-click menu ---------------------------------------------------

    def show_context_menu(self, position: int, global_position) -> None:
        """The editor's own menu, with spelling suggestions on top for a misspelled word and
        Translate when text is selected. Suggestions arrive while the menu is open."""
        menu = self.editor.createStandardContextMenu()
        describe_standard_menu(menu)
        first = menu.actions()[0] if menu.actions() else None
        misspelling = None if self.read_only else self.spelling.misspelling_at(self.document, position)
        if misspelling is not None:
            waiting = QAction("Looking for suggestions…", menu)
            waiting.setEnabled(False)
            menu.insertAction(first, waiting)
            add = QAction(f"Add “{misspelling.word}” to the dictionary", menu)
            set_tip(add, "Add to the dictionary", f"“{esc(misspelling.word)}” is never marked as misspelled again,",
                    "in any story.")
            add.triggered.connect(lambda: self.spelling.add_to_dictionary(misspelling.word))
            ignore = QAction(f"Ignore “{misspelling.word}”", menu)
            set_tip(ignore, "Ignore", f"“{esc(misspelling.word)}” isn't marked as misspelled",
                    italic("until Birch is closed."))
            ignore.triggered.connect(lambda: self.spelling.ignore(misspelling.word))
            menu.insertAction(first, add)
            menu.insertAction(first, ignore)
            menu.insertSeparator(first)

            def add_suggestion(word: str) -> None:
                action = QAction(word, menu)
                set_tip(action, "Spelling suggestion", f"Replaces “{esc(misspelling.word)}” with “{esc(word)}”.")
                font = action.font()
                font.setBold(True)
                action.setFont(font)
                action.triggered.connect(lambda _c=False: self.replace_range(
                    misspelling.start, misspelling.length, word))
                menu.insertAction(waiting, action)
                waiting.setText("Looking for more…")

            def done(found_any: bool) -> None:
                if found_any:
                    menu.removeAction(waiting)
                else:
                    waiting.setText("No suggestions")

            stop_suggestions = self.spelling.suggest(misspelling.word, add_suggestion, done)
        note_id = self.note_marks.note_at(position)
        if note_id is not None:
            note = self.notes_panel.story.note(note_id)
            open_note = QAction(f"Open note: {(note.title if note else '') or 'Untitled note'}", menu)
            set_tip(open_note, "Open the note", "Shows the note on this passage in the Notes tab.")
            open_note.triggered.connect(lambda: self.open_note(note_id))
            menu.insertAction(first, open_note)
        add_note = QAction("Add &note…", menu)
        add_note.setShortcut(self.actions["add_note"].shortcut())
        add_note.setToolTip(self.actions["add_note"].toolTip())
        add_note.setEnabled(not self.read_only and self.note_range_at(position) is not None)
        add_note.triggered.connect(lambda: self.add_note(position))
        menu.insertAction(first, add_note)
        menu.insertSeparator(first)
        block = self.document.findBlock(position)
        entity_id = mention_at(block.text(), position - block.position(), self.story_check.story)
        if entity_id is not None:
            _key, entity = self.story_check.story.find(entity_id)
            open_card = QAction(f"Open card: {entity.name or 'Unnamed'}", menu)
            set_tip(open_card, "Open the card", f"Shows {esc(entity.name or 'Unnamed')} on its board.")
            open_card.triggered.connect(lambda: self.open_requested.emit(entity_id))
            menu.insertAction(first, open_card)
            menu.insertSeparator(first)
        if self.editor.textCursor().hasSelection():
            menu.addSeparator()
            menu.addAction(self.actions["translate"])
        self.exec_menu(menu, global_position)
        if misspelling is not None:
            stop_suggestions()  # answers still on their way must not touch the closed menu
        menu.deleteLater()

    def exec_menu(self, menu: QMenu, global_position) -> None:
        menu.setToolTipsVisible(True)
        menu.exec(global_position)  # its own method so tests can run the menu without a modal loop

    def replace_range(self, start: int, length: int, text: str) -> None:
        if self.read_only:
            return
        cursor = QTextCursor(self.document)
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(text)

