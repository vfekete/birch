import re
from pathlib import Path

from birch import __version__


def test_version_matches_pyproject():
    pyproject = (Path(__file__).parents[1] / "pyproject.toml").read_text()
    assert re.search(r'^version = "(.*)"$', pyproject, re.M).group(1) == __version__


def test_version_is_semantic():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)
