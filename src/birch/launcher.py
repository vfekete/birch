"""Startup sequence: CLI flags, splash handshake, then Qt."""

from __future__ import annotations

import argparse
import sys

from birch import APP_NAME, __version__
from birch.resources import ICON_PATH
from birch.splash_client import SplashClient, debug, launch_bundled_splash
from birch.system_install import InstallPaths, install_if_newer, uninstall


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="birch", description=f"{APP_NAME} story editor")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="remove Birch from ~/.local (binary, menu entry, icons, file type) and exit",
    )
    parser.add_argument("file", nargs="?", help="story file (.birch) to open")
    return parser.parse_known_args(argv)[0]


WORKER_FLAG = "--export-worker"  # Birch started by itself to export in the background


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) == 2 and argv[0] == WORKER_FLAG:
        from birch.export.process import run_worker

        return run_worker(argv[1])
    arguments = parse_arguments(argv)
    if arguments.uninstall:
        return uninstall_from_system()

    compiled = globals().get("__compiled__")  # set by Nuitka in the packaged binary
    launch_bundled_splash(is_compiled=compiled is not None)
    splash = SplashClient.connect_from_env()
    splash.send("starting")
    debug(f"system install: {install_if_newer(compiled, ICON_PATH)}")

    splash.stage("loading_qt")
    from birch.application import run_application

    return run_application(arguments, splash)


def uninstall_from_system() -> int:
    removed = uninstall(InstallPaths.for_user())
    for path in removed:
        print(f"removed {path}")
    if not removed:
        print(f"{APP_NAME} is not installed in ~/.local")
    print("Settings and dictionaries are kept.")
    return 0
