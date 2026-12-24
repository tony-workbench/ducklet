"""Plays the app in a headless browser, at the size of a computer and of a phone, and looks at every screen.

    python tests/ui/check_ui.py [--out DIR] [--browser chromium|webkit|firefox] [--only NAME] [--update-baseline]

Needs Playwright and its browser (`python -m playwright install chromium`). The app runs on its built-in rules with
lessons of its own, so nothing leaves this computer and no key is needed. The last lines name every problem
again and give the result, `RESULT ok: n checks` or `RESULT FAILED: n problems in m checks`; the exit code agrees.
"""

from __future__ import annotations

import argparse
import socket
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import ui_code
import ui_layout
import ui_lost
import ui_media
import ui_room
import ui_screens
import ui_session
import ui_slow
import ui_sounds
import ui_voice
from ui_lessons import MAIN, SECOND, SHORT, UNTRIED, own_words, points_of
from uikit import (
    ROOT,
    SIZES,
    SOUND_BEFORE_A_PRESS,
    Clips,
    Place,
    fake_microphone,
    open_browser,
    open_place,
    playwright,
    wait_for,
)

if TYPE_CHECKING:
    from playwright.sync_api import Browser

ENGINES = ("chromium", "webkit", "firefox")


def tour(place: Place) -> None:
    """A whole visit: pick a friend, solve a problem, explain it, and everything that is there afterwards."""
    run = place.run()
    ui_screens.check_pick(run)
    ui_screens.check_home(run)
    ui_screens.check_tabs(run)
    ui_code.check_add_code(run)
    ui_code.check_steps(run, MAIN)
    ui_session.check_hello(run)
    ui_session.check_two_steps(run)
    ui_session.check_notes(run)
    ui_session.check_help(run)
    ui_session.check_drawer(run)
    ui_session.check_crowded(run)
    ui_session.check_summary(run)
    ui_screens.check_cards(run)
    ui_screens.check_cards_due(run)
    ui_screens.check_skills(run)
    ui_screens.check_results(run)
    ui_screens.check_settings(run)
    ui_screens.check_damaged(run)
    ui_screens.check_locked(run)


def failures(place: Place) -> None:
    place.pick()
    run = place.run("failures")
    ui_code.solve(run, MAIN)
    ui_session.check_failures(run)


def help_follows(place: Place) -> None:
    place.pick()
    run = place.run("help")
    ui_code.solve(run, SECOND)
    ui_session.check_help_follows(run)


def voice(place: Place) -> None:
    place.pick()
    run = place.run("voice", fake_microphone(ui_voice.SECONDS))
    run.with_voice()
    run.page.reload()
    ui_voice.check_lines_said(run)
    ui_voice.check_spoken_summary(run)
    ui_voice.check_hear_it_back(run)
    ui_code.solve(run, UNTRIED)
    run.page.wait_for_selector(".session .mic:not([hidden])")
    ui_voice.check_left_while_asked(run)
    ui_voice.check_recap(run)


def sounds(place: Place) -> None:
    place.pick()
    ui_sounds.check_cues(place)
    ui_sounds.check_sound_files(place)
    run = place.run("clips")
    ui_sounds.check_clips(run)
    ui_sounds.check_stalled_voice(run)
    ui_sounds.check_listening(place, fake_microphone(ui_sounds.SPEAK_AND_PAUSE))


def calm(place: Place) -> None:
    """Reduced motion: no clips and no floating. Every point is explained, so the friend wraps up by itself."""
    place.pick()
    run = place.run("calm", reduced_motion="reduce")
    page = run.page
    ui_code.solve(run, SHORT)
    page.wait_for_timeout(500)
    assert page.locator(".friend video").count() == 0
    assert not ui_layout.page_motion(page), "something moves with reduced motion"
    for point in points_of(SHORT):
        if page.is_visible(".s-ending"):
            break
        run.say(own_words(point))
    page.wait_for_selector(".s-ending .btn")
    wait_for(page, "document.querySelector('.speech-text').textContent.startsWith('You explained ')")
    run.shot("session-wrapped")
    run.finish()
    run.shot("summary-all-clear", full=True)
    ui_sounds.check_calm_mark(run)
    ui_layout.check_dragging(run)
    if place.size == "desktop":
        ui_layout.check_hover(run)


def arrival(place: Place) -> None:
    place.pick()
    ui_layout.check_first_screen(place)
    ui_layout.check_slow_network(place)
    if place.size == "phone":
        ui_layout.check_in_app(place)


def slow(place: Place) -> None:
    """Answers that take long while the learner goes on: on the code steps, in a session with a microphone, elsewhere."""
    place.pick()
    run = place.run("slow", fake_microphone(ui_sounds.SPEAK_AND_PAUSE))
    run.with_voice()
    run.page.reload()
    ui_slow.check_code_steps(run)
    ui_slow.check_session(run)
    run.without_voice()
    ui_slow.check_screens(run)


