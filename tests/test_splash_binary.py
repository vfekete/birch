"""Runs the real splash binary; skipped without make or an X display. It flashes on screen briefly."""

import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest

SPLASH_DIR = Path(__file__).parents[1] / "splash"
SPLASH_BINARY = SPLASH_DIR / "birch-splash"

pytestmark = pytest.mark.skipif(
    not os.environ.get("DISPLAY") or shutil.which("make") is None, reason="needs X display and make"
)


@pytest.fixture(scope="module")
def splash_binary():
    subprocess.run(["make", "--quiet", "-C", str(SPLASH_DIR)], check=True)
    return SPLASH_BINARY


def start_and_connect(splash_binary, tmp_path):
    path = str(tmp_path / "s.sock")
    process = subprocess.Popen([str(splash_binary)], env={**os.environ, "BIRCH_SPLASH_SOCKET": path})
    for _ in range(100):
        try:
            connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            connection.connect(path)
            return process, connection
        except OSError:
            connection.close()
            time.sleep(0.02)
    process.kill()
    pytest.fail("splash never listened")


def test_exits_after_running(splash_binary, tmp_path):
    process, connection = start_and_connect(splash_binary, tmp_path)
    connection.sendall(b'starting\n{"stage": "loading_qt"}\nrunning\n')
    assert process.wait(timeout=5) == 0
    connection.close()


def test_exits_when_app_disconnects(splash_binary, tmp_path):
    process, connection = start_and_connect(splash_binary, tmp_path)
    connection.sendall(b"starting\n")
    connection.close()
    assert process.wait(timeout=5) == 0
