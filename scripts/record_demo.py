"""Records the sessions the demo site replays (docs/demo), one per friend, on the real app.

    python scripts/record_demo.py --all --claude            # the five friends
    python scripts/record_demo.py --friend leo --claude     # one friend again

It starts its own server in a temporary folder with the sample problems, then a headless browser works the
Digit sum problem the way a learner would: by hand, a plan with a mistake that the friend acts out, code with a
bug, a guess, questions until the friend says how to repair the line, the trace, and why it works. The same service
writes the learner's answers in Explain. Every answer of the server and every step of the learner is written to
docs/demo/recordings/<friend>.json, and each line of the friend in their voice to docs/demo/audio/<friend>/.
The friends speak in their ElevenLabs voices: the recording takes the voices that scripts/design_voices.py made
from the app's own state folder (`.ducklet/elevenlabs_voices.json`, or --voices) and fails without all five.
Their words come from Gemini or Claude with the key in the environment (GEMINI_API_KEY, or ANTHROPIC_API_KEY with
--claude, or the claude program with --claude claude-cli), or from an OpenAI-compatible service given with --ai-url and --ai-model. Needs an ElevenLabs key in the
environment (or .env), Playwright with Chromium, and ffmpeg. Keys are never written to the recordings.

    python scripts/record_demo.py --all --dry-run  # what would be recorded and voiced; sends nothing

A session costs model calls and speech. One that went wrong is not started again by itself: --attempts allows it.
A recording voices all its lines anew; --fill voices only the lines without a clip.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1", "playwright==1.65.2"]
# ///

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import evalkit
from pagekit import ROOT, SOUND_BEFORE_A_PRESS, AppServer, Client, Clips, open_browser, playwright

if TYPE_CHECKING:
    from playwright.sync_api import Page, Request, Response  # pyright: ignore[reportMissingImports]

sys.path.insert(0, str(ROOT / "src"))

from ducklet.config import load_settings  # noqa: E402
from ducklet.llm import AnyModel, make_model  # noqa: E402

OUT = ROOT / "docs" / "demo"
FRIENDS = ("leo", "rin", "kai", "roxy", "mia")
START = "def digit_sum(n):\n    total = 0\n    return total"
BUG = (
    "def digit_sum(n):\n    total = 0\n    while n > 0:\n        total += n % 10\n        n = n / 10\n    return total"
)
OTHER_WAY = BUG.replace("total += n % 10", "total = total + n % 10")  # a change that does not touch what is wrong
FIXED = OTHER_WAY.replace("n = n / 10", "n = n // 10")
# The learner works the same problem with every friend and makes the same mistakes, in their own words each time: a plan
# that adds the whole number, code that divides with a single slash, a guess of 47. Then they ask until the friend has
# pointed at the line and said how to repair it, repair it, and say why the program works.
SAYS = {
    "leo": {
        "plan1": "Start a total at zero. While the number is above zero, add the number to the total and divide it by ten. Then return the total.",
        "plan2": "Start a total at zero. While the number is above zero, add the last digit, the number mod ten, to the total, then drop the last digit with floor division by ten. Then return the total.",
        "asks": ["Which line goes wrong?", "I'm still stuck. How do I repair it?"],
        "predict": ["472", "13"],
        "explain": "n % 10 is the remainder after dividing by ten, so it is the last digit, and I add it to total. n // 10 drops that digit, so n gets shorter until it is 0.",
    },
    "rin": {
        "plan1": "Set total to zero. Keep going while the number is bigger than zero: add the number to total, then divide the number by ten. Return total.",
        "plan2": "Set total to zero. Keep going while the number is bigger than zero: add the number mod ten, which is its last digit, to total, then floor divide the number by ten to drop that digit. Return total.",
        "asks": ["Which line makes the decimals?", "I still don't get it. How do I repair that line?"],
        "predict": ["472, I think", "13"],
        "explain": "The mod ten is the remainder after dividing by ten. That is always the last digit, so I add it to total. Floor division by ten drops that digit, so n gets shorter until it is 0.",
    },
    "kai": {
        "plan1": "Total starts at zero. As long as the number is more than zero, add it to the total and divide it by ten. At the end give back the total.",
        "plan2": "Total starts at zero. As long as the number is more than zero, add its last digit, number mod ten, to the total, and cut that digit off with floor division by ten. At the end give back the total.",
        "asks": ["Which line goes wrong?", "I'm still stuck. How do I repair it?"],
        "predict": ["total is 472", "13"],
        "explain": "Mod ten is what is left after dividing by ten, so it is the last digit, and that goes into total. Floor dividing by ten chops that digit off, so n gets shorter until it is 0.",
    },
    "roxy": {
        "plan1": "Make a total of zero. While the number is over zero, add the number to the total and divide the number by ten. Return the total.",
        "plan2": "Make a total of zero. While the number is over zero, add the last digit, the number mod ten, to the total, then remove that digit by floor dividing by ten. Return the total.",
        "asks": ["Which line is it?", "I'm stuck. How do I repair it?"],
        "predict": ["472", "13"],
        "explain": "n % 10 is the remainder after dividing by ten. That is the last digit, so it gets added to total. n // 10 removes it, so n gets shorter until it is 0.",
    },
    "mia": {
        "plan1": "Start a total at zero. While the number is above zero, add the number to the total, then divide it by ten. Then return the total.",
        "plan2": "Start a total at zero. While the number is above zero, add the last digit, the number mod ten, to the total, then drop that digit with floor division by ten. Then return the total.",
        "asks": ["Which line makes the decimals?", "I'm still stuck. How do I repair it?"],
        "predict": ["I think total will be 472", "13"],
        "explain": "n % 10 is the remainder after dividing by ten, so it is the last digit, and I add it to total. n // 10 drops that digit, so n gets shorter until it is 0.",
    },
}
# How the learner answers what the friend asks about their program: the questions differ from session to session, so the
# same AI service that speaks for the friend writes these.
LEARNER = """You are a beginner who wrote this Python program and now explains it to a friend:

