"""Birch entry point. Keep imports light: the splash must connect before Qt loads."""

import sys

from birch.launcher import main

if __name__ == "__main__":
    sys.exit(main())
