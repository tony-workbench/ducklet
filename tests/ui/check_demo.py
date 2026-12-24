"""Plays the recorded demo site (docs/demo) in a headless browser, every friend, and saves screenshots.

    python tests/ui/check_demo.py [--out DIR] [--friend mia] [--browser webkit]
    python tests/ui/check_demo.py --url https://tony-workbench.github.io/ducklet/demo/ --friend mia

It serves docs/demo as plain static files, the way GitHub Pages does (`--url` plays a published copy instead),
picks a friend, then presses only the button the demo marks until the results page. It fails if a line the friend
says has no recording of their voice, if picking a friend plays no hello, if few of their lines are voiced, if the
marked button stops leading anywhere, on any console error or Content-Security-Policy violation, on any request
outside the site, and on anything wider than the window at any step, the hints on the stage included; the message names the part.
The last step of the bar on top may not be cut. Every friend is played on a desktop, a phone, a
small phone, and the small phone with wide letters in place of the page's own, since Android and Linux have wider ones to
fall back on than a Mac; `--wider 10` makes them another ten per cent wider. On a phone their newest words must be in sight at every step, also above a box at the foot. It looks at the first screen on a desktop and on a
small phone: the question is on show within three seconds, the picture plays once and waits, and the buttons need no
scrolling. Then it opens the page the way another app's browser does, with storage
blocked. It also plays the recording with a sound that never ends, comes late or does not load, and
on a slowed computer, and loses one file at a time (`--only trouble`). A result must have been on the screen for four
seconds, and the friend must have finished, before the demo changes the program by itself. A visit with no way on
leaves a picture and a `-stuck.json` with the step, the sounds and the last events. The last line says RESULT ok or RESULT FAILED and how many visits there were; the exit code agrees.
Needs Playwright (`pip install playwright`, `playwright install chromium`).
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from playwright.sync_api import Browser, ElementHandle, Page, Route


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from demo_watch import FAULTS, SETTLED, UNPLACED, WATCH  # noqa: E402
from pagekit import Clips, open_browser, playwright  # noqa: E402
from ui_fit import COVERED, hints_outside  # noqa: E402
from ui_layout import IN_APP, OVERFLOW  # noqa: E402

SITE = ROOT / "docs" / "demo"
FRIENDS = ("leo", "rin", "kai", "roxy", "mia")
WIDE = "small phone, wide letters"
SMALL_PHONE = "small phone"
SMALL = {"width": 375, "height": 667}
SIZES = {
    "desktop": {"width": 1280, "height": 800},
    "phone": {"width": 390, "height": 844},
    SMALL_PHONE: SMALL,
    WIDE: SMALL,
}
FIRST_LOOK = {"desktop": SIZES["desktop"], SMALL_PHONE: SMALL, WIDE: SMALL}
WIDE_LETTERS = {
    "--sans: Figtree": "--sans: Verdana, 'DejaVu Sans'",
    "--mono: 'JetBrains Mono'": "--mono: Menlo, 'DejaVu Sans Mono'",
}
LAST_STEP_CUT = """(() => {
  const bar = document.querySelector('.code-steps');
  if (!bar) return 0;
  const last = bar.querySelector('.code-step:last-child').getBoundingClientRect();
  return Math.round(last.right - bar.getBoundingClientRect().right);
})()"""
PICTURE_AND_COLOURS = """[...document.querySelectorAll('.friend-img.on')].some((img) => img.naturalWidth) &&
  getComputedStyle(document.documentElement).getPropertyValue('--surface').trim() !== ''"""
TROUBLE = (*FAULTS, "does not load", "slow computer")
SLOWER = 6  # times, for the slow computer
PLAN, WRITE = "Act it out", "Run the tests"
LOST = {  # a file that does not come at first, and the button that is reached all the same ("": the results)
    "app.js": PLAN,
    "tokens.css": PLAN,
    "data.json": PLAN,
    "recordings/mia.json": PLAN,
    "home.js": PLAN,
    "code.js": PLAN,
    "code-stage.js": PLAN,  # a part of code.js: WebKit does not ask for it again while the page lives
    "code.css": PLAN,
    "assets/mia/listening.webp": PLAN,
    "session-live.js": "",
}
STUCK_SECONDS = 45
FEWEST_FRAMES = 10  # in the 10 s a press may take: with fewer nothing was drawn
PAGE_AT_WORK_SECONDS = 2  # in those 10 s: with more it is the page that holds its button up
SETTLED_SECONDS = 5  # a slow computer draws a frame a second
HELLO_SECONDS = 15
READ_MS = 4000  # a result and the line about it are on the screen at least this long
MOVES_ON_SECONDS = 90  # by then the demo has changed the program by itself, also with a sound that hangs
NO_STORAGE = """for (const name of ['localStorage', 'sessionStorage'])
    Object.defineProperty(window, name, { get() { throw new DOMException('no', 'SecurityError'); } });
  Object.defineProperty(navigator, 'mediaDevices', { value: undefined });"""
# Playwright adds a style of its own for every WebKit screenshot, and the page's policy refuses it, as it should.
SCREENSHOT_STYLE = "Refused to apply a stylesheet because its hash"
FEWEST_LINES = 5
JOBS = {"chromium": 10, "webkit": 8}  # more at a time run into timeouts, which say nothing about the page


def dress(page: Page, clips: Clips | None, size: str, wider: int) -> None:
    """The clips as this browser plays them, and the letters this size is looked at with."""
    if clips:
        page.route("**/assets/**/*.mp4", clips.handle)
    if size == WIDE:
        page.route("**/tokens.css*", lambda r: r.fulfill(body=widened(r.request.url, wider), content_type="text/css"))


@functools.lru_cache
def widened(url: str, wider: int) -> str:
    """The page's sizes and letters, with wide letters in place of its own, and those `wider` per cent wider still."""
    with urllib.request.urlopen(url, timeout=30) as answer:  # noqa: S310 - the copy that is played
        css = answer.read().decode("utf-8")
    for own, wide in WIDE_LETTERS.items():
        if own not in css:
            raise RuntimeError(f"tokens.css no longer says {own}")
        css = css.replace(own, wide)
    return css + f"\n* {{ letter-spacing: {wider * 0.006:.3f}em !important; }}" if wider else css


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 512  # each page asks for all its scripts at once, and many pages are open

    def handle_error(self, request: object, client_address: object) -> None:
        if not isinstance(sys.exc_info()[1], ConnectionError):  # a browser drops a clip it no longer needs
            super().handle_error(request, client_address)  # type: ignore[arg-type]


