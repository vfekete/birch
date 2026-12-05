"""Exporting the manuscript (not the boards) to PDF, ODT, DOCX and Markdown."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QFont, QTextDocument

from birch.export.docx_writer import write_docx
from birch.export.pdf_writer import Progress, write_pdf
from birch.export.prepare import export_document
from birch.export.writers import ExportError, write_markdown, write_odt
from birch.ui.editor.pages import PageFormat, page_format

__all__ = ["ExportError", "ExportFormat", "FORMATS", "export_manuscript", "format_by_key", "with_extension"]


@dataclass(frozen=True)
class ExportFormat:
    key: str
    label: str
    extension: str

    @property
    def file_filter(self) -> str:
        return f"{self.label} (*{self.extension})"


FORMATS = (
    ExportFormat("pdf", "PDF", ".pdf"),
    ExportFormat("odt", "OpenDocument text", ".odt"),
    ExportFormat("docx", "Word document", ".docx"),
    ExportFormat("markdown", "Markdown", ".md"),
)


def format_by_key(key: str) -> ExportFormat:
    for export_format in FORMATS:
        if export_format.key == key:
            return export_format
    raise ValueError(f"unknown export format: {key}")


def with_extension(path: str | Path, export_format: ExportFormat) -> Path:
    path = Path(path)
    if path.suffix.lower() != export_format.extension:
        path = path.with_name(path.name + export_format.extension)
    return path


def export_manuscript(source: QTextDocument, path: str | Path, key: str, *, font: QFont,
                      title: str, progress: Progress | None = None, paper: PageFormat | None = None) -> Path:
    """Writes the manuscript and returns the path actually written. Raises ExportError.
    paper: the page size of PDF, ODT and DOCX (A5 when not given)."""
    paper = paper or page_format()
    export_format = format_by_key(key)
    path = with_extension(path, export_format).resolve()
    document = export_document(source, font)
    document.setMetaInformation(QTextDocument.MetaInformation.DocumentTitle, title)
    if key == "pdf":
        write_pdf(document, path, title, progress, paper)
    elif key == "odt":
        write_odt(document, path, title, paper)
    elif key == "docx":
        write_docx(document, path, title, font, progress, paper)
    else:
        write_markdown(document, path, title)
    return path
