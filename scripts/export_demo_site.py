"""Builds the recorded demo site in docs/demo/ from the real page code. Standard library only.

    python scripts/export_demo_site.py

It copies index.html, the styles, the scripts and the assets from src/studyfriend/ui/ and changes one thing:
index.html gets `data-demo="1"` on <html> and a Content-Security-Policy meta tag (GitHub Pages cannot send the
header). With that attribute api.js answers from the recordings (demo.js) instead of a server. data.json,
recordings/ and audio/ are written by scripts/record_demo.py and are left alone here.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "src" / "studyfriend" / "ui"
OUT = ROOT / "docs" / "demo"
# The server's policy (web.py) without frame-ancestors, which a meta tag cannot set.
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
       "connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'")
KEPT = {"data.json", "recordings", "audio", "README.md"}  # the recordings and the notes: never touched here


def export(out: Path = OUT) -> list[str]:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.iterdir():  # drop the last export, keep the recordings
        if old.name not in KEPT:
            shutil.rmtree(old) if old.is_dir() else old.unlink()
    written = []
    for src in sorted(UI.iterdir()):
        if src.is_file() and src.suffix in (".js", ".css"):
            shutil.copyfile(src, out / src.name)
            written.append(src.name)
    shutil.copytree(UI / "assets", out / "assets", ignore=shutil.ignore_patterns(".*"))
    written.append("assets/")
    page = (UI / "index.html").read_text()
    page = page.replace('<html lang="en">', '<html lang="en" data-demo="1">', 1)
    page = page.replace('<meta name="page-token" content="__TOKEN__">',
                        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">', 1)
    if 'data-demo="1"' not in page or "__TOKEN__" in page:
        raise SystemExit("index.html has changed: update export_demo_site.py.")
    (out / "index.html").write_text(page)
    written.append("index.html")
    return written


if __name__ == "__main__":
    print("wrote", ", ".join(export()))
    sys.exit(0)