def serve() -> tuple[Server, str]:
    server = Server(("127.0.0.1", 0), functools.partial(Quiet, directory=str(SITE)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


class Visit:
    """One visitor: a page, what went wrong on it, and the recordings it played."""

    def __init__(self, page: Page, url: str, friend: str, size: str, out: Path) -> None:
        self.page, self.url, self.friend = page, url, friend
        self.shots = out / f"{friend}-{size}"
        self.webkit = page.context.browser is not None and page.context.browser.browser_type.name == "webkit"
        self.meter = None if self.webkit else page.context.new_cdp_session(page)
        if self.meter:
            self.meter.send("Performance.enable", {"timeDomain": "threadTicks"})
        self.problems: list[str] = []
        self.voiced: list[str] = []
        self.read_result = False
        self.hangs = False  # its sounds never end, so the page cannot wait for them
        self.listens = size == "desktop"  # hears each answer to the end before asking again
        page.add_init_script(UNPLACED)
        page.add_init_script(WATCH)
        self.finished: set[str] = set()  # files that came
        self.missed: list[str] = []  # files that did not, at first
        page.on("requestfinished", lambda r: self.finished.add(r.url))
        page.on("console", lambda m: self.said(m.type, f"{m.text} {m.location.get('url', '')}".strip()))
        page.on("pageerror", lambda e: self.problems.append(f"page error: {e}"))
        page.on("request", lambda r: self.asked(r.url))

    def said(self, kind: str, text: str) -> None:
        if kind != "error" or (self.webkit and SCREENSHOT_STYLE in text):
            return
        if "Failed to load resource" in text:
            self.missed.append(text)  # the page asks again; check_end tells what never came
            return
        self.problems.append(f"console: {text}")

    def asked(self, url: str) -> None:
        if url.startswith(("http", "ws")) and not url.startswith(self.url):
            self.problems.append(f"request outside the site: {url}")
        if "/audio/" in url:
            self.voiced.append(url.split("/audio/")[1])

    def own_lines(self) -> int:
        return sum(name.startswith(f"{self.friend}/") for name in self.voiced)

    def shot(self, name: str, full_page: bool = False) -> None:
        self.page.screenshot(path=f"{self.shots}-{name}.png", full_page=full_page)

    def shot_of_failure(self) -> None:
        try:
            self.shot("failed")
        except playwright().Error as exc:  # a page that hangs must not hide what went wrong, here and in other visits
            print(f"  no picture of {self.shots.name}: {str(exc).splitlines()[0]}", flush=True)

    def fits(self, where: str) -> None:
        wide = self.page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        if wide > 1:
            self.problems.append(f"{where} is wider than the window: {self.page.evaluate(OVERFLOW)}")
            self.shot(f"wide-{len(self.problems)}")
        cut = self.page.evaluate(LAST_STEP_CUT)
        if cut > 1:
            self.problems.append(f"the last step of the bar is cut by {cut}px on {where}")
            self.shot(f"steps-{len(self.problems)}")

    def in_sight(self, where: str) -> None:
        """On a phone what the friend just said is in the window, and not under the box to answer in. The page brings it
        there with its next frame, which a slow computer draws late: only words that stay covered are a fault."""
        end = time.monotonic() + SETTLED_SECONDS
        while (covered := self.page.evaluate(COVERED)) > 1 and time.monotonic() < end:
            self.page.wait_for_timeout(200)
        if covered > 1:
            self.problems.append(f"{covered}px of the friend's words are out of sight at {where}")
            self.shot(f"covered-{len(self.problems)}")

    def pick(self) -> None:
        self.page.goto(self.url + "#pick")
        self.page.locator(f".pick-one[data-friend='{self.friend}']").click(force=True)
        end = time.monotonic() + HELLO_SECONDS
        self.page.wait_for_timeout(2500)
        while not self.own_lines() and time.monotonic() < end:
            self.page.wait_for_timeout(200)
        if not self.own_lines():
            self.problems.append("picking the friend plays no hello in their voice")
        self.page.locator(".pick-go button").filter(has_text="Study with").first.click()
        self.page.wait_for_url("**#home")
        self.shot("home")

    def follow(self, until: str = "") -> int:
        """Presses the marked button until the results page, or until one that says `until` is marked. How many presses it
        took. It presses only a button that has settled, and gives up only when a last look finds no way on."""
        page, presses, last = self.page, 0, time.monotonic()
        while not page.locator(".practice-next").count():
            late = time.monotonic() - last > STUCK_SECONDS
            button = page.evaluate_handle(SETTLED).as_element()
            if not button:
                if late:
                    break
                page.wait_for_timeout(200)
                continue
            label = (button.text_content() or "").strip()
            if until and until in label:
                break
            if presses % 6 == 0:
                self.shot(f"{presses // 6:02d}")
            self.look_over(label)
            asked = page.locator(".speech-text").first.text_content() if self.asks_for_help(label) else None
            if not self.press(button, label, late):
                continue
            presses, last = presses + 1, time.monotonic()
            if asked is not None:
                self.answer_stays(asked)
            if "Run the tests" in label and not self.read_result:
                self.stays_to_be_read()
            last = time.monotonic()
        return presses

    def press(self, button: ElementHandle, label: str, late: bool) -> bool:
        """False when the page moved on by itself, or when nobody could press because the browser drew nothing while the
        page's own code did next to nothing: then it is pressed again, for as long as STUCK_SECONDS allows."""
        self.page.evaluate("Object.assign(window.watch, { frames: 0, gap: 0, beat: performance.now() })")
        before = self.worked()
        try:  # "I'm done" is pressed twice, as an impatient visitor does
            button.click(click_count=2 if "I’m done" in label else 1, timeout=10_000)
        except playwright().Error:
            if not button.is_visible():
                return False
            frames, busy = self.page.evaluate("window.watch.frames"), self.worked() - before
            said = f"{frames} frames at {label!r}, the page itself at work for {busy:.1f} s"
            print(f"  {self.shots.name}: {said}", flush=True)
            if frames >= FEWEST_FRAMES or busy >= PAGE_AT_WORK_SECONDS or late:
                raise
            print(f"  {self.shots.name}: pressed again", flush=True)
            return False
        return True

    def worked(self) -> float:
        """For how many seconds the page's code has used the processor: a computer that stands still adds nothing. WebKit
        does not tell, so there it is the longest pause between two beats of a timer, whoever caused it."""
        if self.meter:
            found = self.meter.send("Performance.getMetrics")["metrics"]
            return next(one["value"] for one in found if one["name"] == "TaskDuration")
        return self.page.evaluate("Math.max(watch.gap, performance.now() - watch.beat) / 1000")

    def look_over(self, label: str) -> None:
        self.in_sight(repr(label))
        self.fits(f"the page at {label!r}")
        if self.page.locator(".stage .bead-tag").count():
            self.problems += [f"at {label!r}, outside the window: {part}" for part in hints_outside(self.page)]
            if self.page.evaluate("window.unplaced"):
                self.problems.append(f"at {label!r}: the words under a bead were drawn before their place was set")

    def stays_to_be_read(self) -> None:
        """What a failed run says stays on the page until it is read and heard; then the demo goes on by itself."""
        self.read_result = True
        self.page.locator(".status-line.fail").wait_for(timeout=45000)
        self.goes_on("the first result")

    def goes_on(self, after: str) -> None:
        moved = "() => window.watch.changes.some((c) => c.failed && !c.pressing && !c.told && (c.told = true))"
        try:
            self.page.wait_for_function(moved, timeout=MOVES_ON_SECONDS * 1000)
        except playwright().TimeoutError:
            self.problems.append(f"the program does not change by itself after {after}")

    def asks_for_help(self, label: str) -> bool:
        return "Send" in label and self.page.locator(".editor").count() > 0

    def answer_stays(self, before: str) -> None:
        """The friend's answer to a question about the program comes."""
        said = "(before) => (document.querySelector('.speech-text')?.textContent || before) !== before"
        try:
            self.page.wait_for_function(said, arg=before, timeout=20000)
        except playwright().TimeoutError:
            self.problems.append(f"no answer is seen to the question after {before[:40]!r}")
            return
        if self.listens:  # hears it to the end before going on
            self.page.wait_for_function("() => !window.watch.sounds.size", timeout=MOVES_ON_SECONDS * 1000)

    def check_reading(self) -> None:
        """The demo never took a result away before it was read and the friend had finished; a press may."""
        for change in self.page.evaluate("window.watch.changes"):
            if not change["failed"] or change["pressing"]:
                continue
            if change["read"] < READ_MS:
                self.problems.append(f"{change['shown'][:60]!r} was on the screen for only {change['read']} ms")
            if change["speaking"] and not self.hangs:
                self.problems.append(f"the program changes while the friend still says {change['shown'][-60:]!r}")

    def tell_the_stop(self) -> None:
        """All that is needed to see why there was no way on."""
        self.shot("stuck")
        state = self.page.evaluate("""async () => {
          const { trail, changes, longest, sounds } = window.watch;
          const playing = [...sounds].map((a) => [a.src, a.currentTime, a.duration, a.paused, a.error?.message, a.readyState]);
          const { info } = await import('./demo.js');
          return { now: performance.now(), hidden: document.hidden, longest_pause: longest, demo: info.place, playing, changes, trail };
        }""")
        state |= {"missed": self.missed, "problems": self.problems}
        Path(f"{self.shots}-stuck.json").write_text(json.dumps(state, indent=1), encoding="utf-8")
        print(f"  {self.shots.name} stopped: {self.shots}-stuck.json", flush=True)

    def check_end(self, presses: int) -> None:
        page = self.page
        if self.own_lines() < FEWEST_LINES:
            self.problems.append(f"only {self.own_lines()} lines were played in the friend's voice")
        if not page.locator(".practice-next").count():
            self.problems.append(f"stopped after {presses} presses: no marked button and no results page")
            self.tell_the_stop()
            return
        self.check_reading()
        page.wait_for_timeout(800)
        self.shot("results", full_page=True)
        for n in range(page.locator(".say-it").count()):  # the recap and each card's question, read aloud
            page.locator(".say-it").nth(n).click()
            page.wait_for_timeout(700)
        self.fits("the results page")

    def check_files(self) -> None:
        """A file that got lost once and came the second time is no fault; one that never came is."""
        for text in self.missed:
            url = text.rsplit(" ", 1)[-1]
            if url not in self.finished:
                self.problems.append(f"never loaded: {text}")
            else:
                print(f"  {self.shots.name}: loaded at the second try: {url}", flush=True)

    def check_elsewhere(self) -> None:
        """What is not in the recording says so in words, and Settings offers nothing it cannot save."""
        page = self.page
        page.goto(self.url + "#settings")
        page.locator(".settings h1").wait_for()
        if page.locator("input[type=password], .ai-service").count():
            self.problems.append("Settings shows keys and services that the demo cannot save")
        page.goto(self.url + "#home")
        page.locator(".lesson-go").first.wait_for()
        if page.locator("a[href='#add']").count():
            self.problems.append("Home offers to add a problem, which the demo cannot do")
        more = page.locator(".more-problems > summary")
        if more.count():
            more.click()
        other = page.locator(".lesson-go").filter(has_not_text="Digit sum").first
        if other.count():
            other.click()
            page.wait_for_timeout(800)
            if not page.get_by_text("work in the real app").count():
                self.problems.append("another problem gives no word that it works in the real app")


def play(browser: Browser, clips: Clips | None, url: str, wider: int, friend: str, size: str, out: Path) -> list[str]:
    ctx = browser.new_context(viewport=SIZES[size])  # type: ignore[arg-type]
    page = ctx.new_page()
    dress(page, clips, size, wider)
    visit = Visit(page, url, friend, size.replace(", ", "-").replace(" ", "-"), out)
    presses, began = 0, time.monotonic()
    try:
        visit.pick()
        presses = visit.follow()
        visit.check_end(presses)
        unvoiced = page.evaluate("import('./demo.js').then((m) => m.info.unvoiced)")
        visit.problems += [f"no voice for {line!r}" for line in unvoiced]
        visit.check_elsewhere()
        visit.check_files()
    except Exception as exc:  # noqa: BLE001 - one friend's failure must not hide the others
        visit.problems.append(f"{type(exc).__name__}: {str(exc).splitlines()[0]}")
        visit.shot_of_failure()
    finally:
        ctx.close()
    took = f"{presses} presses, {time.monotonic() - began:.0f} s"
    print(f"{friend} {size}: {took}, {'FAILED' if visit.problems else 'ok'}", flush=True)
    return [f"{friend} {size}: {p}" for p in visit.problems]


def first_look(browser: Browser, clips: Clips | None, url: str, wider: int, size: str, out: Path) -> list[str]:
    """What a visitor sees before pressing anything, and how far they get with every button in view."""
    ctx = browser.new_context(viewport=FIRST_LOOK[size])  # type: ignore[arg-type]
    page = ctx.new_page()
    dress(page, clips, size, wider)
    visit = Visit(page, url, "mia", f"first-{size.replace(', ', '-').replace(' ', '-')}", out)

    def in_view(selector: str) -> None:
        box = page.locator(selector).first.bounding_box()
        foot = page.evaluate("""() => {
          const note = document.querySelector('.demo-banner');
          return innerHeight - (note ? note.offsetHeight : 0); }""")
        if not box or box["y"] + box["height"] > foot:
            visit.problems.append(f"{selector} is below what is on the screen")

    try:
        page.goto(url)
        page.locator(".intro-scene:not([data-at='0'])").wait_for(timeout=10000)
        in_view(".intro-go")
        page.locator(".intro-scene[data-at='3']").wait_for(timeout=15000)
        page.wait_for_timeout(3000)
        visit.shot("screen")
        visit.fits("the first screen")
        if not page.locator(".intro-scene[data-at='3']").count():
            visit.problems.append("the first screen does not stop after it has played")
        page.locator(".intro-go").click()
        page.locator(".pick-one[data-friend='mia']").click(force=True)
        page.locator(".pick-go button").filter(has_text="Study with").first.click()
        page.locator(".demo-next").first.click()
        page.locator(".work-by-hand").wait_for()
        page.wait_for_timeout(1500)
        in_view(".work-by-hand .demo-next")
        visit.shot("understand")
    except Exception as exc:  # noqa: BLE001 - the other visits still run
        visit.problems.append(f"{type(exc).__name__}: {str(exc).splitlines()[0]}")
        visit.shot_of_failure()
    finally:
        ctx.close()
    print(f"first look, {size}: {'FAILED' if visit.problems else 'ok'}", flush=True)
    return [f"first look, {size}: {p}" for p in visit.problems]


def play_in_app(browser: Browser, clips: Clips | None, url: str, _wider: int, name: str, out: Path) -> list[str]:
    """A link opened inside another app: a phone, no storage, no microphone. A friend can still be picked and the
    first problem opened."""
    ctx = browser.new_context(viewport=SIZES["phone"], user_agent=IN_APP[name], has_touch=True, is_mobile=True)  # type: ignore[arg-type]
    page = ctx.new_page()
    page.add_init_script(NO_STORAGE)
    if clips:
        page.route("**/assets/**/*.mp4", clips.handle)
    visit = Visit(page, url, "mia", f"in-app-{name}", out)
    try:
        visit.pick()
        page.locator(".demo-next").first.click()
        page.locator(".work-by-hand").wait_for()
        visit.shot("problem")
    except Exception as exc:  # noqa: BLE001 - the other visits still run
        visit.problems.append(f"{type(exc).__name__}: {str(exc).splitlines()[0]}")
        visit.shot_of_failure()
    finally:
        ctx.close()
    print(f"in-app {name}: {'FAILED' if visit.problems else 'ok'}", flush=True)
    return [f"in-app {name}: {p}" for p in visit.problems]


def play_in_trouble(
    browser: Browser, clips: Clips | None, url: str, _wider: int, name: str, friend: str, out: Path
) -> list[str]:
    """The whole recording with one thing wrong from the start to the end: FAULTS, no voice at all, a slow computer."""
    ctx = browser.new_context(viewport=SIZES["phone"])  # type: ignore[arg-type]
    page = ctx.new_page()
    dress(page, clips, "phone", 0)
    if name in FAULTS:
        page.add_init_script(FAULTS[name])
    if name == "does not load":
        page.route("**/audio/**", lambda route: route.abort())
    if name == "slow computer":
        ctx.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": SLOWER})
    visit = Visit(page, url, friend, f"trouble-{name.replace(' ', '-')}", out)
    visit.hangs = name == "never ends"
    try:
        visit.pick()
        visit.check_end(visit.follow())
        if name != "does not load":
            visit.check_files()
    except Exception as exc:  # noqa: BLE001 - the other visits still run
        visit.problems.append(f"{type(exc).__name__}: {str(exc).splitlines()[0]}")
        visit.shot_of_failure()
    finally:
        ctx.close()
    print(f"trouble, {name}, {friend}: {'FAILED' if visit.problems else 'ok'}", flush=True)
    return [f"trouble, {name}, {friend}: {p}" for p in visit.problems]


def play_with_a_file_lost(
    browser: Browser, clips: Clips | None, url: str, _wider: int, name: str, until: str, out: Path
) -> list[str]:
    """One file does not come the first time. The page asks for it again by itself, and the visitor goes on as usual."""
    ctx = browser.new_context(viewport=SIZES["phone"])  # type: ignore[arg-type]
    page = ctx.new_page()
    dress(page, clips, "phone", 0)
    visit = Visit(page, url, "mia", f"lost-{name.replace('/', '-')}", out)
    lost: list[str] = []

    def lose(route: Route) -> None:
        lost.append(route.request.url)
        route.abort()

    page.route(f"**/{name}", lose, times=1)
    try:
        visit.pick()
        visit.follow(until)
        page.wait_for_timeout(1000)
        if not lost:
            visit.problems.append("the file was never asked for, so this shows nothing")
        if until and not page.locator(".demo-next").count():
            visit.problems.append(f"no way on to {until!r}")
            visit.tell_the_stop()
        if page.locator(".trouble").count():
            visit.problems.append("the page gives up")
        if not page.evaluate(PICTURE_AND_COLOURS):
            visit.problems.append("the friend or the colours of the page are missing")
        visit.check_files()
        visit.shot("end")
    except Exception as exc:  # noqa: BLE001 - the other visits still run
        visit.problems.append(f"{type(exc).__name__}: {str(exc).splitlines()[0]}")
        visit.shot_of_failure()
    finally:
        ctx.close()
    print(f"lost once, {name}: {'FAILED' if visit.problems else 'ok'}", flush=True)
    return [f"lost once, {name}: {p}" for p in visit.problems]


def play_all(args: argparse.Namespace, url: str, friends: list[str], out: Path) -> tuple[list[str], int]:
    """What went wrong, and how many visits were made. Each visit has a browser of its own, several at a time."""
    clips = Clips() if args.browser == "chromium" else None  # WebKit plays the MP4s themselves
    if clips:
        clips.prepare()

    jobs = args.jobs or JOBS[args.browser]

    def visit(number: int, kind: Callable[..., list[str]], *who: str) -> list[str]:
        time.sleep(number * 0.3 if number < jobs else 0)  # a Mac lets 128 connections wait: not all pages at once
        with playwright().sync_playwright() as p:
            engine = open_browser(p, args.browser, real_sound=args.real_sound)
            try:
                return kind(engine, clips, url, args.wider, *who, out)
            finally:
                engine.close()

    trouble = [name for name in TROUBLE if clips or name != "slow computer"]  # only Chromium can slow down
    faults = [(play_in_trouble, name, "mia") for name in trouble]
    faults += [(play_in_trouble, "early press", friend) for friend in FRIENDS if friend != "mia"]
    kinds: dict[str, list[tuple[Any, ...]]] = {  # the longest ones first
        "visits": [(play, friend, size) for size in SIZES for friend in friends],
        "trouble": faults + [(play_with_a_file_lost, name, until) for name, until in LOST.items()],
        "looks": [(first_look, size) for size in FIRST_LOOK] + [(play_in_app, name) for name in IN_APP],
    }
    visits = [one for kind, some in kinds.items() if args.only in ("", kind) for one in some]
    with ThreadPoolExecutor(jobs) as pool:
        found = list(pool.map(lambda one: visit(one[0], *one[1]), enumerate(visits)))
    return [problem for problems in found for problem in problems], len(visits)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=None, help="folder for the screenshots")
    parser.add_argument("--friend", choices=FRIENDS, default=None, help="only this friend")
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--url", default=None, help="a published demo, instead of docs/demo")
    parser.add_argument("--jobs", type=int, default=None, help="how many visits at a time (10, WebKit 8)")
    parser.add_argument("--only", choices=("visits", "trouble", "looks"), default="", help="one kind of visit")
    parser.add_argument(
        "--real-sound", action="store_true", help="the browser's own sound, on Linux without a sound card"
    )
    parser.add_argument("--wider", type=int, default=0, help="per cent to add to the width of the wide letters")
    args = parser.parse_args()
    if args.url and urllib.parse.urlsplit(args.url).scheme not in ("http", "https"):
        parser.error("--url needs an http or https address")
    out = args.out or Path(tempfile.mkdtemp(prefix="ducklet-demo-"))
    out.mkdir(parents=True, exist_ok=True)
    server, url = (None, args.url.rstrip("/") + "/") if args.url else serve()
    try:
        problems, visits = play_all(args, url, [args.friend] if args.friend else list(FRIENDS), out)
    finally:
        if server:
            server.shutdown()
            server.server_close()
    print("Screenshots:", out)
    for problem in problems:
        print("FAIL", problem)
    print("RESULT", f"FAILED: {len(problems)} problems in {visits} visits" if problems else f"ok: {visits} visits")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
