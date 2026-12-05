from PySide6.QtGui import QTextDocument

from birch.ui.editor.search_panel import SearchPanel, find_all


def document_with(html):
    document = QTextDocument()
    document.setHtml(html)
    return document


HTML = "<p>The raven flew.</p><h1>Raven</h1><p>A raven, then Ravenna and the RAVEN.</p>"


def test_hits_with_chapter_and_context(qapp):
    hits = find_all(document_with(HTML), "raven", case_sensitive=False, whole_words=True)
    assert [h.chapter for h in hits] == ["Before the first chapter", "Raven", "Raven", "Raven"]
    assert hits[0].context == "The [raven] flew."
    assert "[RAVEN]" in hits[-1].context


def test_case_and_whole_word_options(qapp):
    document = document_with(HTML)
    assert len(find_all(document, "raven", case_sensitive=True, whole_words=False)) == 2
    assert len(find_all(document, "Raven", case_sensitive=False, whole_words=False)) == 5
    assert find_all(document, "", False, False) == []


def test_long_context_is_trimmed(qapp):
    text = "x" * 100 + " needle " + "y" * 100
    hit = find_all(document_with(f"<p>{text}</p>"), "needle", False, False)[0]
    assert hit.context.startswith("…") and hit.context.endswith("…")
    assert len(hit.context) < 100


def test_replace_current_and_all(qtbot):
    document = document_with("<p>cat cat cat</p>")
    panel = SearchPanel(document)
    qtbot.addWidget(panel)
    panel.find_edit.setText("cat")
    panel.replace_edit.setText("dog")
    panel.refresh()
    panel.activate(1)
    panel.replace_current()
    assert document.toPlainText() == "cat dog cat"
    assert panel.replace_all() == 2
    assert document.toPlainText() == "dog dog dog"
    document.undo()
    assert document.toPlainText() == "cat dog cat"


def test_activation_emits_range(qtbot):
    document = document_with("<p>one two one</p>")
    panel = SearchPanel(document)
    qtbot.addWidget(panel)
    panel.find_edit.setText("one")
    panel.refresh()
    with qtbot.waitSignal(panel.hit_activated) as signal:
        panel.activate_next()
    assert signal.args == [0, 3]
    with qtbot.waitSignal(panel.hit_activated) as signal:
        panel.activate_next()
    assert signal.args == [8, 11]