{program}

Answer the friend's last question about it. If the friend asks what a change to the program would do, run the changed
program from its first line with their number; otherwise run it as it is written, with // and %. Be right, and answer every part of the question: what happens, why, and what
would go wrong otherwise, for just the lines it is about. Work out every number yourself, step by step, before you use it.
Speak in the first person, in plain words, in one to three short sentences, 30 words at most. No greeting, no question
back, no list and no block of code. Return only the JSON object {{"answer": "..."}}."""
MOST_ANSWERS = 12  # as many turns as a session has
SECRET = re.compile(r"key|token|secret|password", re.I)


def clean(value: object) -> object:
    """The answer as recorded: no key, token or secret of any kind, and no path of this machine."""
    if isinstance(value, dict):
        return {k: ("" if SECRET.search(k) and isinstance(v, str) else clean(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, str) and (value.startswith(str(Path.home())) or value.startswith(tempfile.gettempdir())):
        return Path(value).name
    if isinstance(value, str) and re.match(r"https?://(127\.0\.0\.1|localhost)[:/]", value):
        return ""  # a service on the recording machine: nothing for a visitor
    return value


def start(root: Path, voice_ids: Path, claude: str = "") -> AppServer:
    """The app in a temporary folder, with the friends' own ElevenLabs voices (the key stays in the environment)."""
    lessons, state = root / "lessons", root / "state"
    for name in ("samples", "practice"):
        shutil.copytree(ROOT / "lessons" / name, lessons / name)
    state.mkdir()
    shutil.copyfile(voice_ids, state / "elevenlabs_voices.json")
    (state / "voice_settings.json").write_text(json.dumps({"format": 1, "voice_service": "elevenlabs"}))
    env = dict(os.environ, DUCKLET_LLM=claude) if claude else None
    key = "ANTHROPIC_API_KEY" if claude == "anthropic" else ""
    return AppServer(state, lessons=lessons, rules=False, env=env, key_env=key)


