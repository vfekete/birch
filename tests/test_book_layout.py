"""Book layout: justified paragraphs, the bundled book font and the story's page size."""

import zipfile

import docx
import pytest
from docx.enum.text import WD_ALIGN_PARAGRAPH
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QTextDocument, QTextFormat
from PySide6.QtPdf import QPdfDocument

from birch.export import export_manuscript
from birch.export.prepare import export_document
from birch.fonts import BOOK_FONT_FAMILY, font_files
from birch.model.story import Story
from birch.settings import KEY_FONT_FAMILY
from birch.storage.birch_file import save_story
from birch.ui.editor.manuscript_editor import DEFAULT_STYLE_SHEET, ManuscriptEditor
from birch.ui.editor.ornaments import SCENE_BREAK_TEXT
from birch.ui.editor.pages import (
    DEFAULT_PAGE_FORMAT, PAGE_FORMAT_SETTING, PAGE_FORMATS, REGION_EU, REGION_US, page_format, page_geometry,
)
from birch.ui.main_window import MainWindow

MANUSCRIPT = ("<h1>The River</h1><p>Anna walked to the river and it was quiet.</p>"
              "<p align='center'>* * *</p><p>Later the wind came.</p>")
POINTS_PER_MM = 72 / 25.4


# --- the font ----------------------------------------------------------------------------------

def test_book_font_ships_with_birch_and_is_registered(bundled_fonts):
    names = {path.name for path in font_files()}
    assert {"EBGaramond-Regular.ttf", "EBGaramond-Italic.ttf", "EBGaramond-Bold.ttf",
            "EBGaramond-BoldItalic.ttf", "OFL.txt"} - names == {"OFL.txt"}  # the licence isn't a font
    assert BOOK_FONT_FAMILY in bundled_fonts
    assert BOOK_FONT_FAMILY in QFontDatabase.families()


def test_book_font_is_the_default(settings):
    assert settings.editor_font.family() == BOOK_FONT_FAMILY
    settings._store.setValue(KEY_FONT_FAMILY, "Serif")  # what 1.2 stored without the user choosing it
    assert settings.editor_font.family() == BOOK_FONT_FAMILY
    settings.editor_font = QFont("DejaVu Sans", 11)
    assert settings.editor_font.family() == "DejaVu Sans"


# --- page sizes --------------------------------------------------------------------------------

def test_a5_is_the_default_and_unknown_keys_fall_back_to_it():
    assert DEFAULT_PAGE_FORMAT == "a5"
    assert page_format().key == page_format(None).key == page_format("folio").key == "a5"
    assert (page_format().width_mm, page_format().height_mm) == (148, 210)


def test_european_and_us_sizes():
    regions = {paper.region for paper in PAGE_FORMATS}
    assert regions == {REGION_EU, REGION_US}
    keys = {paper.key for paper in PAGE_FORMATS}
    assert {"a4", "a5", "b5", "letter", "us_trade", "digest"} <= keys
    assert len(keys) == len(PAGE_FORMATS)
    assert page_format("us_trade").label == "Trade — 6 × 9 in"
    assert page_format("a5").label == "A5 — 148 × 210 mm"
    assert page_format("mass_market").label == "Mass-market paperback — 4.25 × 6.87 in"
    letter = page_format("letter").page_size().size(page_format("letter").page_size().Unit.Inch)
    assert (letter.width(), letter.height()) == pytest.approx((8.5, 11))


def test_page_geometry_follows_the_format():
    a5 = page_geometry(25.4, page_format("a5"))  # 1 px per mm
    assert (a5.width, a5.height, a5.margin) == (148, 210, pytest.approx(17))
    assert page_geometry(25.4, page_format("a4")).text_width > a5.text_width


# --- justified text ----------------------------------------------------------------------------

def test_editor_justifies_paragraphs_but_keeps_centred_ones(qtbot):
    editor = ManuscriptEditor()
    qtbot.addWidget(editor)
    editor.setHtml(MANUSCRIPT)
    assert editor.document().defaultTextOption().alignment() == Qt.AlignmentFlag.AlignJustify
    paragraph = editor.document().findBlockByNumber(1)
    assert not paragraph.blockFormat().hasProperty(QTextFormat.Property.BlockAlignment)
    assert editor.document().findBlockByNumber(2).blockFormat().alignment() & Qt.AlignmentFlag.AlignHCenter


