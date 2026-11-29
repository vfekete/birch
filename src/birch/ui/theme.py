"""Light and night palettes, applied application-wide on the Fusion style."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

NIGHT_COLORS = {
    QPalette.ColorRole.Window: "#1e1e24",
    QPalette.ColorRole.WindowText: "#e4e4ea",
    QPalette.ColorRole.Base: "#121216",
    QPalette.ColorRole.AlternateBase: "#24242c",
    QPalette.ColorRole.Text: "#e4e4ea",
    QPalette.ColorRole.Button: "#2a2a32",
    QPalette.ColorRole.ButtonText: "#e4e4ea",
    QPalette.ColorRole.ToolTipBase: "#2a2a32",
    QPalette.ColorRole.ToolTipText: "#e4e4ea",
    QPalette.ColorRole.PlaceholderText: "#8a8a96",
    QPalette.ColorRole.Highlight: "#b040c8",
    QPalette.ColorRole.HighlightedText: "#ffffff",
    QPalette.ColorRole.Link: "#4cc8e8",
    QPalette.ColorRole.BrightText: "#ff6080",
}
DISABLED_TEXT_NIGHT = "#6a6a74"


def night_palette() -> QPalette:
    palette = QPalette()
    for role, color in NIGHT_COLORS.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(DISABLED_TEXT_NIGHT))
    return palette


def apply_theme(application: QApplication, night_mode: bool) -> None:
    application.setStyle("Fusion")
    palette = night_palette() if night_mode else application.style().standardPalette()
    application.setPalette(palette)