def set_up(client: Client, ai: Mapping[str, str] | None, *, words: bool = True) -> None:
    """The AI service for the friend's words, then a check that every friend speaks in their ElevenLabs voice and that
    the services answer, before anything is paid for. Without `words` only the voice is needed."""
    if ai and "url" in ai:
        service = {"provider": "openai", "base_url": ai["url"], "model": ai["model"], "api_key": ""}
        client.call("POST", "/settings", {"ai": service})
    voice = client.call("GET", "/settings").data["voice_settings"]
    ready = voice["voice_service"] == "elevenlabs" and voice["elevenlabs_ready"]
    if not ready or set(voice["elevenlabs_voices"]) != set(FRIENDS):
        raise SystemExit(
            "The friends would not speak in their ElevenLabs voices: set ELEVENLABS_API_KEY and give "
            "the five designed voices (scripts/design_voices.py)."
        )
    for service in ("", "/elevenlabs") if words else ("/elevenlabs",):
        checked = client.call("POST", f"/settings/check{service}").data
        if not checked.get("ok"):
            raise SystemExit(f"Nothing was recorded. {checked.get('error') or 'A service did not answer.'}")


def learner_of(ai: Mapping[str, str] | None, root: Path) -> AnyModel:
    """The same service that speaks for the friend, for what the learner answers."""
    env = dict(os.environ, DUCKLET_STATE=str(root / "learner"))
    if ai and "claude" in ai:
        env["DUCKLET_LLM"] = ai["claude"]
        settings = load_settings(root, env)
        key = os.environ.get("ANTHROPIC_API_KEY", "") if ai["claude"] == "anthropic" else ""
        return make_model(replace(settings, api_key=key))
    if ai:
        env.update(DUCKLET_LLM="openai", DUCKLET_MODEL=ai["model"])
        return make_model(replace(load_settings(root, env), base_url=ai["url"]))
    return make_model(load_settings(root, env))


