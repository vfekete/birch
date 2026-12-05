"""Exporting in a separate process, so a long export never freezes the window and can be cancelled.

Qt's PDF and ODT writers are single calls that keep Python's GIL, so neither
slices nor a thread would keep the UI responsive (docs/comments-details.md
[11]). The window writes the manuscript HTML and a small job file to a
temporary folder and starts Birch again with --export-worker; that process
does the export and reports on stdout: "progress DONE TOTAL", then
"done PATH" or "error MESSAGE". Cancel kills it and removes the partial file.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

import birch
from birch.launcher import WORKER_FLAG


def worker_command(job_path: Path) -> tuple[str, list[str]]:
    """How to start Birch again: the packaged binary itself, or Python with src/main.py."""
    if "__compiled__" in globals():
        return sys.argv[0], [WORKER_FLAG, str(job_path)]
    main_script = Path(birch.__file__).resolve().parents[1] / "main.py"
    return sys.executable, [str(main_script), WORKER_FLAG, str(job_path)]


class ExportProcess(QObject):
    """Same signals as birch.ui.tasks.Task, so the Waiter can show it."""

    progressed = Signal(int, int)
    finished = Signal(object)  # the written Path
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, html: str, key: str, path: Path, font_family: str, font_size: float,
                 title: str, style_sheet: str, parent: QObject | None = None, page_format: str | None = None) -> None:
        super().__init__(parent)
        self.path = path
        self.running = False
        self._folder = Path(tempfile.mkdtemp(prefix="birch-export-"))
        html_path = self._folder / "manuscript.html"
        html_path.write_text(html, encoding="utf-8")
        self._job = self._folder / "job.json"
        self._job.write_text(json.dumps({
            "html": str(html_path), "key": key, "path": str(path), "font_family": font_family,
            "font_size": font_size, "title": title,
            "style_sheet": style_sheet, "page_format": page_format,
        }), encoding="utf-8")
        self._process = QProcess(self)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("QT_QPA_PLATFORM", "offscreen")
        environment.remove("BIRCH_SPLASH_SOCKET")
        self._process.setProcessEnvironment(environment)
        self._process.readyReadStandardOutput.connect(self._read_output)
        self._process.finished.connect(self._process_finished)
        self._process.errorOccurred.connect(self._process_error)
        self._result: str | None = None
        self._error: str | None = None

    def start(self) -> ExportProcess:
        program, arguments = worker_command(self._job)
        self.running = True
        self._process.start(program, arguments)
        return self

    def cancel(self) -> None:
        if not self.running:
            return
        self.running = False
        self._process.kill()
        self._process.waitForFinished(2000)
        self.path.unlink(missing_ok=True)
        self._cleanup()
        self.cancelled.emit()

    def wait(self, milliseconds: int = 60_000) -> bool:
        """Blocks until done (tests)."""
        self._process.waitForFinished(milliseconds)
        self._read_output()
        if self.running:
            self._process_finished(self._process.exitCode(), self._process.exitStatus())
        return self._result is not None

    def _read_output(self) -> None:
        while self._process.canReadLine():
            line = bytes(self._process.readLine()).decode("utf-8", "replace").strip()
            kind, _, rest = line.partition(" ")
            if kind == "progress":
                done, _, total = rest.partition(" ")
                if done.isdigit() and total.isdigit():
                    self.progressed.emit(int(done), int(total))
            elif kind == "done":
                self._result = rest
            elif kind == "error":
                self._error = rest

    def _process_finished(self, exit_code: int, _status) -> None:
        if not self.running:
            return
        self._read_output()
        self.running = False
        self._cleanup()
        if self._result is not None and exit_code == 0:
            self.finished.emit(Path(self._result))
        else:
            detail = self._error or bytes(self._process.readAllStandardError()).decode("utf-8", "replace").strip()
            self.failed.emit(detail or f"The export stopped unexpectedly (exit code {exit_code}).")

    def _process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart and self.running:
            self.running = False
            self._cleanup()
            self.failed.emit(f"Could not start the export: {self._process.errorString()}")

    def _cleanup(self) -> None:
        shutil.rmtree(self._folder, ignore_errors=True)


def run_worker(job_path: str) -> int:
    """The --export-worker side: one export, reported on stdout."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QFont, QGuiApplication, QTextDocument

    from birch.export import ExportError, export_manuscript
    from birch.fonts import load_bundled_fonts
    from birch.ui.editor.loading import without_body_font
    from birch.ui.editor.pages import page_format

    def report(text: str) -> None:
        print(text, flush=True)

    try:
        job = json.loads(Path(job_path).read_text(encoding="utf-8"))
        application = QGuiApplication.instance() or QGuiApplication([sys.argv[0]])  # noqa: F841 (needed for fonts)
        load_bundled_fonts()
        report("progress 1000 4000")
        document = QTextDocument()
        document.setDefaultStyleSheet(job["style_sheet"])
        document.setHtml(without_body_font(Path(job["html"]).read_text(encoding="utf-8")))
        report("progress 2000 4000")
        font = QFont(job["font_family"])
        font.setPointSizeF(job["font_size"])
        def writing(done: int, total: int) -> None:  # 2..4 of 4 while writing
            report(f"progress {2000 + done * 2000 // max(1, total)} 4000")

        written = export_manuscript(document, job["path"], job["key"], font=font,
                                    title=job["title"], paper=page_format(job.get("page_format")),
                                    progress=writing)
        report("progress 4000 4000")
        report(f"done {written}")
        return 0
    except ExportError as error:
        report(f"error {error}")
        return 1
    except Exception as error:  # anything else still has to reach the window as a message
        report(f"error {type(error).__name__}: {error}")
        return 1
