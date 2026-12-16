"""Builds the recorded demo site in docs/demo/ from the real page code. Standard library only.

    python scripts/export_demo_site.py

It copies index.html, the styles, the scripts and the assets from src/ducklet/ui/ and changes one thing:
index.html gets `data-demo="1"` on <html> and a Content-Security-Policy meta tag (GitHub Pages cannot send the
header). With that attribute api.js answers from the recordings (demo.js) instead of a server. data.json,
recordings/ and audio/ are written by scripts/record_demo.py and are left alone here. results.json, the Results
screen's leak test, is copied from results/leak-report.json the way the server sends it.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "src" / "ducklet" / "ui"
OUT = ROOT / "docs" / "demo"
# The server's policy (web.py) without frame-ancestors, which a meta tag cannot set.
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
       "connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'")
SITE = "https://tony-workbench.github.io/ducklet/"
# How a link to the site looks where it is shared. The app on your own computer has no public address, so only here.
SHARED = f"""<link rel="canonical" href="{SITE}demo/">
<meta property="og:type" content="website">
<meta property="og:title" content="Ducklet">
<meta property="og:description" content="Write your code, watch it run, and explain it out loud to a friend who never writes it for you.">
<meta property="og:url" content="{SITE}demo/">
<meta property="og:image" content="{SITE}img/write.png">
<meta property="og:image:alt" content="The Write step: the problem and its tests, the editor, and the friend">
<meta name="twitter:card" content="summary_large_image">
"""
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
    page = page.replace("<title>", SHARED + "<title>", 1)
    # every script is asked for at once: on a slow phone, finding them one import after another costs seconds
    ahead = "".join(f'<link rel="modulepreload" href="{name}">\n' for name in written if name.endswith(".js") and name != "app.js")
    page = page.replace('<script type="module"', ahead + '<script type="module"', 1)
    if 'data-demo="1"' not in page or "__TOKEN__" in page or "og:image" not in page:
        raise SystemExit("index.html has changed: update export_demo_site.py.")
    (out / "index.html").write_text(page, encoding="utf-8")
    written.append("index.html")
    # the Results screen: the published leak test as App.results sends it (without the drafts that were held back)
    report = json.loads((ROOT / "results" / "leak-report.json").read_text(encoding="utf-8"))
    for row in report.get("rows", []):
        row.get("ducklet", {}).pop("held", None)
    (out / "results.json").write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    written.append("results.json")
    return written


if __name__ == "__main__":
    print("wrote", ", ".join(export()))
    sys.exit(0)
