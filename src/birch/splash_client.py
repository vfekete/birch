"""App side of the splash protocol: newline-delimited text over a Unix socket.

Messages: "starting", optional JSON stage lines, "running". Every call is
best-effort and never raises (see docs/comments-details.md [2]).
"""

from __future__ import annotations

import builtins
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

SOCKET_ENV = "BIRCH_SPLASH_SOCKET"
DEBUG_ENV = "BIRCH_DEBUG"
BUNDLED_SPLASH_NAME = "birch-splash"


class SplashClient:
    def __init__(self, connection: socket.socket | None) -> None:
        self._connection = connection

    @classmethod
    def connect_from_env(cls, attempts: int = 50, retry_delay: float = 0.02) -> SplashClient:
        path = os.environ.get(SOCKET_ENV)
        if not path:
            return cls(None)
        for _ in range(attempts):
            connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                connection.connect(path)
                return cls(connection)
            except OSError:
                connection.close()
                time.sleep(retry_delay)
        return cls(None)

    @property
    def connected(self) -> bool:
        return self._connection is not None

    def send(self, message: str) -> None:
        if self._connection is None:
            return
        try:
            self._connection.sendall((message + "\n").encode("utf-8"))
        except OSError:
            self.close()

    def stage(self, stage: str, detail: str = "") -> None:
        payload = {"stage": stage}
        if detail:
            payload["detail"] = detail
        self.send(json.dumps(payload))

    def running(self) -> None:
        self.send("running")
        self.close()

    def close(self) -> None:
        if self._connection is not None:
            try:
                self._connection.close()
            except OSError:
                pass
            self._connection = None


def debug(message: str) -> None:
    if os.environ.get(DEBUG_ENV):
        print(f"birch: {message}", file=sys.stderr, flush=True)


def launch_bundled_splash(is_compiled: bool) -> None:
    """Packaged binary only: start the splash extracted next to us and export its socket."""
    if not is_compiled or os.environ.get(SOCKET_ENV):
        debug(f"bundled splash skipped (compiled={is_compiled}, socket preset={bool(os.environ.get(SOCKET_ENV))})")
        return
    try:
        binary_dir = getattr(builtins, "__nuitka_binary_dir", None)
        if not binary_dir:
            debug("bundled splash skipped: no __nuitka_binary_dir")
            return
        splash_binary = Path(binary_dir) / BUNDLED_SPLASH_NAME
        if not splash_binary.is_file():
            debug(f"bundled splash skipped: {splash_binary} missing")
            return
        os.chmod(splash_binary, 0o755)
        runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
        socket_path = os.path.join(runtime_dir, f"birch-splash-{os.getpid()}.sock")
        splash_process = subprocess.Popen(
            [str(splash_binary)],
            env={**os.environ, SOCKET_ENV: socket_path},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        # Reap it when it exits, so no zombie process is left behind.
        threading.Thread(target=splash_process.wait, daemon=True).start()
        os.environ[SOCKET_ENV] = socket_path
        debug(f"bundled splash started: {splash_binary}")
    except OSError as error:
        debug(f"bundled splash failed: {error}")
