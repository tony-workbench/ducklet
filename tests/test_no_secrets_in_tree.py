"""No secret, private path or real-looking address in any file under version control (or about to be).

Scans every text file git tracks or would add. A finding names the file, the line and the kind, never the value.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BINARY = {".mp4", ".mov", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".zip", ".gz", ".pdf", ".wav", ".woff", ".woff2"}
KEYS = {
    "Google API key": re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    "Google OAuth token": re.compile(r"\bAQ\.[0-9A-Za-z_-]{20,}|\b1//0[0-9A-Za-z_-]{20,}"),
    "Anthropic API key": re.compile(r"sk-ant-[0-9A-Za-z_-]{20,}"),
    "OpenAI API key": re.compile(r"\bsk-(?:proj-|svcacct-)?[0-9A-Za-z_-]{20,}"),
    "GitHub token": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[0-9A-Za-z]{30,}|\bgithub_pat_[0-9A-Za-z_]{22,}"),
    "FAL key": re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:[0-9a-f]{32}\b"),
    "private key block": re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----"),
    "home folder": re.compile(r"/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|\b[A-Za-z]:\\Users\\[A-Za-z0-9._-]+"),
}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
OK_DOMAINS = {"example.com", "example.org", "example.net", "users.noreply.github.com", "anthropic.com"}


def tracked() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True)
    return [ROOT / line for line in out.stdout.splitlines() if line]


def test_no_secret_or_private_path_in_the_tree():
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout: the files to check are the ones git lists")
    found = []
    files = tracked()
    assert files, "git lists no files"
    for path in files:
        if path.suffix.lower() in BINARY or not path.is_file():
            continue
        if path.name == ".env":
            found.append(f"{path.relative_to(ROOT)}: a .env file")
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for kind, pattern in KEYS.items():
                if pattern.search(line) and path.name != "test_no_secrets_in_tree.py":
                    found.append(f"{path.relative_to(ROOT)}:{n}: {kind}")
            for m in EMAIL.finditer(line):
                if m.group(1).lower() not in OK_DOMAINS and not m.group(1).lower().endswith((".example", ".test")):
                    found.append(f"{path.relative_to(ROOT)}:{n}: an email address")
    assert not found, "\n".join(found[:20])
