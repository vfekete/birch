import subprocess
import sys
from pathlib import Path

from birch.qt_messages import is_harmless

SRC = Path(__file__).parents[1] / "src"

SCRIPT = """
import sys
sys.path.insert(0, {src!r})
from PySide6.QtCore import qWarning
from birch.qt_messages import install_message_filter
install_message_filter()
qWarning("This plugin supports grabbing the mouse only for popup windows")
qWarning("something important")
"""


def test_known_messages_are_harmless():
    assert is_harmless("This plugin supports grabbing the mouse only for popup windows")
    assert is_harmless('Failed to register with host portal QDBusError("x")')
    assert not is_harmless("QFile: cannot open story.birch")


def run_script(debug: bool) -> str:
    env = {"PATH": "/usr/bin:/bin", "QT_QPA_PLATFORM": "offscreen"}
    if debug:
        env["BIRCH_DEBUG"] = "1"
    result = subprocess.run([sys.executable, "-c", SCRIPT.format(src=str(SRC))],
                            capture_output=True, text=True, env=env, timeout=30)
    return result.stderr


def test_filter_drops_harmless_and_keeps_the_rest():
    stderr = run_script(debug=False)
    assert "something important" in stderr
    assert "grabbing the mouse" not in stderr


def test_debug_shows_everything():
    stderr = run_script(debug=True)
    assert "grabbing the mouse" in stderr and "something important" in stderr
