"""Main window: section navigation on the left, the section's view in the centre."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from birch import APP_AUTHOR, APP_NAME, __version__
from birch.settings import THEME_DARK, THEME_LIGHT, THEME_SYSTEM, Settings
from birch.ui.settings_dialog import SettingsDialog
from birch.ui.theme import THEME_LABELS, apply_theme, is_dark

SECTION_LIST_SIDE_PADDING = 10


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
    Section("events", "Events", "Ideas tied to 'some time during the story'.", "0.8.0"),
    Section("timeline", "Timeline", "What happens when and leads to what, in several variants.", "0.9.0"),
    Section("inspirations", "Inspirations", "Seemingly unrelated ideas to turn into story later.", "0.8.0"),
)


class PlaceholderView(QWidget):
    def __init__(self, section: Section, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        title = QLabel(f"<h2>{section.title}</h2>")
        description = QLabel(section.description)
        planned = QLabel(f"<i>Planned for version {section.planned_version}.</i>")
        layout = QVBoxLayout(self)
        layout.addStretch()
        for label in (title, description, planned):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(label)
        layout.addStretch()


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(APP_NAME)
        self.resize(1200, 800)

        self.section_list = QListWidget()
        self.section_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._style_section_list()
        self.section_stack = QStackedWidget()
        for section in SECTIONS:
            item = QListWidgetItem(section.title)
            item.setData(Qt.ItemDataRole.UserRole, section.key)
            self.section_list.addItem(item)
            self.section_stack.addWidget(self._create_view(section))
        self.section_list.currentRowChanged.connect(self.section_stack.setCurrentIndex)
        self.section_list.setCurrentRow(0)

        self.splitter = QSplitter()
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.section_list)
        self.splitter.addWidget(self.section_stack)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.setCentralWidget(self.splitter)

        self._create_menus()
        self.statusBar().showMessage(f"{APP_NAME} {__version__}")

        settings.changed.connect(self.apply_settings)
        self.apply_settings()
        self._restore_window()
        self.fit_section_list()

        application = QApplication.instance()
        if application is not None:
            application.styleHints().colorSchemeChanged.connect(self._system_scheme_changed)

    def _style_section_list(self) -> None:
        # Re-set after every theme change: style sheets don't follow palette changes on their own.
        self.section_list.setStyleSheet(
            f"QListWidget::item {{ padding: 6px {SECTION_LIST_SIDE_PADDING}px; }}"
        )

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
            self.manuscript_editor = QTextEdit()
            self.manuscript_editor.setPlaceholderText(
                "Manuscript draft. Chapters, search and minimap arrive in version 0.3.0."
            )
            return self.manuscript_editor
        return PlaceholderView(section)

    def _create_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        quit_action = QAction("&Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        view_menu = self.menuBar().addMenu("&View")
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
        settings_action = QAction("&Settings…", self)
        settings_action.setShortcut(QKeySequence.StandardKey.Preferences)
        settings_action.triggered.connect(self.open_settings)
        tools_menu.addAction(settings_action)

        help_menu = self.menuBar().addMenu("&Help")
        about_action = QAction(f"&About {APP_NAME}", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)

    def apply_settings(self) -> None:
        theme = self.settings.theme
        application = QApplication.instance()
        if application is not None:
            apply_theme(application, theme)
        self._style_section_list()
        self.theme_actions[theme].setChecked(True)
        self.manuscript_editor.setFont(self.settings.editor_font)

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
        self.settings.save_window(self.saveGeometry(), self.saveState())
        self.settings.sync()
        super().closeEvent(event)
