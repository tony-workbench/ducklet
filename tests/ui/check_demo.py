"""Plays the recorded demo site (docs/demo) in headless Chromium, every friend, and saves screenshots.

    python tests/ui/check_demo.py [--out DIR] [--friend mia]

It serves docs/demo as plain static files, the way GitHub Pages does, picks a friend, then presses only the
button the demo marks until the results page. It fails if a line the friend says has no recording of their voice, if picking a friend plays no hello, if few of their lines are voiced, if the marked
button stops leading anywhere, on any
console error or Content-Security-Policy violation, on any request outside the site, and on horizontal overflow.
Needs Playwright (`pip install playwright`, `playwright install chromium`).
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parents[2] / "docs" / "demo"
ASSETS = SITE / "assets"
CLIPS = None
SIZES = {"desktop": {"width": 1280, "height": 800}, "phone": {"width": 390, "height": 844}}


class Clips:
    """Serves the MP4 clips as WebM: Playwright's Chromium cannot play H.264 (real browsers play the MP4s)."""

    def __init__(self, folder: Path):
        self.folder = folder

    def webm(self, name: str) -> Path:
        out = self.folder / name.replace("/", "_").replace(".mp4", ".webm")
        if not out.exists():
            src = ASSETS / name
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-c:v", "libvpx", "-deadline", "realtime",
                            "-cpu-used", "8", "-b:v", "1200k", "-an", str(out)], check=True)
        return out

    def prepare(self) -> None:
        """Converts every clip before a page opens: a conversion during play would use up the wait for the next button."""
        for src in sorted(ASSETS.rglob("*.mp4")):
            self.webm(src.relative_to(ASSETS).as_posix())

    def handle(self, route):
        out = self.webm(route.request.url.split("/assets/")[1])
        route.fulfill(body=out.read_bytes(), content_type="video/webm")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 64  # the page asks for all its scripts at once, as in ducklet.web


def serve():
    handler = functools.partial(Quiet, directory=str(SITE))
    server = Server(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


def play(browser, url: str, friend: str, size: str, out: Path) -> list[str]:
    problems: list[str] = []
    ctx = browser.new_context(viewport=SIZES[size])
    page = ctx.new_page()
    page.route("**/assets/**/*.mp4", CLIPS.handle)
    page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text}"))
    page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
    page.on("request", lambda r: r.url.startswith(("http", "ws")) and not r.url.startswith(url)
            and problems.append(f"request outside the site: {r.url}"))
    voiced: list[str] = []
    page.on("request", lambda r: "/audio/" in r.url and voiced.append(r.url.split("/audio/")[1]))
    page.goto(url + "#pick")
    page.locator(f".pick-one[data-friend='{friend}']").click(force=True)
    page.wait_for_timeout(2500)
    if not any(v.startswith(f"{friend}/") for v in voiced):
        problems.append("picking the friend plays no hello in their voice")
    page.locator(".pick-go button, button.btn.big").filter(has_text="Study with").first.click()
    page.wait_for_url("**#home")
    page.screenshot(path=out / f"{friend}-{size}-home.png")
    presses, idle_since, shots = 0, time.time(), 0
    while time.time() - idle_since < 45:
        if page.locator(".practice-next").count():
            break
        ring = page.locator(".demo-next")
        if ring.count() and ring.first.is_visible() and ring.first.is_enabled():
            if presses % 6 == 0:
                page.screenshot(path=out / f"{friend}-{size}-{shots:02d}.png")
                shots += 1
            ring.first.scroll_into_view_if_needed()
            ring.first.click()
            presses += 1
            idle_since = time.time()
            page.wait_for_timeout(400)
        else:
            page.wait_for_timeout(300)
    if sum(v.startswith(f"{friend}/") for v in voiced) < 5:
        problems.append(f"only {len(voiced)} lines were played in the friend's voice")
    if not page.locator(".practice-next").count():
        problems.append(f"stopped after {presses} presses: no marked button for 45 s, and no results page")
        page.screenshot(path=out / f"{friend}-{size}-stuck.png")
    else:
        page.wait_for_timeout(800)
        page.screenshot(path=out / f"{friend}-{size}-results.png", full_page=True)
        for n in range(page.locator(".say-it").count()):  # the recap and each card's question, read aloud
            page.locator(".say-it").nth(n).click()
            page.wait_for_timeout(700)
    unvoiced = page.evaluate("import('./demo.js').then((m) => m.info.unvoiced)")
    problems += [f"no voice for {line!r}" for line in unvoiced]
    wide = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    if wide > 1:
        problems.append(f"the page is {wide}px wider than the window")
    # another problem says, in words, that it is only in the real app
    page.goto(url + "#home")
    page.wait_for_timeout(800)
    other = page.locator(".lesson-go").filter(has_not_text="Digit sum").first
    if other.count():
        other.click()
        page.wait_for_timeout(800)
        if not page.get_by_text("work in the real app").count():
            problems.append("another problem gives no word that it works in the real app")
    ctx.close()
    print(f"{friend} {size}: {presses} presses, {'ok' if not problems else 'FAILED'}")
    return [f"{friend} {size}: {p}" for p in problems]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--friend", default=None)
    args = parser.parse_args()
    index = json.loads((SITE / "data.json").read_text())
    friends = [args.friend] if args.friend else list(index["recordings"])
    out = args.out or Path(tempfile.mkdtemp(prefix="ducklet-demo-"))
    out.mkdir(parents=True, exist_ok=True)
    global CLIPS
    clips = Path(tempfile.gettempdir()) / "ducklet-webm-clips"
    clips.mkdir(exist_ok=True)
    CLIPS = Clips(clips)
    CLIPS.prepare()
    server, url = serve()
    problems: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for friend in friends:
                problems += play(browser, url, friend, "desktop", out)
            problems += play(browser, url, friends[0], "phone", out)
            browser.close()
    finally:
        server.shutdown()
    print("Screenshots:", out)
    for problem in problems:
        print("FAIL", problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
