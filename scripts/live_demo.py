"""Publishing the recorded demo with a way back: keep what is live, look at the public pages, put the old ones back.

    python scripts/live_demo.py keep            # before a push: the live site is as committed; keep a copy of it
    python scripts/live_demo.py check           # after a push: the public pages answer and are the ones in docs/demo
    python scripts/live_demo.py check --browser # and the demo plays to its end in a browser
    python scripts/live_demo.py back            # put the last kept copy back into docs/demo; pushing it is yours

GitHub Pages serves docs/ of the main branch, so a push is the release and a push of the kept copy undoes it. Kept
copies and the list of releases (time to the millisecond in UTC, version, code hash, commit) are in .local/releases/.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import evalkit
from evalkit import ROOT, SetupError, StopRun, say
from export_demo_site import OUT, SITE, stale

HOME = ROOT / ".local" / "releases"
PAGES = ("", "demo/", "demo/index.html", "demo/app.js", "demo/base.css", "demo/data.json", "demo/version.json")
SAME = ("demo/index.html", "demo/app.js", "demo/base.css")  # compared byte for byte


def fetch(url: str) -> tuple[int, bytes]:
    """The address as a new visitor gets it, past any copy kept on the way."""
    request = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "ducklet"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except OSError:
        return 0, b""


def stamp_of(raw: bytes) -> dict[str, Any]:
    try:
        stamp = json.loads(raw)
    except ValueError:
        return {}
    return stamp if isinstance(stamp, dict) else {}


def local_stamp(site: Path = OUT) -> dict[str, Any]:
    try:
        return stamp_of((site / "version.json").read_bytes())
    except OSError:
        return {}


def problems(url: str, site: Path = OUT) -> list[str]:
    """What is wrong with the public pages, compared with the ones in `site`. A page that an older, kept demo does not
    have is not asked for."""
    out = []
    for page in PAGES:
        if page.startswith("demo/") and not (site / page.removeprefix("demo/")).exists():
            continue
        status, raw = fetch(url + page)
        if status != 200:
            out.append(f"{url}{page} answers {status or 'nothing'}")
        elif page == "demo/version.json" and (live := stamp_of(raw)) != local_stamp(site):
            out.append(f"live is code {live.get('code')}, docs/demo is {local_stamp(site).get('code')}")
        elif page in SAME and raw != (site / page.removeprefix("demo/")).read_bytes():
            out.append(f"{page} is not the one in docs/demo")
    return out


def git(*args: str) -> bytes:
    """What git prints. A git that fails or hangs stops the run: an empty answer would look like an empty file."""
    try:
        done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StopRun(f"git {args[0]} did not run: {type(exc).__name__}") from exc
    if done.returncode:
        words = done.stderr.decode("utf-8", "replace").strip().splitlines() or [f"exit code {done.returncode}"]
        raise StopRun(f"git {args[0]} failed: {words[0]}")
    return done.stdout


def committed(path: str) -> bytes:
    return git("show", f"HEAD:{path}")


def kept_stamp() -> dict[str, Any]:
    """The committed version.json; {} for a demo from before it had one."""
    path = "docs/demo/version.json"
    return stamp_of(committed(path)) if git("ls-tree", "--name-only", "HEAD", path).strip() else {}


def keep(url: str) -> dict[str, Any]:
    """Keeps the committed demo as the copy to go back to, after making sure that it is what is live."""
    status, raw = fetch(url + "demo/index.html")
    if status != 200:
        raise StopRun(f"{url}demo/ answers {status or 'nothing'}")
    if raw != committed("docs/demo/index.html"):
        raise StopRun("the live page is not the one in the last commit: find out why before you publish over it")
    commit = git("rev-parse", "HEAD").decode().strip()
    when = datetime.now(timezone.utc)
    name = when.strftime("%Y%m%dT%H%M%S") + ".tar.gz"
    HOME.mkdir(parents=True, exist_ok=True)
    git("archive", "--format=tar.gz", "-o", str(HOME / name), "HEAD", "docs/demo")
    row = {"kept": name, "at": when.isoformat(timespec="milliseconds"), "commit": commit, **kept_stamp()}
    evalkit.append(HOME / "releases.jsonl", row)
    return row


def back(home: Path = HOME, root: Path = ROOT) -> Mapping[str, Any]:
    """Puts the last kept copy into docs/demo. Files that the copy does not have are left out of it again."""
    rows = [row for row in evalkit.read_lines(home / "releases.jsonl") if "kept" in row]
    if not rows:
        raise SetupError("No copy is kept: `keep` makes one before a push.")
    with tarfile.open(home / rows[-1]["kept"]) as pack:
        names = {m.name for m in pack.getmembers() if m.isfile()}
        for old in (root / "docs" / "demo").rglob("*"):
            if old.is_file() and old.relative_to(root).as_posix() not in names:
                old.unlink()
        for member in pack.getmembers():  # our own archive of a commit; only plain files inside docs/demo are taken
            if member.isfile() and member.name.startswith("docs/demo/") and ".." not in member.name:
                target = root / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                source = pack.extractfile(member)
                target.write_bytes(source.read() if source else b"")
    evalkit.append(home / "releases.jsonl", {"put_back": rows[-1]["kept"], "at": now()})
    return rows[-1]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def receipt(url: str, found: list[str], home: Path = HOME) -> dict[str, Any]:
    """What was released, what it goes back to, and what is wrong with it. The demo is files only: nothing behind it
    changes with a release."""
    kept = [row for row in evalkit.read_lines(home / "releases.jsonl") if "kept" in row]
    before = {k: kept[-1].get(k) for k in ("commit", "kept", "code")} if kept else None
    return {
        "at": now(),
        "url": url,
        "live": local_stamp(),
        "goes_back_to": before,
        "backend_change": "none",
        "problems": found,
    }


def is_put_back(home: Path = HOME) -> bool:
    """docs/demo holds a kept copy: it is older than the page's code, and that is meant."""
    moves = [row for row in evalkit.read_lines(home / "releases.jsonl") if "kept" in row or "put_back" in row]
    return bool(moves) and "put_back" in moves[-1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("keep", "check", "back"))
    parser.add_argument("--url", default=SITE, help=f"the public site (default: {SITE})")
    parser.add_argument("--browser", action="store_true", help="with check: also play the demo in headless Chromium")
    args = parser.parse_args(argv)
    url = args.url.rstrip("/") + "/"

    def work() -> int:
        if args.what == "keep":
            evalkit.finish(keep(url))
            return 0
        if args.what == "back":
            evalkit.finish(back())
            say("docs/demo is as it was kept. Commit and push it to publish it.")
            return 0
        old = [] if is_put_back(HOME) else stale()
        found = problems(url) + ([f"docs/demo is not exported: {', '.join(old[:3])}"] if old else [])
        if args.browser and not found:
            play = [sys.executable, str(ROOT / "tests" / "ui" / "check_demo.py"), "--url", f"{url}demo/"]
            if subprocess.run(play, cwd=ROOT, timeout=1800).returncode:
                found.append("the demo does not play to its end in a browser")
        result = receipt(url, found, HOME)
        evalkit.append(HOME / "releases.jsonl", result)
        evalkit.finish(result)
        return 1 if found else 0

    return evalkit.guarded(work)


if __name__ == "__main__":
    raise SystemExit(main())
