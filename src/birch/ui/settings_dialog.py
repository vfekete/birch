"""Settings dialog for the user-optional (OFU) options."""

from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFontComboBox,
    QFormLayout,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from birch.settings import THEME_DARK, THEME_LIGHT, THEME_SYSTEM, Settings

THEME_LABELS = {
    THEME_SYSTEM: "Follow system",
    THEME_LIGHT: "Light",
    THEME_DARK: "Dark (night mode)",
}


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self._settings = settings

        self.theme_combo = QComboBox()
        for theme, label in THEME_LABELS.items():
            self.theme_combo.addItem(label, theme)
        self.theme_combo.setCurrentIndex(self.theme_combo.findData(settings.theme))

        font = settings.editor_font
        self.font_family_combo = QFontComboBox()
        self.font_family_combo.setCurrentFont(font)
        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(6, 72)
        self.font_size_spin.setValue(font.pointSize())

        form = QFormLayout()
        form.addRow("Theme:", self.theme_combo)
        form.addRow("Editor font:", self.font_family_combo)
        form.addRow("Font size:", self.font_size_spin)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def accept(self) -> None:
        self._settings.theme = self.theme_combo.currentData()
        self._settings.editor_font = QFont(self.font_family_combo.currentFont().family(), self.font_size_spin.value())
        super().accept()
