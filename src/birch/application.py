"""Creates the QApplication and main window, then reports "running" to the splash."""

from __future__ import annotations

import argparse
import signal
import sys

from PySide6.QtCore import QLoggingCategory, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from birch import APP_NAME, __version__
from birch.resources import ICON_PATH
from birch.settings import Settings
from birch.splash_client import SplashClient
from birch.ui.main_window import MainWindow


# Harmless Qt Wayland focus noise (see docs/comments-details.md [5]); QT_LOGGING_RULES still overrides it.
QUIET_LOGGING_RULES = "qt.qpa.wayland.textinput=false"


def create_application(argv: list[str]) -> QApplication:
    QLoggingCategory.setFilterRules(QUIET_LOGGING_RULES)
    application = QApplication.instance() or QApplication(argv)
    application.setOrganizationName("birch")
    application.setApplicationName("birch")
    application.setApplicationDisplayName(APP_NAME)
    application.setApplicationVersion(__version__)
    application.setDesktopFileName("birch")
    if ICON_PATH.is_file():
        application.setWindowIcon(QIcon(str(ICON_PATH)))
    return application


def run_application(arguments: argparse.Namespace, splash: SplashClient) -> int:
    application = create_application(sys.argv)
    splash.stage("creating_window")
    window = MainWindow(Settings())
    window.show()

    # Wait for the first real paint before letting the splash go (see docs/comments-details.md [3]).
    application.processEvents()
    application.processEvents()
    splash.running()

    signal.signal(signal.SIGINT, lambda *_: application.quit())
    interrupt_pump = QTimer()
    interrupt_pump.timeout.connect(lambda: None)
    interrupt_pump.start(200)

    return application.exec()