class Recorder:
    """Drives the page and writes down, in order, what the learner did and what the server answered."""

    def __init__(self, page: Page, friend: str, name: str, learner: AnyModel) -> None:
        self.page, self.friend, self.name, self.learner = page, friend, name, learner
        self.items: list[dict] = []
        self.lines: dict[tuple[str, str], str] = {}  # (friend, text) -> mood
        self.asked: dict[Request, dict[str, Any]] = {}  # a request of the page -> its item in the recording
        self.jobs: dict[str, dict[str, Any]] = {}  # a slow answer is fetched as a job: job -> the item it answers
        self.pending: set[Request] = set()  # what the page has asked and not heard yet
        self.last = time.time()
        self.on = False
        page.on("request", self.request)
        page.on("response", self.answered)
        page.on("requestfinished", self.finished)
        page.on("requestfailed", self.finished)

    def request(self, r: Request) -> None:
        path = r.url.split("/api/v1", 1)[-1] if "/api/v1" in r.url else None
        if path is None or path.startswith("/voice/"):  # a line's audio as it streams: the demo plays its own copy
            return
        self.pending.add(r)
        self.last = time.time()
        body = {}
        if r.method == "POST":
            try:
                body = json.loads(r.post_data or "{}")
            except (ValueError, UnicodeDecodeError):
                body = {}
        if path in ("/speak", "/speak/stream"):
            if body.get("text"):
                self.lines.setdefault((body.get("friend") or self.friend, body["text"]), body.get("mood", ""))
            return
        if path.startswith("/jobs/"):  # the answer to an earlier item, on its way
            if item := self.jobs.get(path.removeprefix("/jobs/")):
                self.asked[r] = item
            return
        if self.on:
            item = {"x": True, "method": r.method, "path": path, "body": clean(body)}
            self.items.append(item)
            self.asked[r] = item  # filled in when the answer comes

    def answered(self, res: Response) -> None:
        """A look at a job that is not ready: the page never reads its body, so the browser never calls it finished."""
        if res.status == 202 and "/api/v1/jobs/" in res.url:
            self.finished(res.request)

    def finished(self, r: Request) -> None:
        if r not in self.pending:
            return
        self.pending.remove(r)
        self.last = time.time()
        item = self.asked.pop(r, None)
        if item is None:
            return
        res = r.response()
        if res and res.status == 202 and "/jobs/" in r.url:
            return
        try:
            data = clean(res.json()) if res else {}
        except Exception:  # noqa: BLE001 - the page dropped it (it looked ahead, then moved on): nothing to replay
            self.items = [one for one in self.items if one is not item]
            return
        if res and res.status == 202 and isinstance(data, dict) and "job" in data:
            self.jobs[str(data["job"])] = item
            return
        item["status"], item["data"] = res.status if res else 0, data

    def waits(self) -> bool:
        """Has the page asked for something it has not heard yet? A slow answer comes as a job, and between two looks
        at a job no request is open."""
        return bool(self.pending) or any(item.get("x") and "status" not in item for item in self.items)

    def settle(self, quiet: float = 4.0, timeout: float = 120) -> None:
        """Until no request has been open or finished for `quiet` seconds: a friend's answer can take a while, and a
        line is voiced only after the move before it (a cheer, a nod) has played."""
        end = time.time() + timeout
        while time.time() < end:
            if not self.waits() and time.time() - self.last >= quiet:
                break
            self.page.wait_for_timeout(200)
        # on the code screen, until the friend's line on show has been asked for in their voice
        line = self.page.locator(".speech-text")
        end = time.time() + 20
        while time.time() < end and line.count() and line.first.is_visible():
            text = line.first.inner_text().strip()
            if not text or any(said.startswith(text[:40]) or text.startswith(said[:40]) for _, said in self.lines):
                return
            self.page.wait_for_timeout(300)

    def fill(self, sel: str, value: str) -> None:
        box = self.page.locator(sel).first
        box.wait_for(timeout=60000)
        box.fill(value)
        self.items.append({"act": "fill", "sel": sel, "value": value})
        self.page.wait_for_timeout(300)

    def click(self, text: str, sel: str = "button", settle: bool = True) -> None:
        button = (self.page.locator(sel, has_text=text) if text else self.page.locator(sel)).first
        try:
            button.wait_for(timeout=60000)
        except Exception as exc:
            shot = Path(tempfile.gettempdir()) / f"record-demo-{self.friend}.png"
            self.page.screenshot(path=shot)
            raise SystemExit(f"{self.friend}: no {text or sel!r} to press. The page as it was: {shot}") from exc
        self.items.append({"act": "click", "sel": sel, **({"text": text} if text else {})})
        button.click()
        if settle:
            self.settle()

    def visible(self, sel: str) -> bool:
        box = self.page.locator(sel)
        return box.count() > 0 and box.first.is_visible()


def record(friend: str, keep: Path, voice_ids: Path, ai: dict[str, str] | None) -> dict[str, Any]:
    playwright()  # said before anything is started
    with tempfile.TemporaryDirectory() as tmp:
        server = start(Path(tmp), voice_ids, claude=(ai or {}).get("claude", ""))
        try:
            client = Client(server.open_url)
            set_up(client, ai)
            USED["sessions"] += 1
            with playwright().sync_playwright() as p:
                browser = open_browser(p, flags=(SOUND_BEFORE_A_PRESS,))
                page = browser.new_context(viewport={"width": 1280, "height": 800}).new_page()
                page.route("**/assets/**/*.mp4", Clips().handle)
                rec, hello = session_of(page, server, friend, learner_of(ai, Path(tmp)))
                browser.close()
            lines = spoken(friend, rec.items) | recaps(friend, rec.items) | dict(rec.lines)
            lines.setdefault((friend, hello), "warm")  # what they say on the pick screen
            lines = fixed_lines(friend) | lines
            audio = voices(client, lines, keep / "audio" / friend)
        finally:
            server.stop()
    if unheard := [i["path"] for i in rec.items if i.get("x") and not i.get("status") and i["method"] == "POST"]:
        raise SystemExit(f"{friend}: the learner went on before the friend had answered: {unheard}")
    items = [i for i in rec.items if not i.get("x") or i.get("status")]
    began = next(i for i in items if i.get("x") and i["method"] == "POST" and i["path"] == "/code")
    return {"friend": friend, "problem": began["body"]["lesson"], "hello": hello, "items": items, "audio": audio}


