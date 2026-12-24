"""What the page checks share: the app and the browser they run in, one page with its errors, and stand-ins for the
voice and the microphone."""

from __future__ import annotations

import io
import json
import math
import os
import struct
import sys
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ui_lessons import write_lessons

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Page, Route

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from pagekit import SOUND_BEFORE_A_PRESS, AppServer, Client, Clips, open_browser, playwright  # noqa: E402, F401 - the page checks take it from here

SIZES = {"desktop": (1280, 800), "phone": (390, 844)}
MURMURS = ("Mm.", "Mm-hm.", "Oh?")  # the friend's tiny sounds (reactions.js)
SETTLED = """() => Promise.race([new Promise((r) => setTimeout(r, 3000)), Promise.allSettled(document.getAnimations()
  .filter((a) => a.effect?.getComputedTiming().endTime !== Infinity).map((a) => a.finished))])"""
SAY_NEXT = ".say-next:not([hidden], :empty)"  # a line about the messages that says something now
IDLE = "!document.querySelector('.session')?.classList.contains('busy')"


def wait_for(page: Page, expression: str, arg: Any = None, timeout: float = 15.0) -> None:
    """Waits until the expression is true. Polled from here: Playwright's own polling needs eval, which the page's
    Content-Security-Policy refuses, as it should."""
    end = time.monotonic() + timeout
    while not page.evaluate(expression, arg):
        if time.monotonic() > end:
            raise AssertionError(f"waited {timeout:.0f} s for: {expression} ({arg!r})" if arg else expression)
        page.wait_for_timeout(50)


def until(page: Page, done: Callable[[], bool], timeout: float = 10.0) -> bool:
    end = time.monotonic() + timeout
    while not done() and time.monotonic() < end:
        page.wait_for_timeout(100)
    return done()


# Rules of a sheet that the open screen does not load, yet would apply to something on it (sheets.js).
MISSING_SHEETS = """async () => {
  const { sheetsOf } = await import('./sheets.js');
  const has = new Set(['tokens', 'base', 'button', 'friend', 'demo', ...sheetsOf(document.body.dataset.screen)]);
  const all = ['input', 'say', 'pick', 'home', 'session', 'code', 'understand', 'plan', 'write', 'trace', 'summary',
    'cards', 'results', 'settings'];
  window.sheetTexts ??= Object.fromEntries(await Promise.all(all.map(async (n) => [n, await (await fetch(`${n}.css`)).text()])));
  const selectors = (rules) => [...rules].flatMap((r) => r.selectorText ? [r.selectorText] : r.cssRules && !r.name ? selectors(r.cssRules) : []);
  return all.filter((n) => !has.has(n)).flatMap((n) => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(window.sheetTexts[n]);
    return selectors(sheet.cssRules).filter((s) => document.querySelector(s.replace(/::[\\w-]+/g, '') || 'none')).map((s) => `${n}.css: ${s}`);
  }); }"""


def overlaps(page: Page, query: str) -> list[str]:
    """Pairs of the visible elements matching `query` that lie over each other, or leave the screen sideways."""
    return page.evaluate(
        """(query) => {
      const hit = (a, b) => !(a.right <= b.left + 1 || b.right <= a.left + 1 || a.bottom <= b.top + 1 || b.bottom <= a.top + 1);
      const boxes = [...document.querySelectorAll(query)].filter((e) => e.offsetParent)
        .map((e) => [e.className, e.getBoundingClientRect()]);
      const bad = [];
      boxes.forEach(([name, a], j) => {
        if (a.left < 0 || a.right > innerWidth) bad.push(`${name}: off the screen`);
        boxes.slice(j + 1).forEach(([other, b]) => { if (hit(a, b)) bad.push(`${name} over ${other}`); });
      });
      return bad; }""",
        query,
    )


# --- stand-ins for the voice and the microphone ------------------------------------------------------------------


def wav(samples: list[float], rate: int = 16000) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(samples)}h", *(int(v * 32767) for v in samples)))
    return out.getvalue()


