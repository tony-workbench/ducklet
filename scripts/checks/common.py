"""What the checks behind verify.sh share: where the repository is, and one way to end.

A check is a function that returns what is wrong, one line each. `run` prints the lines and exits with 1, or says
"ok" and exits with 0; an empty input is something wrong, never a pass.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for part in ("src", "scripts"):
    if str(ROOT / part) not in sys.path:
        sys.path.insert(0, str(ROOT / part))


def git(root: Path, *args: str, text: str | None = None) -> str:
    """What git prints. A git that fails raises: its empty answer must not look like "nothing found"."""
    done = subprocess.run(["git", *args], cwd=root, input=text, capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise RuntimeError(f"git {args[0]} failed: {done.stderr.strip()[:200]}")
    return done.stdout


def run(check: Callable[[Path], list[str]], doc: str | None, argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=doc)
    parser.add_argument("--root", type=Path, default=ROOT, help="the folder to check (default: this repository)")
    args = parser.parse_args(argv)
    try:
        wrong = check(args.root)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        wrong = [f"the check could not run: {type(exc).__name__}: {exc}"]
    print("\n".join(wrong) if wrong else "ok")
    return 1 if wrong else 0