def session_of(page: Page, server: AppServer, friend: str, learner: AnyModel) -> tuple[Recorder, str]:
    """Opens the printed address, picks the friend and works the problem to the end."""
    page.goto(server.open_url)
    page.wait_for_timeout(1000)  # the page trades the key in the address for its cookie
    page.goto(server.url + "#pick")
    one = page.locator(f".pick-one[data-friend='{friend}']")
    one.click(force=True)
    name = one.locator(".pick-name").inner_text().strip()
    rec = Recorder(page, friend, name, learner)
    page.locator("button", has_text=f"Study with {name}").click()
    page.wait_for_url("**#home")
    rec.on = True
    page.reload()
    rec.settle()
    run(rec, name)
    rec.on = False
    return rec, page.evaluate(f"import('./api.js').then((m) => m.app.friends['{friend}'].hello)")


def run(rec: Recorder, name: str) -> None:
    page, says = rec.page, SAYS[rec.friend]
    rec.click("Digit sum", sel=".lesson-go")
    # 1. by hand
    rec.fill(".hand-input.big", "45")
    rec.fill("textarea.hand-input", "9+8+7+6+5+4+3+2+1")
    rec.click("Check")
    rec.click("Next: say your plan")
    # 2. a plan with a mistake, acted out, then put right
    rec.fill(".plan-box", says["plan1"])
    rec.click(f"Act it out, {name}")
    rec.click("Change the plan")
    rec.fill(".plan-box", says["plan2"])
    rec.click(f"Act it out, {name}")
    rec.click("Next: write it in Python")
    # 3. a first line, then code with a bug and a change that does not help: the friend asks for a guess
    for code in (START, BUG, OTHER_WAY):
        rec.fill("textarea.editor", code)
        rec.click("Run the tests")
    rec.fill(".probe-input", "47")
    rec.click("", sel=".probe .btn")
    # they ask which line it is, and only when they are still stuck how to repair it
    for message in says["asks"]:
        rec.fill(".say-box", message)
        rec.click("Send")
    rec.fill("textarea.editor", FIXED)
    rec.click("Run the tests")
    # 4. the trace: two steps, then from question to question
    rec.click("Trace it step by step")
    for _ in range(2):
        rec.click("Next step →", settle=False)
        page.wait_for_timeout(250)
    answers = list(says["predict"])
    for _ in range(20):
        if rec.visible(".status-line.ask textarea"):
            rec.fill(".status-line.ask textarea", answers[0] if len(answers) > 1 else answers[-1])
            answers = answers[1:] or answers
            rec.click("Show me")
        onward = [
            text
            for text in ("Jump to the next question", "Jump to the end")
            if rec.visible(f"button:has-text('{text}')")
        ]
        if not onward:
            break
        rec.click(onward[0], settle=False)
        page.wait_for_timeout(250)
    # 5. why it works
    rec.click(f"Tell {name} why it works")
    explain(rec, says["explain"])
    if rec.visible("button:has-text('I’m done')"):
        rec.click("I’m done")
    page.locator("button", has_text="See how it went").wait_for(timeout=120000)
    rec.settle(quiet=3)
    rec.click("See how it went")
    rec.settle(quiet=2)
    # the results page reads the recap and each card's question aloud on a press: their voices are kept too
    buttons = page.locator(".say-it")
    for n in range(buttons.count()):
        before = len(rec.lines)
        buttons.nth(n).click()
        for _ in range(60):
            if len(rec.lines) > before:
                break
            page.wait_for_timeout(250)
        rec.settle(quiet=1.5)


