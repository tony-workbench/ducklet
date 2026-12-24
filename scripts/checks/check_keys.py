"""No key, private path or real-looking email address in any file that git tracks or would add.

A finding names the file, the line and the kind, never the value. No files to look at is a failure, not a pass.
"""

from __future__ import annotations

import re
from pathlib import Path

from common import git, run

BINARY = {
    ".mp3", ".mp4", ".mov", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".zip", ".gz", ".pdf", ".wav", ".woff",
    ".woff2",
}  # fmt: skip
KEYS = {
    "Google API key": re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
    "Google OAuth token": re.compile(r"\bAQ\.[0-9A-Za-z_-]{20,}|\b1//0[0-9A-Za-z_-]{20,}"),
    "Anthropic API key": re.compile(r"sk-ant-[0-9A-Za-z_-]{20,}"),
    "OpenAI API key": re.compile(r"\bsk-(?:proj-|svcacct-)?[0-9A-Za-z_-]{20,}"),
    "ElevenLabs API key": re.compile(r"\bsk_[0-9a-f]{40,}"),
    "GitHub token": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[0-9A-Za-z]{30,}|\bgithub_pat_[0-9A-Za-z_]{22,}"),
    "Databricks token": re.compile(r"\bdapi[0-9a-f]{30,}"),
    "FAL key": re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:[0-9a-f]{32}\b"),
    "private key block": re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----"),
    "home folder": re.compile(r"/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|\b[A-Za-z]:\\Users\\[A-Za-z0-9._-]+"),
}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
OK_DOMAINS = {"example.com", "example.org", "example.net", "users.noreply.github.com", "anthropic.com"}
OK_ENDINGS = (".example", ".test")


def listed(root: Path) -> list[Path]:
    """Every file git tracks or would add, that is still there."""
    names = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    return [root / name for name in names if name and (root / name).is_file()]


def findings(path: Path, name: str) -> list[str]:
    """What this file holds that it must not."""
    if path.name == ".env":
        return [f"{name}: a .env file"]
    if path.suffix.lower() in BINARY:
        return []
    out = []
    for n, line in enumerate(path.read_bytes().decode("utf-8", "replace").splitlines(), 1):
        out += [f"{name}:{n}: {kind}" for kind, pattern in KEYS.items() if pattern.search(line)]
        for found in EMAIL.finditer(line):
            domain = found[1].lower()
            if domain not in OK_DOMAINS and not domain.endswith(OK_ENDINGS):
                out.append(f"{name}:{n}: an email address")
    return out


def check(root: Path) -> list[str]:
    files = listed(root)
    if not files:
        return ["git lists no files, so nothing was looked at"]
    return [found for path in files for found in findings(path, path.relative_to(root).as_posix())]


if __name__ == "__main__":
    raise SystemExit(run(check, __doc__))
