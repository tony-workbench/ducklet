"""The camera, the sound and the captions of the demo video (make_demo_video.py has its scenes).

A page of the app stands in front of the camera on the film's own clock (scripts/film/film.js): `Stage` steps it from one
picture to the next, moves the pointer, types and zooms; `Film` writes down what is heard when. The captions and the sound
are made from that list at the end.
"""

from __future__ import annotations

import base64
import difflib
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any

from pagekit import ROOT, Clips

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Locator  # pyright: ignore[reportMissingImports]

SITE = ROOT / "docs" / "demo"
KIT = ROOT / "scripts" / "film"
KEPT = ROOT / "docs" / "production" / "film"
FPS = 30
VIEW = (1440, 720)  # the page, in its own pixels
PICTURE = (1920, 960)  # the page in the film; the captions stand on a bar under it
BAR = 120
FRIEND = "mia"
NAMES = {"leo": "Leo", "rin": "Rin", "kai": "Kai", "roxy": "Roxy", "mia": "Mia"}
COLOURS = {"leo": "#b5dcc6", "rin": "#cfc8f5", "kai": "#a8dcf5", "roxy": "#efbfd4", "mia": "#f6d79a"}
NARRATOR = "iP95p4xoKVk53GoZ742B"  # Chris, a stock voice of ElevenLabs: none of the friends
VOICE_MODEL = "eleven_v4"
THINK_ALOUD = ("Hmm, let me think.", "Hold on, let me think about that.", "Mm, give me a second.")
NO_BUBBLE = ("Ooh, let me picture it", "When line 4 has run")  # the hello, and a question that is the page's headline
MURMURS = ("Mm.", "Mm-hm.", "Oh?")  # ui/reactions.js: said while the learner types; a caption, but no line on the page
QUIET = 3.0  # seconds without a voice, at most
LATE = 3.2  # seconds from a line on the page to its voice: a cheer or a nod may come first
REST = 0.35  # seconds a caption stays after its words
LARGEST_FILE = 9_000_000  # bytes: GitHub plays a film on its page only under 10 MB
LONGEST_CAPTION = 66  # characters: one line on the bar
PLAIN = """.demo-banner { display: none !important } .demo-next { outline: 0 !important; animation: none !important }
  html[data-demo] { --foot: 0px !important } ::-webkit-scrollbar { display: none } * { caret-color: transparent }"""
WORDS_IN_VIEW = """([x, y, w, h]) => { const el = [...document.querySelectorAll('.speech-text')].find((e) => e.checkVisibility());
  if (!el) return ''; const r = el.getBoundingClientRect();
  const wide = Math.min(r.right, x + w) - Math.max(r.left, x), high = Math.min(r.bottom, y + h) - Math.max(r.top, y);
  return wide > r.width * 0.3 && high > r.height * 0.3 ? el.textContent.trim() : ''; }"""
Box = tuple[float, float, float, float]  # x, y, width, height on the page


# --- the narrator, and the time of every word said in the film ------------------------------------------------------

# Written for the ear and never the words on the screen. The marks in brackets are directions for the voice.
LINES = {
    "why": "This code works. [curious] But can you say why?",
    "idea": "Ducklet gives you a friend who helps, and leaves the writing to you.",
    "plan": "Then say your plan, and your friend does exactly what you said.",
    "write": "Now you write it.",
    "stuck": "Stuck? Your friend shows you where to look.",
    "trace": "Next, watch it run, and guess what comes.",
    "later": "Days later, the same idea comes back in a new problem.",
    "own": "Bring your own code, too.",
    "talk": "And hold the button to just say it.",
    "number": "And does the friend hold back? In our test, every time.",
    "end": "[warmly] Come and explain something to a friend.",
}


def spoken(text: str) -> str:
    """The words without the directions for the voice."""
    return re.sub(r"\[\w+\] ?", "", text)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def recording() -> dict[str, Any]:
    return json.loads((SITE / "recordings" / f"{FRIEND}.json").read_text(encoding="utf-8"))


def friends_lines() -> dict[Path, str]:
    """Every clip of a friend the film may play, with its words."""
    index = json.loads((SITE / "data.json").read_text(encoding="utf-8"))
    lines = {SITE / said["file"]: said["text"] for said in index["hello"].values()}
    return lines | {SITE / file: text for text, file in recording()["audio"][FRIEND].items()}