def answer(learner: AnyModel, talk: list[dict[str, Any]]) -> str:
    """What the learner says to the friend's last question, in the words of LEARNER. `talk` is the session's log."""
    lines = [f"{'You' if row['who'] == 'you' else 'Friend'}: {row['text']}" for row in talk[-5:]]
    said = learner.ask_json("answer", LEARNER.format(program=FIXED), "\n".join(lines), max_tokens=3000)
    return " ".join(str(said["answer"]).split())


def explain(rec: Recorder, first: str) -> None:
    """The learner says why their program works, then answers what the friend asks until every part is clear."""
    message = first
    for _ in range(MOST_ANSWERS):
        rec.fill(".say-box", message)
        rec.click("Send")
        now = next(i["data"] for i in reversed(rec.items) if i.get("x") and "/sessions/" in i["path"] and i.get("data"))
        if now["done"] or not rec.visible(".say-box"):
            return
        message = answer(rec.learner, now["log"])


MURMURS = ("Mm.", "Mm-hm.", "Oh?")  # ui/reactions.js: said while the learner talks


USED = {"sessions": 0, "characters": 0}  # paid for in this run
Lines = dict[tuple[str, str], str]  # (friend, text) -> mood


def fixed_lines(friend: str) -> Lines:
    """The fixed lines the page says when the moment comes (a murmur, "Hmm, let me think." while an answer is slow,
    a "got it" opener): whether one comes up depends on timing, so every one of them is voiced."""
    from ducklet import session

    lines = {(friend, t): "" for t in MURMURS}
    lines.update({(friend, t): "thinking" for t in session.THINK_ALOUD})
    lines.update({(friend, t): "gotit" for t in session.GOT_IT.get(friend, [])})
    return lines


def recaps(friend: str, items: list[dict[str, Any]]) -> Lines:
    """What the friend says last, and the questions of the cards, which the results page reads aloud. The recording can
    miss both, so they are taken from the session itself."""
    ends = [item["data"] for item in items if isinstance(item.get("data"), dict) and item["data"].get("recap")]
    fronts = {(friend, card["front"]): "" for end in ends for card in end.get("cards", [])}
    return fronts | {(friend, end["recap"]): end["line"]["mood"] for end in ends}


SHORTEST = 16  # characters: a shorter piece is said with the next one (ui/speech.js)


def sentences(text: str) -> list[str]:
    """A line in English cut the way the page cuts it to be said (`sentences` in ui/speech.js)."""
    out, carry = [], ""
    for piece in re.sub(r"([.?!]+[\"'”’)]*)\s+", r"\1\n", text.strip()).split("\n"):
        carry = f"{carry} {piece}".strip()
        if len(carry) >= SHORTEST:
            out.append(carry)
            carry = ""
    if carry:
        out[-1:] = [f"{out[-1]} {carry}" if out else carry]
    return out


def spoken(friend: str, items: list[dict[str, Any]]) -> Lines:
    """Every sentence of the friend's lines in Explain. The page asks for one while it says the one before, so a learner
    who goes on early never hears the last ones: a visitor who listens to the end does."""
    lines: Lines = {}
    for data in (item["data"] for item in items if isinstance(item.get("data"), dict)):
        line = data.get("line") or {}
        if not line.get("text") or data.get("recap"):  # the last line is said in one piece: recaps
            continue
        rest = line["text"] if line.get("rest") is None else line["rest"]  # an opener is asked for by itself
        for part in sentences(re.sub(r"([.!?…])([\"”’']+)\.", r"\1\2", rest)):
            lines.setdefault((friend, part), line["mood"])
    return lines


def clip_name(friend: str, text: str) -> str:
    return hashlib.sha1(f"{friend}\n{text}".encode()).hexdigest()[:12] + ".mp3"


