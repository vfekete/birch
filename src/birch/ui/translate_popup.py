"""The window that shows a translation of the selected text."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from birch.services.translate import TRANSLATION_LANGUAGES, Translator

TranslatorFactory = Callable[[str, str, str], Translator]  # (text, source, target)
PREVIEW_CHARACTERS = 400


class TranslationPopup(QDialog):
    def __init__(self, text: str, selection: QTextCursor, source: str, target: str,
                 make_translator: TranslatorFactory, service_name: str, parent: QWidget | None = None,
                 read_only: bool = False) -> None:
        super().__init__(parent)
        self.read_only = read_only  # the story is open read-only: no Replace selection
        self.setWindowTitle("Translation")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.text = text
        self.selection = QTextCursor(selection)  # follows later edits, so Replace still hits the right text
        self.make_translator = make_translator
        self.service_name = service_name
        self.translator: Translator | None = None

        self.source_combo = self._language_combo(source)
        self.target_combo = self._language_combo(target)
        again = QPushButton("Translate")
        again.clicked.connect(self.translate)
        languages = QHBoxLayout()
        languages.addWidget(QLabel("From"))
        languages.addWidget(self.source_combo)
        languages.addWidget(QLabel("to"))
        languages.addWidget(self.target_combo)
        languages.addWidget(again)
        languages.addStretch()

        preview = text if len(text) <= PREVIEW_CHARACTERS else text[:PREVIEW_CHARACTERS] + "…"
        self.original = QLabel(preview)
        self.original.setWordWrap(True)
        self.original.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.original.setStyleSheet("color: palette(placeholder-text);")
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.status = QLabel()
        self.status.setWordWrap(True)

        buttons = QDialogButtonBox()
        self.copy_button = buttons.addButton("Copy", QDialogButtonBox.ButtonRole.ActionRole)
        self.replace_button = buttons.addButton("Replace selection", QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(QDialogButtonBox.StandardButton.Close)
        self.copy_button.clicked.connect(lambda: QApplication.clipboard().setText(self.result.toPlainText()))
        self.replace_button.clicked.connect(self.replace_selection)
        buttons.rejected.connect(self.close)

        layout = QVBoxLayout(self)
        layout.addLayout(languages)
        layout.addWidget(self.original)
        layout.addWidget(self.result, 1)
        layout.addWidget(self.status)
        layout.addWidget(buttons)
        self.resize(520, 360)
        self.translate()

    def _language_combo(self, code: str) -> QComboBox:
        combo = QComboBox()
        for language_code, name in TRANSLATION_LANGUAGES.items():
            combo.addItem(name, language_code)
        combo.setCurrentIndex(max(0, combo.findData(code)))
        return combo

    def translate(self) -> None:
        if self.translator is not None and self.translator.running:
            self.translator.cancel()
        self.result.clear()
        self._set_ready(False)
        self.status.setText(f"Translating with {self.service_name}…")
        self.translator = self.make_translator(self.text, self.source_combo.currentData(),
                                               self.target_combo.currentData())
        self.translator.setParent(self)
        self.translator.finished.connect(self._translated)
        self.translator.failed.connect(self._failed)
        self.translator.start()

    def _translated(self, text: str) -> None:
        self.result.setPlainText(text)
        self.status.setText(f"Translated by {self.service_name}.")
        self._set_ready(True)

    def _failed(self, message: str) -> None:
        self.status.setText(message)
        self._set_ready(False)

    def _set_ready(self, ready: bool) -> None:
        self.copy_button.setEnabled(ready)
        self.replace_button.setEnabled(ready and not self.read_only and not self.selection.isNull()
                                       and self.selection.hasSelection())

    def replace_selection(self) -> None:
        if self.selection.hasSelection():
            self.selection.insertText(self.result.toPlainText())
        self.close()

    def closeEvent(self, event) -> None:
        if self.translator is not None and self.translator.running:
            self.translator.cancel()
        super().closeEvent(event)
