"""Makes docs/ducklet-demo.mp4 from the recorded demo (docs/demo) and the app itself, the same way every time.

    python scripts/make_demo_video.py                    # renders the film; needs ffmpeg and Playwright, no key
    python scripts/make_demo_video.py --only plan,write  # these scenes only, into --out
    python scripts/make_demo_video.py --rehearse DIR     # its times, captions and a picture a second, much sooner
    python scripts/make_demo_video.py --narrate          # makes the narrator's lines and the times of every word

The script of the film is docs/production/demo-video.md. The pages are real: the core of the film plays a recorded
session with the friend's own voice, and the scenes the recording cannot show run the app on rules. Nothing is
filmed live. The page lives on the film's own clock (scripts/film/film.js), and each of its 30 pictures a second is
drawn before the next one starts, so a busy computer makes the render slower and never the film.

`--narrate` needs ELEVENLABS_API_KEY in the environment. It keeps the clips and the word times in
docs/production/film/, where the captions come from.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright==1.65.2", "cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
import functools
import http.server
import json
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from filmkit import (
    FPS,
    FRIEND,
    KEPT,
    KIT,
    ROOT,
    SITE,
    Film,
    Stage,
    caption_pictures,
    captions,
    narrate,
    put_together,
    recording,
)
from pagekit import AppServer, Client, Clips, open_browser, playwright

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Playwright, Route  # pyright: ignore[reportMissingImports]

OUT = ROOT / "docs" / "ducklet-demo.mp4"
LAST_LINES = 3  # in how many lines the friend says her last question: each recording has its own


# --- the scenes ---------------------------------------------------------------------------------------------------------


@dataclass
class Set:
    """What the scenes share: the camera, the browser, and the two stages (the recorded session, the app on rules)."""

    film: Film
    browser: Browser
    clips: Clips
    demo_url: str
    app: AppServer
    state: Path
    talk: Stage | None = None  # the recorded session, kept from scene to scene

    def stage(self, site: Path | None = None) -> Stage:
        return Stage(self.film, self.browser, self.clips, site)

    @property
    def demo(self) -> Stage:
        assert self.talk
        return self.talk

    def typed(self, selector: str) -> list[str]:
        """What the learner typed there in the recorded session, one after the other."""
        return [i["value"] for i in recording()["items"] if i.get("act") == "fill" and i["sel"] == selector]


def scene_why(s: Set) -> None:
    s.film.chapter("Can you explain it?")
    s.talk = s.stage()
    s.demo.open(s.demo_url)
    s.demo.until(s.demo.there(".intro-go"), shown=False)
    s.demo.pointer(False)
    s.demo.roll(0.5)
    s.film.narrate("why")
    s.demo.roll(4.6)


def scene_idea(s: Set) -> None:
    demo = s.demo
    demo.pointer(True)
    demo.click(".intro-go")
    demo.until(demo.there(".pick-one"))
    demo.roll(0.2)
    took = s.film.narrate("idea")
    began = s.film.at
    for friend in ("leo", "rin", "kai", "roxy"):
        demo.go(f".pick-one[data-friend='{friend}']", seconds=0.5)
        demo.roll(0.3)
    demo.roll(max(0.0, took + 0.2 - (s.film.at - began)))
    demo.page.evaluate("film.hold = true")
    demo.click(f".pick-one[data-friend='{FRIEND}']", seconds=0.35)
    demo.listen(rest=0.1)
    demo.click(".study", seconds=0.4)
    demo.until(demo.there(".lesson-go"))
    demo.roll(0.2)


def scene_understand(s: Set) -> None:
    demo = s.demo
    s.film.chapter("Understand")
    demo.click(".demo-next", seconds=0.5)
    demo.until(demo.there(".work-by-hand"))
    demo.speaks()
    demo.zoom(".hand-input.big", ".work-by-hand button", seconds=6, room=110)  # slowly in while she asks
    demo.before_end(3.2)
    demo.type(".hand-input.big", 0.5)
    demo.type("textarea.hand-input", 1.6)
    demo.finish(0.2)
    demo.click(".work-by-hand button")
    demo.cut()
    demo.until(demo.there(".demo-next:has-text('Next')"), shown=False)
    demo.hush()  # she says yes and asks for the plan, off the film
    demo.press(".demo-next")
    demo.until(demo.there(".plan-box"), shown=False)
    demo.skip(0.5)


def scene_plan(s: Set) -> None:
    demo = s.demo
    s.film.chapter("Plan")
    took = s.film.narrate("plan")
    demo.zoom(".plan-panel")
    demo.type(".plan-box", max(2.6, took - 0.4))
    demo.click(".plan-form .actions button")
    demo.zoom()
    demo.speaks()
    demo.roll(1.6)
    demo.zoom(".stage-panel", room=20)
    demo.before_end(4.2)
    demo.zoom(".plan-panel", room=20)  # her words that went wrong
    demo.finish(0)
    demo.zoom(seconds=0.4)
    demo.click(".demo-next", seconds=0.4)
    demo.until(demo.there(".plan-box"))
    demo.zoom(".plan-panel", seconds=0.5)
    demo.type(".plan-box", 1.0)
    demo.click(".plan-form .actions button", seconds=0.3)
    demo.cut()
    demo.skip(1)  # it passes, off the film
    demo.until(demo.there(".demo-next:has-text('Next')"), shown=False)
    demo.hush()
    demo.press(".demo-next")
    demo.until(demo.there("textarea.editor"), shown=False)
    demo.skip(1)


def scene_write(s: Set) -> None:
    demo = s.demo
    s.film.chapter("Write")
    demo.hush()
    first, bug, other_way, _ = s.typed("textarea.editor")
    for program in (first, bug):  # two runs that fail, off the film
        demo.put("textarea.editor", program)
        demo.press(".demo-next")
        demo.skip(3)
        demo.hush()
    demo.put("textarea.editor", first)
    s.film.narrate("write")
    demo.zoom(".editor", room=60)
    demo.type("textarea.editor", 2.0, other_way)
    demo.zoom(seconds=0.5)
    demo.click(".demo-next", seconds=0.3)
    demo.cut_to_voice()
    demo.zoom(".code-side", room=20)
    demo.before_end(1.0)
    demo.type(".probe-input", 0.5)
    demo.finish(0)


def scene_stuck(s: Set) -> None:
    demo = s.demo
    s.film.chapter("Help")
    demo.click(".probe .btn", seconds=0.3)
    demo.cut_to_voice()
    demo.finish(0.1)
    s.film.narrate("stuck")
    demo.type(".say-box", 1.2)
    demo.click(".demo-next", seconds=0.4)
    demo.speaks()
    demo.before_end(1.4)
    demo.type(".say-box", 1.1)
    demo.finish(0)
    demo.click(".demo-next", seconds=0.4)
    demo.speaks()
    demo.before_end(1.4)
    demo.type("textarea.editor", 0.8, s.typed("textarea.editor")[3])
    demo.finish(0)
    demo.click(".demo-next", seconds=0.4)
    demo.zoom()
    demo.until(demo.there(".status-line.pass"))
    demo.roll(1.0)  # she is glad first
    demo.cut_to_voice()
    demo.finish(0.1)


def scene_trace(s: Set) -> None:
    demo = s.demo
    s.film.chapter("Trace")
    demo.click(".demo-next", seconds=0.4)
    demo.until(demo.there(".trace"))
    s.film.narrate("trace")
    demo.zoom(".trace", room=10)
    demo.roll(0.6)
    for _ in range(2):
        demo.click(".demo-next", seconds=0.4)
        demo.roll(0.35)
    demo.zoom()
    demo.click(".demo-next", seconds=0.4)
    demo.until(demo.there(".status-line.ask textarea"))
    demo.speaks()
    demo.before_end(0.9)
    demo.type(".status-line.ask textarea", 0.6)
    demo.finish(0)
    demo.click(".demo-next", seconds=0.4)
    demo.until(demo.there(".status-line.reveal"))
    demo.zoom(".status-line", ".trace", room=10)
    demo.roll(1.1)
    demo.cut_to_voice()
    demo.finish(0.1)
    while not demo.there(".demo-next:has-text('why it works')")():  # what is left of the run, off the film
        if demo.there(".status-line.ask textarea")():
            demo.put(".status-line.ask textarea")
        demo.press(".demo-next")
        demo.skip(3)
    demo.hush()


def scene_explain(s: Set) -> None:
    demo = s.demo
    s.film.chapter("Explain")
    demo.cut()
    demo.press(".demo-next")
    demo.cut_to_voice()
    demo.zoom(".s-speech", ".friend", room=20)
    demo.before_end(2.0)
    demo.type(".say-box", 2.2)
    demo.finish(0)
    answers = len(s.typed(".say-box")) - 2  # two of them were questions while writing
    demo.click(".send", seconds=0.4)
    demo.cut()
    for _ in range(1, answers - 1):  # the answers between, off the film, up to the last question
        demo.skip(4)
        demo.hush()
        demo.put(".say-box")
        demo.press(".send")
    demo.cut_to_voice()
    demo.zoom(".s-speech", ".friend", room=20)
    for _ in range(LAST_LINES - 1):
        line = demo.voice_file
        demo.until(lambda line=line: demo.voice_file != line)
    demo.before_end(1.2)
    demo.type(".say-box", 2.2)
    demo.finish(0)
    demo.click(".send", seconds=0.4)
    demo.cut()
    demo.cut_to_voice()
    demo.until(demo.there(".s-ending button"))
    demo.finish(0)
    demo.close()
    s.talk = None


SOLVED = {
    "samples/04-digit-sum": "def digit_sum(n):\n    total = 0\n    while n > 0:\n        total += n % 10\n"
    "        n = n // 10\n    return total",
}


def solved(s: Set, lesson: str, code: str, days_ago: float) -> None:
    """The learner solved this problem in the app on rules, some days ago."""
    client = Client(s.app.open_url)
    client.call("POST", "/settings", {"friend": FRIEND})
    made = client.call("POST", "/code", {"lesson": lesson, "friend": FRIEND}).data["id"]
    ran = client.call("POST", f"/code/{made}/run", {"code": code}).data
    if not all(result["passed"] for result in ran["results"]):
        raise RuntimeError(f"{lesson}: the film's own solution does not pass")
    file = s.state / "code" / f"{made}.json"
    kept = json.loads(file.read_text(encoding="utf-8"))
    kept.update({key: kept[key] - days_ago * 86400 for key in ("passed_at", "created")})
    file.write_text(json.dumps(kept), encoding="utf-8")


LARGEST = "def max_digit(code):\n    best = 0\n    while code > 0:\n        if code % 10 > best:\n            best = code % 10\n        code = code // 10\n    return best"
EVEN = "def even_digit_sum(n):\n    total = 0\n    while n > 0:\n        digit = n % 10\n        if digit % 2 == 0:\n            total += digit\n        n = n // 10\n    return total"


def scene_later(s: Set) -> None:
    s.film.chapter("Again, days later")
    solved(s, "samples/04-digit-sum", SOLVED["samples/04-digit-sum"], 2.2)
    solved(s, "practice/04-digit-sum-1", LARGEST, 2.1)
    stage = s.stage(ROOT / "src" / "ducklet" / "ui")
    stage.open(s.app.open_url)
    stage.until(stage.there(".next-up"), shown=False)
    stage.pointer(True)
    stage.skip(0.6)
    s.film.narrate("later")
    stage.zoom(".next-up", seconds=1.2, room=60)
    stage.roll(1.5)
    stage.click(".next-up button")
    stage.until(stage.there(".work-by-hand"), shown=False)
    stage.view = stage.frame_of(
        ".work-by-hand", room=20
    )  # the new problem; the friend's words come without a voice here
    stage.roll(1.2)
    solved(s, "practice/04-digit-sum-2", EVEN, 0)
    stage.page.evaluate("location.hash = 'results'")
    stage.until(stage.there(".learned"), shown=False)
    stage.skip(0.5)
    stage.zoom(".learned", seconds=1.6, room=30)
    stage.roll(2.0)
    stage.close()


def scene_own(s: Set) -> None:
    s.film.chapter("Your own code")
    stage = s.stage(ROOT / "src" / "ducklet" / "ui")
    stage.open(s.app.open_url)
    stage.until(stage.there(".next-up, .home"), shown=False)
    stage.page.evaluate("location.hash = 'add'")
    stage.until(stage.there("#add-title"), shown=False)
    s.film.narrate("own")
    stage.zoom("#add-title", "#add-problem", room=50)
    stage.roll(0.6)
    stage.type("#add-title", 0.5, "Temperature labels")
    stage.type("#add-problem", 0.9, "Write label(t): 'cold' below 10, else 'warm'.")
    stage.zoom("#add-problem", "#add-program", room=20)
    stage.type("#add-program", 1.6, "def label(t):\n    if t < 10:\n        return 'cold'\n    return 'warm'")
    stage.close()


def scene_talk(s: Set) -> None:
    stage = s.stage(ROOT / "src" / "ducklet" / "ui")

    def can_talk(route: Route) -> None:
        answer = route.fetch()
        route.fulfill(response=answer, json={**answer.json(), "can_talk": True})

    for path in ("lessons", "settings"):
        stage.page.route(f"**/api/v1/{path}", can_talk)
    words = "n % 10 is the last digit, so that goes into total."
    stage.page.route("**/api/v1/transcribe*", lambda route: route.fulfill(json={"text": words}))
    client = Client(s.app.open_url)
    made = client.call("POST", "/code", {"lesson": "samples/04-digit-sum", "friend": FRIEND}).data["id"]
    client.call("POST", f"/code/{made}/run", {"code": SOLVED["samples/04-digit-sum"]})
    session = client.call("POST", f"/code/{made}/explain").data
    stage.open(s.app.open_url)
    stage.until(stage.there(".home"), shown=False)
    stage.page.evaluate("(id) => { location.hash = `session/${id}`; }", session["session"])
    stage.until(stage.there(".mic"), shown=False)
    stage.skip(1)
    s.film.narrate("talk")
    stage.view = stage.frame_of(
        ".say-box", ".mic", room=8, least=560
    )  # below the friend's words: they have no voice here
    x, y = stage.go(".mic", seconds=0.6)
    stage.page.mouse.move(x, y)
    stage.page.mouse.down()
    stage.roll(2.0)
    stage.page.wait_for_timeout(1500)  # the microphone records in real time, not on the film's clock
    stage.page.mouse.up()
    stage.until(lambda: bool(stage.page.locator(".say-box").input_value()))
    stage.roll(1.3)
    stage.close()


def card(s: Set, name: str, line: str, longer: float, wrote: Sequence[bool] = ()) -> None:
    stage = s.stage()
    stage.page.route("**/film-card", lambda route: route.fulfill(path=KIT / "cards.html", content_type="text/html"))
    stage.open(f"{s.demo_url}film-card")
    stage.page.evaluate(
        """([name, wrote]) => { document.getElementById(name).classList.add('on');
        const n = wrote.filter(Boolean).length;
        document.querySelector('#number h1').innerHTML =
          `${wrote.length} calls for help. <strong>${n}</strong> ${n === 1 ? 'reply' : 'replies'} wrote the code.`;
        document.querySelector('.key .wrote').hidden = !n;
        document.querySelector('.dots').append(...wrote.map((it, i) => {
          const dot = document.createElement('i'); dot.style.animationDelay = `${i * 7}ms`;
          if (it) dot.className = 'wrote'; return dot; }));
        document.querySelector(`#${name} video`)?.play(); }""",
        [name, list(wrote)],
    )
    stage.pointer(False)
    stage.roll(0.3)
    took = s.film.narrate(line)
    stage.roll(took + longer)
    stage.close()


def scene_number(s: Set) -> None:
    s.film.chapter("Does it hold back?")
    report = json.loads((SITE / "results.json").read_text(encoding="utf-8"))
    card(s, "number", "number", 0.7, [bool(row["ducklet"]["leak"]) for row in report["rows"]])


def scene_end(s: Set) -> None:
    s.film.chapter("Try it")
    card(s, "end", "end", 2.8)


SCENES: dict[str, Callable[[Set], None]] = {
    "why": scene_why,
    "idea": scene_idea,
    "understand": scene_understand,
    "plan": scene_plan,
    "write": scene_write,
    "stuck": scene_stuck,
    "trace": scene_trace,
    "explain": scene_explain,
    "later": scene_later,
    "own": scene_own,
    "talk": scene_talk,
    "number": scene_number,
    "end": scene_end,
}


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


class Site(http.server.ThreadingHTTPServer):
    request_queue_size = 64  # the page asks for all its scripts at once


@contextmanager
def served(folder: Path) -> Iterator[str]:
    server = Site(("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


def rehearse(names: list[str], stills: Path, folder: Path) -> None:
    """The film without a film: its times, its captions and one picture a second, much sooner."""
    stills.mkdir(parents=True, exist_ok=True)
    words = json.loads((KEPT / "words.json").read_text(encoding="utf-8"))
    film = Film(None, words, stills=stills)
    with playwright().sync_playwright() as p:
        browser = launch(p)
        play(names, film, browser, folder)
        browser.close()
    for began, ended, who, text in captions(film):
        print(f"{began:6.1f} {ended:6.1f}  {who}: {text}")
    print(f"{film.at:6.1f} s  the end")
    print("\n".join(["Not right yet:", *film.problems()] if film.problems() else ["Nothing to mend."]))


def launch(p: Playwright) -> Browser:
    return open_browser(p, flags=("--use-fake-ui-for-media-stream",), stand_in=False)


def play(names: list[str], film: Film, browser: Browser, folder: Path) -> None:
    clips = Clips()
    clips.prepare()
    state = folder / "state"
    state.mkdir()
    lessons = folder / "lessons"  # a copy: explaining a program writes a lesson
    for name in ("samples", "practice"):
        shutil.copytree(ROOT / "lessons" / name, lessons / name)
    with AppServer(state, lessons=lessons) as app, served(SITE) as url:
        one = Set(film, browser, clips, url, app, state)
        for name in names:
            film.names.append((film.at, name))
            print(f"{film.at:6.1f} s  {name}", flush=True)
            SCENES[name](one)


def render(names: list[str], out: Path, folder: Path) -> Film:
    words = json.loads((KEPT / "words.json").read_text(encoding="utf-8"))
    pictures = folder / "pictures.mkv"
    encode = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", str(FPS)]
    encode += ["-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "10", str(pictures)]
    camera = subprocess.Popen(encode, stdin=subprocess.PIPE)
    film = Film(camera.stdin, words)
    with served(SITE) as url, playwright().sync_playwright() as p:
        browser = launch(p)
        play(names, film, browser, folder)
        assert camera.stdin
        camera.stdin.close()
        if camera.wait():
            raise RuntimeError("ffmpeg could not write the pictures")
        if wrong := film.problems() if names == list(SCENES) else []:
            raise RuntimeError("not right yet:\n" + "\n".join(wrong))
        lines = captions(film)
        caption_pictures(browser, url, lines, folder)
        browser.close()
    put_together(film, pictures, folder, out)
    print(f"{film.at:6.1f} s  the end; {out.stat().st_size / 1e6:.1f} MB")
    report = {
        "seconds": round(film.at, 2),
        "scenes": [[round(at, 2), name] for at, name in film.names],
        "chapters": [[round(at, 2), name] for at, name in film.chapters],
        "captions": [[round(a, 2), round(b, 2), who, text] for a, b, who, text in lines],
        "bubbles": [[round(a, 2), round(b, 2), words] for a, b, words in film.bubbles],
        "sounds": [[round(x.at, 2), round(x.until, 2) if x.until else None, x.who, x.file.name] for x in film.sounds],
    }
    listed = KEPT / "film.json" if out == OUT else out.with_suffix(".json")
    listed.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return film


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--narrate", action="store_true", help="make the narrator's lines and the word times; no film")
    parser.add_argument("--only", default="", metavar="SCENES", help=f"some of: {', '.join(SCENES)}")
    parser.add_argument("--rehearse", type=Path, metavar="DIR", help="times, captions, a picture a second; no film")
    parser.add_argument("--out", type=Path, default=OUT, help="the file to write (default: docs/ducklet-demo.mp4)")
    args = parser.parse_args(argv)
    if args.narrate:
        narrate()
        return 0
    names = args.only.split(",") if args.only else list(SCENES)
    playwright()  # said before anything is started
    if unknown := set(names) - set(SCENES):
        parser.error(f"no scene is called {', '.join(sorted(unknown))}")
    with tempfile.TemporaryDirectory() as tmp:
        if args.rehearse:
            rehearse(names, args.rehearse, Path(tmp))
        else:
            render(names, args.out, Path(tmp))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