def room(place: Place) -> None:
    place.pick()
    ui_room.check_room(place)


def sight(place: Place) -> None:
    """A small phone, all five friends: what each one says stays above the box, also when a long answer makes it tall."""
    small = {"width": 375, "height": 667}
    for friend in ("leo", "rin", "kai", "roxy", "mia"):
        place.pick(friend)
        run = place.run(f"sight-{friend}", viewport=small)
        ui_code.check_words_in_sight(run, MAIN)
        ui_session.check_words_in_sight(run)
        run.page.context.close()


def look(place: Place, update: bool = False) -> None:
    ui_layout.check_look(place, update=update)


CHECKS: dict[str, Callable[[Place], None]] = {
    "tour": tour,
    "failures": failures,
    "lost": ui_lost.check_lost,
    "help": help_follows,
    "voice": voice,
    "sounds": sounds,
    "calm": calm,
    "arrival": arrival,
    "slow": slow,
    "room": room,
    "sight": sight,
    "look": look,
}
CHROMIUM_ONLY = {"voice", "sounds", "slow"}  # they need its stand-in microphone and its rules for sound


def port_closed(url: str) -> bool:
    port = int(url.rstrip("/").rsplit(":", 1)[1])
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) != 0


def check(name: str, browser: Browser, engine: str, clips: Clips, out: Path, size: str, update: bool) -> list[str]:
    """One check on a server of its own. Whatever happens, the server is stopped and its port is free again."""
    began = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="ducklet-ui-") as tmp:
        place = open_place(browser, engine, clips, out, size, Path(tmp))
        try:
            if name == "look":
                look(place, update)
            else:
                CHECKS[name](place)
        except Exception as exc:  # noqa: BLE001 - the other checks still run
            place.problems.append(f"{size} {name}: {describe(exc)}")
            keep_pictures(browser, out, f"{size}-{name}")
        finally:
            for context in browser.contexts:
                context.close()
            place.server.stop()
        if not port_closed(place.server.url):
            place.problems.append(f"{size} {name}: the server still answers after the check")
    verdict = f"{len(place.problems)} problems" if place.problems else "ok"
    print(f"{size} {name}: {verdict} ({time.monotonic() - began:.0f} s)", flush=True)
    for problem in place.problems:
        print("  -", problem, flush=True)
    return place.problems


def describe(exc: Exception) -> str:
    here = [f for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).parent == Path(__file__).parent]
    where = " < ".join(f"{Path(f.filename).name}:{f.lineno}" for f in reversed(here[-3:]))
    return f"{type(exc).__name__}: {str(exc)[:600]} ({where})"


def keep_pictures(browser: Browser, out: Path, name: str) -> None:
    for n, page in enumerate(page for context in browser.contexts for page in context.pages):
        try:
            page.screenshot(path=str(out / f"{name}-failed-{n}.png"), timeout=10_000)
        except playwright().Error as exc:  # a page that hangs must not hide what went wrong
            print(f"  no picture of page {n}: {str(exc).splitlines()[0]}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=None, help="folder for the screenshots")
    parser.add_argument("--browser", choices=ENGINES, default="chromium")
    parser.add_argument("--only", choices=(*CHECKS, "media"), action="append", help="only this check")
    parser.add_argument("--size", choices=tuple(SIZES), action="append", help="only this size")
    parser.add_argument(
        "--real-sound", action="store_true", help="the browser's own sound, on Linux without a sound card"
    )
    parser.add_argument("--update-baseline", action="store_true", help="keep the pictures as the new baseline")
    args = parser.parse_args()
    out = args.out or Path(tempfile.mkdtemp(prefix="ducklet-ui-"))
    out.mkdir(parents=True, exist_ok=True)
    names = args.only or [*CHECKS, "media"]
    done = int("media" in names)
    problems = ui_media.check_media(ROOT, needed=args.real_sound or args.only == ["media"]) if "media" in names else []
    clips = Clips()
    if args.browser == "chromium" and clips.ffmpeg:
        clips.prepare()
    with playwright().sync_playwright() as p:
        flags = (SOUND_BEFORE_A_PRESS,) if args.browser == "chromium" else ()
        browser = open_browser(p, args.browser, flags=flags, real_sound=args.real_sound)
        try:
            for size in args.size or SIZES:
                for name in CHECKS:
                    if name == "sight" and size != "phone":
                        continue
                    if name in names and (args.browser == "chromium" or name not in CHROMIUM_ONLY):
                        done += 1
                        problems += check(name, browser, args.browser, clips, out, size, args.update_baseline)
        finally:
            browser.close()
    print("Screenshots:", out)
    for problem in problems:
        print("FAIL", problem)
    print("RESULT", f"FAILED: {len(problems)} problems in {done} checks" if problems else f"ok: {done} checks")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
