"""Main window: section navigation on the left, the section's view in the centre."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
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

from birch import APP_NAME, __version__
from birch.settings import Settings
from birch.ui.settings_dialog import SettingsDialog
from birch.ui.theme import apply_theme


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
        self.section_list.setIconSize(QSize(20, 20))
        self.section_list.setMaximumWidth(220)
        self.section_list.setStyleSheet("QListWidget::item { padding: 6px 10px; }")
        self.section_stack = QStackedWidget()
        for section in SECTIONS:
            item = QListWidgetItem(section.title)
            item.setData(Qt.ItemDataRole.UserRole, section.key)
            self.section_list.addItem(item)
            self.section_stack.addWidget(self._create_view(section))
        self.section_list.currentRowChanged.connect(self.section_stack.setCurrentIndex)
        self.section_list.setCurrentRow(0)

        splitter = QSplitter()
        splitter.addWidget(self.section_list)
        splitter.addWidget(self.section_stack)
        splitter.setStretchFactor(1, 1)
        self.setCentralWidget(splitter)

        self._create_menus()
        self.statusBar().showMessage(f"{APP_NAME} {__version__}")

        settings.changed.connect(self.apply_settings)
        self.apply_settings()
        self._restore_window()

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
        self.night_mode_action = QAction("&Night mode", self, checkable=True)
        self.night_mode_action.setShortcut("Ctrl+Shift+N")
        self.night_mode_action.toggled.connect(self._set_night_mode)
        view_menu.addAction(self.night_mode_action)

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
        night_mode = self.settings.night_mode
        application = QApplication.instance()
        if application is not None:
            apply_theme(application, night_mode)
        self.night_mode_action.blockSignals(True)
        self.night_mode_action.setChecked(night_mode)
        self.night_mode_action.blockSignals(False)
        self.manuscript_editor.setFont(self.settings.editor_font)

    def _set_night_mode(self, enabled: bool) -> None:
        self.settings.night_mode = enabled

    def open_settings(self) -> None:
        SettingsDialog(self.settings, self).exec()

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"<h3>{APP_NAME} {__version__}</h3>"
            "<p>An editor that helps you catch and hold a story: manuscript, characters, "
            "places, events and timelines in one file.</p><p>MIT License</p>",
        )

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
