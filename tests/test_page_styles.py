"""scripts/checks/check_styles.py finds a value that should be a token, and lets one with a reason pass."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "scripts" / "checks" / "check_styles.py"


def check(root: Path) -> tuple[int, str]:
    done = subprocess.run(
        [sys.executable, str(CHECK), "--root", str(root)], capture_output=True, text=True, timeout=60, check=False
    )
    return done.returncode, done.stdout.strip()


@pytest.mark.parametrize(
    "rule,found",
    [
        (".a { width: 37px; }", "width: 37px has no token"),
        (".a { color: #123456; }", "#123456 has no token"),
        (".a { color: rgba(1, 2, 3, 0.5); }", "rgba(1, 2, 3, 0.5) has no token"),
        (".a {\n  /* ad-hoc: a reason */\n  gap: 8px;\n}", "gap: 8px has a token"),
        ("@media (max-width: 820px) { .a { top: 7px; } }", "top: 7px has no token"),
        ("/* ad-hoc: outside the rule */ .a { width: 37px; }", "width: 37px has no token"),
        (".a { width: 37px; /* ad-hoc: a reason */ }", ""),
        ("@keyframes b { /* ad-hoc: a hop */ from { top: 7px; } }", ""),
        (".a { border: 1px solid var(--line); min-height: 100dvh; margin: 0; }", ""),
        (".a { background: url('x-37px.png'); }", ""),
        ("@media (max-width: 820px) { .a { gap: var(--xs); } }", ""),
    ],
)
def test_a_raw_value_needs_a_reason(tmp_path, rule, found):
    ui = tmp_path / "src" / "ducklet" / "ui"
    ui.mkdir(parents=True)
    (ui / "tokens.css").write_text(":root { --xs: 8px; }")
    (ui / "a.css").write_text(rule)
    code, said = check(tmp_path)
    assert (code, said) == (0, "ok") if not found else (code == 1 and found in said), said


def test_the_sheets_of_the_page_pass():
    assert check(ROOT) == (0, "ok")