def test_paragraph_after_a_scene_break_is_justified_again(qtbot):
    editor = ManuscriptEditor()
    qtbot.addWidget(editor)
    editor.setHtml("<p>Text</p>")
    editor.insert_scene_break(next(iter(SCENE_BREAK_TEXT)))
    block = editor.textCursor().block()
    assert not block.blockFormat().hasProperty(QTextFormat.Property.BlockAlignment)
    assert block.previous().blockFormat().alignment() & Qt.AlignmentFlag.AlignHCenter


def test_justified_lines_reach_the_right_edge(qtbot):
    editor = ManuscriptEditor()
    qtbot.addWidget(editor)
    document = editor.document()
    document.setTextWidth(300)
    document.setPlainText("word " * 60)
    document.documentLayout()
    block = document.begin()
    line = block.layout().lineAt(0)
    right = max(run.boundingRect().right() for run in line.glyphRuns())
    assert right == pytest.approx(line.width(), abs=0.5)


@pytest.fixture
def source(qapp):
    editor = ManuscriptEditor()
    editor.document().setDefaultStyleSheet(DEFAULT_STYLE_SHEET)
    editor.setHtml(MANUSCRIPT)
    yield editor.document()
    editor.deleteLater()


def test_export_document_marks_body_paragraphs_justified(source):
    document = export_document(source, QFont(BOOK_FONT_FAMILY, 12))
    alignments = []
    block = document.begin()
    while block.isValid():
        alignments.append(block.blockFormat().alignment())
        block = block.next()
    assert alignments[1] == alignments[3] == Qt.AlignmentFlag.AlignJustify
    assert alignments[2] & Qt.AlignmentFlag.AlignHCenter


# --- exports use the page size --------------------------------------------------------------------

def export(source, tmp_path, key, paper=None):
    return export_manuscript(source, tmp_path / "story", key, font=QFont(BOOK_FONT_FAMILY, 12), title="Tale",
                             paper=paper)


@pytest.mark.parametrize("key", [None, "us_trade"])
def test_pdf_has_the_page_size(source, tmp_path, key):
    paper = page_format(key)
    pdf = QPdfDocument()
    assert pdf.load(str(export(source, tmp_path, "pdf", page_format(key) if key else None))) == \
        QPdfDocument.Error.None_
    size = pdf.pagePointSize(0)
    assert (size.width(), size.height()) == pytest.approx(
        (paper.width_mm * POINTS_PER_MM, paper.height_mm * POINTS_PER_MM), abs=1.5)
    assert "Anna walked" in pdf.getAllText(0).text()


def test_docx_has_the_page_size_and_justified_paragraphs(source, tmp_path):
    output = docx.Document(str(export(source, tmp_path, "docx", page_format("digest"))))
    section = output.sections[0]
    assert section.page_width.mm == pytest.approx(139.7, abs=0.1)
    assert section.left_margin.mm == pytest.approx(page_format("digest").margin_mm, abs=0.1)
    paragraphs = output.paragraphs
    assert paragraphs[1].alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert paragraphs[2].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert output.styles["Normal"].font.name == BOOK_FONT_FAMILY


def test_odt_has_the_page_size_and_justified_paragraphs(source, tmp_path):
    path = export(source, tmp_path, "odt", page_format("a5"))
    with zipfile.ZipFile(path) as archive:
        assert archive.namelist()[0] == "mimetype"
        styles = archive.read("styles.xml").decode()
        manifest = archive.read("META-INF/manifest.xml").decode()
        content = archive.read("content.xml").decode()
    assert 'fo:page-width="148mm"' in styles and 'fo:page-height="210mm"' in styles
    assert 'manifest:full-path="styles.xml"' in manifest
    assert 'fo:text-align="justify"' in content


# --- the window ----------------------------------------------------------------------------------

@pytest.fixture
def window(qtbot, settings):
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


def test_page_size_menu_stores_the_size_in_the_story(qtbot, window, tmp_path):
    assert window.page_format_actions["a5"].isChecked()
    window.page_format_actions["letter"].trigger()
    assert window.document.story.document_settings[PAGE_FORMAT_SETTING] == "letter"
    assert window.document.modified
    assert window.chapters_view.page_format.key == "letter"

    story = Story()
    story.manuscript_html = MANUSCRIPT
    story.document_settings[PAGE_FORMAT_SETTING] = "b5"
    path = tmp_path / "s.birch"
    save_story(story, path)
    window.document.set_modified(False)
    assert window.open_path(str(path))
    qtbot.waitUntil(lambda: not window._loading_story)
    assert window.page_format_actions["b5"].isChecked()
    assert window.chapters_view.page_format.key == "b5"


