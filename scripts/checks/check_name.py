"""The package, the command and the product share one name, and the version is the same in both places."""

from __future__ import annotations

import re
from pathlib import Path

from common import run

NAME = "ducklet"


def check(root: Path) -> list[str]:
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    code = (root / "src" / NAME / "__init__.py").read_text(encoding="utf-8")
    wrong = []
    if not re.search(rf'^name = "{NAME}"$', text, re.M):
        wrong.append(f"the package is not named {NAME}")
    if not re.search(rf'^{NAME} = "{NAME}\.__main__:main"$', text, re.M):
        wrong.append(f"the command is not {NAME}")
    package = re.search(r'^version = "([^"]+)"$', text, re.M)
    program = re.search(r'^__version__ = "([^"]+)"', code, re.M)
    if not package or not program or package[1] != program[1]:
        wrong.append("pyproject.toml and __init__.py do not name the same version")
    return wrong


if __name__ == "__main__":
    raise SystemExit(run(check, __doc__))
