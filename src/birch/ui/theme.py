"""Light and night palettes on the Fusion style, or the system's own colours."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from birch.settings import THEME_DARK, THEME_LIGHT, THEME_SYSTEM

THEME_LABELS = {
    THEME_SYSTEM: "Follow system",
    THEME_LIGHT: "Light",
    THEME_DARK: "Dark (night mode)",
}

Role = QPalette.ColorRole

NIGHT_COLORS = {
    Role.Window: "#1e1e24",
    Role.WindowText: "#e4e4ea",
    Role.Base: "#121216",
    Role.AlternateBase: "#24242c",
    Role.Text: "#e4e4ea",
    Role.Button: "#2a2a32",
    Role.ButtonText: "#e4e4ea",
    Role.ToolTipBase: "#2a2a32",
    Role.ToolTipText: "#e4e4ea",
    Role.PlaceholderText: "#8a8a96",
    Role.Highlight: "#b040c8",
    Role.HighlightedText: "#ffffff",
    Role.Link: "#4cc8e8",
    Role.BrightText: "#ff6080",
}
LIGHT_COLORS = {
    Role.Window: "#efeff2",
    Role.WindowText: "#1e1e24",
    Role.Base: "#ffffff",
    Role.AlternateBase: "#f4f4f7",
    Role.Text: "#1e1e24",
    Role.Button: "#e6e6ea",
    Role.ButtonText: "#1e1e24",
    Role.ToolTipBase: "#ffffe8",
    Role.ToolTipText: "#1e1e24",
    Role.PlaceholderText: "#80808a",
    Role.Highlight: "#9a2cb4",
    Role.HighlightedText: "#ffffff",
    Role.Link: "#1a7fa8",
    Role.BrightText: "#d01040",
}
DISABLED_TEXT = {THEME_DARK: "#6a6a74", THEME_LIGHT: "#a0a0a8"}


def build_palette(theme: str) -> QPalette:
    colors = NIGHT_COLORS if theme == THEME_DARK else LIGHT_COLORS
    palette = QPalette()
    for role, color in colors.items():
        palette.setColor(role, QColor(color))
    for role in (Role.Text, Role.WindowText, Role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(DISABLED_TEXT[theme]))
    return palette


def apply_theme(application: QApplication, theme: str) -> None:
    """theme: "light" / "dark" force our palette; anything else follows the system."""
    application.setStyle("Fusion")
    style_hints = application.styleHints()
    if theme in (THEME_LIGHT, THEME_DARK):
        style_hints.setColorScheme(Qt.ColorScheme.Dark if theme == THEME_DARK else Qt.ColorScheme.Light)
        application.setPalette(build_palette(theme))
    else:
        style_hints.unsetColorScheme()
        application.setPalette(application.style().standardPalette())


def is_dark(application: QApplication) -> bool:
    return application.styleHints().colorScheme() == Qt.ColorScheme.Dark
