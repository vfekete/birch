"""Long work in small slices on the UI thread, with an optional waiter (progress dialog).

Most heavy work here is Qt calls on the manuscript's QTextDocument. A Python
thread doesn't help with those: the document belongs to the UI thread, and
PySide keeps the GIL during calls such as setHtml() or toHtml(), so the UI
would freeze anyway (docs/comments-details.md [11]). Instead a task is a
generator that does a little work per step and yields its progress; the
runner calls it for a time budget per event-loop turn, so the window keeps
repainting and answering, and cancelling is just "stop calling it".
"""

from __future__ import annotations

import time
from collections.abc import Callable, Generator

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QProgressDialog, QPushButton, QWidget

from birch.ui.tooltips import set_tip

SLICE_MS = 25  # work per event-loop turn
WAITER_DELAY_MS = 400  # tasks that finish sooner never show the waiter
PROGRESS_STEPS = 1000

Progress = tuple[int, int]  # (done, total); total 0 = unknown
Steps = Generator[Progress | None, None, object]


class Task(QObject):
    """Runs steps in slices. The first slice runs right away, so short tasks finish inside start()."""

    progressed = Signal(int, int)
    finished = Signal(object)  # the generator's return value
    cancelled = Signal()

    def __init__(self, steps: Steps, parent: QObject | None = None, slice_ms: int | None = None) -> None:
        super().__init__(parent)
        self._steps = steps
        self._slice = (SLICE_MS if slice_ms is None else slice_ms) / 1000
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._run_slice)
        self.running = False
        self.done = False
        self.result: object = None

    def start(self) -> Task:
        self.running = True
        self._run_slice()
        if self.running:
            self._timer.start()
        return self

    def cancel(self) -> None:
        if not self.running:
            return
        self.running = False
        self._timer.stop()
        self._steps.close()
        self.cancelled.emit()

    def run_to_end(self) -> object:
        """Finishes synchronously (tests, shutdown)."""
        while self.running:
            self._run_slice(budget=float("inf"))
        return self.result

    def _run_slice(self, budget: float | None = None) -> None:
        deadline = time.perf_counter() + (self._slice if budget is None else budget)
        progress = None
        try:
            while self.running:
                progress = next(self._steps) or progress
                if time.perf_counter() >= deadline:
                    break
        except StopIteration as stop:
            self._timer.stop()
            if progress is not None:
                self.progressed.emit(*progress)  # the last slice's progress, e.g. 100 %
            self.running = False
            self.done = True
            self.result = stop.value
            self.finished.emit(stop.value)
            return
        if progress is not None:
            self.progressed.emit(*progress)


class Waiter(QObject):
    """A window-modal progress dialog with Cancel for one task; shown only if the task takes a while."""

    def __init__(self, parent: QWidget, label: str, task: Task) -> None:
        super().__init__(parent)
        self.task = task
        self.dialog = QProgressDialog(label, "Cancel", 0, 0, parent)
        self.dialog.setWindowTitle("Please wait")
        self.dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self.dialog.setMinimumDuration(0)
        self.dialog.setAutoClose(False)
        self.dialog.setAutoReset(False)
        self.dialog.canceled.connect(task.cancel)
        cancel = QPushButton("Cancel")
        set_tip(cancel, "Cancel", "Stops it.", keys="Esc")
        self.dialog.setCancelButton(cancel)
        self.dialog.hide()
        self._latest: Progress = (0, 0)
        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.timeout.connect(self._show)
        task.progressed.connect(self._progress)
        task.finished.connect(self._close)
        task.cancelled.connect(self._close)
        failed = getattr(task, "failed", None)  # e.g. ExportProcess
        if failed is not None:
            failed.connect(self._close)

    def set_label(self, text: str) -> None:
        self.dialog.setLabelText(text)

    def arm(self) -> None:
        if self.task.running:
            self._show_timer.start(WAITER_DELAY_MS)
        else:
            self._close()

    def _show(self) -> None:
        if self.task.running:
            self.dialog.show()
            self._apply_progress()

    def _progress(self, done: int, total: int) -> None:
        self._latest = (done, total)
        # setValue() would show the dialog by itself, even for a task that is about to finish.
        if self.dialog.isVisible():
            self._apply_progress()

    def _apply_progress(self) -> None:
        done, total = self._latest
        if total > 0:
            self.dialog.setMaximum(PROGRESS_STEPS)
            self.dialog.setValue(min(PROGRESS_STEPS, int(done * PROGRESS_STEPS / total)))
        else:
            self.dialog.setMaximum(0)

    def _close(self, *_args) -> None:
        self._show_timer.stop()
        self.dialog.close()
        self.dialog.deleteLater()
        self.deleteLater()


def run_with_waiter(parent: QWidget, label: str, steps: Steps,
                    on_finished: Callable[[object], None] | None = None,
                    on_cancelled: Callable[[], None] | None = None) -> Task:
    """Starts steps; shows a waiter after a short delay if they're not done; calls back at the end."""
    task = Task(steps, parent)
    if on_finished is not None:
        task.finished.connect(on_finished)
    if on_cancelled is not None:
        task.cancelled.connect(on_cancelled)
    waiter = Waiter(parent, label, task)
    task.start()
    waiter.arm()
    return task
