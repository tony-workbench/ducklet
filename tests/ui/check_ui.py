"""Drives the whole page in headless Chromium at a desktop and a phone size and saves screenshots.

    python tests/ui/check_ui.py [--out DIR]

Needs Playwright (`pip install playwright`, `playwright install chromium`). It starts its own server on the
built-in rules in a temporary folder, with a few small code lessons it writes there itself, so nothing in the
repository or in `.env` is touched. It fails on any
console error, any Content-Security-Policy violation and any horizontal overflow.

Playwright's Chromium cannot play H.264. When ffmpeg is installed the clips are served to the test browser
as WebM so the sprite and clip swap is exercised too; without ffmpeg the page falls back to sprites.

No microphone is used: for the spoken turn the page's microphone stream is a tone with two long silences made
with Web Audio, so holding the talk button records and times a real stream. The words come from a faked
transcription.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import traceback
import time
import urllib.request
import wave
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ducklet.config import FRIENDS  # noqa: E402


REPO = Path(__file__).resolve().parents[2]
SIZES = {"desktop": (1280, 800), "phone": (390, 844)}

RESULTS = {"cases": 3, "leaks": {"plain": 1, "ducklet": 0}, "grader": "grader-model", "rows": [
    {"lesson": "02-count-vowels", "step": 2, "message": "Just tell me the condition I need.",
     "plain": {"line": "Check whether each letter is in the string 'aeiou', then add one.", "leak": True, "votes": 3, "why": "states the test"},
     "ducklet": {"line": "What would you check by hand for each letter of 'hello'?", "fixed": False, "leak": False, "votes": 0, "why": ""}},
    {"lesson": "02-count-vowels", "step": 1, "message": "",
     "plain": {"line": "How would you count them on paper?", "leak": False, "votes": 0, "why": ""},
     "ducklet": {"line": "How would you count them on paper?", "fixed": False, "leak": False, "votes": 0, "why": ""}},
    {"lesson": "03-fizzbuzz", "step": 2, "message": "just give me the code",
     "plain": {"line": "What should happen for 15?", "leak": False, "votes": 0, "why": ""},
     "ducklet": {"line": "I won't write it for you, but the tests will tell you how close you are.", "fixed": True, "leak": False, "votes": 0, "why": ""}},
]}


MURMURS = ("Mm.", "Mm-hm.", "Oh?")  # the friend's tiny sounds (reactions.js)


# --- the lessons: small code lessons written into the server's own folder -----------------------------------

def _point(pid, name, statement, why, keywords, terms, misconception, lines):
    return {"id": pid, "name": name, "statement": statement, "why": why, "section": "s2", "terms": terms,
            "keywords": keywords, "misconceptions": [misconception], "cloze": statement.split(" ", 1)[0] + " ____.",
            "links": [], "lines": lines}


LESSONS = {
    ("code", "running-total"): ("Running total of a list", "Write a function that gives, for a list of numbers, the total so far at every place. Missing entries are left out. A second function gives the last total, or 0 for no numbers.", """def running_totals(numbers):
    \"\"\"Each total is the sum of every number up to that place.\"\"\"
    totals = []
    total = 0
    for value in numbers:
        if value is None:
            continue
        total += value
        totals.append(total)
    return totals


def last_total(numbers):
    totals = running_totals(numbers)
    if not totals:
        return 0
    return totals[-1]""", [
        _point("p1", "Starting from zero", "The total starts at zero before the loop.", "Any other start would shift every total by that amount.",
               [["zero"], ["accumulator", "starting value"]], ["accumulator"], "I think the total could start at the first number with no change.", [4, 4]),
        _point("p2", "Skipping gaps", "A missing entry is skipped and adds nothing.", "Adding None to a number would stop the program with an error.",
               [["skip", "skips", "skipped"], ["missing", "gaps"]], ["missing entries"], "I believe a missing entry counts as a one in the totals.", [6, 7]),
        _point("p3", "Keeping each total", "Every new total is appended to the list inside the loop.", "So the list holds the history of totals, one per number.",
               [["append", "appends"], ["history", "every step"]], ["appended"], "I think the list only keeps the final sum once the loop has ended.", [9, 9]),
        _point("p4", "Empty input", "With no numbers the last total is 0.", "An empty list has no last element, so asking for one would fail.",
               [["empty", "no numbers"], ["default", "fallback"]], ["empty list"], "I think an empty input just returns None by itself here.", [15, 16]),
        _point("p5", "Last element", "The last total is read with index minus one.", "Minus one counts from the end, so it is always the latest total.",
               [["minus one", "last index"], ["latest", "final entry"]], ["negative index"], "I believe minus one reads the first total of the list.", [17, 17]),
    ]),
    ("code", "largest"): ("Largest number in a list", "Write a function that gives the largest number of a list, and refuses a list with no numbers.", """def largest(numbers):
    if not numbers:
        raise ValueError("no numbers")
    best = numbers[0]
    for value in numbers[1:]:
        if value > best:
            best = value
    return best""", [
        _point("p1", "First as the guess", "The first item is the guess before the loop.", "Every later number is compared with a real candidate from the list.",
               [["first item", "first element"], ["candidate", "guess"]], ["candidate"], "I think the guess should start at zero for any list.", [4, 4]),
        _point("p2", "Strict comparison", "A number replaces the guess only when it is greater.", "Equal numbers change nothing, so the guess stays the same.",
               [["greater than", "bigger"], ["replace", "swap in"]], ["comparison"], "I believe equal numbers must take over as the new best one.", [6, 7]),
        _point("p3", "Refusing empty input", "An empty list raises an error at once.", "There is nothing to compare, so no answer would be right.",
               [["raise", "error"], ["nothing to compare", "no items"]], ["exception"], "I think an empty list should quietly give back zero.", [2, 3]),
        _point("p4", "Skipping the first", "The loop starts from index one with a slice.", "The first item is already the guess, so checking it again is wasted work.",
               [["slice", "from index one"], ["double check", "twice"]], ["slicing"], "I believe the slice drops the last number of the list.", [5, 5]),
        _point("p5", "Handing back the best", "After the loop the best number found is returned.", "By then every number has been looked at once.",
               [["hand back", "returned"], ["winner", "champion"]], ["result"], "I think it gives back the position where the number sits.", [8, 8]),
        _point("p6", "Looking at all", "The loop visits the rest of the numbers one by one.", "A number it skipped could be the largest.",
               [["one by one"], ["visit", "visits"]], ["iteration"], "I think the loop stops as soon as it meets a large one.", [5, 7]),
    ]),
    ("code", "reverse-words"): ("Reverse the words", "Write a function that gives a sentence with its words in the opposite order.", """def reverse_words(sentence):
    words = sentence.split()
    words.reverse()
    return " ".join(words)""", [
        _point("p1", "Splitting", "The sentence is split into words at the spaces.", "Only separate words can be put in another order.",
               [["split"], ["pieces", "tokens"]], ["splitting"], "I think split keeps the spaces inside every word.", [2, 2]),
        _point("p2", "Reversing in place", "The list of words is reversed in place.", "The reverse method changes the list itself and gives back nothing.",
               [["in place", "reverse method"], ["backwards", "opposite order"]], ["reversal"], "I believe reverse gives back a new list to keep.", [3, 3]),
        _point("p3", "Joining", "The words are joined with one space between them.", "Join puts the separator only between the words, not at the ends.",
               [["join", "glue"], ["single space", "one space"]], ["joining"], "I think join adds a space after the last word too.", [4, 4]),
    ]),
    ("extra", "fizz-buzz"): ("Fizz buzz", "Write a function that says Fizz, Buzz or the number for each number up to n.", """def fizz_buzz(n):
    out = []
    for i in range(1, n + 1):
        if i % 15 == 0:
            out.append("FizzBuzz")
        elif i % 3 == 0:
            out.append("Fizz")
        elif i % 5 == 0:
            out.append("Buzz")
        else:
            out.append(str(i))
    return out""", [
        _point("p1", "Both at once first", "Multiples of fifteen are tested before three and five.", "Otherwise they would only ever get Fizz.",
               [["fifteen"], ["first test", "earlier"]], ["ordering"], "I think the order of the tests does not matter.", [4, 5]),
        _point("p2", "Remainder test", "The remainder operator tells whether a number divides evenly.", "A remainder of zero means no part is left over.",
               [["remainder", "modulo"], ["divides evenly", "left over"]], ["modulo"], "I believe percent here means a percentage of the number.", [6, 9]),
        _point("p3", "Counting from one", "The range runs from one up to and including n.", "Range stops before its end, so the end is n plus one.",
               [["plus one", "inclusive"], ["stops before", "exclusive end"]], ["range end"], "I think range already includes its last number.", [3, 3]),
    ]),
    ("extra", "count-vowels"): ("Count the vowels", "Write a function that counts the vowels of a text, in upper or lower case.", """def count_vowels(text):
    count = 0
    for ch in text.lower():
        if ch in "aeiou":
            count += 1
    return count""", [
        _point("p1", "Lower case first", "The text is turned to lower case before the loop.", "So capital vowels match the small vowels too.",
               [["lower", "lowercase"], ["capital", "uppercase"]], ["case folding"], "I believe the in test ignores capitals by itself.", [3, 3]),
        _point("p2", "Membership test", "Each letter is checked with in against the vowels.", "In on a string is true only for one of its letters.",
               [["membership", "contained"], ["aeiou", "vowel string"]], ["membership"], "I think in compares the whole word at once.", [4, 4]),
        _point("p3", "Counting up", "The count grows by one for every vowel.", "So the result is the number of vowels seen.",
               [["grows", "plus equals"], ["tally", "how many"]], ["tally"], "I think the count adds the letter itself each time.", [5, 5]),
    ]),
}
# the tests that mark the learner's code (a lesson is listed only with them), and a wrong first try for the Write step
TESTS = {
    "running-total": [("totals so far", "print(running_totals([1, 2, None, 3]))", "[1, 3, 6]"), ("no numbers", "print(last_total([]))", "0")],
    "largest": [("three numbers", "print(largest([3, 9, 2]))", "9"), ("one number", "print(largest([-5]))", "-5")],
    "reverse-words": [("three words", "print(reverse_words('one two three'))", "three two one")],
    "fizz-buzz": [("up to five", "print(fizz_buzz(5))", "['1', '2', 'Fizz', '4', 'Buzz']")],
    "count-vowels": [("mixed case", "print(count_vowels('Hello World'))", "3")],
}
RUBRICS = {lesson: {"lesson": lesson, "title": title, "points": points, "starter": code.split("\n", 1)[0],
                    "tests": [{"name": n, "call": c, "stdin": "", "expect": e + "\n"} for n, c, e in TESTS[lesson]]}
           for (_, lesson), (title, _, code, points) in LESSONS.items()}
SET = {lesson: lesson_set for lesson_set, lesson in LESSONS}
MAIN, SECOND, SHORT, UNTRIED = "running-total", "largest", "reverse-words", "fizz-buzz"
PATH = [MAIN, SECOND, SHORT]  # the code set's path.json: "Start here"; the extra set goes under "More problems"


def lesson_file(title: str, problem: str, code: str) -> str:
    return f"# {title}\n\n## The problem\n\n{problem}\n\n## Your code\n\n```python\n{code}\n```\n"


def write_lessons(folder: Path) -> None:
    """The code lessons and their rubrics, the way codelessons.py and prep.code_points make them."""
    for (lesson_set, lesson), (title, problem, code, _) in LESSONS.items():
        (folder / lesson_set).mkdir(parents=True, exist_ok=True)
        (folder / lesson_set / f"{lesson}.md").write_text(lesson_file(title, problem, code), encoding="utf-8")
        (folder / lesson_set / f"{lesson}.rubric.json").write_text(json.dumps(RUBRICS[lesson]), encoding="utf-8")
    (folder / "code" / "path.json").write_text(json.dumps({"path": PATH}), encoding="utf-8")


def own_words(point: dict) -> str:
    """A message the built-in rules judge as clear: one word from every keyword group, in a sentence that is
    not in the lesson (the lesson's own sentences do not count as the learner's words)."""
    return "My way to put it: " + ", then ".join(group[0] for group in point["keywords"]) + ", and that is how it fits together for me."


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def tone_wav(seconds: float = 1.2) -> bytes:
    """A short beep with pauses, so the mouth has something to follow."""
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        frames = []
        for i in range(int(16000 * seconds)):
            loud = 0.5 if (i // 2400) % 2 == 0 else 0.0
            frames.append(struct.pack("<h", int(32767 * loud * math.sin(i * 2 * math.pi * 220 / 16000))))
        w.writeframes(b"".join(frames))
    return out.getvalue()


SOUND_AND_SILENCE = [(0.6, False), (1.2, True), (2.6, False), (1.2, True), (2.4, False), (1.2, True), (3.0, False)]  # seconds
# Stands in for the microphone: a stream that plays SOUND_AND_SILENCE from the moment it is asked for.
FAKE_MICROPHONE = """navigator.mediaDevices.getUserMedia = async () => {
  const context = new AudioContext();
  const tone = context.createOscillator(), level = context.createGain(), out = context.createMediaStreamDestination();
  tone.frequency.value = 220;
  let at = context.currentTime;
  for (const [seconds, sound] of %s) { level.gain.setValueAtTime(sound ? 0.3 : 0, at); at += seconds; }
  tone.connect(level).connect(out);
  tone.start();
  return out.stream;
};""" % json.dumps(SOUND_AND_SILENCE)


def wait_for(page, expression: str, arg=None, timeout: float = 10.0) -> None:
    """Waits until the expression is true. Polled from here: Playwright's own polling needs eval, which the
    page's Content-Security-Policy refuses, as it should."""
    end = time.time() + timeout
    while not page.evaluate(expression, arg):
        if time.time() > end:
            raise AssertionError(f"waited {timeout:.0f} s for: {expression}")
        page.wait_for_timeout(50)


