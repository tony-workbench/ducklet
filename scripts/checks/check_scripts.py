"""Every script can be read by Python and answers `--help` with nothing installed but what the app needs, and the shell
scripts are valid shell."""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from common import run

OPTIONAL = ("playwright", "pytest", "ruff", "pyright")  # a reader who installed the app has none of these


def help_of(path: Path) -> subprocess.CompletedProcess[str]:
    """`--help`, with the optional packages out of reach even where they are installed."""
    with tempfile.TemporaryDirectory() as tmp:
        for name in OPTIONAL:
            stand_in = f'raise ModuleNotFoundError("{name} is not installed", name="{name}")\n'
            Path(tmp, f"{name}.py").write_text(stand_in, encoding="utf-8")
        env = os.environ | {"PYTHONPATH": os.pathsep.join([tmp, os.environ.get("PYTHONPATH", "")]).rstrip(os.pathsep)}
        command = [sys.executable, str(path), "--help"]
        return subprocess.run(command, capture_output=True, text=True, timeout=60, env=env)


def check(root: Path) -> list[str]:
    scripts = sorted((root / "scripts").glob("*.py"))
    if not scripts:
        return ["there are no scripts to check"]
    wrong = []
    page_checks = [p for p in (root / "tests" / "ui").glob("*.py") if "def main(" in p.read_text(encoding="utf-8")]
    for path in scripts + sorted(page_checks) + sorted((root / "scripts" / "checks").glob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            wrong.append(f"{path.name}:{exc.lineno}: {exc.msg}")
            continue
        if not ast.get_docstring(tree):
            wrong.append(f"{path.name} does not say what it is for")
        if path.parent.name != "checks" and "def main(" in path.read_text(encoding="utf-8"):
            help_ = help_of(path)
            if help_.returncode:
                wrong.append(f"{path.name} --help ends with {help_.returncode}: {help_.stderr.strip()[-200:]}")
    bash = shutil.which("bash") or "bash"  # by its path: Windows would take the one of WSL before Git's
    for path in (root / "verify.sh", *sorted((root / ".githooks").glob("*"))):
        shell = subprocess.run([bash, "-n", path.as_posix()], capture_output=True, text=True, timeout=60)
        if shell.returncode:
            wrong.append(f"{path.name}: {shell.stderr.strip()[-200:]}")
    return wrong


if __name__ == "__main__":
    raise SystemExit(run(check, __doc__))