def test_page_view_uses_the_page_size(qtbot, window):
    window.chapters_view.set_page_options(True, False, False)
    a5_width = window.chapters_view.page_view.page_geometry.width
    window.page_format_actions["a4"].trigger()
    qtbot.waitUntil(lambda: window.chapters_view.page_view.page_geometry.width > a5_width)
    geometry = window.chapters_view.page_view.page_geometry
    assert geometry.width / geometry.height == pytest.approx(210 / 297, abs=0.01)


def test_page_size_menu_is_off_in_read_only_mode(qtbot, window, tmp_path):
    story = Story()
    story.manuscript_html = MANUSCRIPT
    path = tmp_path / "s.birch"
    save_story(story, path)
    assert window.open_path(str(path), read_only=True)
    qtbot.waitUntil(lambda: not window._loading_story)
    assert not window.page_format_menu.isEnabled()
    window.choose_page_format("letter")
    assert PAGE_FORMAT_SETTING not in window.document.story.document_settings


# --- headings and the stored font -------------------------------------------------------------------

def test_headings_are_not_stretched_and_enter_after_one_gives_body_text(qtbot):
    from PySide6.QtTest import QTest

    editor = ManuscriptEditor()
    qtbot.addWidget(editor)
    editor.setHtml("<p>Intro</p>")
    editor.insert_chapter("A rather long chapter title that would be stretched")
    heading = editor.document().findBlockByNumber(1)
    assert heading.blockFormat().headingLevel() == 1
    assert heading.blockFormat().alignment() == Qt.AlignmentFlag.AlignLeft
    body = editor.textCursor().block()
    assert not body.blockFormat().hasProperty(QTextFormat.Property.BlockAlignment)
    cursor = editor.textCursor()
    cursor.setPosition(heading.position() + heading.length() - 1)
    editor.setTextCursor(cursor)
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QTest.keyClicks(editor, "Text")
    typed = editor.textCursor().block()
    assert typed.text() == "Text" and typed.blockFormat().headingLevel() == 0
    assert not typed.blockFormat().hasProperty(QTextFormat.Property.BlockAlignment)
    editor.undo()  # the typing
    editor.undo()  # Enter, alignment included
    assert editor.document().blockCount() == 3


def test_headings_get_left_alignment_back_after_loading(qtbot):
    from birch.ui.editor.chapters_view import ChaptersView

    view = ChaptersView()
    qtbot.addWidget(view)
    view.load_manuscript(MANUSCRIPT, 100, 0)
    qtbot.waitUntil(lambda: view.text_stack.isEnabled())
    assert view.document.begin().blockFormat().alignment() == Qt.AlignmentFlag.AlignLeft
    assert not view.document.findBlockByNumber(1).blockFormat().hasProperty(QTextFormat.Property.BlockAlignment)


def test_the_font_a_story_was_saved_with_doesnt_stick(qtbot):
    from birch.ui.editor.chapters_view import ChaptersView
    from birch.ui.editor.loading import without_body_font

    saved = ("<html><head></head><body style=\" font-family:'Sans Serif'; font-size:9pt; font-weight:400;"
             " font-style:normal;\"><p>Plain <span style=\" font-family:'DejaVu Sans Mono';\">code</span></p>"
             "</body></html>")
    assert "font" not in without_body_font(saved).split("<p>")[0]
    assert "DejaVu Sans Mono" in without_body_font(saved)
    view = ChaptersView()
    qtbot.addWidget(view)
    view.editor.set_base_font(QFont(BOOK_FONT_FAMILY, 12))
    view.load_manuscript(saved, 100, 0)
    qtbot.waitUntil(lambda: view.text_stack.isEnabled())
    fragments = view.document.begin().begin()
    plain = fragments.fragment().charFormat()
    assert not plain.hasProperty(QTextFormat.Property.FontFamilies)
    assert not plain.hasProperty(QTextFormat.Property.FontPointSize)
    fragments += 1
    assert fragments.fragment().charFormat().fontFamilies() == ["DejaVu Sans Mono"]


def test_chapters_pasted_between_stories_take_the_story_font(qapp):
    from birch.ui.editor.chapters import chapters_from_mime, chapters_to_mime

    source = QTextDocument()
    source.setDefaultFont(QFont("DejaVu Sans", 9))
    source.setHtml("<h1>One</h1><p>Text</p>")
    contents = chapters_from_mime(chapters_to_mime(source, [0]))
    target = QTextDocument()
    from birch.ui.editor.chapters import rewrite_chapters

    rewrite_chapters(target, contents)
    block = target.lastBlock()
    assert block.text() == "Text"
    assert not block.begin().fragment().charFormat().hasProperty(QTextFormat.Property.FontFamilies)
