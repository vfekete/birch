"""ODT and Markdown writers, built on Qt. PDF and DOCX have their own modules."""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ElementTree
import zipfile
from io import BytesIO
from pathlib import Path

from PySide6.QtGui import QTextDocument, QTextDocumentWriter

from birch.export.prepare import blocks
from birch.ui.editor.pages import PageFormat, page_format

TEXT_NS = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
NAMESPACE_DECLARATION = re.compile(rb'xmlns:([\w.-]+)="([^"]+)"')
STYLES_ENTRY = "styles.xml"
# Qt writes no styles.xml, so an ODT from Qt has no page size; this one gives it the story's.
ODT_STYLES = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" \
xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" \
xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" office:version="1.2">
 <office:automatic-styles>
  <style:page-layout style:name="birch-page">
   <style:page-layout-properties fo:page-width="{width}mm" fo:page-height="{height}mm" \
fo:margin-top="{margin}mm" fo:margin-bottom="{margin}mm" fo:margin-left="{margin}mm" fo:margin-right="{margin}mm"/>
  </style:page-layout>
 </office:automatic-styles>
 <office:master-styles>
  <style:master-page style:name="Standard" style:page-layout-name="birch-page"/>
 </office:master-styles>
</office:document-styles>
"""
STYLES_MANIFEST_ENTRY = b'<manifest:file-entry manifest:media-type="text/xml" manifest:full-path="styles.xml"/>'


class ExportError(Exception):
    """Shown to the user as is."""


def check_writable(path: Path) -> None:
    try:
        with open(path, "ab"):
            pass
    except OSError as error:
        raise ExportError(f"Cannot write {path}: {error.strerror or error}") from error


def write_markdown(document: QTextDocument, path: Path, title: str) -> None:
    text = document.toMarkdown(QTextDocument.MarkdownFeature.MarkdownDialectGitHub)
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as error:
        raise ExportError(f"Cannot write {path}: {error.strerror or error}") from error


def write_odt(document: QTextDocument, path: Path, title: str, paper: PageFormat | None = None) -> None:
    check_writable(path)
    buffer_path = path.with_name(path.name + ".tmp")
    writer = QTextDocumentWriter(str(buffer_path), b"odf")
    if not writer.write(document):
        buffer_path.unlink(missing_ok=True)
        raise ExportError(f"Cannot write {path}")
    del writer
    levels = [block.blockFormat().headingLevel() for block in blocks(document)]
    try:
        _finish_odt(buffer_path, levels, paper or page_format())
        os.replace(buffer_path, path)
    except OSError as error:
        raise ExportError(f"Cannot write {path}: {error.strerror or error}") from error
    finally:
        buffer_path.unlink(missing_ok=True)


def _finish_odt(path: Path, levels: list[int], paper: PageFormat) -> None:
    """Turns heading paragraphs into ODF outline headings (docs/comments-details.md [8]) and
    adds the page size."""
    with zipfile.ZipFile(path) as archive:
        entries = [(info, archive.read(info.filename)) for info in archive.infolist()]
    replaced: dict[str, bytes] = {}
    content = next((data for info, data in entries if info.filename == "content.xml"), None)
    if content is not None:
        headings = _odt_content_with_headings(content, levels)
        if headings is not None:
            replaced["content.xml"] = headings
    manifest = next((data for info, data in entries if info.filename == "META-INF/manifest.xml"), None)
    add_styles = manifest is not None and all(info.filename != STYLES_ENTRY for info, _data in entries)
    if add_styles:
        replaced["META-INF/manifest.xml"] = manifest.replace(
            b"</manifest:manifest>", b" " + STYLES_MANIFEST_ENTRY + b"\n</manifest:manifest>")
    output = BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for info, data in entries:
            # ODF wants "mimetype" first and uncompressed; keep every entry's own compression.
            archive.writestr(info, replaced.get(info.filename, data))
        if add_styles:
            styles = ODT_STYLES.format(width=paper.width_mm, height=paper.height_mm, margin=paper.margin_mm)
            archive.writestr(STYLES_ENTRY, styles.encode("utf-8"), zipfile.ZIP_DEFLATED)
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
