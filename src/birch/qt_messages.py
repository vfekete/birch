"""Drops known-harmless Qt platform messages; everything else is printed as usual.

Set BIRCH_DEBUG=1 to see all messages (see docs/comments-details.md [5]).
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QMessageLogContext, QtMsgType, qInstallMessageHandler

from birch.splash_client import DEBUG_ENV

HARMLESS_MESSAGES = (
    "QWaylandTextInputv3::disableSurface",
    "QWaylandTextInputv3::enableSurface",
    "supports grabbing the mouse only for popup windows",
    "Failed to register with host portal",
)


def is_harmless(message: str) -> bool:
    return any(fragment in message for fragment in HARMLESS_MESSAGES)


def _filter(message_type: QtMsgType, context: QMessageLogContext, message: str) -> None:
    if is_harmless(message):
        return
    category = context.category if context.category and context.category != "default" else ""
    print(f"{category}: {message}" if category else message, file=sys.stderr, flush=True)


def install_message_filter() -> bool:
    """Returns False when BIRCH_DEBUG asks to keep every message."""
    if os.environ.get(DEBUG_ENV):
        return False
    qInstallMessageHandler(_filter)
    return True
