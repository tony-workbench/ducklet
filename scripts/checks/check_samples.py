"""The command lists the ten sample problems."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from common import run

SAMPLES = 10


def check(root: Path) -> list[str]:
    env = os.environ | {"PYTHONPATH": str(root / "src"), "DUCKLET_LESSONS": str(root / "lessons")}
    command = [sys.executable, "-m", "ducklet", "lessons"]
    done = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True, timeout=60)
    if done.returncode:
        return [f"`ducklet lessons` ended with {done.returncode}: {done.stderr.strip()[-300:]}"]
    found = sum(line.startswith("samples/") for line in done.stdout.splitlines())
    return [] if found == SAMPLES else [f"{found} sample problems are listed, not {SAMPLES}"]


if __name__ == "__main__":
    raise SystemExit(run(check, __doc__))