def voices(client: Client, lines: Lines, folder: Path) -> dict[str, dict[str, str]]:
    """Each line of the friend, made once with /api/v1/speak and kept as a small MP3 under a name made from the
    friend and the words."""
    audio: dict[str, dict[str, str]] = {}
    folder.mkdir(parents=True, exist_ok=True)
    missing, letters = [], 0
    for (friend, text), mood in sorted(lines.items()):
        file = folder / clip_name(friend, text)
        answer = client.call("POST", "/speak", {"text": text, "friend": friend, "mood": mood})
        if answer.status != 200 or not answer.kind.startswith("audio/"):
            missing.append(f"{text[:40]!r} ({answer.status})")
            continue
        letters += len(text)
        USED["characters"] += len(text)
        small_mp3(answer.data, file)
        audio.setdefault(friend, {})[text] = f"audio/{folder.name}/{file.name}"
    evalkit.say(f"  {letters} characters of speech")
    if missing:  # every line in the friend's voice, or the recording is not kept
        raise SystemExit(f"No voice for {len(missing)} lines: " + "; ".join(missing[:3]))
    return audio


def small_mp3(raw: bytes, file: Path) -> None:
    half = file.with_suffix(".part.mp3")
    command = ["ffmpeg", "-loglevel", "error", "-y", "-i", "pipe:0", "-ac", "1", "-b:a", "64k", str(half)]
    subprocess.run(command, input=raw, check=True, timeout=120)
    half.replace(file)


def unvoiced(friend: str) -> Lines:
    """The fixed lines, and everything the friend says in this recording, that have no clip."""
    rec = json.loads((OUT / "recordings" / f"{friend}.json").read_text(encoding="utf-8"))
    have = rec["audio"].get(friend, {})
    lines = {(friend, text): "" for text in have} | fixed_lines(friend)
    lines |= spoken(friend, rec["items"]) | recaps(friend, rec["items"])
    return {key: mood for key, mood in lines.items() if key[1] not in have or not (OUT / have[key[1]]).is_file()}


def fill(friend: str, voice_ids: Path) -> dict[str, Any]:
    """Voices the fixed lines (and any other line) a recording does not have yet, without recording it again."""
    file = OUT / "recordings" / f"{friend}.json"
    rec = json.loads(file.read_text(encoding="utf-8"))
    todo = unvoiced(friend)
    if todo:
        with tempfile.TemporaryDirectory() as tmp:
            server = start(Path(tmp), voice_ids)
            try:
                client = Client(server.open_url)
                set_up(client, None, words=False)
                made = voices(client, todo, OUT / "audio" / friend)
            finally:
                server.stop()
        rec["audio"].setdefault(friend, {}).update(made.get(friend, {}))
        write_json(file, rec)
    return rec


def write_json(file: Path, value: object) -> None:
    file.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def record_one(friend: str, args: argparse.Namespace) -> None:
    ai = (
        {"claude": args.claude}
        if args.claude
        else {"url": args.ai_url, "model": args.ai_model}
        if args.ai_url
        else None
    )
    for attempt in range(1, args.attempts + 1):
        evalkit.say(f"recording {friend} ({attempt} of {args.attempts})")
        rec = record(friend, OUT, args.voices, ai)
        failed = [i["path"] for i in rec["items"] if i.get("x") and i["status"] >= 300]
        if not failed:
            break
        evalkit.say(f"  an answer went wrong: {failed}")
    else:
        raise SystemExit(f"{friend}: no clean session. Run it again, or allow more with --attempts.")
    write_json(OUT / "recordings" / f"{friend}.json", rec)
    said = {Path(clip).name for clip in rec["audio"].get(friend, {}).values()}
    for clip in (OUT / "audio" / friend).glob("*.mp3"):  # lines of the recording this one replaces
        if clip.name not in said:
            clip.unlink()
    posts = sum(1 for i in rec["items"] if i.get("x") and i["method"] == "POST")
    voiced = sum(len(v) for v in rec["audio"].values())
    evalkit.say(f"  {len(rec['items'])} steps, {posts} answers, {voiced} lines in voice")


