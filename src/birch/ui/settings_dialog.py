"""Settings dialog for the user-optional (OFU) options. Theme lives in View > Theme."""

from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFontComboBox,
    QFormLayout,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from birch.settings import Settings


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

        self.autosave_checkbox = QCheckBox("Save the story automatically")
        self.autosave_checkbox.setChecked(settings.autosave_enabled)
        self.autosave_minutes_spin = QSpinBox()
        self.autosave_minutes_spin.setRange(1, 60)
        self.autosave_minutes_spin.setSuffix(" min")
        self.autosave_minutes_spin.setValue(settings.autosave_minutes)
        self.autosave_minutes_spin.setEnabled(settings.autosave_enabled)
        self.autosave_checkbox.toggled.connect(self.autosave_minutes_spin.setEnabled)

        form = QFormLayout()
        form.addRow("Editor font:", self.font_family_combo)
        form.addRow("Font size:", self.font_size_spin)
        form.addRow("Autosave:", self.autosave_checkbox)
        form.addRow("Every:", self.autosave_minutes_spin)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def accept(self) -> None:
        self._settings.autosave_enabled = self.autosave_checkbox.isChecked()
        self._settings.autosave_minutes = self.autosave_minutes_spin.value()
        self._settings.editor_font = QFont(self.font_family_combo.currentFont().family(), self.font_size_spin.value())
        super().accept()
