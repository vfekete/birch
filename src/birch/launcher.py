"""Startup sequence: CLI flags, splash handshake, then Qt."""

from __future__ import annotations

import argparse
import sys

from birch import APP_NAME, __version__
from birch.splash_client import SplashClient, launch_bundled_splash


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="birch", description=f"{APP_NAME} story editor")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("file", nargs="?", help="story file to open (from v0.2.0)")
    return parser.parse_known_args(argv)[0]


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(sys.argv[1:] if argv is None else argv)

    launch_bundled_splash(is_compiled="__compiled__" in globals())
    splash = SplashClient.connect_from_env()
    splash.send("starting")

    splash.stage("loading_qt")
    from birch.application import run_application

    return run_application(arguments, splash)