def write_index() -> None:
    """data.json: the problem, and for each friend their recording and what they say on the pick screen."""
    files = {f: OUT / "recordings" / f"{f}.json" for f in FRIENDS}
    recs = {f: json.loads(file.read_text(encoding="utf-8")) for f, file in files.items() if file.is_file()}
    problems = {rec["problem"] for rec in recs.values()}
    if len(problems) != 1:
        raise SystemExit(f"The recordings are of different problems: {sorted(problems)}. Record them all again.")
    index = {
        "problem": problems.pop(),
        "title": "Digit sum",
        "friend": "mia" if "mia" in recs else next(iter(recs)),
        "recordings": {f: f"recordings/{f}.json" for f in recs},
        "hello": {f: {"text": r["hello"], "file": r["audio"][f][r["hello"]]} for f, r in recs.items()},
    }
    (OUT / "data.json").write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")


def dry_run(friends: tuple[str, ...], args: argparse.Namespace) -> int:
    """What would be paid for. The friends' own words are written during the session, so only the fixed ones are known."""
    fixed = {f: len(unvoiced(f) if args.fill else fixed_lines(f)) for f in friends}
    plan = {
        "sessions": 0 if args.fill else len(friends),
        "at_most": 0 if args.fill else len(friends) * args.attempts,
        "fixed_lines_to_voice": fixed,
        "voices": args.voices.is_file(),
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "sent": 0,
    }
    evalkit.finish(plan)
    return 0


def arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="record all five friends")
    group.add_argument("--friend", choices=FRIENDS, help="record one friend")
    group.add_argument(
        "--fill", action="store_true", help="voice the lines the five recordings lack, without recording again"
    )
    parser.add_argument(
        "--voices",
        type=Path,
        default=ROOT / ".ducklet" / "elevenlabs_voices.json",
        help="the friends' ElevenLabs voices (default: .ducklet/elevenlabs_voices.json)",
    )
    parser.add_argument(
        "--ai-url",
        default="",
        help="an OpenAI-compatible service for the friend's words, e.g. http://127.0.0.1:8089/v1",
    )
    parser.add_argument(
        "--claude",
        nargs="?",
        const="anthropic",
        default="",
        choices=("anthropic", "claude-cli"),
        help="Claude writes the friend's words: with ANTHROPIC_API_KEY, or through the claude program (claude-cli)",
    )
    parser.add_argument("--ai-model", default="", help="its model, e.g. google/gemini-4-hydrogen")
    parser.add_argument(
        "--attempts", type=int, choices=(1, 2, 3), default=1, help="sessions a friend may take (default: 1)"
    )
    parser.add_argument("--yes", action="store_true", help="agree to what the dry run shows, without a question")
    parser.add_argument("--dry-run", action="store_true", help="say what would be recorded and voiced; send nothing")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = arguments().parse_args(argv)

    def work() -> int:
        friends = (args.friend,) if args.friend else FRIENDS
        if args.dry_run:
            return dry_run(friends, args)
        if not args.voices.is_file():
            evalkit.say(f"No ElevenLabs voices at {args.voices}: make them with scripts/design_voices.py.")
            return 2
        sessions = 0 if args.fill else len(friends) * args.attempts
        # how much a session makes the friend say is known only afterwards, so there its number is what is agreed to
        letters = None if sessions else sum(len(text) for f in friends for _, text in unvoiced(f))
        what = f"up to {sessions} sessions" if sessions else f"{letters} characters of missing fixed lines"
        by = evalkit.agreed(args.yes, f"{what} of {', '.join(friends)}: model calls and ElevenLabs speech.")
        (OUT / "recordings").mkdir(parents=True, exist_ok=True)
        try:
            for friend in friends:
                if args.fill:
                    evalkit.say(f"{friend}: {len(fill(friend, args.voices)['audio'][friend])} lines in voice")
                else:
                    record_one(friend, args)
        finally:  # what was used is written down for a session that failed too
            if sessions:
                evalkit.spent("record_demo", by, "sessions", sessions, USED["sessions"])
            evalkit.spent("record_demo", by, "characters", letters, USED["characters"])
        write_index()
        evalkit.finish({"friends": list(friends), **USED})
        return 0

    return evalkit.guarded(work)


if __name__ == "__main__":
    raise SystemExit(main())