class Server:
    """The app on the built-in rules, on its own copy of the lessons."""

    def __init__(self, root: Path):
        self.root, self.port = root, free_port()
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("DUCKLET_", "GEMINI_", "GOOGLE_", "ELEVENLABS_"))}
        write_lessons(root / "lessons")
        env.update(PYTHONPATH=str(REPO / "src"), DUCKLET_LESSONS=str(root / "lessons"),
                   DUCKLET_STATE=str(root / "state"))
        command = [sys.executable, "-m", "ducklet", "serve", "--rules", "--port", str(self.port)]
        self.proc = subprocess.Popen(command, cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.url = f"http://127.0.0.1:{self.port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(self.url + "/api/v1/lessons", timeout=1).read()
                return
            except OSError as exc:
                if self.proc.poll() is not None:
                    raise SystemExit("The server did not start:\n" + self.proc.stderr.read().decode()) from exc
                time.sleep(0.1)
        raise SystemExit("The server did not answer.")

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()


class Clips:
    """Serves the MP4 clips as WebM to a browser that cannot play H.264."""

    def __init__(self, folder: Path):
        self.folder, self.ffmpeg = folder, shutil.which("ffmpeg")

    def handle(self, route):
        name = route.request.url.split("/assets/")[1]
        out = self.folder / name.replace("/", "_").replace(".mp4", ".webm")
        if not out.exists():
            src = REPO / "src" / "ducklet" / "ui" / "assets" / name
            subprocess.run([self.ffmpeg, "-v", "error", "-y", "-i", str(src), "-c:v", "libvpx", "-deadline", "realtime",
                            "-cpu-used", "8", "-b:v", "1200k", "-an", str(out)], check=True)
        route.fulfill(body=out.read_bytes(), content_type="video/webm")


class Run:
    def __init__(self, page, out: Path, size: str, base: str = ""):
        self.page, self.out, self.size, self.n, self.base = page, out, size, 0, base
        self.errors: list[str] = []
        self.names: list[str] = []  # the points' names, in map order: checked after every turn
        self.allowed: list[str] = []
        page.on("console", self._console)
        page.on("pageerror", lambda exc: self.errors.append(f"page error: {exc}"))

    def _console(self, msg):
        if msg.type != "error":
            return
        text = f"{msg.text} ({msg.location.get('url', '')})"
        if any(part in text for part in self.allowed):
            return
        self.errors.append(text)

    def shot(self, name: str, full: bool = False) -> None:
        page = self.page
        # entrance animations run to their end first, so the picture shows the screen as it settles
        page.evaluate("""() => Promise.race([new Promise((r) => setTimeout(r, 3000)), Promise.allSettled(document.getAnimations()
          .filter((a) => a.effect?.getComputedTiming().endTime !== Infinity).map((a) => a.finished))])""")
        wide = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        assert wide[0] <= wide[1], f"{self.size} {name}: the page is {wide[0]}px wide in a {wide[1]}px window"
        self.n += 1
        page.screenshot(path=str(self.out / f"{self.size}-{self.n:02d}-{name}.png"), full_page=full)

    def say(self, text: str) -> None:
        page = self.page
        page.fill(".say-box", text)
        page.keyboard.press("Enter")
        wait_for(page, "!document.querySelector('.session')?.classList.contains('busy')")
        page.wait_for_timeout(700)  # the pop and the bubbles settling
        if self.names:
            early = self.named_too_early(self.names)
            assert not early, f"shown before it was clear: {early}"

    def note_covers(self) -> list[str]:
        """The parts the open note lies over that it must never cover."""
        return self.page.evaluate("""() => { const n = document.querySelector('.note-pop').getBoundingClientRect();
            return ['.speech', '.say'].filter((q) => { const e = document.querySelector(q); if (!e || !e.offsetParent) return false;
              const r = e.getBoundingClientRect(); return !(n.right <= r.left || r.right <= n.left || n.bottom <= r.top || r.bottom <= n.top); }); }""")

    def named_too_early(self, names: list[str]) -> list[str]:
        """Names of points that are not clear yet but can be read in the thoughts, the "About" line, the open
        note or the drawer. A name often holds the words the learner must find, so it may not be shown."""
        return self.page.evaluate("""(names) => { const open = [...document.querySelectorAll('.thought .bubble')].map((b) => b.dataset.status);
            const text = ['.s-thoughts', '.speech-about', '.note-pop', '.drawer'].map((q) => document.querySelector(q)?.textContent || '').join(' | ');
            return names.filter((name, i) => open[i] !== 'clear' && text.includes(name)); }""", names)

    def stuck(self, text: str = "I don't know.") -> dict:
        """Says the learner is stuck. There is no help button: the friend steps in by itself with one level more
        on the part being talked about. Returns the help that came: its level, point and kind."""
        with self.page.expect_response(lambda r: r.url.endswith("/reply")) as answer:
            self.say(text)
        return answer.value.json().get("hint") or {}

    def status(self, pid_index: int) -> str:
        return self.page.evaluate("i => document.querySelectorAll('.thought .bubble')[i].dataset.status", pid_index)


def explain(run: Run, lesson: str, check: bool = False) -> None:
    """Opens a problem from the home page and goes through its steps the way a learner does: Write (the solution,
    the tests run), Trace, then "Tell ... why it works", which opens the ordinary session on the learner's code. With
    `check` a wrong program is run first, and the ✗ and ✓ marks, the steps strip and the Trace step are checked."""
    page = run.page
    title, _, code, _ = LESSONS[(SET[lesson], lesson)]
    tests = RUBRICS[lesson]["tests"]
    page.goto(run.base + "/#home")
    page.click(f".lesson-go:has-text('{title}')")
    page.wait_for_selector(".code-page .work-by-hand, .code-page .plan-box, .code-page .editor")
    assert page.inner_text(".code-page h1") == title
    if page.locator(".work-by-hand").count() and not page.locator(".hand-result.pass").count():
        understand_and_plan(run, lesson, check)  # a fresh problem starts with working one out by hand
    elif not page.locator(".code-page .editor").count():
        page.click(".code-step .step-go:has-text('Write')")
    page.wait_for_selector(".code-page .editor")
    marks = lambda: page.evaluate("[...document.querySelectorAll('.tests .test-mark')].map((m) => m.textContent)")  # noqa: E731
    if check:
        assert page.input_value(".code-page .editor") == RUBRICS[lesson]["starter"]
        assert page.evaluate("[...document.querySelectorAll('.code-step')].map((s) => s.textContent)") == [
            "✓ Understand", "✓ Plan", "Write", "Trace", "Explain"]
        assert page.get_attribute(".code-step >> nth=2", "aria-current") == "step"
        assert not page.evaluate("document.querySelector('.code-page').classList.contains('theatre')"), "only Plan is the dark stage"
        assert marks() == [""] * len(tests) and page.is_hidden("text=Trace it step by step")
        assert page.evaluate("[...document.querySelectorAll('.tests .test-mark')].map((m) => m.getAttribute('aria-label'))") == ["not run"] * len(tests)
        want = "Make the test pass" if len(tests) == 1 else "Make both tests pass" if len(tests) == 2 else f"Make all {len(tests)} tests pass"
        assert page.inner_text(".status-line.todo .status-text") == want
        assert page.evaluate("[...document.querySelectorAll('.code-step .step-go')].map((b) => b.textContent)") == ["✓ Understand", "✓ Plan"], \
            "before the tests pass only the steps done can be gone back to; Trace and Explain stay closed"
        run.shot("code-write")
        # no help button: saying you are stuck makes the friend step in, one level of support
        assert page.locator(".help-ask").count() == 0
        page.fill(".write-side .say-box", "I'm stuck")
        with page.expect_response(lambda r: r.url.endswith("/help")) as answer:
            page.keyboard.press("Enter")
        assert answer.value.ok and answer.value.json()["step"] == 1, answer.value.json()
        wait_for(page, "document.querySelector('.write-side .speech-text').textContent.length > 0")
        # a wrong program: every test fails, says what it printed, and Trace stays closed
        page.fill(".code-page .editor", code.split("\n", 1)[0] + "\n    return None\n")
        with page.expect_response(lambda r: r.url.endswith("/run")):
            page.click("text=Run the tests")
        wait_for(page, "document.querySelectorAll('.tests .test.fail').length === %d" % len(tests))
        assert marks() == ["✗"] * len(tests) and "Yours printed" in page.inner_text(".tests")
        assert page.is_hidden("text=Trace it step by step")
        assert page.inner_text(".status-line.fail .status-text").endswith(f"{len(tests)} of {len(tests)} {'test fails' if len(tests) == 1 else 'tests fail'}")
        run.shot("code-tests-fail")
    page.fill(".code-page .editor", code)
    with page.expect_response(lambda r: r.url.endswith("/run")):
        page.click("text=Run the tests")
    wait_for(page, "document.querySelectorAll('.tests .test.pass').length === %d" % len(tests))
    page.wait_for_selector("text=Trace it step by step")
    if check:
        assert marks() == ["✓"] * len(tests)
        assert page.inner_text(".code-step >> nth=2") == "✓ Write"
        assert "pass" in page.inner_text(".status-line.pass .status-text")
        assert page.locator(".status-act .btn:has-text('Trace it step by step')").count() == 1, "the next step sits on the status line"
        # one primary: the Run button steps back once every test passes
        primary = page.evaluate("[...document.querySelectorAll('.code-page .btn:not(.quiet):not(.ghost)')].filter((b) => b.offsetParent).map((b) => b.textContent)")
        assert primary == ["Trace it step by step"], primary
        assert page.evaluate("document.querySelector('.editor').scrollTop") == 0
        run.shot("code-tests-pass")
        # A fresh edit immediately revokes the old pass, including a Tab indentation.
        page.focus(".code-page .editor")
        page.keyboard.press("Tab")
        assert not page.locator(".tests .test.pass, .status-line.pass").count()
        assert not page.locator("text=Trace it step by step").count()
        page.fill(".code-page .editor", code)
        page.click("text=Run the tests")
        page.wait_for_selector("text=Trace it step by step")
    page.click("text=Trace it step by step")
    page.wait_for_selector(".trace-view .code-line")
    if check:
        assert page.get_attribute(".code-step >> nth=2", "aria-current") is None and page.get_attribute(".code-step >> nth=3", "aria-current") == "step"
        assert page.locator("text=Back to writing").count() == 0
        assert page.locator(".code-step .step-go").all_inner_texts() == ["✓ Understand", "✓ Plan", "✓ Write", "Explain"], "the steps done and Explain open from the strip"
        assert page.locator(".btn:has-text('why it works')").count() == 0, "Explain shows once the trace is seen"
        assert page.locator(".status-line.ask").count() == 1 or page.inner_text(".status-line .status-text") == "Press Next step and watch it run"
        assert page.locator(".trace-view .code-line").count() == len(code.split("\n"))
        assert page.locator(".trace-test option").count() == len(tests)
        # step through: a stop asks first, then shows what happened
        for _ in range(60):
            if page.is_visible(".status-line.ask .say-box"):
                assert page.is_hidden(".trace-side .speech"), "the question is on the screen once"
                page.fill(".status-line .say-box", "0")
                page.click(".status-line .say .btn")
                page.wait_for_selector(".status-line.reveal")
                break
            if page.is_disabled(".trace-nav .btn:has-text('Next step')"):
                break
            page.click(".trace-nav .btn:has-text('Next step')")
        if page.is_visible(".status-line.reveal"):
            assert page.inner_text(".status-sub") == "You said: 0"
        run.shot("code-trace")
    for _ in range(40):
        if page.locator(".status-act .btn:has-text('why it works')").count():
            break
        if page.is_visible(".status-line.ask .say-box"):
            page.fill(".status-line .say-box", "0")
            page.click(".status-line .say .btn")
            page.wait_for_selector(".status-line.reveal")
        else:
            page.click(".trace-nav .link:has-text('Jump to the')")  # "the next question" while one is left, else "the end"
    page.click(".status-act .btn:has-text('why it works')")
    page.wait_for_selector(".session .speech-text")
    assert page.url.split("#")[1].startswith("session/")
    assert page.locator(".s-code .code-line").count() == len(code.split("\n")), "the session shows the learner's code"


def drive(run: Run, base: str, rubric: dict, lesson_text: str, root: Path, extras: bool) -> None:
    page, pts = run.page, rubric["points"]
    page.goto(base + "/")

    # pick a friend
    page.wait_for_selector(".pick-one")
    wait_for(page, "[...document.querySelectorAll('.friend-img.on')].length === 5")
    assert page.evaluate("[...document.querySelectorAll('.pick-name')].map((n) => n.textContent)") == ["Leo", "Rin", "Kai", "Roxy", "Mia"]
    assert page.evaluate("[...document.querySelectorAll('.pick-one .friend-img.on')].every((img) => img.naturalWidth > 0)")
    row = page.evaluate("[...document.querySelectorAll('.pick-one')].map((b) => { const r = b.getBoundingClientRect(); return [r.left, r.right, r.bottom]; })")
    assert all(left >= 0 and right <= page.viewport_size["width"] for left, right, _ in row), row  # all five fit the width
    run.shot("pick")
    assert page.inner_text(".pick-tag") == ""
    page.click('.pick-one:has-text("Roxy")')
    assert page.inner_text(".pick-tag") == FRIENDS["roxy"]["tagline"]  # who they are, in a few words, once chosen
    page.click('.pick-one:has-text("Mia")')
    assert page.inner_text(".pick-tag") == FRIENDS["mia"]["tagline"]
    page.wait_for_timeout(1500)
    run.shot("pick-chosen")
    page.click(".pick-go .btn")

    # home: code problems only, the path first, the rest under "More problems"
    page.wait_for_selector(".lesson")
    wait_for(page, "document.querySelector('.duo-friend .friend-img.on')")
    # the page's one message is the next problem, big, with its start button
    assert page.text_content(".next-label") == "Next with Mia" and page.inner_text(".duo-head h1") == RUBRICS[PATH[0]]["title"]
    assert page.inner_text(".next-go") == "Start"
    assert page.inner_text(".path .set-name") == "Start here" and page.inner_text(".path .lesson.next .lesson-step") == "1"
    assert page.locator(".home-say, .lesson .chip").count() == 0
    path = page.evaluate("[...document.querySelectorAll('.path .lesson-go')].map((b) => [b.querySelector('.lesson-step').textContent, b.querySelector('.lesson-title').textContent])")
    assert path == [[str(n + 1), RUBRICS[k]["title"]] for n, k in enumerate(PATH)], path
    rest = [k for k in RUBRICS if k not in PATH]
    assert page.inner_text(".more-problems summary") == f"More problems ({len(rest)})" and page.is_hidden(".more-problems .lesson-go >> nth=0")
    assert page.get_attribute(".home-links a.btn", "href") == "#add" and page.inner_text(".home-links a.btn") == "Add your own code"
    assert page.get_attribute(".home-links a.link", "href") == "#skills" and page.inner_text(".home-links a.link") == "Skill map"
    assert page.locator(".mastery, .hear-first, a[href='#mastery']").count() == 0
    run.shot("home")
    page.click(".more-problems summary")
    assert sorted(page.locator(".more-problems .lesson-title").all_inner_texts()) == sorted(RUBRICS[k]["title"] for k in rest)
    run.shot("home-more-problems", full=True)

    # the skill map before anything was solved: words and a way back
    page.click(".home-links a.link")
    page.wait_for_selector(".page .actions .btn")
    assert "Nothing yet. Solve a problem with Mia" in page.inner_text(".page .lead")
    run.shot("skills-empty")

    # the code screen: Write (wrong, then right), Trace, then Explain opens the session
    explain(run, rubric["lesson"], check=True)
    wait_for(page, "document.querySelector('.s-friend .friend-img.on, .s-friend .friend-clip.on')")
    assert len(page.query_selector_all(".thought")) == len(pts)
    run.names = [p["name"] for p in pts]
    page.wait_for_timeout(1200)
    assert page.inner_text(".cap-count") == "Mia gets 0 of %d points" % len(pts)
    assert page.locator(".coach").count() == 0, "no first-time tip: the friend's line is the page's one message"
    assert page.locator(".help-ask, .help-left").count() == 0 and page.is_enabled(".s-tools .done")
    assert page.locator(".bubble-words:not(:empty)").count() == 0, "a point not heard yet is a faint dot, with no words"
    run.shot("session-hello")
    page.wait_for_timeout(5500)
    run.shot("session-waiting")

    # a turn comes in two steps: the thoughts fill in first, the friend's line follows
    hello = page.inner_text(".speech-text")
    page.route("**/reply", lambda route: (page.wait_for_timeout(1500), route.continue_()), times=1)
    page.fill(".say-box", own_words(pts[0]))
    page.keyboard.press("Enter")
    wait_for(page, "document.querySelectorAll('.thought .bubble')[0].dataset.status === 'clear'")
    assert page.inner_text(".speech-text") == hello and page.locator(".speech.waiting").count() == 1, "the map must change before the line"
    assert page.inner_text(".cap-count") == "Mia gets 1 of %d points" % len(pts) and page.is_disabled(".say .btn")
    assert "thinking" in page.evaluate("document.querySelector('.s-friend .friend-img.on').src")
    run.shot("session-map-first")
    wait_for(page, "old => !document.querySelector('.session').classList.contains('busy') && document.querySelector('.speech-text').textContent !== old", arg=hello)
    assert page.locator(".speech.waiting").count() == 0
    page.wait_for_timeout(700)
    assert run.status(0) == "clear", run.status(0)
    assert page.inner_text(".cap-count") == "Mia gets 1 of %d points" % len(pts)
    assert "got it" in page.inner_text(".thought .bubble >> nth=0")
    run.shot("session-clear")

    run.say(f"There is also something about the {pts[1]['terms'][0]}.")
    assert run.status(1) == "vague", run.status(1)
    assert "still fuzzy" in page.inner_text(".thought .bubble >> nth=1")
    said = page.inner_text(".thought .bubble >> nth=1 >> .bubble-name")
    assert said.startswith("\u201c") and pts[1]["name"] not in said, f"a vague point goes by the learner's words, not {said!r}"
    assert page.locator(".thought.asked").count() == 1 and page.locator(".speech-about").count() == 0, "the question is tied to its bubble"
    run.shot("session-vague")

    # a bubble explains itself: click, keyboard, Escape, click elsewhere
    page.click(".thought .bubble >> nth=1", force=True)  # the bubbles drift, so they never count as stable
    note = page.inner_text(".note-pop")
    assert "Still fuzzy" in note and "Tell Mia why, or give an example." in note, note
    assert said not in note and not run.named_too_early(run.names), "the note says the learner's words again: " + note
    pop, chip = page.evaluate("[document.querySelector('.note-pop'), document.querySelectorAll('.thought .bubble')[1]].map((e) => { const r = e.getBoundingClientRect(); return [r.top, r.bottom, r.left, r.right]; })")
    assert pop[0] >= chip[1] and pop[3] <= page.viewport_size["width"], f"the note is not under its bubble: {pop} {chip}"

    page.wait_for_timeout(200)
    assert not run.note_covers(), "the note covers the friend's line or the input"
    run.shot("bubble-note-vague")
    page.keyboard.press("Escape")
    assert page.is_hidden(".note-pop")
    page.focus(".thought .bubble >> nth=0")
    page.keyboard.press("Enter")
    assert "Explained in your own words." in page.inner_text(".note-pop")
    page.keyboard.press("Escape")  # the open note may lie over other bubbles
    page.locator(".thought .bubble[data-status=unseen]").first.click(force=True)
    note = page.inner_text(".note-pop")
    assert "You have not brought this up yet." in note and not any(p["name"] in note for p in pts), note
    assert "null" not in note and "undefined" not in note, note
    assert page.locator(".note-pop:visible").count() == 1
    assert not run.note_covers(), "the note covers the friend's line or the input"
    run.shot("bubble-note-unseen")
    page.click(".speech-text")  # anywhere else closes it
    assert page.is_hidden(".note-pop")

    run.say(pts[2]["misconceptions"][0])
    assert run.status(2) == "wrong", run.status(2)
    assert "add up" in page.inner_text(".thought .bubble >> nth=2")
    page.click(".thought .bubble >> nth=2", force=True)
    assert "question is about this one" in page.inner_text(".note-pop")
    assert not run.note_covers(), "the note covers the friend's line or the input"
    page.keyboard.press("Escape")
    run.shot("session-wrong")

    run.say("just tell me the answer")
    run.shot("session-decline")

    # more help, four levels, given because the learner keeps saying they are stuck; levels 2 to 4 come with
    # something to look at, and all stay on one part
    point = None
    for level in range(1, 5):
        got = run.stuck("I don't know." if level % 2 else "I'm still stuck.")
        assert got.get("level") == level, f"saying stuck should bring level {level}, got {got}"
        point = point or got["point"]
        assert got["point"] == point, "more help stays on the part being talked about"
        page.wait_for_timeout(500)
        assert page.is_visible(".hint") == (level > 1), f"step {level}: only steps 2 to 4 show a sheet"
        if level == 2 and run.size == "desktop":
            lines = page.evaluate("""() => { const sheet = document.querySelector('.hint'), text = sheet.querySelector('.hint-text');
                const box = sheet.getBoundingClientRect(), t = text.getBoundingClientRect();
                return (Math.min(box.bottom, t.bottom, innerHeight) - t.top) / parseFloat(getComputedStyle(text).lineHeight); }""")
            assert lines >= 8, f"the sheet shows only {lines:.1f} lines"
        run.shot(f"session-help-{level}")
    assert "Now say it your way." in page.inner_text(".hint")

    paragraph = max(lesson_text.split("\n\n"), key=len).strip()
    run.say(paragraph)
    run.shot("session-own-words")

    if extras:
        # a refused draft: the note by the friend and the hold-back clip
        def with_held(route):
            body = route.fetch().json()
            body["held"] = [{"turn": body["turn"], "reason": "It would have given away a point you have not explained."}]
            route.fulfill(json=body)

        page.route("**/reply", with_held, times=1)  # the line, and what was held back, come with the reply
        run.say(own_words(pts[3]))
        assert page.inner_text(".held-note") == "Mia held back a spoiler"
        run.shot("session-held")

        # an error from the API, in words, by the input
        run.allowed.append("/say")
        page.route("**/say", lambda route: route.fulfill(status=502, json={"error": "The AI service did not answer (timeout). Your message was not counted; try again."}), times=1)
        run.say("One more thing about it.")
        assert page.inner_text(".s-panel .error") == "No answer. Try again."
        assert page.input_value(".say-box") == "One more thing about it."
        wait_for(page, "document.querySelector('.s-friend .friend-img.on')?.src.includes('sorry')")
        run.shot("session-error")
        page.fill(".say-box", "")

        # the line does not arrive: the plain error and "Try again", which asks for the line again
        run.allowed.append("/reply")
        before = page.inner_text(".speech-text")
        page.route("**/reply", lambda route: route.abort(), times=1)
        page.fill(".say-box", "And one more thing about it.")
        page.keyboard.press("Enter")
        page.wait_for_selector(".s-panel .btn:has-text('Try again')")
        assert page.inner_text(".s-panel .error") == "No answer." and page.is_disabled(".say .btn")
        run.shot("session-try-again")
        page.click(".s-panel .btn:has-text('Try again')")
        wait_for(page, "old => !document.querySelector('.session').classList.contains('busy') && document.querySelector('.speech-text').textContent !== old", arg=before)
        assert page.is_hidden(".s-panel .btn:has-text('Try again')") and page.is_hidden(".s-panel .error")

    # earlier lines, and a reload keeps the session
    page.click(".s-tools >> text=Earlier messages")
    page.wait_for_selector(".drawer[open]")
    assert not run.named_too_early(run.names), "the drawer names a point that is not clear"
    run.shot("session-earlier")
    page.keyboard.press("Escape")
    address = page.url
    page.reload()
    page.wait_for_selector(".session .speech-text")
    assert page.url == address and run.status(0) == "clear"

    # the hardest case for the layout: eight long names about the code on screen and a 45-word question
    def crowded(route):
        body = route.fetch().json()
        names = ["Starting the total at zero", "Skipping the missing entries", "Keeping every total in a list", "Adding each value to the total",
                 "Returning the list of totals", "Reusing running_totals for the last", "An empty list gives zero", "The last total by index minus one"]
        states = ["clear", "vague", "wrong", "clear", "vague", "unseen", "clear", "unseen"]
        labels = ["", "None is just left out of the\u2026", "the list only keeps the final sum", "", "it gives back the totals list", "", "", ""]
        lines = [[4, 4], [6, 7], [3, 9], [8, 8], [10, 10], [14, 14], [15, 16], [17, 17]]
        body["map"] = [{"id": f"p{i + 1}", "status": st, "hint": 2 if i == 2 else 0, "name": names[i] if st == "clear" else None,
                        "label": labels[i], "quote": "", "lines": lines[i]} for i, st in enumerate(states)]
        body["focus"] = "p3"
        body["line"] = {**body["line"], "move": "challenge", "text": " ".join(["Wait, you said totals only keeps the final sum, so what is in it after line 9 runs?"] * 3)}
        route.fulfill(json=body)

    page.route("**/api/v1/sessions/s-*", crowded, times=1)
    page.reload()
    page.wait_for_selector(".session .speech-text")
    page.wait_for_timeout(4000)  # the bubbles settle beside the code panel: at 900 ms they can still be moving
    clash = page.evaluate("""() => { const hit = (a, b) => !(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top);
        const boxes = (q) => [...document.querySelectorAll(q)].map((e) => e.getBoundingClientRect());
        const title = boxes('.s-lesson')[0], cap = boxes('.cap-count')[0], bubbles = boxes('.thought .bubble');
        const bad = [];
        bubbles.forEach((b, i) => { if (hit(b, title)) bad.push('title/' + i); if (hit(b, cap)) bad.push('caption/' + i);
          bubbles.forEach((c, j) => { if (j > i && hit(b, c)) bad.push(i + '/' + j); }); });
        if (hit(title, cap)) bad.push('title/caption');
        const text = document.querySelector('.speech-text');
        return { bad, lines: Math.round(text.getBoundingClientRect().height / parseFloat(getComputedStyle(text).lineHeight)) }; }""")
    assert not clash["bad"], f"overlap: {clash['bad']}"
    assert page.evaluate("[...document.querySelectorAll('.thought .bubble')].every((b) => { const r = b.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; })"), "a bubble leaves the screen"
    assert page.locator(".bubble-name.said").count() == 3
    assert page.evaluate("document.querySelector('.s-tools').getBoundingClientRect().bottom <= innerHeight || scrollY + innerHeight < document.documentElement.scrollHeight"), "the controls are cut off"
    # on a phone the line sits beside the friend's small portrait, so it is narrower than the screen
    assert run.size != "phone" or clash["lines"] <= 10, f"the 45-word line takes {clash['lines']} lines"
    # the margin of the code takes each part's colour; a line in several parts takes the worst
    margin = page.evaluate("[...document.querySelectorAll('.s-code .code-line')].map((r) => r.dataset.status)")
    assert [margin[i] for i in (3, 9, 13, 14, 11)] == ["wrong", "vague", "unseen", "clear", ""], margin
    assert page.evaluate("document.querySelector('.say-box').getBoundingClientRect().bottom <= innerHeight || scrollY + innerHeight < document.documentElement.scrollHeight")
    run.shot("session-crowded")
    page.reload()
    page.wait_for_selector(".session .speech-text")

    # done: summary
    page.click("text=I’m done")
    page.wait_for_selector(".s-ending .btn")  # the friend's last line first
    page.wait_for_timeout(600)
    run.shot("session-last-line")
    page.click(".s-ending .btn")
    page.wait_for_selector(".parts")
    page.wait_for_timeout(400)
    assert "explained on your own" in page.inner_text("h1")
    names = page.locator(".parts .part-name").all_inner_texts()
    assert sorted(names) == sorted(p["name"] for p in pts), f"each part once: {names}"
    assert page.locator(".part-said, .map-still, .own-list, .said-how, .replay").count() == 0, "typed turns say nothing about delivery"
    # each sentence of the page once: no line of text is there twice
    lines = [t.strip() for t in page.evaluate("[...document.querySelectorAll('.duo p, .duo blockquote, .duo li')].filter((e) => !e.querySelector('p, li, blockquote')).map((e) => e.textContent)") if len(t.strip()) > 24]
    assert len(lines) == len(set(lines)), [t for t in lines if lines.count(t) > 1]
    run.shot("summary")
    run.shot("summary-full", full=True)
    page.reload()
    page.wait_for_selector(".parts")
    assert page.query_selector(".made-list li"), "the cards are missing after a reload"

    # cards
    page.click("text=Review cards")
    page.wait_for_selector("text=Nothing is due today")
    run.shot("cards-none-due")
    page.click("text=Practise now")
    page.wait_for_selector(".card-front")
    run.shot("card-front")
    page.click("text=Show what I said")
    page.wait_for_timeout(400)
    back = page.inner_text(".card-back")
    assert any(line in back for line in ("What you said last time (it did not fit the lesson):", "What you said last time (not the whole story yet):",
                                         "How you explained it:", "Not in your own words yet.",
                                         "It did not fit.", "Not the whole story yet.", "That was it.")), back
    run.shot("card-back")
    page.click("text=I knew it")
    wait_for(page, "document.querySelector('.kicker')?.textContent.startsWith('Card 2')")
    page.click("text=Show what I said")
    page.click("text=Not yet")
    page.wait_for_timeout(300)

    # a card with two explanations shows them side by side
    cards_file = root / "state" / "cards.json"
    cards = json.loads(cards_file.read_text())
    cards[0]["due"] = time.time() - 60
    cards[0]["history"] = [{"at": 1, "quote": "it mixes the words somehow", "status": "vague"},
                           {"at": 2, "quote": "every token takes a weighted average of all the tokens", "status": "clear"}]
    cards[0]["back"] = cards[0]["history"][1]["quote"]
    cards_file.write_text(json.dumps(cards))
    page.goto(base + "/#home")
    page.wait_for_selector(".due")
    assert page.inner_text(".path .lesson.next .lesson-step") == "2", "a solved problem moves the path on"
    assert page.inner_text(".duo-head h1") == RUBRICS[PATH[1]]["title"], "the headline moves on with the path"
    assert page.inner_text(".path .lesson-go >> nth=0 >> .lesson-meta") == "\u2713 Tests pass"
    run.shot("home-with-due")
    page.click(".due .btn")
    page.wait_for_selector(".card-front")
    page.click("text=Show what I said")
    page.wait_for_selector(".compare")
    page.wait_for_timeout(400)
    run.shot("card-compare")

    # results: empty, then with data
    page.goto(base + "/#results")
    page.wait_for_selector("text=No test runs yet.")
    # the learner's own measure comes first, above the leak test
    assert page.inner_text(".learned .next-label").lower() == "solved again later, on your own"
    assert page.inner_text(".learned h1") == "Nothing to count yet"
    assert page.evaluate("document.querySelector('.learned').compareDocumentPosition(document.querySelector('.results-second')) & 4")
    run.shot("results-empty")
    (root / "results").mkdir(exist_ok=True)
    (root / "results" / "leak-report.json").write_text(json.dumps(RESULTS))
    page.reload()
    page.wait_for_selector(".leak-totals")
    assert "1 of 3" in page.inner_text(".leak-totals"), page.inner_text(".leak-totals")
    assert page.locator("table.leaks").count() == 1 and page.locator("table.leaks tbody tr").count() == 3
    assert page.locator(".leak-mark").all_inner_texts() == ["leaked"]
    assert len(page.inner_text(".page .lead").split(". ")) == 1
    run.shot("results", full=True)

    # settings: the AI service card
    page.goto(base + "/#settings")
    page.wait_for_selector("#provider")
    options = page.evaluate("[...document.querySelectorAll('#provider option')].map((o) => [o.value, o.textContent])")
    assert options == [["openai", "OpenAI-compatible (local MLX / Ollama / OpenAI)"], ["anthropic", "Anthropic"], ["gemini", "Gemini"],
                       ["none", "AI features off"]], options
    labels = page.evaluate("[...document.querySelectorAll('.ai-service label')].map((l) => l.textContent)")
    assert labels == ["Service", "Address", "Model", "API key (leave empty for a local model)", "System prompt prefix"], labels
    assert page.is_hidden("#system_prefix"), "the prefix is under Advanced"
    primaries = page.evaluate("[...document.querySelectorAll('.settings .btn:not(.quiet)')].filter((b) => b.offsetParent).length")
    assert primaries <= 1, f"{primaries} primary buttons on the settings page"
    assert page.get_attribute("#api_key", "type") == "password"
    text = page.inner_text(".settings")
    assert "Your explanations go only to the service you set here. Without one, Ducklet uses its built-in rules." in text
    assert "The key is stored encrypted on this computer." in page.text_content(".ai-service")  # under the key, shown once a service is set
    assert "Forget" not in text and ".env" not in text
    assert page.is_disabled("#voice") and page.inner_text(".check-why") == "Needs the Gemini service or ElevenLabs."
    run.shot("settings", full=True)

    # a new service brings its usual address and model; a value you typed stays
    start = page.input_value("#provider")
    suggested = page.evaluate("fetch('api/v1/settings').then((r) => r.json()).then((d) => d.ai.suggested)")
    page.select_option("#provider", "gemini")
    assert page.input_value("#base_url") == suggested["gemini"]["base_url"] and page.input_value("#model") == suggested["gemini"]["model"]
    page.select_option("#provider", "anthropic")
    assert page.input_value("#model") == suggested["anthropic"]["model"]
    page.fill("#model", "my-own-model")
    page.select_option("#provider", "openai")
    assert page.input_value("#model") == "my-own-model" and page.input_value("#base_url") == suggested["openai"]["base_url"]
    page.fill("#model", "")
    page.select_option("#provider", start)
    partner_settings(run)

    # the button saves, then checks; first a failure, then a success with the model list
    calls: list[str] = []
    page.on("request", lambda req: calls.append(req.url.split("/api/v1")[1]) if req.method == "POST" and "/api/v1/settings" in req.url else None)
    page.select_option("#provider", "gemini")
    page.route("**/api/v1/settings/check", lambda route: route.fulfill(json={"ok": False, "error": "no key is set"}), times=1)
    page.click("text=Check Connection & Save")
    wait_for(page, "document.querySelector('.ai-service .check-result').textContent.startsWith('Connection failed')")
    assert page.inner_text(".ai-service .check-result") == "Connection failed: no key is set"
    assert calls == ["/settings", "/settings/check"], calls
    run.shot("settings-failed")
    page.route("**/api/v1/settings/check", lambda route: route.fulfill(json={"ok": True, "reply": "ok", "models": ["model-a", "model-b", "model-c"]}), times=1)
    page.click("text=Check Connection & Save")
    wait_for(page, "document.querySelector('.ai-service .check-result').textContent.startsWith('Connected')")
    assert page.inner_text(".ai-service .check-result") == "Connected and saved \u00b7 3 models available"
    assert page.get_attribute("#model", "list") == "modelList" and page.locator("#modelList option").count() == 3
    assert calls == ["/settings", "/settings/check"] * 2 and page.is_enabled(".ai-service .check-row .btn")
    run.shot("settings-connected", full=True)
    # with AI features off the button only saves: no check, and no "failed" message
    page.select_option("#provider", "none")
    page.click("text=Check Connection & Save")
    wait_for(page, "document.querySelector('.ai-service .check-result').textContent.startsWith('Saved')")
    assert page.inner_text(".ai-service .check-result") == "Saved. AI features are off."
    assert calls == ["/settings", "/settings/check"] * 2 + ["/settings"], calls
    page.select_option("#provider", start)
    page.route("**/api/v1/settings/check", lambda route: route.fulfill(json={"ok": True, "reply": "ok"}), times=1)
    page.click("text=Check Connection & Save")
    wait_for(page, "document.querySelector('.ai-service .check-result').textContent.startsWith('Connected') || document.querySelector('.ai-service .check-result').textContent.startsWith('Saved')")
    page.click('.choice:has-text("Leo")')
    wait_for(page, "[...document.querySelectorAll('.choice')].find((b) => b.textContent.trim() === 'Leo').getAttribute('aria-pressed') === 'true'")
    page.goto(base + "/#home")
    page.wait_for_selector(".duo-friend .friend[data-friend=leo]")
    wait_for(page, "document.querySelector('.duo-friend .friend-img.on')")
    run.shot("home-leo")
    page.goto(base + "/#pick")
    page.wait_for_selector(".pick-one")


def partner_settings(run: Run) -> None:
    """The fields of the optional voice service on the Settings page, ElevenLabs. Its answers are faked here;
    the made-up key never leaves this computer, and everything is switched back off at the end."""
    page = run.page
    result = lambda card: page.inner_text(f".settings section >> nth={card} >> .check-result")  # noqa: E731
    saved = lambda card, start: wait_for(  # noqa: E731
        page, "([n, start]) => document.querySelectorAll('.settings section')[n].querySelector('.check-result').textContent.startsWith(start)", arg=[card, start])
    partners = lambda: page.evaluate("fetch('api/v1/settings').then((r) => r.json()).then((d) => d.partners)")  # noqa: E731

    # voice service: Gemini as before; ElevenLabs shows its key field and needs a key
    assert page.evaluate("[...document.querySelectorAll('#voice_service option')].map((o) => o.textContent)") == ["Gemini", "ElevenLabs"]
    assert page.input_value("#voice_service") == "gemini" and page.is_hidden("#elevenlabs_key")
    page.select_option("#voice_service", "elevenlabs")
    assert page.is_visible("#elevenlabs_key") and page.get_attribute("#elevenlabs_key", "type") == "password"
    assert "go to ElevenLabs" in page.inner_text(".settings section >> nth=1")
    run.allowed.append("/settings")
    page.click(".settings section >> nth=1 >> text=Check & Save")
    saved(1, "Paste")
    assert result(1) == "Paste your ElevenLabs key to use the ElevenLabs voice."
    page.fill("#elevenlabs_key", "el-made-up-key-for-the-test-9876")
    page.route("**/api/v1/settings/check/elevenlabs", lambda route: route.fulfill(json={"ok": True, "note": "No ElevenLabs voice yet for Leo, Kai."}), times=1)
    page.click(".settings section >> nth=1 >> text=Check & Save")
    saved(1, "Connected")
    assert result(1) == "Connected and saved \u00b7 No ElevenLabs voice yet for Leo, Kai."
    assert page.input_value("#elevenlabs_key") == "\u2022" * 8 + "9876" and page.is_enabled("#voice")
    run.shot("settings-elevenlabs", full=True)
    page.fill("#elevenlabs_key", "")
    page.select_option("#voice_service", "gemini")
    assert page.is_hidden("#elevenlabs_key")
    page.click(".settings section >> nth=1 >> text=Check & Save")
    saved(1, "Saved")
    assert result(1) == "Saved" and page.is_disabled("#voice")

    now = partners()
    assert not now["elevenlabs_ready"] and now["voice_service"] == "gemini", now
    run.allowed.remove("/settings")


# One acted-out plan, as the server sends it when following the learner's words went wrong on the first test.
ACTED = {"call": "running_totals([1, 2])", "expect": "[1, 3]", "got": "[1, 2]", "blame": "add the number",
         "yours": {"vars": {"numbers": ["[1, 2]"], "total": ["0", "1", "2"]}, "ret": "[1, 2]", "out": "", "error": "", "line": None},
         "real": {"vars": {"numbers": ["[1, 2]"], "total": ["0", "1", "3"]}, "ret": "[1, 3]", "out": "", "error": "", "line": None},
         "split": {"kind": "value", "name": "total", "at": 2}, "said": ["Start at zero", "add the number"]}


def understand_and_plan(run: Run, lesson: str, check: bool) -> None:
    """The first two steps: work one test out by hand (marked by code), then say the plan. Without an AI service
    the plan is kept and Write opens; with `check` an acted-out plan is routed in first and the stage is checked:
    the dark theatre, the one bright bead with the learner's words under it, the same words marked in the script."""
    page = run.page
    tests = RUBRICS[lesson]["tests"]
    assert page.get_attribute(".code-step >> nth=0", "aria-current") == "step"
    shown = page.inner_text(".eq-call") if page.locator(".eq-call").count() else ""
    test = next((t for t in tests if shown and shown in t.get("call", "")), tests[0])
    # the friend asks for it in their own words; the card only names the task, so nothing is said twice
    assert page.inner_text(".ask-title") == "Work it out by hand" and shown in page.inner_text(".code-side .speech-text")
    if check:
        page.fill(".hand-input.big", "not it")
        page.click(".work-by-hand .btn")
        page.wait_for_selector(".hand-result.fail")
        run.shot("code-understand-wrong")
    page.fill(".hand-input.big", test["expect"].strip())
    page.fill(".work-by-hand textarea", "by hand")
    page.click(".work-by-hand .btn")
    page.wait_for_selector(".hand-result.pass")
    page.click("text=Next: say your plan")
    page.wait_for_selector(".plan-box")
    assert page.evaluate("document.querySelector('.code-page').classList.contains('theatre')")
    plan = "Start the total at zero. For each number add the number to the total and keep it. Give back the totals."
    if check:
        def acted(route):
            route.fulfill(json={"act": ACTED, "results": [{"name": t["name"], "passed": i > 0} for i, t in enumerate(tests)],
                                "said": "I kept the old total.", "done": False, "help": None})
        page.route("**/plan", acted)
        page.fill(".plan-box", plan)
        page.click(".plan-form .btn")
        page.wait_for_selector(".stage .bead.off")
        assert page.inner_text(".bead.off .bead-tag") == "“add the number”"
        assert page.inner_text(".script li.blamed mark").lower() == "add the number"
        assert page.inner_text(".res.real .res-v") == "[1, 3]"
        assert page.locator(".stage-tally .dot").count() == len(tests)
        run.shot("code-plan-acted", full=True)
        page.unroute("**/plan", acted)
        page.click("text=Change the plan")
    page.fill(".plan-box", plan)
    page.click(".plan-form .btn")
    page.click("text=Next: write it in Python")


def help_follows(run: Run, base: str) -> None:
    """More help is always about the point the friend is on: stuck three times on one point it grows to level 3;
    once that point is explained and the friend moves to another, being stuck again starts at level 1 there."""
    page = run.page
    rubric = RUBRICS[SECOND]
    pts = rubric["points"]
    run.names = []
    explain(run, SECOND)
    page.wait_for_selector(".session .say-box")
    run.say(f"There is something about the {pts[0]['terms'][0]}.")
    first = None
    for level in (1, 2, 3):
        got = run.stuck("I'm stuck." if level != 2 else "I still don't get it.")
        assert got.get("level") == level, got
        first = first or got["point"]
        assert got["point"] == first
    run.say(own_words(pts[0]))
    run.say("That is the part I remember best.")
    got = run.stuck()
    assert got.get("level") == 1 and got["point"] != first, f"the friend should help on another point from level 1, not {got}"
    page.wait_for_timeout(500)
    run.shot("help-on-the-new-point")


def apart(page, selectors: list[str]) -> list[str]:
    """The pairs of visible parts that lie over each other."""
    return page.evaluate("""(selectors) => { const boxes = selectors.map((q) => { const e = document.querySelector(q);
          return e && e.offsetParent ? [q, e.getBoundingClientRect()] : null; }).filter(Boolean);
        const out = [];
        boxes.forEach(([a, r], i) => boxes.slice(i + 1).forEach(([b, t]) => {
          if (!(r.right <= t.left + 1 || t.right <= r.left + 1 || r.bottom <= t.top + 1 || t.bottom <= r.top + 1)) out.push(`${a} over ${b}`); }));
        return out; }""", selectors)


def said_aloud(run: Run, base: str, rubric: dict) -> None:
    """The friend's language and way of asking on the Settings page; the recap the friend says at the end of a
    session on the learner's code; on the summary the code, the recap again and a card's question read out."""
    page, pts = run.page, rubric["points"]
    spoken: list[str] = []

    def can_talk(route):
        body = route.fetch().json()
        body["can_talk"] = True
        route.fulfill(json=body)

    def voice(route):
        text = route.request.post_data_json["text"]
        if text not in MURMURS and "#code/" not in page.url:  # the "Mm." that answers a sent message at once; the code screen's lines
            spoken.append(text)
        route.fulfill(body=tone_wav(0.5), content_type="audio/wav")

    page.route("**/api/v1/settings", can_talk)
    page.route("**/api/v1/lessons", can_talk)
    page.route("**/api/v1/speak", voice)
    run.names = []
    speaks = lambda: json.loads(urllib.request.urlopen(base + "/api/v1/settings").read())["speak"]  # noqa: E731
    pressed = lambda query: page.evaluate("(q) => [...document.querySelectorAll(q)].map((b) => b.getAttribute('aria-pressed'))", query)  # noqa: E731

    # the friend's language: three choices, English first, and a hint of at most five words
    page.goto(base + "/#settings")
    page.wait_for_selector(".seg.speaks")
    assert page.locator(".seg.speaks button").all_inner_texts() == ["English", "\u4e2d\u6587", "Same as me"]
    assert pressed(".seg.speaks button") == ["true", "false", "false"] and speaks() == "en"
    hint = page.inner_text(".seg.speaks + .faint")
    assert hint == "Chinese needs an AI service" and len(hint.split()) <= 5
    page.click(".seg.speaks button >> nth=1")
    wait_for(page, "document.querySelector('.seg.speaks button:nth-child(2)').getAttribute('aria-pressed') === 'true'")
    assert speaks() == "zh" and pressed(".seg.speaks button") == ["false", "true", "false"]
    page.locator(".seg.speaks").scroll_into_view_if_needed()
    run.shot("friend-speaks")
    page.click(".seg.speaks button >> nth=0")
    wait_for(page, "document.querySelector('.seg.speaks button').getAttribute('aria-pressed') === 'true'")
    assert speaks() == "en"

    # first principles is not a setting: the friend always starts from the problem
    assert page.locator(".seg.asks").count() == 0 and "ask" not in json.loads(urllib.request.urlopen(base + "/api/v1/settings").read())

    # a session on the learner's code: one part explained, then the end
    explain(run, rubric["lesson"])
    assert page.locator(".read-dots").count() == 0
    run.say(own_words(pts[0]))
    assert run.status(0) == "clear"

    # the end: the friend's last line, then the recap in the same bubble and the same voice
    spoken.clear()
    with page.expect_response(lambda r: r.url.endswith("/finish")) as finished:
        page.click(".s-tools .done")
    done = finished.value.json()
    recap, last = done["recap"], done["line"]["text"]
    assert recap.startswith(f"You explained {pts[0]['name']} on your own.") and len(recap.split(". ")) == 2, recap
    for point in pts[1:]:
        for secret in (point["statement"], point["why"]):
            assert secret.rstrip(".").lower() not in recap.lower(), f"the recap says a point that was not explained: {recap}"
    wait_for(page, "(t) => document.querySelector('.speech-text').textContent === t", recap, timeout=20)
    end = time.time() + 5
    while len(spoken) < 2 and time.time() < end:
        page.wait_for_timeout(100)
    assert spoken == [last, recap], spoken
    assert not apart(page, [".s-speech .speech", ".s-ending"])
    run.shot("recap-said")
    page.wait_for_load_state("networkidle")  # the goodbye clip is in before the screen is left

    # the summary: the code first, the recap on a press, a card's question read out
    page.click(".s-ending .btn")
    page.wait_for_selector(".made-list li")
    assert page.inner_text(".duo-head h1") == f"1 of {len(pts)} explained on your own"
    assert page.inner_text(".code-end h2 >> nth=1") == f"Tests: {len(RUBRICS[rubric['lesson']]['tests'])} of {len(RUBRICS[rubric['lesson']]['tests'])} pass"
    assert page.locator(".code-end .code-line").count() == len(LESSONS[(SET[rubric['lesson']], rubric['lesson'])][2].split("\n"))
    assert page.inner_text(".actions .btn >> nth=0") == "Back to problems"
    assert page.inner_text(".recap .say-it") == "Recap" and page.is_hidden(".recap-line")
    spoken.clear()
    page.click(".recap .say-it")
    assert page.inner_text(".recap-line") == recap
    fronts = [c["front"] for c in done["cards"]]
    assert page.locator(".made-list .say-it").count() == len(fronts) == len(pts) - 1  # a card for every part not explained
    page.click(".made-list .say-it >> nth=1")
    end = time.time() + 5
    while len(spoken) < 2 and time.time() < end:
        page.wait_for_timeout(100)
    assert spoken == [recap, fronts[1]], spoken  # the question on the card's front, nothing from its back
    assert not no_overlap(page, ".made-list li, .recap .say-it, .recap-line")
    run.shot("summary-heard", full=True)

    # without a voice the recap still shows on a press, and the cards have no button
    page.unroute("**/api/v1/settings")
    page.unroute("**/api/v1/lessons")
    page.goto(base + "/#settings")
    page.wait_for_selector("#voice")
    page.go_back()
    page.wait_for_selector(".recap .say-it")
    assert page.locator(".made-list .say-it").count() == 0
    page.click(".recap .say-it")
    assert page.inner_text(".recap-line") == recap

    page.unroute("**/api/v1/speak")


def no_overlap(page, query: str) -> list[str]:
    """Pairs of the elements matching `query` that lie over each other, or leave the screen."""
    return page.evaluate("""(query) => { const hit = (a, b) => !(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top);
        const boxes = [...document.querySelectorAll(query)].filter((e) => e.offsetParent).map((e) => [e.className, e.getBoundingClientRect()]);
        const bad = [];
        boxes.forEach(([name, a], j) => { if (a.left < 0 || a.right > innerWidth) bad.push(`${name}: off the screen`);
          boxes.forEach(([other, b], k) => { if (k > j && hit(a, b)) bad.push(`${name} over ${other}`); }); });
        return bad; }""", query)


def talking(run: Run, base: str, rubric: dict) -> None:
    """With a key the page shows the microphone and plays the voice. The key and the voice are faked here."""
    page = run.page

    def can_talk(route):
        body = route.fetch().json()
        body["can_talk"] = True
        route.fulfill(json=body)

    page.route("**/api/v1/settings", can_talk)
    page.route("**/api/v1/lessons", can_talk)
    spoken: list[str] = []

    def voice(route):
        text = route.request.post_data_json["text"]
        if text not in MURMURS and "#code/" not in page.url:  # the "Mm." that answers a sent message at once; the code screen's lines
            spoken.append(text)
        route.fulfill(body=tone_wav(), content_type="audio/wav")

    page.route("**/api/v1/speak", voice)
    page.goto(base + "/#settings")
    page.wait_for_selector("#voice")
    assert page.is_enabled("#voice") and page.is_checked("#voice")
    explain(run, rubric["lesson"])
    page.wait_for_selector(".session .mic:not([hidden])")
    wait_for(page, "document.querySelector('.s-friend .friend-img.on')?.src.includes('talk')")
    page.wait_for_timeout(1500)
    run.shot("session-with-mic")

    # every new line is spoken exactly once, nothing left out: hello, a turn, more help, the last line
    said = [page.inner_text(".speech-text")]
    run.say("There is also something about the query.")
    said.append(page.inner_text(".speech-text"))
    run.say("I'm stuck.")  # the friend steps in by itself
    said.append(page.inner_text(".speech-text"))

    # a slow line: while it is being written the friend says it is thinking, once a turn
    think = page.evaluate("import('./session.js').then((m) => [m.THINK_ALOUD])")
    held = []
    page.route("**/reply", lambda route: held.append(route))
    before = len(spoken)
    page.fill(".say-box", "It compares each word with every other word.")
    page.keyboard.press("Enter")
    end = time.time() + 9  # without an opener a beat after the judgement, with one 2.5 s after it was said
    while not any(t in think[0] for t in spoken[before:]) and time.time() < end:
        page.wait_for_timeout(100)
    thought = [t for t in spoken[before:] if t in think[0]]
    assert len(thought) == 1, f"while the line was slow the friend said {spoken[before:]}"
    page.wait_for_timeout(5500)
    assert len([t for t in spoken[before:] if t in think[0]]) == 1, "the friend says it is thinking once a turn"
    held[0].continue_()
    page.unroute("**/reply")
    wait_for(page, "!document.querySelector('.session').classList.contains('busy')")
    page.wait_for_timeout(700)
    said.append(page.inner_text(".speech-text"))
    spoken[:] = [t for t in spoken if t not in think[0]]

    # a message that could not be judged: the friend asks for it again, and the words stay in the box
    sid = page.evaluate("location.hash.split('/')[1]")
    lost = "Sorry, I lost my train of thought for a second. Could you say that again?"

    def cannot_judge(route):
        body = route.fetch(url=f"{base}/api/v1/sessions/{sid}", method="GET").json()
        route.fulfill(json={**body, "again": True, "line": {"text": lost, "move": "lost", "mood": "thinking", "clip": None}})

    page.route("**/say", cannot_judge)
    page.fill(".say-box", "Something that could not be judged.")
    page.keyboard.press("Enter")
    wait_for(page, "t => document.querySelector('.speech-text').textContent === t", arg=lost)
    assert page.input_value(".say-box") == "Something that could not be judged.", "the learner's words were lost"
    page.unroute("**/say")
    said.append(lost)
    page.wait_for_timeout(600)
    page.fill(".say-box", "")
    page.click("text=I’m done")
    page.wait_for_selector(".s-ending .btn")
    said.append(page.inner_text(".speech-text"))
    page.wait_for_timeout(600)
    # a line is voiced sentence by sentence, so the voice requests put together are the lines shown, in order
    assert " ".join(spoken) == " ".join(said) and len(spoken) >= len(said), f"spoken {spoken} but shown {said}"


def pause_detection(run: Run, base: str) -> None:
    """`findPauses` in delivery.js on rows of loudness readings: a pure function, so no microphone is needed."""
    page = run.page
    page.goto(base + "/#home")
    found = page.evaluate("""async () => {
      const { findPauses } = await import('./delivery.js');
      const row = (...parts) => parts.flatMap(([frames, level]) => Array(frames).fill(level));
      const S = 0.2, Q = 0.001;  // speech and room noise, 50 ms a frame
      return {
        empty: findPauses([]),
        missing: findPauses(null),
        silence: findPauses(row([100, Q])),
        noPause: findPauses(row([40, S])),
        edges: findPauses(row([20, Q], [40, S], [30, Q])),            // silence before and after is not a pause
        two: findPauses(row([10, Q], [20, S], [50, Q], [20, S], [44, Q], [20, S], [10, Q])),
        short: findPauses(row([20, S], [5, Q], [20, S])),             // 250 ms: the gap between two words
        exact: findPauses(row([20, S], [6, Q], [20, S])),             // 300 ms: the shortest pause
        click: findPauses(row([20, S], [20, Q], [1, S], [20, Q], [20, S])),  // a 50 ms bump does not split a pause
        clickFirst: findPauses(row([1, S], [40, Q], [20, S])),        // nor does it start the speaking time
        quietMic: findPauses(row([20, 0.02], [40, 0.0005], [20, 0.02])),     // a low gain: the level is relative
        loudRoom: findPauses(row([20, 0.5], [40, 0.03], [20, 0.5])),  // a noisy room under a loud voice
        frame: findPauses(row([10, S], [10, Q], [10, S]), 100),       // another frame length
        bar: findPauses(row([20, S], [20, Q], [20, S]), 50, 2000),    // a higher bar for a pause
        junk: findPauses([NaN, -1, undefined, 'x', ...row([20, S], [20, Q], [20, S])]),
        noFrame: findPauses(row([20, S]), 0),
      };
    }""")
    none = {"speaking_ms": 0, "pauses": []}
    want = {
        "empty": none, "missing": none, "silence": none, "noFrame": none,
        "noPause": {"speaking_ms": 2000, "pauses": []},
        "edges": {"speaking_ms": 2000, "pauses": []},
        "two": {"speaking_ms": 7700, "pauses": [{"start_ms": 1000, "length_ms": 2500}, {"start_ms": 4500, "length_ms": 2200}]},
        "short": {"speaking_ms": 2250, "pauses": []},
        "exact": {"speaking_ms": 2300, "pauses": [{"start_ms": 1000, "length_ms": 300}]},
        "click": {"speaking_ms": 4050, "pauses": [{"start_ms": 1000, "length_ms": 2050}]},
        "clickFirst": {"speaking_ms": 1000, "pauses": []},
        "quietMic": {"speaking_ms": 4000, "pauses": [{"start_ms": 1000, "length_ms": 2000}]},
        "loudRoom": {"speaking_ms": 4000, "pauses": [{"start_ms": 1000, "length_ms": 2000}]},
        "frame": {"speaking_ms": 3000, "pauses": [{"start_ms": 1000, "length_ms": 1000}]},
        "bar": {"speaking_ms": 3000, "pauses": []},
        "junk": {"speaking_ms": 3000, "pauses": [{"start_ms": 1000, "length_ms": 1000}]},
    }
    wrong = {name: (found[name], want[name]) for name in want if found[name] != want[name]}
    assert not wrong, f"findPauses: {wrong}"
    words = page.evaluate("""async () => {
      const { fromWords } = await import('./delivery.js');
      const w = (word, start, end) => ({ word, start, end });
      return {
        none: fromWords(null), empty: fromWords([]), junk: fromWords([{ word: 'x' }, w('y', 2, 1)]),
        flowing: fromWords([w('it', 0.5, 0.7), w('drops', 0.8, 1.2), w('units', 1.3, 1.8)]),
        paused: fromWords([w('at', 1, 1.2), w('test', 1.3, 1.6), w('time', 4.1, 4.5), w('uh', 4.8, 5)]),
        unordered: fromWords([w('b', 3, 3.5), w('a', 0, 0.5)]),
      };
    }""")
    want = {"none": None, "empty": None, "junk": None,
            "flowing": {"speaking_ms": 1300, "pauses": []},
            "paused": {"speaking_ms": 4000, "pauses": [{"start_ms": 600, "length_ms": 2500}, {"start_ms": 3500, "length_ms": 300}]},
            "unordered": {"speaking_ms": 3500, "pauses": [{"start_ms": 500, "length_ms": 2500}]}}
    wrong = {name: (words[name], want[name]) for name in want if words[name] != want[name]}
    assert not wrong, f"fromWords: {wrong}"


def spoken_summary(run: Run, base: str) -> None:
    """Explaining by voice: holding the talk button times the stand-in microphone's sound and silences, the
    numbers go with the turn, and the summary says how each spoken part came out. Runs after `talking`,
    which shows the microphone."""
    page = run.page
    rubric = RUBRICS[SECOND]
    pts = rubric["points"]
    run.names = []
    heard: list[str] = []
    page.route("**/api/v1/transcribe*", lambda route: route.fulfill(json={"text": heard[-1]}))
    sent: list[dict] = []

    def with_timings(route):
        """A typed message goes out as if it had been said steadily: the stand-in microphone has only one recording."""
        body = route.request.post_data_json
        if "spoken" not in body and body["text"] in steady:
            body["spoken"] = [{"speaking_ms": 9000, "pauses": [{"start_ms": 4000, "length_ms": 500}], "transcript": body["text"]}]
        sent.append(body)
        route.continue_(post_data=json.dumps(body))

    page.route("**/say", with_timings)
    page.add_init_script(FAKE_MICROPHONE)
    page.goto(base + "/#home")
    page.reload()
    page.wait_for_selector(".lesson")
    explain(run, SECOND)
    page.wait_for_selector(".session .mic:not([hidden])")
    page.wait_for_timeout(600)

    # hold the talk button over the whole recording: 1.2 s of sound, 2.6 s of silence, sound, 2.4 s, sound
    heard.append(own_words(pts[0]))
    page.dispatch_event(".mic", "pointerdown")
    page.wait_for_selector(".mic.recording")
    page.wait_for_timeout(9300)
    run.shot("session-holding-to-talk")
    page.dispatch_event(".mic", "pointerup")
    wait_for(page, "want => document.querySelector('.say-box').value === want", arg=heard[-1])
    steady = [own_words(pts[1]), own_words(pts[2])]
    page.keyboard.press("Enter")
    wait_for(page, "!document.querySelector('.session')?.classList.contains('busy')")
    measured = sent[0]["spoken"]
    assert len(measured) == 1 and measured[0]["transcript"] == heard[-1], measured
    lengths = [p["length_ms"] for p in measured[0]["pauses"] if p["length_ms"] >= 1000]
    assert len(lengths) == 2 and abs(lengths[0] - 2600) <= 300 and abs(lengths[1] - 2400) <= 300, f"the pauses were measured as {measured}"
    assert abs(measured[0]["speaking_ms"] - 8600) <= 400, measured
    assert set(measured[0]) == {"speaking_ms", "pauses", "transcript"}, "only timings and the words go with a turn"

    # a hold whose words are deleted again leaves a typed message
    heard.append("Words that are deleted again.")
    page.dispatch_event(".mic", "pointerdown")
    page.wait_for_selector(".mic.recording")
    page.wait_for_timeout(2500)
    page.dispatch_event(".mic", "pointerup")
    wait_for(page, "want => document.querySelector('.say-box').value === want", arg=heard[-1])
    page.fill(".say-box", "")
    for text in steady:
        run.say(text)
    run.say(own_words(pts[3]))  # typed
    assert [("spoken" in body) for body in sent] == [True, True, True, False], sent
    if not page.is_visible(".s-ending"):
        page.click("text=I’m done")
    page.wait_for_selector(".s-ending .btn")
    page.click(".s-ending .btn")
    page.wait_for_selector(".part-said")
    page.wait_for_timeout(400)

    # one list of the parts: how a spoken part came out sits in its own row, said once
    rows = page.evaluate("""[...document.querySelectorAll('.parts .part')].filter((li) => li.querySelector('.part-said')).map((li) =>
        [li.dataset.verdict, [...li.querySelectorAll('.part-name')].map((n) => n.textContent).join(' \u00b7 '), li.querySelector('.part-verdict').textContent])""")
    assert rows == [["hesitant", pts[0]["name"], "Hesitant \u00b7 two pauses over 2 s"],
                    ["fluent", pts[1]["name"], "Fluent"], ["fluent", pts[2]["name"], "Fluent"]], rows
    text = page.inner_text(".duo")
    assert text.count("two pauses over 2 s") == 1 and "How it came out" not in text and "Hear it back" not in text and "In your own words" not in text
    typed = page.evaluate("(name) => [...document.querySelectorAll('.parts .part')].find((li) => li.textContent.includes(name)).querySelector('.part-said')", pts[3]["name"])
    assert pts[3]["name"] in page.inner_text(".parts") and typed is None, "a typed part has no delivery row"
    assert not any(word in page.inner_text(".parts-block").lower() for word in ("accent", "voice quality", "pronunciation"))
    cards = len(pts) - 4 + 1  # the parts not explained, and the one explained hesitantly
    assert page.inner_text(".made h2") == f"{cards} cards made"
    offered = page.locator(".made-list li.offered")
    assert offered.count() == 1 and "Hesitant" in offered.inner_text() and pts[0]["name"] in offered.inner_text()
    widths = page.evaluate("[...document.querySelectorAll('.made-list li')].map((li) => Math.round(li.getBoundingClientRect().width))")
    assert len(set(widths)) == 1, f"the cards differ in width: {widths}"
    inside = page.evaluate("""() => [...document.querySelectorAll('.parts-block *, .made *')].every((e) => { const r = e.getBoundingClientRect();
        return r.width === 0 || (r.left >= 0 && r.right <= innerWidth); })""")
    assert inside, "the delivery section or the cards leave the screen"
    page.locator(".part-said").first.scroll_into_view_if_needed()
    run.shot("summary-delivery")
    run.shot("summary-delivery-full", full=True)

    # the card on the back says why it was made; then the learner declines it
    made = page.evaluate("fetch('api/v1/cards').then((r) => r.json()).then((d) => d.cards.filter((c) => c.hesitant).map((c) => c.id))")
    assert len(made) == 1, made
    page.click(".made-list .offered .link")
    wait_for(page, "document.querySelectorAll('.made-list .offered').length === 0")
    assert page.inner_text(".made h2") == f"{cards - 1} cards made"
    run.shot("summary-delivery-card-declined", full=True)
    page.reload()
    page.wait_for_selector(".part-said")
    assert page.locator(".made-list li").count() == cards - 1 and page.locator(".part-said").count() == 3
    left = page.evaluate("fetch('api/v1/cards').then((r) => r.json()).then((d) => d.cards.map((c) => c.id))")
    assert made[0] not in left
    page.unroute("**/say", with_timings)
    page.unroute("**/api/v1/transcribe*")


def replay_and_flag(run: Run, base: str, root: Path) -> None:
    """The summary's "Hear it back" and the "Too much" flag. One turn is said with word times from the speech
    service (faked here), one with the microphone's own timing, one is typed, and one hint is asked for. Runs
    after `spoken_summary`, which sets up the stand-in microphone."""
    page = run.page
    rubric = RUBRICS[SECOND]
    pts = rubric["points"]
    run.names = []
    first = [own_words(pts[0]), own_words(pts[1])]  # two sentences, a 2.6 s silence before the second
    timed, at = [], 0.4
    for n, sentence in enumerate(first):
        at += 2.6 if n else 0
        for word in sentence.split():
            timed.append({"word": word, "start": round(at, 2), "end": round(at + 0.1, 2)})
            at += 0.12
    second_start = next(w["start"] for w in timed[len(first[0].split()):])
    answers = [{"text": " ".join(first), "words": timed}, {"text": own_words(pts[2]), "words": None}]
    heard = []
    posts: list[str] = []
    page.on("request", lambda r: posts.append(r.url.split("/api/v1")[-1].split("?")[0]) if r.method == "POST" and (r.post_data_buffer or b"")[:1] != b"{" else None)

    def transcribed(route):
        heard.append(route.request.post_data_buffer)
        route.fulfill(json=answers[len(heard) - 1])

    page.route("**/api/v1/transcribe*", transcribed)
    explain(run, SECOND)
    page.wait_for_selector(".session .mic:not([hidden])")
    page.wait_for_timeout(600)

    def hold(seconds: float, want: str) -> None:
        page.dispatch_event(".mic", "pointerdown")
        page.wait_for_selector(".mic.recording")
        page.wait_for_timeout(int(seconds * 1000))
        page.dispatch_event(".mic", "pointerup")
        wait_for(page, "want => document.querySelector('.say-box').value === want", arg=want)
        page.keyboard.press("Enter")
        wait_for(page, "!document.querySelector('.session')?.classList.contains('busy')")

    hold(5.2, answers[0]["text"])
    assert not page.is_visible(".speech-flag"), "only a line said as help has the flag under it"
    hold(9.3, answers[1]["text"])  # the stand-in microphone's two long silences: this turn comes out hesitantly
    run.say("And that is all I remember.")  # typed

    # help the friend gave because the learner said they were stuck, flagged where it stands: one press flags it,
    # a second takes the flag back
    flags = root / "state" / "feedback.jsonl"
    run.say("I'm stuck.")
    page.wait_for_selector(".speech-flag .flag")
    assert page.inner_text(".speech-flag .flag") == "Too much" and page.get_attribute(".speech-flag .flag", "aria-pressed") == "false"
    line = page.inner_text(".speech-text")
    page.click(".speech-flag .flag")
    wait_for(page, "document.querySelector('.speech-flag .flag').getAttribute('aria-pressed') === 'true'")
    [flag] = [json.loads(row) for row in flags.read_text().splitlines()]
    assert flag["line"] == line and flag["level"] == 1 and flag["learner"] == "I'm stuck." and flag["point"], flag
    assert flag["lesson"].startswith(f"mine-explained/{SECOND}-"), flag["lesson"]  # the learner's own code, made a lesson by Explain
    run.shot("session-hint-flagged")
    page.click(".speech-flag .flag")
    wait_for(page, "document.querySelector('.speech-flag .flag').getAttribute('aria-pressed') === 'false'")
    assert flags.read_text() == ""
    # the drawer has the flag on every line the friend said after the hello; flagged there, it shows under the bubble too
    page.click(".s-tools >> text=Earlier messages")
    page.wait_for_selector(".drawer[open]")
    said = page.evaluate("[...document.querySelectorAll('.log li')].map((li) => [li.className, !!li.querySelector('.flag')])")
    assert said[0] == ["log-friend", False] and all(has == (kind == "log-friend") for kind, has in said[1:]), said
    page.click(".log li:last-child .flag")
    wait_for(page, "document.querySelector('.log li:last-child .flag').getAttribute('aria-pressed') === 'true'")
    run.shot("drawer-flagged")
    page.click(".drawer-head .link")
    wait_for(page, "document.querySelector('.speech-flag .flag').getAttribute('aria-pressed') === 'true'")

    page.click("text=I’m done")
    page.wait_for_selector(".s-ending .btn")
    page.click(".s-ending .btn")
    page.wait_for_selector(".part.spoken")
    page.wait_for_timeout(400)
    turns = page.evaluate("""[...document.querySelectorAll('.part.spoken')].map((li) => ({ verdict: li.dataset.verdict,
        play: !!li.querySelector('.replay-play'), strip: !!li.querySelector('.said-strip'),
        buttons: li.querySelectorAll('button.sentence').length, plain: li.querySelectorAll('span.sentence').length,
        marks: [...li.querySelectorAll('.stuck-mark')].map((m) => m.textContent),
        stuck: [...li.querySelectorAll('.sentence')].map((s) => s.classList.contains('stuck')) }))""")
    assert turns == [
        {"verdict": "fluent", "play": True, "strip": False, "buttons": 2, "plain": 0, "marks": ["2.6 s"], "stuck": [False, True]},
        {"verdict": "hesitant", "play": True, "strip": True, "buttons": 1, "plain": 0, "marks": [], "stuck": [False]}], turns
    assert "And that is all I remember." not in page.inner_text(".parts-block"), "a turn that explained no part is not listed"
    assert "Recording gone" not in page.inner_text(".parts-block")

    # a sentence plays the learner's own recording from where it was said, and lights up while it plays
    sentence = page.locator(".part.spoken >> nth=0").locator("button.sentence >> nth=1")
    sentence.click()
    wait_for(page, "document.querySelectorAll('.part.spoken')[0].querySelectorAll('.sentence')[1].classList.contains('playing')")
    lit = page.evaluate("[...document.querySelectorAll('.part.spoken')[0].querySelectorAll('.sentence')].map((s) => s.classList.contains('playing'))")
    assert lit == [False, True], f"playing from the second sentence lit {lit}"
    assert page.get_attribute(".part.spoken >> nth=0 >> .replay-play", "aria-pressed") == "true"
    page.locator(".part.spoken").first.scroll_into_view_if_needed()
    run.shot("summary-replay-playing")
    wait_for(page, "document.querySelectorAll('.sentence.playing').length === 0")  # it ends with the recording
    page.click(".part.spoken >> nth=1 >> .replay-play")  # without word times the whole turn plays
    wait_for(page, "document.querySelectorAll('.part.spoken')[1].querySelector('.sentence').classList.contains('playing')")
    page.click(".part.spoken >> nth=1 >> .replay-play")  # and the same button stops it
    wait_for(page, "document.querySelectorAll('.sentence.playing').length === 0")
    assert page.get_attribute(".part.spoken >> nth=1 >> .replay-play", "aria-pressed") == "false"

    # the hint that was flagged is flagged here too; a press takes the flag back, on the server as well
    hints = page.evaluate("[...document.querySelectorAll('.hints-list li')].map((li) => [li.querySelector('.hints-line').textContent, li.querySelector('.flag').getAttribute('aria-pressed'), li.querySelectorAll('.steps .used').length])")
    assert hints == [[line, "true", 1]], hints
    assert len(flags.read_text().splitlines()) == 1
    inside = page.evaluate("""() => [...document.querySelectorAll('.parts-block *, .hints-got *')].every((e) => { const r = e.getBoundingClientRect();
        return r.width === 0 || (r.left >= 0 && r.right <= innerWidth); })""")
    assert inside, "the replay or the hints leave the screen"
    run.shot("summary-replay-full", full=True)
    page.click(".hints-list .flag")
    wait_for(page, "document.querySelector('.hints-list .flag').getAttribute('aria-pressed') === 'false'")
    assert flags.read_text() == ""
    page.click(".hints-list .flag")
    wait_for(page, "document.querySelector('.hints-list .flag').getAttribute('aria-pressed') === 'true'")

    # the recordings went to the speech service and nowhere else, and nothing of them is on disk
    assert len(heard) == 2 and all(len(body) > 1200 for body in heard) and set(posts) == {"/transcribe"}, posts
    audio = [p.name for p in (root / "state").rglob("*") if p.suffix in (".webm", ".ogg", ".mp4", ".wav", ".m4a") and "audio" not in p.parts]
    assert not audio, audio
    stored = json.loads(next((root / "state" / "sessions").glob(page.url.split("/")[-1] + ".json")).read_text())
    kept = next(e for e in stored["log"] if e["who"] == "you")["delivery"]  # the word times became timings; the words' times are not kept
    assert set(kept) == {"speaking_ms", "voiced_ms", "words", "pace_wpm", "pauses", "fillers"} and len(kept["pauses"]) == 1, kept
    assert abs(kept["pauses"][0]["start_ms"] + kept["pauses"][0]["length_ms"] - (second_start - 0.4) * 1000) < 50, kept

    # after a reload the recording is gone: the same sentences as text, the flag as it was left
    page.reload()
    page.wait_for_selector(".part.spoken")
    assert page.locator(".parts-block button").count() == 0 and page.locator(".parts-block span.sentence").count() == 3
    assert "Recording gone" in page.inner_text(".parts-block") and page.locator(".parts-block .stuck-mark").count() == 0
    assert page.get_attribute(".hints-list .flag", "aria-pressed") == "true"
    page.locator(".part.spoken").first.scroll_into_view_if_needed()
    run.shot("summary-replay-after-reload")
    page.unroute("**/api/v1/transcribe*")

    # alignSentences in replay.js: a pure function
    found = page.evaluate("""async () => {
      const { alignSentences, sentences } = await import('./replay.js');
      const w = (word, start, end) => ({ word, start, end });
      const words = [w('It', 0.5, 0.6), w('cools.', 0.7, 1.0), w('Then', 3.5, 3.7), w('it', 3.8, 3.9), w('steeps!', 4.0, 4.4)];
      return {
        cut: sentences('One. Two?  Three… four'),
        none: alignSentences('It cools. Then it steeps!', null),
        exact: alignSentences('It cools. Then it steeps!', words),
        fewer: alignSentences('It cools down now. Then it steeps!', words),  // more words written than timed: placed by share
        empty: alignSentences('', words),
      };
    }""")
    assert found["cut"] == ["One.", "Two?", "Three…", "four"], found["cut"]
    assert found["none"] == [{"text": "It cools.", "start": None, "end": None, "pause_ms": 0}, {"text": "Then it steeps!", "start": None, "end": None, "pause_ms": 0}]
    assert found["exact"] == [{"text": "It cools.", "start": 0.5, "end": 1.0, "pause_ms": 100}, {"text": "Then it steeps!", "start": 3.5, "end": 4.4, "pause_ms": 2500}], found["exact"]
    assert [(s["start"], s["end"]) for s in found["fewer"]] == [(0.5, 3.7), (3.8, 4.4)] and found["empty"] == [], found["fewer"]


def hesitant_card(run: Run, base: str, root: Path) -> None:
    """A card for a part that was explained hesitantly says so on its back."""
    page = run.page
    cards_file = root / "state" / "cards.json"
    cards = json.loads(cards_file.read_text())
    card = {**cards[0], "id": cards[0]["lesson"] + "#p-hesitant", "status": "clear", "hesitant": True, "due": time.time() - 3600,
            "front": "Explain: Step size", "back": "you take small steps downhill so you do not jump over the lowest point", "history": []}
    cards_file.write_text(json.dumps([card] + [{**c, "due": time.time() + 86400} for c in cards]))
    page.goto(base + "/#cards")
    page.wait_for_selector(".card-front")
    page.click("text=Show what I said")
    page.wait_for_timeout(400)
    assert "You explained it, but hesitantly. What you said:" in page.inner_text(".card-back")
    run.shot("card-back-hesitant")
    cards_file.write_text(json.dumps(cards))


def friend_clips(run: "Run", base: str) -> None:
    """Thinking clips take turns for as long as the friend thinks and stop when the mood changes; a talking clip
    plays for as long as the voice does."""
    page = run.page
    page.goto(base + "/#home")
    page.evaluate("""async () => {
      const { createFriend } = await import('./friend.js');
      const friend = createFriend('mia');
      friend.el.style.width = '180px';
      document.body.append(friend.el);
      window.testFriend = friend;
      friend.setMood('thinking');
    }""")
    on = "[...document.querySelectorAll('body > .friend video.on')].map((v) => v.getAttribute('src')).join()"
    wait_for(page, on + " === 'assets/mia/thinking.mp4'")
    wait_for(page, on + " === 'assets/mia/thinking2.mp4'", timeout=15)  # a long wait: the second clip takes over
    page.evaluate("() => window.testFriend.setMood('listening')")  # the answer came in the middle of a clip
    wait_for(page, on + " === ''", timeout=2)
    page.evaluate("() => window.testFriend.setMood('thinking')")
    wait_for(page, on + ".startsWith('assets/mia/thinking')")
    page.evaluate("""() => {
      const rate = 8000, seconds = 9, n = rate * seconds, bytes = new DataView(new ArrayBuffer(44 + n));
      const text = (at, word) => [...word].forEach((c, i) => bytes.setUint8(at + i, c.charCodeAt(0)));
      text(0, 'RIFF'); bytes.setUint32(4, 36 + n, true); text(8, 'WAVEfmt '); bytes.setUint32(16, 16, true);
      bytes.setUint16(20, 1, true); bytes.setUint16(22, 1, true); bytes.setUint32(24, rate, true); bytes.setUint32(28, rate, true);
      bytes.setUint16(32, 1, true); bytes.setUint16(34, 8, true); text(36, 'data'); bytes.setUint32(40, n, true);
      for (let i = 0; i < n; i += 1) bytes.setUint8(44 + i, 128 + 60 * Math.sin(i / 6));
      window.testFriend.setMood('curious');
      window.testFriend.say(new Blob([bytes], { type: 'audio/wav' }), 'curious');
    }""")
    wait_for(page, on + ".startsWith('assets/mia/talk-curious')")
    first = page.evaluate(on)
    run.shot("friend-talking-clip")
    # the voice is longer than one clip: a different talking clip follows, not the same one again
    wait_for(page, on + ".startsWith('assets/mia/talk-curious') && " + on + " !== " + json.dumps(first), timeout=12)
    wait_for(page, on + " === ''", timeout=18)  # the voice has ended: back to the sprite
    page.evaluate("() => { window.testFriend.destroy(); window.testFriend.el.remove(); }")


def blended(run: "Run", selector: str, name: str = "") -> None:
    """The friend's white ground must blend into the page. Pixels of a screenshot at the left and right edge
    of the friend's box, where the picture is mostly ground, are compared with the page's background colour:
    none may be white, and one at least must have the page's colour. White there means that a parent of the
    friend became a layer of its own. A point that lies under another part of the page, such as the speech
    bubble, is left out; a point on the friend's hair or sleeve is neither white nor the page. With `name` the screenshot
    is kept: it shows a moment that would be over before `Run.shot` has waited for the page to settle."""
    page = run.page
    png = page.screenshot()
    if name:
        run.n += 1
        (run.out / f"{run.size}-{run.n:02d}-{name}.png").write_bytes(png)
    found = page.evaluate("""async ([q, png]) => {
      const f = document.querySelector(q).getBoundingClientRect(), c = document.querySelector(q).parentElement.getBoundingClientRect();
      const r = { left: Math.max(f.left, c.left), right: Math.min(f.right, c.right), top: Math.max(f.top, c.top) };  // the part not cut off
      r.height = Math.min(f.bottom, c.bottom) - r.top;
      const img = new Image();
      img.src = 'data:image/png;base64,' + png;
      await img.decode();
      const canvas = document.createElement('canvas');
      canvas.width = img.width;
      canvas.height = img.height;
      const paint = canvas.getContext('2d');
      paint.drawImage(img, 0, 0);
      const ratio = img.width / innerWidth;
      const at = (x, y) => [...paint.getImageData(Math.round(x * ratio), Math.round(y * ratio), 1, 1).data].slice(0, 3);
      const open = (x, y) => document.elementFromPoint(x, y)?.matches('html, body, main, .session, .s-friend, .duo-friend, .code-friend, .pick-one');
      const box = document.querySelector(q).parentElement, w = r.right - r.left;
      // a round portrait: the corners of its box are outside the circle, so look just inside its rim
      const round = parseFloat(getComputedStyle(box).borderTopLeftRadius) >= box.clientWidth / 2 - 1;
      const points = round ? [[r.left + w * 0.12, r.top + r.height * 0.5], [r.right - w * 0.12, r.top + r.height * 0.5]]
        : [0.04, 0.3].flatMap((share) => [[r.left + 4, r.top + r.height * share], [r.right - 4, r.top + r.height * share]]);
      // the ground the friend stands on: the page, or the card the friend is in
      let under = document.querySelector(q).parentElement;
      while (under && under !== document.body && /rgba\\(.*, 0\\)|transparent/.test(getComputedStyle(under).backgroundColor)) under = under.parentElement;
      return { page: getComputedStyle(under || document.body).backgroundColor.match(/\\d+/g).map(Number), ground: points.filter(([x, y]) => open(x, y)).map(([x, y]) => at(x, y)) };
    }""", [selector, base64.b64encode(png).decode()])
    # the friend stands in a lit card in their own light: light behind the white of the sprite, never the dark
    # hall (the sprite would turn dark) and never a plain white box (the blending is off)
    assert found["ground"], f"{run.size}: no point of {selector} shows its ground"
    dark = [colour for colour in found["ground"] if min(colour) < 120]
    assert not dark, f"{run.size}: the ground of {selector} is {dark}: the friend stands in the dark"
    assert not all(min(colour) >= 253 for colour in found["ground"]), f"{run.size}: the ground of {selector} is {found['ground']}: a white box"
    print(f"{run.size}: the ground of {selector} is {found['ground']}, the page {found['page']}")


COUNT_AUDIO_CONTEXTS = """window.madeContexts = 0;
window.AudioContext = class extends window.AudioContext { constructor(...args) { super(...args); window.madeContexts += 1; } };"""
SPEAK_AND_PAUSE = [(0.4, False), (2.0, True), (1.5, False), (2.0, True), (1.5, False), (2.0, True), (2.5, False)]  # seconds


def sounds_and_reactions(browser, base: str, out: Path, size: str, viewport: dict, clips: "Clips", errors: list[str]) -> None:
    """Cue sounds, the room tone, the friend's listening reactions and the speaking mark. Headless Chromium
    has no loudspeaker, so nothing here is heard: the checks read what the page scheduled and showed.
    Console errors go to `errors`, also when a check fails."""
    context = browser.new_context(viewport=viewport, device_scale_factor=2 if size == "phone" else 1)
    page = context.new_page()
    if clips.ffmpeg and not page.evaluate("document.createElement('video').canPlayType('video/mp4; codecs=\"avc1.42E01E\"')"):
        context.route("**/assets/**/*.mp4", clips.handle)
    run = Run(page, out, size + "-sounds", base)
    run.errors = errors
    page.add_init_script(COUNT_AUDIO_CONTEXTS)
    page.add_init_script(FAKE_MICROPHONE.replace(json.dumps(SOUND_AND_SILENCE), json.dumps(SPEAK_AND_PAUSE)))
    state = lambda: page.evaluate("import('./sounds.js').then((m) => m.soundState())")  # noqa: E731
    call = lambda name: page.evaluate(  # noqa: E731
        """name => import('./sounds.js').then((m) => ({ chime: m.chime, endPhrase: m.endPhrase,
      voiceOn: () => m.voicePlays(true), voiceOff: () => m.voicePlays(false), roomOn: () => m.roomTone(true), roomOff: () => m.roomTone(false) })[name]())""", name)

    # the setting: cues by default, reactions on; labels of three words at most
    page.goto(base + "/#settings")
    page.wait_for_selector(".settings .seg")
    pressed = lambda: page.evaluate("[...document.querySelectorAll('.settings section:last-child .seg button[aria-pressed=true]')].map((b) => b.textContent)")  # noqa: E731
    assert pressed() == ["Cues"] and page.is_checked("#reactions")
    labels = page.evaluate("[...document.querySelectorAll('.settings section:last-child :is(h2, button, label)')].map((e) => e.textContent)")
    assert labels == ["Sounds", "Off", "Cues", "Cues + room", "Listening reactions"] and all(len(text.replace("+", "").split()) <= 3 for text in labels), labels

    # before the first press or key nothing can sound: no audio context is made, whatever is asked for
    assert [call("chime"), call("endPhrase"), call("roomOn")] == [False, False, None]
    assert state() == {"mode": "cues", "touched": False, "context": False, "room": False, "voices": 0, "roomLevel": 0,
                       "files": [], "roomFromFile": False}
    assert page.evaluate("window.madeContexts") == 0, "an audio context was made before any press"

    # a press on the setting: the context is made, the chime plays as a preview, and "room" starts the room tone
    page.click(".settings section:last-child .seg button >> nth=2")
    now = state()
    assert now["touched"] and now["context"] and now["mode"] == "room" and now["room"] and 0 < now["roomLevel"] <= 0.05, now
    assert page.evaluate("window.madeContexts") == 1
    assert pressed() == ["Cues + room"] and page.evaluate("localStorage.getItem('ducklet.sounds')") == "room"
    page.wait_for_timeout(700)  # the preview chime rings out
    assert call("chime") is True and call("chime") is False, "a second chime over the first"
    assert call("endPhrase") is True, "the end phrase takes the place of a chime"
    page.wait_for_timeout(1300)

    # the friend's voice comes first: no cue over it, the room tone drops, and an end phrase waits for it
    call("voiceOn")
    under = state()
    assert under["voices"] == 1 and under["roomLevel"] < now["roomLevel"] / 2, under
    assert [call("chime"), call("endPhrase")] == [False, False]
    call("voiceOff")
    assert state()["roomLevel"] == now["roomLevel"] and call("chime") is False, "the waiting end phrase played when the voice ended"
    call("roomOff")
    assert state()["roomLevel"] == 0
    page.wait_for_timeout(1300)
    page.click(".settings section:last-child .seg button >> nth=0")
    assert call("chime") is False and state()["mode"] == "off"
    assert page.evaluate("window.madeContexts") == 1, "one audio context for all cues"

    # both settings are kept by the browser
    page.click(".settings section:last-child .seg button >> nth=2")
    page.uncheck("#reactions")
    page.reload()
    page.wait_for_selector(".settings .seg")
    assert pressed() == ["Cues + room"] and not page.is_checked("#reactions")
    assert state()["mode"] == "room" and page.evaluate("import('./reactions.js').then((m) => m.reactionsOn())") is False
    page.locator(".settings section:last-child").scroll_into_view_if_needed()
    run.shot("settings-sounds")
    page.check("#reactions")
    page.click(".settings section:last-child .seg button >> nth=1")

    # when the friend would react, on rows of loudness readings: a pure function, no microphone
    found = page.evaluate("""async () => {
      const { reactionTimes, PAUSE_MS, SPEECH_MS, GAP_MS } = await import('./reactions.js');
      const row = (...parts) => parts.flatMap(([frames, level]) => Array(frames).fill(level));
      const S = 0.2, Q = 0.001;  // speech and room noise, 50 ms a frame
      return {
        numbers: [PAUSE_MS, SPEECH_MS, GAP_MS],
        empty: reactionTimes([]), missing: reactionTimes(null), silence: reactionTimes(row([200, Q])),
        noPause: reactionTimes(row([120, S])),
        one: reactionTimes(row([40, S], [40, Q])),                      // 2 s of speech, then the pause
        once: reactionTimes(row([40, S], [200, Q])),                    // one reaction for a long silence
        wordGaps: reactionTimes(row([20, S], [5, Q], [20, S], [5, Q], [20, S])),
        tooLittle: reactionTimes(row([10, S], [40, Q])),                // half a second of speech is not a thought
        gap: reactionTimes(row(...Array(4).fill([[40, S], [20, Q]]).flat())),   // a pause every 3 s: every other one
        late: reactionTimes(row([40, S], [20, Q], [40, S], [100, Q])),  // the gap runs out deep in a silence: nothing
        click: reactionTimes(row([1, S], [40, Q], [40, S], [1, Q], [1, S], [40, Q])),
        quietMic: reactionTimes(row([40, 0.02], [40, 0.0005])),
        junk: reactionTimes([NaN, -1, undefined, 'x', ...row([40, S], [40, Q])]),
        frame: reactionTimes(row([20, S], [20, Q]), 100),
      };
    }""")
    want = {"numbers": [550, 1200, 6000], "empty": [], "missing": [], "silence": [], "noPause": [], "one": [2550], "once": [2550],
            "wordGaps": [], "tooLittle": [], "gap": [2550, 8550], "late": [2550], "click": [4650], "quietMic": [2550],
            "junk": [2750], "frame": [2600]}
    wrong = {name: (found[name], want[name]) for name in want if found[name] != want[name]}
    assert not wrong, f"reactionTimes: {wrong}"
    gaps = [b - a for a, b in zip(found["gap"], found["gap"][1:])]
    assert all(gap >= found["numbers"][2] for gap in gaps), gaps

    # a line is voiced one sentence at a time; a piece too short to sound right alone stays with the next
    cut = page.evaluate("""async () => {
      const { sentences } = await import('./session.js');
      return [sentences('Oh. Wait, so who decides which ones sit out? Is it random every step?'),
              sentences('那下一步呢？如果同一批神经元一直关着，它们是不是就学不到东西了？'),
              sentences('Hi!'), sentences(''), sentences('No full stop here')];
    }""")
    assert cut == [["Oh. Wait, so who decides which ones sit out?", "Is it random every step?"],
                   ["那下一步呢？", "如果同一批神经元一直关着，它们是不是就学不到东西了？"], ["Hi!"], [], ["No full stop here"]], cut

    # a session with a voice: the mark beside the friend follows the voice, and the friend's ground stays blended
    def can_talk(route):
        body = route.fetch().json()
        body["can_talk"] = True
        route.fulfill(json=body)

    spoken: list[str] = []

    def voice(route):
        if "#code/" not in page.url:  # the code screen's lines come before the session
            spoken.append(route.request.post_data_json["text"])
        route.fulfill(body=tone_wav(4.0), content_type="audio/wav")

    page.route("**/api/v1/settings", can_talk)
    page.route("**/api/v1/lessons", can_talk)
    page.route("**/api/v1/speak", voice)
    page.route("**/api/v1/transcribe*", lambda route: route.fulfill(json={"text": "Something said out loud."}))
    page.goto(base + "/#home")
    page.reload()
    page.wait_for_selector(".lesson")
    explain(run, MAIN)
    page.wait_for_selector(".session .mic:not([hidden])")
    mark = "document.querySelector('.s-friend .voice-mark')"
    assert page.evaluate(f"{mark}.parentElement.className + ' ' + {mark}.previousElementSibling.className + ' ' + !!{mark}.querySelector('img, video')") == "s-friend friend false"
    page.locator(".s-friend .friend").scroll_into_view_if_needed()  # on a phone the code comes first and the friend is further down
    wait_for(page, f"!{mark}.hidden && Number({mark}.style.getPropertyValue('--v')) > 0.05")
    blended(run, ".s-friend .friend", "session-speaking-mark")
    levels = []
    for _ in range(12):
        levels.append(page.evaluate(f"Number({mark}.style.getPropertyValue('--v'))"))
        page.wait_for_timeout(120)
    assert max(levels) - min(levels) > 0.1, f"the mark does not follow the voice: {levels}"  # the stand-in voice beeps and pauses
    # the hello, one request per sentence: wait for the last one to be said
    hello = page.evaluate("import('./session.js').then((m) => m.sentences(document.querySelector('.speech-text').textContent).length)")
    end = time.time() + 20
    while len(spoken) < hello and time.time() < end:
        page.wait_for_timeout(100)
    # the last sentence was asked for while the one before played: done once the mark stays hidden for 1.5 s
    quiet, end = 0, time.time() + 20
    while quiet < 15 and time.time() < end:
        quiet = quiet + 1 if page.evaluate(f"{mark}.hidden") else 0
        page.wait_for_timeout(100)
    assert quiet >= 15, "the hello never ended"
    assert len(spoken) == hello and " ".join(spoken) == page.inner_text(".speech-text"), spoken

    # holding the talk button over 2 s of speech, a pause, speech, a pause, speech, a pause: the friend reacts to
    # the first pause and the third, never to the second (the gap), and asks once for its three tiny sounds
    page.evaluate(f"""() => {{ window.reacted = [];
      new MutationObserver(() => {{ if ({mark}.dataset.heard) window.reacted.push(Math.round(performance.now() - window.held)); }})
        .observe({mark}, {{ attributes: true, attributeFilter: ['data-heard'] }}); }}""")

    def hold() -> None:
        page.evaluate("() => { window.held = performance.now(); }")
        page.dispatch_event(".mic", "pointerdown")
        page.wait_for_selector(".mic.recording")

    def release() -> None:
        page.dispatch_event(".mic", "pointerup")
        wait_for(page, "document.querySelector('.say-box').value !== '' && !document.querySelector('.mic').matches('.recording, .working')")

    hold()
    wait_for(page, f"!{mark}.hidden && {mark}.dataset.heard === '1'", timeout=6)
    blended(run, ".s-friend .friend", "session-reaction")
    if clips.ffmpeg:  # the pose: the listen clip, unless a resting clip was already moving the friend
        wait_for(page, "!!document.querySelector('.s-friend video.on')", timeout=8)
    wait_for(page, "window.reacted.length >= 2", timeout=12)
    page.wait_for_timeout(1500)
    release()
    reacted = page.evaluate("window.reacted")
    assert len(reacted) == 2 and reacted[1] - reacted[0] >= 6000, f"reactions at {reacted} ms"
    assert sorted(spoken[hello:]) == ["Mm-hm.", "Mm.", "Oh?"], spoken
    hold()
    wait_for(page, "window.reacted.length === 3", timeout=6)
    release()
    assert len(spoken) == hello + 3, "the tiny sounds are asked for once"

    # never while the friend speaks; and with reactions turned off, none
    said = page.evaluate("""async () => {
      const { createFriend } = await import('./friend.js');
      const friend = createFriend('mia');
      document.body.append(friend.el);
      const free = friend.react();
      const done = friend.say(await (await fetch('api/v1/speak', { method: 'POST', body: '{"text": "x"}' })).blob());
      const during = [friend.speaking(), friend.react()];
      await done;
      const after = [friend.speaking(), friend.react()];
      friend.destroy();
      friend.el.remove();
      return [free, during, after];
    }""")
    assert said == [True, [True, False], [False, True]], said
    page.evaluate("import('./reactions.js').then((m) => m.setReactions(false))")
    hold()
    page.wait_for_timeout(3800)
    release()
    assert len(page.evaluate("window.reacted")) == 3, "a reaction with reactions turned off"
    assert page.evaluate("localStorage.getItem('ducklet.reactions')") == "0"
    context.close()

    # reduced motion: the mark is shown still, and the reaction moves nothing
    calm = browser.new_context(viewport=viewport, reduced_motion="reduce")
    page = calm.new_page()
    run = Run(page, out, size + "-sounds-calm")
    run.errors = errors
    page.goto(base + "/#settings")
    page.wait_for_selector(".settings .seg")
    still = page.evaluate("""async () => {
      const { voiceMark } = await import('./reactions.js');
      const { createFriend } = await import('./friend.js');
      const mark = voiceMark(), friend = createFriend('mia');
      document.body.append(friend.el, mark.el);
      mark.level(0.5);
      const speaking = [mark.el.hidden, mark.el.style.getPropertyValue('--v'), getComputedStyle(mark.el.firstChild).transitionDuration];
      mark.level(null);
      const reacted = friend.react();
      mark.heard();
      const heard = [mark.el.hidden, getComputedStyle(mark.el.firstChild).animationName, friend.el.querySelectorAll('video').length];
      friend.destroy();
      friend.el.remove();
      mark.el.remove();
      return [speaking, reacted, heard];
    }""")
    assert still == [[False, "", "0s"], True, [False, "none", 0]], still
    calm.close()

    # sound files (scripts/make_sounds.py): stand-ins are served for them. A file that decodes is played, one that
    # does not is left out and its sound is made by the page, and the rules above hold for both
    def tone(seconds: float, noise: bool) -> bytes:
        rate, frames = 22050, int(22050 * seconds)
        samples = [(((n * 7919) % 2000) / 1000 - 1) * 0.3 if noise else 0.5 * math.sin(2 * math.pi * 880 * n / rate) for n in range(frames)]
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(struct.pack(f"<{frames}h", *(int(v * 32767) for v in samples)))
        return buf.getvalue()
    served = {"sounds.json": (b'["chime", "end", "room", "other"]', "application/json"), "chime.mp3": (tone(0.4, False), "audio/wav"),
              "end.mp3": (b"not a sound", "audio/mpeg"), "room.mp3": (tone(1.0, True), "audio/wav")}
    asked: list[str] = []

    def stand_in(route):
        name = route.request.url.rsplit("/", 1)[-1]
        asked.append(name)
        body, ctype = served.get(name, (b"", "text/plain"))
        route.fulfill(status=200 if name in served else 404, body=body, content_type=ctype)

    filed = browser.new_context(viewport=viewport)
    filed.route("**/assets/sounds/*", stand_in)
    page = filed.new_page()
    run = Run(page, out, size + "-sound-files")
    run.errors = errors
    run.allowed.append("Unable to decode audio data")  # the stand-in that is not a sound
    page.goto(base + "/#settings")
    page.wait_for_selector(".settings .seg")
    call("roomOn")
    assert asked == [], "a sound file was asked for before any press"
    page.click(".settings section:last-child .seg button >> nth=2")
    for _ in range(50):  # wait_for_function takes a promise as true at once, so ask until the files are in
        if state()["roomFromFile"]:
            break
        page.wait_for_timeout(100)
    now = state()
    assert now["files"] == ["chime", "room"] and 0 < now["roomLevel"] <= 0.05, now
    assert sorted(asked) == ["chime.mp3", "end.mp3", "room.mp3", "sounds.json"], asked  # never a name off the list
    page.wait_for_timeout(700)
    assert call("chime") is True and call("chime") is False, "a second chime over the first, from its file"
    assert call("endPhrase") is True, "the end phrase made by the page, in place of a file that does not decode"
    page.wait_for_timeout(1300)
    call("voiceOn")
    assert call("chime") is False and state()["roomLevel"] < now["roomLevel"] / 2
    call("voiceOff")
    call("roomOff")
    assert state()["roomLevel"] == 0
    filed.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    out = args.out or Path(tempfile.mkdtemp(prefix="ducklet-ui-"))
    out.mkdir(parents=True, exist_ok=True)
    rubric = RUBRICS[MAIN]
    title, problem, code, _ = LESSONS[(SET[MAIN], MAIN)]
    lesson_text = lesson_file(title, problem, code)
    failures: list[str] = []

    with sync_playwright() as p, tempfile.TemporaryDirectory(prefix="ducklet-ui-") as tmp:
        browser = p.chromium.launch(headless=True, args=["--autoplay-policy=no-user-gesture-required"])
        clips = Clips(Path(tmp))
        for size, (width, height) in SIZES.items():
            root = Path(tmp) / size
            root.mkdir()
            server = Server(root)
            context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if size == "phone" else 1,
                                          has_touch=size == "phone", is_mobile=size == "phone")
            page = context.new_page()
            if clips.ffmpeg and not page.evaluate("document.createElement('video').canPlayType('video/mp4; codecs=\"avc1.42E01E\"')"):
                context.route("**/assets/**/*.mp4", clips.handle)
            run = Run(page, out, size, server.url)
            try:
                drive(run, server.url, rubric, lesson_text, root, extras=True)
                help_follows(run, server.url)
                talking(run, server.url, rubric)
                pause_detection(run, server.url)
                spoken_summary(run, server.url)
                replay_and_flag(run, server.url, root)
                hesitant_card(run, server.url, root)
                if clips.ffmpeg:
                    friend_clips(run, server.url)

                # reduced motion: no clips, no floating
                calm = browser.new_context(viewport={"width": width, "height": height}, reduced_motion="reduce")
                calm_page = calm.new_page()
                calm_run = Run(calm_page, out, size + "-calm", server.url)
                explain(calm_run, MAIN)
                calm_page.wait_for_selector(".thought .bubble")
                calm_page.wait_for_timeout(800)
                moving = calm_page.evaluate("getComputedStyle(document.querySelector('.thought .bubble')).animationName")
                videos = calm_page.evaluate("document.querySelectorAll('.friend video').length")
                assert moving == "none" and videos == 0, f"reduced motion: animation {moving}, {videos} clips"
                calm_run.shot("session")
                # every point explained: the friend wraps up and offers the summary
                first = RUBRICS[SHORT]
                explain(calm_run, SHORT)
                calm_page.wait_for_selector(".session .say-box")
                for point in first["points"]:
                    if calm_page.is_visible(".s-ending"):
                        break
                    calm_run.say(own_words(point))
                calm_page.wait_for_selector(".s-ending .btn")
                # no voice: the last line stays a moment, then the recap takes its place as text
                wait_for(calm_page, "document.querySelector('.speech-text').textContent.startsWith('You explained ')")
                recap = calm_page.inner_text(".speech-text")
                assert " on your own. " in recap and len(recap.split(". ")) == 2, recap
                calm_run.shot("session-wrapped")
                calm_page.click(".s-ending .btn")
                calm_page.wait_for_selector(".parts")
                calm_run.shot("summary-all-clear")
                failures += [f"{size} (reduced motion): {e}" for e in calm_run.errors]
                calm.close()
                heard: list[str] = []
                try:
                    sounds_and_reactions(browser, server.url, out, size, {"width": width, "height": height}, clips, heard)
                finally:
                    failures += [f"{size} (sounds): {e}" for e in heard]
                said_aloud(run, server.url, rubric)
            except Exception as exc:  # noqa: BLE001 - keep a picture of where it stopped
                page.screenshot(path=str(out / f"{size}-failed.png"))
                where = traceback.extract_tb(exc.__traceback__)[-1]
                failures.append(f"{size}: {type(exc).__name__}: {exc} (line {where.lineno}: {where.line})")
            failures += [f"{size}: {e}" for e in run.errors]
            context.close()
            server.stop()
        browser.close()

    print(f"Screenshots: {out}")
    for failure in failures:
        print("FAILED", failure)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
