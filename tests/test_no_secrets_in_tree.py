"""No secret, private path or real-looking address in any file under version control (or about to be): the same check
as in verify.sh. tests/test_verify.py shows that it finds what is planted."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_no_secret_or_private_path_in_the_tree():
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout: the files to check are the ones git lists")
    command = [sys.executable, str(ROOT / "scripts" / "checks" / "check_keys.py")]
    done = subprocess.run(command, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
