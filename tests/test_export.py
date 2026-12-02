import xml.etree.ElementTree as ElementTree
import zipfile

import docx
import pytest
from PySide6.QtGui import QFont, QTextDocument
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QMessageBox

from birch.export import FORMATS, ExportError, export_manuscript
from birch.export.prepare import export_document
from birch.export.writers import TEXT_NS
from birch.ui.editor.manuscript_editor import DEFAULT_STYLE_SHEET
from birch.ui.editor.ornaments import ASTERISM, DIAMONDS, LINE, NONE
from birch.ui.main_window import MainWindow

MANUSCRIPT = (
    "<h1>The River</h1>"
    "<p>Anna walked to the <i>cold</i> river and it was <b>quiet</b>.</p>"
    "<p align='center'>* * *</p>"
    "<p>Later the wind came.</p>"
    "<h1>The Forest</h1>"
    "<h2>Morning</h2>"
    "<p>Birds sang.</p>"
)
FONT = QFont("DejaVu Serif", 12)


@pytest.fixture
def source(qapp):
    document = QTextDocument()
    document.setDefaultStyleSheet(DEFAULT_STYLE_SHEET)
    document.setHtml(MANUSCRIPT)
    return document


def export(source, tmp_path, key, style=DIAMONDS, name="story"):
    return export_manuscript(source, tmp_path / name, key, font=FONT, delimiter_style=style, title="Tale")


def outline(document: QTextDocument) -> list[str]:
    lines, block = [], document.begin()
    while block.isValid():
        level = block.blockFormat().headingLevel()
        lines.append(f"{'H%d' % level if level else 'p'}:{block.text()}")
        block = block.next()
    return lines


