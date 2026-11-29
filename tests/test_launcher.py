import subprocess
import sys
from pathlib import Path

import pytest

from birch import __version__

ENTRY = Path(__file__).parents[1] / "src" / "main.py"


@pytest.mark.parametrize("flag", ["--version", "--help"])
def test_cli_flags_exit_without_qt(flag):
    result = subprocess.run([sys.executable, str(ENTRY), flag], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0
    if flag == "--version":
        assert __version__ in result.stdout