def tone_wav(seconds: float = 1.2) -> bytes:
    """A short beep with pauses, so the mouth has something to follow."""
    beep = [0.5 * math.sin(i * 2 * math.pi * 220 / 16000) for i in range(int(16000 * seconds))]
    return wav([v if (i // 2400) % 2 == 0 else 0.0 for i, v in enumerate(beep)])


def fake_microphone(parts: list[tuple[float, bool]]) -> str:
    """A microphone that plays `parts` (seconds, sound or silence) from the moment it is asked for."""
    return """if (window.fakeMicrophone) window.fakeMicrophone(PARTS); // silent.js
else navigator.mediaDevices.getUserMedia = async () => { // with the browser's real sound: a real stream of a tone
  const context = new AudioContext();
  const tone = context.createOscillator(), level = context.createGain(), out = context.createMediaStreamDestination();
  tone.frequency.value = 220;
  let at = context.currentTime;
  for (const [seconds, sound] of PARTS) { level.gain.setValueAtTime(sound ? 0.3 : 0, at); at += seconds; }
  tone.connect(level).connect(out);
  tone.start();
  return out.stream;
};""".replace("PARTS", json.dumps(parts))


# --- one page ----------------------------------------------------------------------------------------------------


# Playwright adds a style of its own for every WebKit screenshot, and the page's policy refuses it, as it should.
SCREENSHOT_STYLE = "Refused to apply a stylesheet because its hash"


@dataclass
class Run:
    """A page at one size: what went wrong on it, its screenshots, and what a learner does on it."""

    page: Page
    base: str
    out: Path
    name: str
    root: Path
    size: str = "desktop"
    problems: list[str] = field(default_factory=list)
    allowed: list[str] = field(default_factory=list)  # parts of console errors that a check brings about itself
    points: list[str] = field(default_factory=list)  # the points' names in map order: checked after every turn
    spoken: list[str] = field(default_factory=list)  # what the stand-in voice was asked to say in a session
    shots: int = 0

    def __post_init__(self) -> None:
        self.page.on("console", self._console)
        self.page.on("pageerror", lambda exc: self.problems.append(f"{self.name}: page error: {exc}"))

    def _console(self, msg: Any) -> None:
        text = f"{msg.text} ({msg.location.get('url', '')})"
        if msg.type == "error" and not any(part in text for part in self.allowed):
            self.problems.append(f"{self.name}: {text}")

    def go(self, screen: str) -> None:
        self.page.goto(f"{self.base}#{screen}")

    def shot(self, name: str, full: bool = False) -> None:
        """Entrance animations run to their end first, so the picture shows the screen as it settles."""
        self.page.evaluate(SETTLED)
        wide = self.page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        assert wide[0] <= wide[1], f"{self.name} {name}: the page is {wide[0]} px wide in a {wide[1]} px window"
        unstyled = self.page.evaluate(MISSING_SHEETS)
        assert not unstyled, f"{self.name} {name}: the screen does not load a sheet it needs: {unstyled[:5]}"
        self.shots += 1
        self.page.screenshot(path=str(self.out / f"{self.name}-{self.shots:02d}-{name}.png"), full_page=full)

    def api(self, path: str) -> Any:
        return self.page.evaluate("(p) => fetch(`api/v1${p}`).then((r) => r.json())", path)

    def say(self, text: str) -> None:
        page = self.page
        page.fill(".say-box", text)
        page.keyboard.press("Enter")
        wait_for(page, IDLE)
        page.wait_for_timeout(700)  # the pop and the bubbles settling
        early = self.named_too_early()
        assert not early, f"shown before it was clear: {early}"

    def named_too_early(self) -> list[str]:
        """Names of points that are not clear yet but can be read in the thoughts, the open note or the drawer. A
        name often holds the words the learner must find, so it may not be shown."""
        return self.page.evaluate(
            """(names) => { const open = [...document.querySelectorAll('.thought .bubble')].map((b) => b.dataset.status);
            const text = ['.s-thoughts', '.note-pop', '.drawer'].map((q) => document.querySelector(q)?.textContent || '').join(' | ');
            return names.filter((name, i) => open[i] !== 'clear' && text.includes(name)); }""",
            self.points,
        )

    def stuck(self, text: str = "I don't know.") -> dict:
        """Says the learner is stuck. There is no help button: the friend steps in by itself with one level more on
        the part being talked about. Returns the help that came: its level, point and kind."""
        self.say(text)
        sid = self.page.evaluate("location.hash.split('/')[1]")
        return self.api(f"/sessions/{sid}").get("hint") or {}

    def status(self, n: int) -> str:
        return self.page.evaluate("i => document.querySelectorAll('.thought .bubble')[i].dataset.status", n)

    def line(self) -> str:
        return self.page.inner_text(".speech-text")

    def finish(self) -> None:
        """Ends the session, unless it has ended by itself, and opens the summary."""
        if not self.page.is_visible(".s-ending"):
            self.page.click(".s-tools .done")
        self.page.wait_for_selector(".s-ending .btn")
        self.page.click(".s-ending .btn")
        self.page.wait_for_selector(".parts")

    def with_voice(self, seconds: float = 0.5) -> None:
        """The page as with a voice service. What it says in a session (not on the code screen, and not the tiny
        "Mm.") is kept in `spoken`."""

        def can_talk(route: Route) -> None:
            body = route.fetch().json()
            route.fulfill(json={**body, "can_talk": True})

        def voice(route: Route) -> None:
            text = (route.request.post_data_json or {})["text"]
            if text not in MURMURS and "#code/" not in self.page.url:
                self.spoken.append(text)
            route.fulfill(body=tone_wav(seconds), content_type="audio/wav")

        for path in ("settings", "lessons"):
            self.page.route(f"**/api/v1/{path}", can_talk)
        self.page.route("**/api/v1/speak", voice)
        self.page.route("**/api/v1/speak/stream", lambda route: route.fulfill(json={"url": ""}))

    def without_voice(self) -> None:
        for path in ("settings", "lessons", "speak", "speak/stream"):
            self.page.unroute(f"**/api/v1/{path}")


# --- the app and the browser -------------------------------------------------------------------------------------


@dataclass
class Place:
    """One size of window with its own server, on the built-in rules and its own copy of the lessons."""

    browser: Browser
    engine: str
    clips: Clips
    server: AppServer
    out: Path
    size: str
    root: Path
    problems: list[str] = field(default_factory=list)

    def run(self, name: str = "", script: str = "", **options: Any) -> Run:
        """A fresh browser context, let in by the address the server printed."""
        width, height = SIZES[self.size]
        phone = {"has_touch": True, "is_mobile": True, "device_scale_factor": 2} if self.size == "phone" else {}
        context = self.browser.new_context(**{"viewport": {"width": width, "height": height}, **phone, **options})
        if self.engine == "chromium" and self.clips.ffmpeg:
            context.route("**/assets/**/*.mp4", self.clips.handle)
        page = context.new_page()
        if script:
            page.add_init_script(script)
        label = f"{self.size}-{name}" if name else self.size
        run = Run(page, self.server.url, self.out, label, self.root, self.size, self.problems)
        if self.engine == "webkit":
            run.allowed.append(SCREENSHOT_STYLE)
        page.goto(self.server.open_url)
        page.wait_for_selector(".pick-one, .home")
        return run

    def pick(self, friend: str = "mia") -> None:
        answer = Client(self.server.open_url).call("POST", "/settings", {"friend": friend})
        assert answer.status in (200, 202), answer


def open_place(browser: Browser, engine: str, clips: Clips, out: Path, size: str, root: Path) -> Place:
    root.mkdir(parents=True, exist_ok=True)
    write_lessons(root / "lessons")
    env = plain_environment()
    env["PATH"] = f"{claude_stand_in(root / 'bin')}{os.pathsep}{env.get('PATH', '')}"
    server = AppServer(root / "state", lessons=root / "lessons", env=env, log=root / "server.log")
    return Place(browser, engine, clips, server, out, size, root)


def claude_stand_in(folder: Path) -> Path:
    """A `claude` program that is there and not signed in, so Settings looks the same on every computer."""
    folder.mkdir(parents=True, exist_ok=True)
    row = '{"type": "result", "is_error": true, "result": "Not logged in"}'
    if os.name == "nt":
        (folder / "claude.cmd").write_text(f"@echo {row}\n@exit /b 1\n", encoding="utf-8")
    else:
        (folder / "claude").write_text(f"#!/bin/sh\necho '{row}'\nexit 1\n", encoding="utf-8")
        (folder / "claude").chmod(0o755)
    return folder


def plain_environment() -> dict[str, str]:
    """This computer's environment without anything that sets the app or a service: the checks are the same
    everywhere and ask no service. The keys are set to nothing, so a `.env` file here cannot fill them in."""
    drop = ("DUCKLET_", "GEMINI_", "GOOGLE_", "ELEVENLABS_", "OPENAI_", "ANTHROPIC_")
    kept = {k: v for k, v in os.environ.items() if not k.startswith(drop)}
    return kept | {"GEMINI_API_KEY": "", "ELEVENLABS_API_KEY": ""}