def odt_paragraphs(path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        root = ElementTree.fromstring(archive.read("content.xml"))
    result = []
    for element in root.iter():
        if element.tag == f"{{{TEXT_NS}}}h":
            result.append(f"H{element.get(f'{{{TEXT_NS}}}outline-level')}:{''.join(element.itertext())}")
        elif element.tag == f"{{{TEXT_NS}}}p":
            result.append(f"p:{''.join(element.itertext())}")
    return result


# --- the prepared document -------------------------------------------------

def test_delimiters_go_between_chapters_only(source):
    assert outline(export_document(source, FONT, DIAMONDS)) == [
        "H1:The River", "p:Anna walked to the cold river and it was quiet.", "p:* * *",
        "p:Later the wind came.", "p:◆ ◆ ◆", "H1:The Forest", "H2:Morning", "p:Birds sang.",
    ]


@pytest.mark.parametrize("style, text", [(ASTERISM, "⁂"), (LINE, "———")])
def test_delimiter_style_is_written_as_text(source, style, text):
    assert f"p:{text}" in outline(export_document(source, FONT, style))


def test_no_delimiter_style_adds_nothing(source):
    assert outline(export_document(source, FONT, NONE)) == outline(source)


def test_headings_get_explicit_sizes(source):
    document = export_document(source, FONT, DIAMONDS)
    heading = next(iter(document.findBlockByNumber(0))).fragment()
    assert heading.charFormat().fontPointSize() == pytest.approx(24.0)  # 2x, as in the editor
    assert document.defaultFont().pointSizeF() == 12


def test_export_leaves_the_editor_document_alone(source):
    before = source.toHtml()
    export_document(source, FONT, DIAMONDS)
    assert source.toHtml() == before
    assert not source.isUndoAvailable()


# --- the files ------------------------------------------------------------

def test_pdf_contains_headings_and_text(source, tmp_path):
    path = export(source, tmp_path, "pdf")
    assert path.name == "story.pdf"
    pdf = QPdfDocument()
    assert pdf.load(str(path)) == QPdfDocument.Error.None_
    text = "".join(pdf.getAllText(page).text() for page in range(pdf.pageCount()))
    for expected in ("The River", "cold", "◆ ◆ ◆", "The Forest", "Morning", "Birds sang."):
        assert expected in text
    assert pdf.metaData(QPdfDocument.MetaDataField.Title) == "Tale"


def test_odt_has_outline_headings(source, tmp_path):
    path = export(source, tmp_path, "odt")
    assert odt_paragraphs(path) == [
        "H1:The River", "p:Anna walked to the cold river and it was quiet.", "p:* * *",
        "p:Later the wind came.", "p:◆ ◆ ◆", "H1:The Forest", "H2:Morning", "p:Birds sang.",
    ]
    with zipfile.ZipFile(path) as archive:
        first = archive.infolist()[0]
        assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
        assert b'fo:font-size="24pt"' in archive.read("content.xml")
    assert not (tmp_path / "story.odt.tmp").exists()


def test_odt_keeps_lists(qapp, tmp_path):
    document = QTextDocument()
    document.setHtml("<h1>One</h1><ul><li>first</li><li>second</li></ul><h1>Two</h1>")
    path = export(document, tmp_path, "odt")
    assert odt_paragraphs(path) == ["H1:One", "p:first", "p:second", "p:◆ ◆ ◆", "H1:Two"]


def test_docx_maps_headings_and_formatting(source, tmp_path):
    path = export(source, tmp_path, "docx")
    output = docx.Document(str(path))
    assert [(p.style.name, p.text) for p in output.paragraphs] == [
        ("Heading 1", "The River"), ("Normal", "Anna walked to the cold river and it was quiet."),
        ("Normal", "* * *"), ("Normal", "Later the wind came."), ("Normal", "◆ ◆ ◆"),
        ("Heading 1", "The Forest"), ("Heading 2", "Morning"), ("Normal", "Birds sang."),
    ]
    runs = {run.text: run for run in output.paragraphs[1].runs}
    assert runs["cold"].italic and not runs["cold"].bold
    assert runs["quiet"].bold
    assert output.paragraphs[4].alignment == docx.enum.text.WD_ALIGN_PARAGRAPH.CENTER
    assert output.styles["Normal"].font.name == "DejaVu Serif"
    assert output.core_properties.title == "Tale"


def test_docx_keeps_line_breaks(qapp, tmp_path):
    document = QTextDocument()
    document.setPlainText("first line second line")
    output = docx.Document(str(export(document, tmp_path, "docx")))
    assert output.paragraphs[0].text == "first line\nsecond line"


def test_markdown(source, tmp_path):
    text = export(source, tmp_path, "markdown").read_text(encoding="utf-8")
    assert text.startswith("# The River\n")
    assert "*cold*" in text and "**quiet**" in text
    assert "\n◆ ◆ ◆\n" in text
    assert "\n# The Forest\n" in text and "\n## Morning\n" in text


def test_extension_is_added_once(source, tmp_path):
    assert export(source, tmp_path, "markdown", name="tale.md").name == "tale.md"
    assert export(source, tmp_path, "docx", name="tale.v2").name == "tale.v2.docx"


@pytest.mark.parametrize("key", [export_format.key for export_format in FORMATS])
def test_unwritable_target_raises_export_error(source, tmp_path, key):
    with pytest.raises(ExportError):
        export_manuscript(source, tmp_path / "missing" / "story", key, font=FONT,
                          delimiter_style=DIAMONDS, title="Tale")


# --- the File menu --------------------------------------------------------

@pytest.fixture
def window(qtbot, settings):
    window = MainWindow(settings)
    window.show()
    yield window
    window.document.set_modified(False)
    window.close()
    window.deleteLater()


def wait_for_export(window, qtbot):
    job = window.export_job
    qtbot.waitUntil(lambda: not job.running, timeout=60_000)
    return job


def test_export_from_menu_runs_in_a_separate_process(window, tmp_path, monkeypatch, settings, qtbot):
    asked = []
    monkeypatch.setattr(window, "ask_export_path", lambda key: asked.append(key) or str(tmp_path / "out"))
    window.manuscript_editor.insert_chapter("Chapter 1")
    window.manuscript_editor.textCursor().insertText("Hello")
    window.export_actions["docx"].trigger()
    assert asked == ["docx"]
    wait_for_export(window, qtbot)
    assert [p.text for p in docx.Document(str(tmp_path / "out.docx")).paragraphs] == ["Chapter 1", "Hello"]
    assert settings.last_export_directory == str(tmp_path)
    assert "Exported to" in window.statusBar().currentMessage()
    assert window.document.modified  # exporting is not saving


def test_export_can_be_cancelled(window, tmp_path, monkeypatch, qtbot):
    monkeypatch.setattr(window, "ask_export_path", lambda key: str(tmp_path / "out"))
    window.manuscript_editor.setPlainText("text " * 1000)
    assert window.export_story("pdf")
    window.export_job.cancel()
    assert not window.export_job.running
    assert not (tmp_path / "out.pdf").exists()
    assert "cancelled" in window.statusBar().currentMessage()


def test_export_cancelled_dialog(window, monkeypatch):
    monkeypatch.setattr(window, "ask_export_path", lambda key: "")
    assert not window.export_story("pdf")


def test_unwritable_target_is_reported_at_once(window, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(window, "ask_export_path", lambda key: str(tmp_path / "missing" / "out"))
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: shown.append(args[1:3]))
    assert not window.export_story("odt")
    assert shown and shown[0][0] == "Cannot export"


def test_worker_reports_errors(window, tmp_path, monkeypatch, qtbot):
    from birch.export.process import ExportProcess

    target = tmp_path / "out.odt"
    job = ExportProcess("<p>x</p>", "nonsense", target, "Serif", 12, DIAMONDS, "T", "")
    failures = []
    job.failed.connect(failures.append)
    job.start()
    job.wait()
    assert failures and "unknown export format" in failures[0]


def test_default_export_name_follows_the_story(window, tmp_path, monkeypatch, settings):
    from PySide6.QtWidgets import QFileDialog

    seen = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (seen.append(args[2]), ("", ""))[1])
    settings.last_export_directory = str(tmp_path)
    window.export_story("pdf")
    assert seen == [str(tmp_path / "Untitled.pdf")]
