"""Builds the recorded demo site in docs/demo/ from the real page code.

    python scripts/export_demo_site.py           # write the page into docs/demo/
    python scripts/export_demo_site.py --check   # is docs/demo/ what this code gives? changes nothing

It copies index.html, the styles, the scripts and the assets from src/ducklet/ui/ and changes one thing: index.html
gets `data-demo="1"` on <html>, the server's Content-Security-Policy as a meta tag (GitHub Pages cannot send the
header), and the tags a shared link shows. With that attribute api.js answers from the recordings (demo.js) instead
of a server. data.json, recordings/ and audio/ are written by scripts/record_demo.py and are left alone here.
results.json, the Results screen's help test, is copied from results/claude/leak-report.json the way the server sends it.

version.json says which page is live: the package's version and `code`, a hash of every file written here. It holds
no commit id, because a commit can be rewritten while its files stay the same. To find the commit of a published
page, compare its `code` with the one in docs/demo/version.json: `git log -p -- docs/demo/version.json` lists them.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ducklet import __version__  # noqa: E402
from ducklet.sessionview import report_shown  # noqa: E402
from ducklet.web import CSP as SERVER_CSP  # noqa: E402

UI = ROOT / "src" / "ducklet" / "ui"
OUT = ROOT / "docs" / "demo"
REPORT = ROOT / "results" / "claude" / "leak-report.json"
# The server's policy without frame-ancestors, which a meta tag cannot set.
CSP = "; ".join(rule for rule in SERVER_CSP.split("; ") if not rule.startswith("frame-ancestors"))
SITE = "https://tony-workbench.github.io/ducklet/"
# How a link to the site looks where it is shared. The app on your own computer has no public address, so only here.
SHARED = f"""<link rel="canonical" href="{SITE}demo/">
<meta property="og:type" content="website">
<meta property="og:title" content="Ducklet: learn to program by explaining it to a friend">
<meta property="og:description" content="Write your code, watch it run, and explain it out loud to a friend who helps you, and leaves the writing to you.">
<meta property="og:url" content="{SITE}demo/">
<meta property="og:image" content="{SITE}img/write.jpg">
<meta property="og:image:width" content="1280">
<meta property="og:image:height" content="800">
<meta property="og:image:alt" content="The Write step: the problem and its tests, the editor, and the friend">
<meta name="twitter:card" content="summary_large_image">
"""
KEPT = {"data.json", "recordings", "audio", "README.md"}  # the recordings and the notes: never touched here
STAMPED_APART = KEPT | {"version.json", "results.json"}
CHARSET = re.compile(r'<meta charset="utf-8" ?/?>\n')
TOKEN = re.compile(r'\s*<meta name="page-token"[^>]*>')  # shortcut: only while a page still carries one


def demo_page(page: str) -> str:
    """index.html as the demo serves it. An index.html without the lines this looks for is an error."""
    policy = f'<meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
    page = TOKEN.sub("", page)
    for old, new in (
        (re.compile('<html lang="en">'), '<html lang="en" data-demo="1">'),
        (CHARSET, '<meta charset="utf-8">\n' + policy),  # the policy holds for everything after it
        (re.compile("<title>"), SHARED + "<title>"),
    ):
        page, found = old.subn(lambda _, new=new: new, page, count=1)
        if not found:
            raise ValueError(f"index.html has no {old.pattern} any more: update export_demo_site.py")
    if "__TOKEN__" in page:
        raise ValueError("index.html still has a place for the page's token")
    return page


def code_hash(out: Path) -> str:
    """One hash of every page file: another byte in any of them is another page."""
    whole = hashlib.sha256()
    for path in sorted(p for p in out.rglob("*") if p.is_file()):
        name = path.relative_to(out).as_posix()
        if name.split("/")[0] in STAMPED_APART or path.name.startswith("."):
            continue
        whole.update(f"{name}\n{hashlib.sha256(path.read_bytes()).hexdigest()}\n".encode())
    return whole.hexdigest()[:16]


def export(out: Path = OUT) -> list[str]:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.iterdir():  # drop the last export, keep the recordings
        if old.name not in KEPT:
            shutil.rmtree(old) if old.is_dir() else old.unlink()
    written = []
    for src in sorted(UI.rglob("*")):
        name = src.relative_to(UI)
        if src.is_file() and src.suffix in (".js", ".css") and name.parts[0] != "assets":
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, out / name)
            written.append(name.as_posix())
    shutil.copytree(UI / "assets", out / "assets", ignore=shutil.ignore_patterns(".*"))
    (out / "index.html").write_text(demo_page((UI / "index.html").read_text(encoding="utf-8")), encoding="utf-8")
    report = report_shown(json.loads(REPORT.read_text(encoding="utf-8")))
    results = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    (out / "results.json").write_text(results + "\n", encoding="utf-8")
    stamp = {"format": 1, "version": __version__, "code": code_hash(out)}
    (out / "version.json").write_text(json.dumps(stamp) + "\n", encoding="utf-8")
    return [*written, "assets/", "index.html", "results.json", "version.json"]


def stale(site: Path = OUT) -> list[str]:
    """The files of the site that are not what this code gives, by name."""
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp)
        export(fresh)

        def files(folder: Path) -> dict[str, bytes]:
            every = (p for p in folder.rglob("*") if p.is_file() and not p.name.startswith("."))
            named = {p.relative_to(folder).as_posix(): p for p in every}
            return {n: p.read_bytes() for n, p in named.items() if n.split("/")[0] not in KEPT}

        want, have = files(fresh), files(site)
    return sorted(name for name in want.keys() | have.keys() if want.get(name) != have.get(name))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="say which files are out of date; write nothing")
    args = parser.parse_args(argv)
    if args.check:
        old = stale()
        if old:
            print(f"docs/demo is out of date ({', '.join(old[:5])}): run scripts/export_demo_site.py", file=sys.stderr)
        return 1 if old else 0
    print("wrote", ", ".join(export()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
