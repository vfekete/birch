"""PDF, ODT and Markdown writers, all built on Qt. DOCX lives in docx_writer.py."""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ElementTree
import zipfile
from io import BytesIO
from pathlib import Path

from PySide6.QtCore import QLocale, QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument, QTextDocumentWriter

from birch import APP_NAME, __version__
from birch.export.prepare import blocks

PAGE_MARGIN_MM = 25.0
PRINT_FRAME_MARGIN_MM = 20.0  # QTextDocument.print() adds 2 cm of its own (it holds the page number)
TEXT_NS = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
NAMESPACE_DECLARATION = re.compile(rb'xmlns:([\w.-]+)="([^"]+)"')


class ExportError(Exception):
    """Shown to the user as is."""


def page_size() -> QPageSize:
    if QLocale().measurementSystem() == QLocale.MeasurementSystem.ImperialUSSystem:
        return QPageSize(QPageSize.PageSizeId.Letter)
    return QPageSize(QPageSize.PageSizeId.A4)


def check_writable(path: Path) -> None:
    try:
        with open(path, "ab"):
            pass
    except OSError as error:
        raise ExportError(f"Cannot write {path}: {error.strerror or error}") from error


def write_pdf(document: QTextDocument, path: Path, title: str) -> None:
    check_writable(path)
    writer = QPdfWriter(str(path))
    writer.setTitle(title)
    writer.setCreator(f"{APP_NAME} {__version__}")
    writer.setPageSize(page_size())
    side = PAGE_MARGIN_MM - PRINT_FRAME_MARGIN_MM
    margins = QMarginsF(side, side, side, side)
    writer.setPageMargins(margins, QPageLayout.Unit.Millimeter)
    document.print_(writer)  # also numbers the pages
    del writer  # the file is finished when the writer goes away
    if not path.exists() or path.stat().st_size == 0:
        raise ExportError(f"Cannot write {path}")


def write_markdown(document: QTextDocument, path: Path, title: str) -> None:
    text = document.toMarkdown(QTextDocument.MarkdownFeature.MarkdownDialectGitHub)
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as error:
        raise ExportError(f"Cannot write {path}: {error.strerror or error}") from error


def write_odt(document: QTextDocument, path: Path, title: str) -> None:
    check_writable(path)
    buffer_path = path.with_name(path.name + ".tmp")
    writer = QTextDocumentWriter(str(buffer_path), b"odf")
    if not writer.write(document):
        buffer_path.unlink(missing_ok=True)
        raise ExportError(f"Cannot write {path}")
    del writer
    levels = [block.blockFormat().headingLevel() for block in blocks(document)]
    try:
        _mark_odt_headings(buffer_path, levels)
        os.replace(buffer_path, path)
    except OSError as error:
        raise ExportError(f"Cannot write {path}: {error.strerror or error}") from error
    finally:
        buffer_path.unlink(missing_ok=True)


def _mark_odt_headings(path: Path, levels: list[int]) -> None:
    """Turns heading paragraphs into ODF outline headings (docs/comments-details.md [8])."""
    with zipfile.ZipFile(path) as archive:
        entries = [(info, archive.read(info.filename)) for info in archive.infolist()]
    content = next((data for info, data in entries if info.filename == "content.xml"), None)
    if content is None:
        return
    rewritten = _odt_content_with_headings(content, levels)
    if rewritten is None:
        return
    output = BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for info, data in entries:
            # ODF wants "mimetype" first and uncompressed; keep every entry's own compression.
            archive.writestr(info, rewritten if info.filename == "content.xml" else data)
    path.write_bytes(output.getvalue())


def _odt_content_with_headings(content: bytes, levels: list[int]) -> bytes | None:
    """None when the paragraphs don't line up with the document's blocks."""
    for prefix, uri in _namespaces(content):
        ElementTree.register_namespace(prefix, uri)
    root = ElementTree.fromstring(content)
    paragraph_tag = f"{{{TEXT_NS}}}p"
    paragraphs = [element for element in root.iter() if element.tag == paragraph_tag]
    if len(paragraphs) != len(levels):
        return None
    for paragraph, level in zip(paragraphs, levels):
        if level > 0:
            paragraph.tag = f"{{{TEXT_NS}}}h"
            paragraph.set(f"{{{TEXT_NS}}}outline-level", str(level))
    return ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)


def _namespaces(content: bytes) -> list[tuple[str, str]]:
    """Prefixes as Qt wrote them, so the rewritten file keeps "text:", "office:", … ."""
    return [(prefix.decode(), uri.decode()) for prefix, uri in NAMESPACE_DECLARATION.findall(content)]