def narrate() -> None:
    """Makes the narrator's lines that changed, and asks speech to text when each word of every clip is said."""
    from ducklet.elevenlabs import ElevenLabs

    service = ElevenLabs(os.environ["ELEVENLABS_API_KEY"])
    KEPT.mkdir(parents=True, exist_ok=True)
    file = KEPT / "words.json"
    known = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {"narrator": {}, "words": {}}
    for name, text in LINES.items():
        clip = KEPT / f"{name}.mp3"
        if known["narrator"].get(name) != text or not clip.is_file():
            clip.write_bytes(service.speak(NARRATOR, text, VOICE_MODEL, "mp3_44100_128"))
            known["narrator"][name] = text
    words = {}
    clips = {KEPT / f"{name}.mp3": spoken(text) for name, text in LINES.items()} | friends_lines()
    for clip, text in clips.items():
        mark = sha(clip)
        words[mark] = known["words"].get(mark) or heard(service, clip, text)
    whole = {"narrator": {name: known["narrator"][name] for name in LINES}, "words": words}
    file.write_text(json.dumps(whole, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def heard(service: Any, clip: Path, text: str) -> dict[str, Any]:
    said = service.transcribe(clip.read_bytes(), "audio/mpeg")
    times = [[w["word"], round(w["start"], 2), round(w["end"], 2)] for w in said["words"]]
    return {"text": text, "heard": said["text"], "times": times}


def letters(text: str) -> str:
    return re.sub(r"\W", "", text).lower()


def bare(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", word.lower())


def moments(words: list[str], times: list[list[Any]], seconds: float) -> list[tuple[float, float]]:
    """When each word is said. Speech to text may count the words otherwise ("//" is two slashes): the words it heard
    alike give their times, and those between them share the time that is left by their letters."""
    if len(times) == len(words):
        return [(start, end) for _, start, end in times]
    begun, ended = (times[0][1], times[-1][2]) if times else (0.0, seconds)
    pairs = difflib.SequenceMatcher(None, [bare(w) for w in words], [bare(t[0]) for t in times], False)
    known = {
        a + n: times[b + n] for a, b, size in pairs.get_matching_blocks() for n in range(size) if bare(words[a + n])
    }
    out: list[tuple[float, float]] = []
    n = 0
    while n < len(words):
        if n in known:
            out.append((known[n][1], known[n][2]))
            n += 1
            continue
        last = next((m for m in range(n, len(words)) if m in known), len(words))
        at, until = out[-1][1] if out else begun, known[last][1] if last in known else ended
        letters = [len(w) + 1 for w in words[n:last]]
        each = (until - at) / sum(letters)
        for count in letters:
            out.append((at, at + each * count))
            at += each * count
        n = last
    return out


def phrases(text: str, times: list[list[Any]], seconds: float) -> list[tuple[float, float, str]]:
    """The words cut into captions of one line, each with the moments it is said. A caption ends with a sentence or
    a clause where it can."""
    words = text.split()
    said = moments(words, times, seconds)
    out, first = [], 0
    for n, word in enumerate(words):
        now = " ".join(words[first : n + 1])
        rest = " ".join(words[n + 1 :])
        full = len(now) + 1 + len(words[n + 1] if rest else "") > LONGEST_CAPTION
        stop = word[-1] in ".!?" or (word[-1] in ",:;" and len(now) > LONGEST_CAPTION * 0.5)
        if not rest or full or (stop and len(now) > 12 and len(rest) > 8):
            out.append((said[first][0], said[n][1], now))
            first = n + 1
    return out


# --- the film: pictures one by one, and what is heard when -----------------------------------------------------------


@dataclass
class Sound:
    file: Path
    at: float  # seconds into the film
    who: str  # a friend, "narrator" or "cue"
    until: float | None = None  # where it is cut off, in seconds into the film


@dataclass
class Film:
    """Takes one picture after another off a page, and keeps the zoom, the sounds and the chapters."""

    out: IO[bytes] | None  # takes the pictures, one JPEG after another
    words: dict[str, Any]
    count: int = 0  # pictures so far
    sounds: list[Sound] = field(default_factory=list)
    chapters: list[tuple[float, str]] = field(default_factory=list)
    names: list[tuple[float, str]] = field(default_factory=list)  # the scenes, for the check of the film
    stills: Path | None = None  # a rehearsal: one picture a second goes here
    bubbles: list[tuple[float, float, str]] = field(default_factory=list)  # from, to, the friend's words on the page

    @property
    def at(self) -> float:
        return self.count / FPS

    def chapter(self, name: str) -> None:
        self.chapters.append((self.at, name))

    def seconds_of(self, file: Path) -> float:
        got = self.words["words"][sha(file)]["times"]
        return got[-1][2] if got else 0.5

    def shows(self, words: str) -> None:
        """The friend's words that can be read in this picture."""
        if self.bubbles and self.bubbles[-1][2] == words and self.at - self.bubbles[-1][1] < 0.5:
            self.bubbles[-1] = (self.bubbles[-1][0], self.at, words)
        elif words:
            self.bubbles.append((self.at, self.at, words))

    def said(self, sound: Sound) -> str:
        return self.words["words"][sha(sound.file)]["text"]

    def problems(self) -> list[str]:
        """Where the page, the voice and the captions do not say the same, and where nobody speaks for too long."""
        voices = sorted((s for s in self.sounds if s.who != "cue"), key=lambda s: s.at)
        out = [
            f"{s.at:6.1f} s  a voice is cut off: {self.said(s)}"
            for s in voices
            if s.until is not None and s.until < s.at + self.seconds_of(s.file) - 0.1
        ]
        for began, ended, words in self.bubbles:
            left = letters(words)
            for sound in voices:
                if sound.at <= max(ended, began + LATE) and sound.at <= began + LATE + 20:
                    left = left.replace(letters(self.said(sound)), "")
            first = next((s.at for s in voices if s.at > began - 1 and letters(self.said(s)) in letters(words)), began)
            if ended - began > 0.5 and (left or first - began > LATE):
                out.append(f"{began:6.1f} s  words on the page that nobody says: {words}")
        for sound in voices:
            words, over = letters(self.said(sound)), sound.at + self.seconds_of(sound.file)
            seen = any(words in letters(text) and a < over and b > sound.at for a, b, text in self.bubbles)
            if sound.who != "narrator" and not seen and not self.said(sound).startswith(NO_BUBBLE):
                out.append(f"{sound.at:6.1f} s  a line that is not on the page: {self.said(sound)}")
        spoken_until = 0.0
        for sound in voices:
            if sound.at - spoken_until > QUIET:
                out.append(f"{spoken_until:6.1f} s  nobody speaks for {sound.at - spoken_until:.1f} s")
            spoken_until = max(spoken_until, sound.at + self.seconds_of(sound.file))
        if self.at - spoken_until > QUIET:
            out.append(f"{spoken_until:6.1f} s  nobody speaks to the end, {self.at - spoken_until:.1f} s")
        return sorted(out)

    def narrate(self, name: str) -> float:
        """The narrator starts to speak now. How many seconds it takes."""
        clip = KEPT / f"{name}.mp3"
        self.sounds.append(Sound(clip, self.at, "narrator"))
        return self.seconds_of(clip)


def box_of(spot: Locator) -> Any:
    box = spot.bounding_box()
    if not box:
        raise RuntimeError(f"not on the page: {spot}")
    return box


class Stage:
    """A page of the app in front of the film's camera, and the hand that uses it."""

    def __init__(self, film: Film, browser: Browser, clips: Clips, site: Path | None) -> None:
        self.film, self.site = film, site
        context = browser.new_context(
            viewport={"width": VIEW[0], "height": VIEW[1]},
            device_scale_factor=2,
            bypass_csp=True,
            permissions=["microphone"],
        )
        self.context = context
        self.page = context.new_page()
        self.page.clock.install()
        self.page.on("pageerror", lambda error: print(f"page error: {error}", flush=True))
        self.page.on("console", lambda m: print(f"console: {m.text}", flush=True) if m.type == "error" else None)
        self.page.add_init_script(path=KIT / "film.js")
        self.page.add_init_script(
            "document.addEventListener('DOMContentLoaded', () => { const s = new CSSStyleSheet();"
            f"s.replaceSync({json.dumps(PLAIN)}); document.adoptedStyleSheets = [s]; }});"
        )
        self.page.route("**/assets/**/*.mp4", clips.handle)
        self.camera = context.new_cdp_session(self.page)
        self.clock = 0.0  # the film's clock on this page, in milliseconds
        self.whole: Box = (0.0, 0.0, float(VIEW[0]), float(VIEW[1]))
        self.view: Box = self.whole
        self.move: tuple[Box, Box, float, float] | None = None  # from, to, when it began, how long
        self.playing: dict[int, Sound | None] = {}  # the voices on the page; None: it began off the film
        self.voice_until = 0.0
        self.voice_file: Path | None = None
        self.voice_from = 0.0
        self.voice_id = 0
        self.unheard = 0.0  # until when a line is said that began off the film

    def close(self) -> None:
        self.quiet()
        self.context.close()

    def open(self, url: str) -> None:
        self.page.goto(url)
        self.page.clock.pause_at(int(time.time() * 1000) + 3_600_000)

    # time

    def step(self, ms: float, shown: bool) -> None:
        before, self.clock = self.clock, self.clock + ms
        self.page.clock.run_for(int(self.clock) - int(before))
        for sound in self.page.evaluate("(now) => film.tick(now)", self.clock):
            self.hear(sound, shown)
        if shown:
            if self.clock < self.unheard - 300:  # a mouth that moves without a voice
                print(f"{self.film.at:6.1f} s  a line that began off the film goes on without sound", flush=True)
                self.unheard = 0.0
            self.shoot()
        else:
            self.quiet()

    def hear(self, sound: dict[str, Any], shown: bool) -> None:
        film = self.film
        if sound.get("on"):
            file = (self.site or SITE) / sound["url"].split("?")[0]
            mine = Sound(file, film.at, FRIEND) if shown else None
            if mine:
                film.sounds.append(mine)
            self.playing[sound["id"]] = mine
            self.voice_file, self.voice_from, self.voice_id = file, self.clock, sound["id"]
            self.voice_until = self.clock + sound["seconds"] * 1000
            self.unheard = 0.0 if shown else self.voice_until
        elif sound.get("off"):
            if mine := self.playing.get(sound["id"]):
                mine.until = film.at if mine.until is None else mine.until
            self.voice_until, self.unheard = self.clock, 0.0
        elif sound.get("cue") and shown and sound["seconds"] < 5:
            name = "end" if sound["seconds"] > 1.2 else "chime"
            film.sounds.append(Sound(SITE / "assets" / "sounds" / f"{name}.mp3", film.at, "cue"))

    def shoot(self) -> None:
        self.film.count += 1
        if self.film.count % 5 == 0:
            self.film.shows(self.page.evaluate(WORDS_IN_VIEW, list(self.zoomed())))
        if not self.film.out and self.film.count % FPS:  # a rehearsal keeps one picture a second
            return
        x, y, w, _ = self.zoomed()
        clip = {"x": x, "y": y, "width": w, "height": w * VIEW[1] / VIEW[0], "scale": PICTURE[0] / w}
        shot = self.camera.send("Page.captureScreenshot", {"format": "jpeg", "quality": 96, "clip": clip})
        picture = base64.b64decode(shot["data"])
        if self.film.out:
            self.film.out.write(picture)
        elif self.film.stills:
            (self.film.stills / f"{self.film.count // FPS:03d}.jpg").write_bytes(picture)

    def zoomed(self) -> Box:
        if self.move:
            old, new, began, ms = self.move
            part = min(1.0, (self.clock - began) / ms)
            smooth = part * part * (3 - 2 * part)
            self.view = tuple(a + (b - a) * smooth for a, b in zip(old, new))  # type: ignore[assignment]
            if part == 1:
                self.move = None
        return self.view

    def roll(self, seconds: float) -> None:
        for _ in range(round(seconds * FPS)):
            self.step(1000 / FPS, shown=True)

    def skip(self, seconds: float) -> None:
        """The page lives on, and the film does not show it."""
        for _ in range(round(seconds * 10)):
            self.step(100, shown=False)

    def until(self, ready: Callable[[], bool], shown: bool = True, longest: float = 40, each: float = 100) -> None:
        """Goes on until that is so; off the film in steps of so many milliseconds."""
        each = 1000 / FPS if shown else each
        for _ in range(round(longest * 1000 / each)):
            if ready():
                return
            self.step(each, shown)
        raise self.lost(f"waited {longest} s of film")

    def there(self, selector: str) -> Callable[[], bool]:
        spot = self.page.locator(selector)
        return lambda: spot.count() > 0 and spot.first.is_visible()

    # the voice

    def speaks(self, shown: bool = True) -> None:
        """Until the friend has begun to speak after the last press: a line from before it does not count, nor a murmur."""

        def begun() -> bool:
            if not self.voice_file or self.voice_until <= self.clock or self.voice_from < self.pressed:
                return False
            return self.film.words["words"][sha(self.voice_file)]["text"] not in MURMURS

        self.until(begun, shown, 12)

    def listen(self, rest: float = 0.35) -> None:
        """Until the friend has said their whole line, with a short rest after it. No line is cut in the film: one that
        is too long for it is too long for the app."""
        self.speaks()
        self.finish(rest)

    def before_end(self, seconds: float) -> None:
        """Until so many seconds are left of the line that is being said: the learner begins to type then."""
        self.until(lambda: self.clock >= self.voice_until - seconds * 1000)

    def finish(self, rest: float = 0.35) -> None:
        """Until the line that is being said has ended."""
        self.until(lambda: self.clock >= self.voice_until)
        if rest:
            self.roll(rest)

    def cut_to_voice(self) -> None:
        """Off the film until the friend begins the line that answers the last press, and back on it with its first
        sound. What they murmur while they think is not in the film."""
        since = self.clock

        def begun() -> bool:
            if not self.voice_file or self.voice_from <= since:
                return False
            return self.film.words["words"][sha(self.voice_file)]["text"] not in (*MURMURS, *THINK_ALOUD)

        self.until(begun, shown=False, each=1000 / FPS)
        assert self.voice_file
        self.unheard = 0.0
        sound = Sound(self.voice_file, self.film.at, FRIEND)
        self.playing[self.voice_id] = sound
        self.film.sounds.append(sound)

    def quiet(self) -> None:
        """The film hears no more of the line that is being said. One that has only just begun was never in it."""
        for sound in self.playing.values():
            if not sound or sound.until is not None:
                continue
            sound.until = self.film.at
            if sound.until - sound.at < 0.2 and sound in self.film.sounds:
                self.film.sounds.remove(sound)

    def hush(self) -> None:
        """Off the film: until nobody speaks."""
        self.until(lambda: self.clock >= self.voice_until, shown=False)

    # the hand

    def spot(self, selector: str, text: str = "") -> Locator:
        found = self.page.locator(selector, has_text=text) if text else self.page.locator(selector)
        seen = next((one for one in found.all() if one.is_visible()), None)
        if not seen:
            raise self.lost(f"{selector} {text} is not on the page")
        return seen

    def lost(self, why: str) -> RuntimeError:
        shot = Path(tempfile.gettempdir()) / "film-stuck.png"
        self.page.screenshot(path=shot)
        return RuntimeError(f"{why}; the page as it was: {shot}")

    def go(self, selector: str, text: str = "", seconds: float = 0.6) -> tuple[float, float]:
        box = box_of(self.spot(selector, text))
        x, y = box["x"] + min(box["width"] / 2, 120), box["y"] + box["height"] / 2
        self.page.evaluate("([x, y, ms]) => film.point(x, y, ms)", [x, y, seconds * 1000])
        self.roll(seconds)
        return x, y

    def click(self, selector: str, text: str = "", seconds: float = 0.6) -> None:
        x, y = self.go(selector, text, seconds)
        self.page.evaluate("film.press()")
        self.roll(0.12)
        self.pressed = self.clock
        self.page.mouse.click(x, y)
        self.roll(0.12)

    def press(self, selector: str, text: str = "") -> None:
        """A press the film does not show."""
        self.pressed = self.clock
        self.spot(selector, text).evaluate("(el) => el.click()")

    def type(self, selector: str, seconds: float, text: str | None = None) -> None:
        if text is None:
            self.offered(selector)
        self.page.evaluate("([s, t, ms]) => film.type(s, t, ms)", [selector, text, seconds * 1000])
        self.roll(seconds + 0.25)

    def offered(self, selector: str, shown: bool = True) -> None:
        """Until the recording offers the next words for this box."""
        there = "(s) => film.wanted.has(document.querySelector(s))"
        self.until(lambda: self.page.evaluate(there, selector), shown, 25)

    def put(self, selector: str, text: str | None = None) -> None:
        if text is None:
            self.offered(selector, shown=False)
        self.page.evaluate("([s, t]) => film.type(s, t, 1)", [selector, text])
        self.skip(0.2)

    def pointer(self, on: bool) -> None:
        self.page.evaluate("(on) => film.showPointer(on)", on)

    # the camera

    def frame_of(self, *selectors: str, room: float = 40, least: float = VIEW[0] / 2) -> Box:
        """The part of the page that holds these things, in the shape of the picture."""
        boxes = [box_of(self.page.locator(s).first) for s in selectors]
        left, top = min(b["x"] for b in boxes), min(b["y"] for b in boxes)
        right, foot = max(b["x"] + b["width"] for b in boxes), max(b["y"] + b["height"] for b in boxes)
        wide = max(right - left + 2 * room, (foot - top + 2 * room) * VIEW[0] / VIEW[1], least)
        wide = min(wide, VIEW[0])
        high = wide * VIEW[1] / VIEW[0]
        x = min(max(0, (left + right - wide) / 2), VIEW[0] - wide)
        y = min(max(0, (top + foot - high) / 2), VIEW[1] - high)
        return x, y, wide, high

    def zoom(self, *selectors: str, seconds: float = 0.8, room: float = 40) -> None:
        """Moves in on these things while the film goes on; without any, back to the whole page."""
        to = self.frame_of(*selectors, room=room) if selectors else self.whole
        self.move = (self.view, to, self.clock, seconds * 1000)

    def cut(self) -> None:
        self.view, self.move = self.whole, None


# --- captions, sound and the file ------------------------------------------------------------------------------------


def captions(film: Film) -> list[tuple[float, float, str, str]]:
    """What stands on the bar when: from, to, who speaks, the words. Never two at once."""
    out: list[tuple[float, float, str, str]] = []
    for sound in sorted((s for s in film.sounds if s.who != "cue"), key=lambda s: s.at):
        said = film.words["words"][sha(sound.file)]
        for start, end, text in phrases(said["text"], said["times"], film.seconds_of(sound.file)):
            began, ended = sound.at + start, sound.at + end + REST
            if sound.until is not None:
                if began > sound.until - 0.25:
                    continue
                ended = min(ended, sound.until + 0.2)
            if out and out[-1][1] > began:
                out[-1] = (out[-1][0], began, *out[-1][2:])
            who = sound.who if sound.who == "narrator" else next(f for f in NAMES if f"/{f}/" in sound.file.as_posix())
            out.append((began, ended, who, text))
    if out:  # the last one goes with its voice
        out[-1] = (out[-1][0], out[-1][1] - REST, *out[-1][2:])
    return [c for c in out if c[1] - c[0] > 0.1]


def caption_pictures(browser: Browser, demo_url: str, lines: list[tuple[float, float, str, str]], folder: Path) -> None:
    """The bar as a list of pictures with their lengths, for ffmpeg's concat."""
    page = browser.new_page(viewport={"width": PICTURE[0], "height": BAR})
    page.route("**/film-card", lambda route: route.fulfill(path=KIT / "cards.html", content_type="text/html"))
    page.goto(f"{demo_url}film-card")
    draw = """([name, colour, text]) => { const bar = document.getElementById('bar'); bar.className = 'on';
      const who = document.createElement('b'); who.textContent = name; who.style.color = colour;
      bar.replaceChildren(...(name ? [who] : []), document.createTextNode(text)); return document.fonts.ready.then(() =>
      bar.scrollHeight <= bar.clientHeight && bar.scrollWidth <= bar.clientWidth); }"""
    listed, at = [], 0.0

    def add(name: str, seconds: float) -> None:
        listed.append(f"file '{name}.png'\nduration {seconds:.3f}\n")

    page.evaluate(draw, ["", "", ""])
    page.screenshot(path=folder / "empty.png")
    for n, (began, ended, who, text) in enumerate(lines):
        if not page.evaluate(draw, [NAMES.get(who, ""), COLOURS.get(who, ""), text]):
            raise RuntimeError(f"the caption does not fit on the bar: {text}")
        page.screenshot(path=folder / f"c{n}.png")
        if began - at > 0.001:
            add("empty", began - at)
        add(f"c{n}", ended - began)
        at = ended
    add("empty", 60)
    listed.append("file 'empty.png'\n")
    (folder / "captions.txt").write_text("".join(listed), encoding="utf-8")
    page.close()


def loudness(file: Path) -> float:
    """Of the speech in a clip, in LUFS. A clip too short to be measured counts as it is."""
    command = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-i",
        str(file),
        "-af",
        "apad=pad_dur=1,ebur128",
        "-f",
        "null",
        "-",
    ]
    said = subprocess.run(command, capture_output=True, text=True, check=True, timeout=120).stderr
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", said)
    return float(found[-1]) if found else -16.0


def mix(film: Film, folder: Path) -> Path:
    """Every voice as loud as the next one, each at its moment; a cue is far under them."""
    inputs: list[str] = []
    chains, names = [], []
    level: dict[Path, float] = {}
    for n, sound in enumerate(film.sounds):
        inputs += ["-i", str(sound.file)]
        if sound.file not in level:
            level[sound.file] = -32 if sound.who == "cue" else -18
            level[sound.file] = max(-20.0, min(20.0, level[sound.file] - loudness(sound.file)))
        chain = [f"[{n}:a]aresample=48000,aformat=channel_layouts=mono"]
        if sound.until is not None:
            long = max(0.05, sound.until - sound.at)
            chain += [f"atrim=0:{long:.3f}", f"afade=t=out:st={max(0.0, long - 0.08):.3f}:d=0.08"]
        chain += [f"volume={level[sound.file]:.2f}dB", f"adelay={round(sound.at * 1000)}:all=1"]
        chains.append(",".join(chain) + f"[s{n}]")
        names.append(f"[s{n}]")
    ending = f"amix=inputs={len(names)}:normalize=0,alimiter=limit=0.89:level=0,apad=whole_dur={film.at:.3f}"
    out = folder / "sound.wav"
    graph = ";".join([*chains, "".join(names) + ending + f",atrim=0:{film.at:.3f},pan=stereo|c0=c0|c1=c0[mix]"])
    ffmpeg(*inputs, "-filter_complex", graph, "-map", "[mix]", str(out))
    return out


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True, timeout=1800)


def put_together(film: Film, pictures: Path, folder: Path, out: Path) -> None:
    marks = [";FFMETADATA1", "title=Ducklet"]
    ends = [at for at, _ in film.chapters[1:]] + [film.at]
    for (at, name), end in zip(film.chapters, ends):
        marks += [
            "[CHAPTER]",
            "TIMEBASE=1/1000",
            f"START={round(at * 1000)}",
            f"END={round(end * 1000)}",
            f"title={name}",
        ]
    (folder / "marks.txt").write_text("\n".join(marks) + "\n", encoding="utf-8")
    sound = mix(film, folder)
    graph = (
        f"[1:v]fps={FPS},scale={PICTURE[0]}:{BAR}[bar];[0:v]scale={PICTURE[0]}:{PICTURE[1]}[page];"
        "[page][bar]vstack,format=yuv420p[film]"
    )
    for crf in range(31, 36):
        ffmpeg(
            *("-i", str(pictures), "-f", "concat", "-safe", "0", "-i", str(folder / "captions.txt")),
            *(
                "-i",
                str(sound),
                "-i",
                str(folder / "marks.txt"),
                "-filter_complex",
                graph,
                "-map",
                "[film]",
                "-map",
                "2:a",
            ),
            *("-map_metadata", "3", "-map_chapters", "3", "-frames:v", str(film.count), "-c:v", "libx264", "-preset"),
            *("slow", "-crf", str(crf), "-tune", "animation", "-profile:v", "high", "-color_primaries", "bt709"),
            *("-color_trc", "bt709", "-colorspace", "bt709", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart"),
            str(out),
        )
        if out.stat().st_size <= LARGEST_FILE:
            return
    raise RuntimeError("the film does not fit into the size GitHub plays")
