"""Settings dialog for the user-optional (OFU) options. Theme lives in View > Theme."""

from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFontComboBox,
    QFormLayout,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from birch.ui.tooltips import kbd, note, set_tip
from birch.services.translate import LIBRETRANSLATE, SERVICE_LABELS, SERVICES, TRANSLATION_LANGUAGES
from birch.settings import Settings
from birch.ui.editor.ornaments import DELIMITER_LABELS


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self._settings = settings

        font = settings.editor_font
        self.font_family_combo = QFontComboBox()
        self.font_family_combo.setCurrentFont(font)
        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(6, 72)
        self.font_size_spin.setValue(font.pointSize())

        self.delimiter_combo = QComboBox()
        for style, label in DELIMITER_LABELS.items():
            self.delimiter_combo.addItem(label, style)
        self.delimiter_combo.setCurrentIndex(self.delimiter_combo.findData(settings.delimiter_style))
        set_tip(self.delimiter_combo, "Chapter delimiter", "Drawn between chapters in the draft view.",
                note("In page view and in exports every chapter starts on a new page instead."))
        set_tip(self.font_family_combo, "Editor font", "The font of the manuscript on screen.")
        set_tip(self.font_size_spin, "Font size", "In points.")

        self.scrolling_combo = QComboBox()
        self.scrolling_combo.addItem("Smooth", False)
        self.scrolling_combo.addItem("Page by page (wheel and PgUp/PgDn)", True)
        self.scrolling_combo.setCurrentIndex(self.scrolling_combo.findData(settings.scroll_by_page))
        self.zoomed_out_combo = QComboBox()
        self.zoomed_out_combo.addItem("Pages side by side", True)
        self.zoomed_out_combo.addItem("One column of pages", False)
        self.zoomed_out_combo.setCurrentIndex(self.zoomed_out_combo.findData(settings.pages_side_by_side))
        set_tip(self.zoomed_out_combo, "Zoomed out", "Page view: what to show when several pages fit across.")
        set_tip(self.scrolling_combo, "Scrolling", "Smoothly, or a page at a time",
                f"({kbd('wheel')}, {kbd('PgUp')} and {kbd('PgDn')}).")

        self.translate_service_combo = QComboBox()
        for service in SERVICES:
            self.translate_service_combo.addItem(SERVICE_LABELS[service], service)
        self.translate_service_combo.setCurrentIndex(self.translate_service_combo.findData(settings.translate_service))
        self.translate_server_edit = QLineEdit(settings.translate_server_url)
        self.translate_server_edit.setPlaceholderText("https://libretranslate.example.org")
        self.translate_key_edit = QLineEdit(settings.translate_api_key)
        self.translate_key_edit.setPlaceholderText("only if the server needs one")
        self.translate_key_edit.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.translate_target_combo = QComboBox()
        for code, name in TRANSLATION_LANGUAGES.items():
            self.translate_target_combo.addItem(name, code)
        self.translate_target_combo.setCurrentIndex(max(0, self.translate_target_combo.findData(settings.translate_target)))
        self.translate_service_combo.currentIndexChanged.connect(self._update_translate_fields)
        set_tip(self.translate_service_combo, "Translation service", "Where selected text is sent to be translated.",
                note("Only the selected text, nothing else."))
        set_tip(self.translate_server_edit, "LibreTranslate server", "The address of your LibreTranslate server.")
        set_tip(self.translate_key_edit, "API key", "If your server needs one.")
        set_tip(self.translate_target_combo, "Translate to", "The language translations are shown in.")
        self._update_translate_fields()

        self.autosave_checkbox = QCheckBox("Save the story automatically")
        self.autosave_checkbox.setChecked(settings.autosave_enabled)
        self.autosave_minutes_spin = QSpinBox()
        self.autosave_minutes_spin.setRange(1, 60)
        self.autosave_minutes_spin.setSuffix(" min")
        self.autosave_minutes_spin.setValue(settings.autosave_minutes)
        self.autosave_minutes_spin.setEnabled(settings.autosave_enabled)
        self.autosave_checkbox.toggled.connect(self.autosave_minutes_spin.setEnabled)
        set_tip(self.autosave_checkbox, "Save automatically", "Saves a story that has a file, every few minutes.")
        set_tip(self.autosave_minutes_spin, "Every", "How often to save automatically.")

        form = QFormLayout()
        form.addRow("Editor font:", self.font_family_combo)
        form.addRow("Font size:", self.font_size_spin)
        form.addRow("Chapter delimiter:", self.delimiter_combo)
        form.addRow("Scrolling:", self.scrolling_combo)
        form.addRow("Zoomed out:", self.zoomed_out_combo)
        form.addRow("Translate with:", self.translate_service_combo)
        form.addRow("Server address:", self.translate_server_edit)
        form.addRow("API key:", self.translate_key_edit)
        form.addRow("Translate into:", self.translate_target_combo)
        form.addRow("Autosave:", self.autosave_checkbox)
        form.addRow("Every:", self.autosave_minutes_spin)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        set_tip(buttons.button(QDialogButtonBox.StandardButton.Ok), "OK", "Keeps these settings.")
        set_tip(buttons.button(QDialogButtonBox.StandardButton.Cancel), "Cancel", "Closes without changing anything.",
                keys="Esc")

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _update_translate_fields(self) -> None:
        server = self.translate_service_combo.currentData() == LIBRETRANSLATE
        self.translate_server_edit.setEnabled(server)
        self.translate_key_edit.setEnabled(server)

    def accept(self) -> None:
        self._settings.delimiter_style = self.delimiter_combo.currentData()
        self._settings.scroll_by_page = self.scrolling_combo.currentData()
        self._settings.pages_side_by_side = self.zoomed_out_combo.currentData()
        self._settings.translate_service = self.translate_service_combo.currentData()
        self._settings.translate_server_url = self.translate_server_edit.text()
        self._settings.translate_api_key = self.translate_key_edit.text()
        self._settings.translate_target = self.translate_target_combo.currentData()
        self._settings.autosave_enabled = self.autosave_checkbox.isChecked()
        self._settings.autosave_minutes = self.autosave_minutes_spin.value()
        self._settings.editor_font = QFont(self.font_family_combo.currentFont().family(), self.font_size_spin.value())
        super().accept()
