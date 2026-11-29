"""Settings dialog for the user-optional (OFU) options."""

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

        self.night_mode_checkbox = QCheckBox("Night mode (dark background, light text)")
        self.night_mode_checkbox.setChecked(settings.night_mode)

        font = settings.editor_font
        self.font_family_combo = QFontComboBox()
        self.font_family_combo.setCurrentFont(font)
        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(6, 72)
        self.font_size_spin.setValue(font.pointSize())

        form = QFormLayout()
        form.addRow(self.night_mode_checkbox)
        form.addRow("Editor font:", self.font_family_combo)
        form.addRow("Font size:", self.font_size_spin)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def accept(self) -> None:
        self._settings.night_mode = self.night_mode_checkbox.isChecked()
        self._settings.editor_font = QFont(self.font_family_combo.currentFont().family(), self.font_size_spin.value())
        super().accept()
