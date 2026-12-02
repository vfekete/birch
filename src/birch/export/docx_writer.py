"""DOCX via python-docx: walks the prepared document block by block."""

from __future__ import annotations

from pathlib import Path

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QTextBlock, QTextDocument, QTextListFormat

from birch import APP_NAME, __version__
from birch.export.prepare import HEADING_SCALE, blocks
from birch.export.writers import ExportError

MAX_HEADING_LEVEL = 9  # Word's built-in "Heading 1" … "Heading 9"
PX_TO_PT = 0.75
LINE_SEPARATOR = " "  # Shift+Enter inside a paragraph
ALIGNMENTS = (
    (Qt.AlignmentFlag.AlignHCenter, WD_ALIGN_PARAGRAPH.CENTER),
    (Qt.AlignmentFlag.AlignRight, WD_ALIGN_PARAGRAPH.RIGHT),
    (Qt.AlignmentFlag.AlignJustify, WD_ALIGN_PARAGRAPH.JUSTIFY),
)
NUMBERED_LIST_STYLES = {
    QTextListFormat.Style.ListDecimal, QTextListFormat.Style.ListLowerAlpha,
    QTextListFormat.Style.ListUpperAlpha, QTextListFormat.Style.ListLowerRoman,
    QTextListFormat.Style.ListUpperRoman,
}


def write_docx(document: QTextDocument, path: Path, title: str, font: QFont) -> None:
    output = docx.Document()
    _set_up_styles(output, font)
    output.core_properties.title = title
    output.core_properties.author = ""
    output.core_properties.comments = f"Exported from {APP_NAME} {__version__}"
    body = output.paragraphs[0]._element.getparent() if output.paragraphs else None
    if body is not None:  # the template may start with an empty paragraph
        for paragraph in list(output.paragraphs):
            body.remove(paragraph._element)
    for block in blocks(document):
        _add_block(output, block)
    try:
        output.save(str(path))
    except OSError as error:
        raise ExportError(f"Cannot write {path}: {error.strerror or error}") from error


def _set_up_styles(output, font: QFont) -> None:
    base_size = font.pointSizeF() if font.pointSizeF() > 0 else 12.0
    normal = output.styles["Normal"]
    normal.font.name = font.family()
    normal.font.size = Pt(base_size)
    for level in range(1, MAX_HEADING_LEVEL + 1):
        style = output.styles[f"Heading {level}"]
        style.font.name = font.family()
        style.font.color.rgb = RGBColor(0, 0, 0)  # the template's headings are blue
        style.font.size = Pt(round(base_size * HEADING_SCALE.get(level, 1.0), 1))
        _drop_theme_fonts(style)


def _drop_theme_fonts(style) -> None:
    """Theme font references (Calibri Light, …) win over the font name, so remove them."""
    fonts = style.element.rPr.rFonts if style.element.rPr is not None else None
    if fonts is None:
        return
    for attribute in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        fonts.attrib.pop(qn(f"w:{attribute}"), None)


def _add_block(output, block: QTextBlock) -> None:
    block_format = block.blockFormat()
    level = min(block_format.headingLevel(), MAX_HEADING_LEVEL)
    if level > 0:
        paragraph = output.add_heading("", level)
    else:
        paragraph = output.add_paragraph(style=_list_style(block))
    for flag, alignment in ALIGNMENTS:
        if block_format.alignment() & flag:
            paragraph.alignment = alignment
            break
    paragraph.paragraph_format.space_before = Pt(block_format.topMargin() * PX_TO_PT)
    paragraph.paragraph_format.space_after = Pt(block_format.bottomMargin() * PX_TO_PT)
    for item in block:
        fragment = item.fragment()
        char_format = fragment.charFormat()
        for index, part in enumerate(fragment.text().split(LINE_SEPARATOR)):
            run = paragraph.add_run()
            if index:
                run.add_break()
            run.add_text(part)
            if level == 0:  # heading styles are bold already
                run.bold = char_format.fontWeight() >= QFont.Weight.DemiBold or None
            run.italic = char_format.fontItalic() or None
            run.underline = char_format.fontUnderline() or None
            run.font.strike = char_format.fontStrikeOut() or None


def _list_style(block: QTextBlock) -> str | None:
    text_list = block.textList()
    if text_list is None:
        return None
    return "List Number" if text_list.format().style() in NUMBERED_LIST_STYLES else "List Bullet"
