"""Records the sessions the demo site replays (docs/demo), one per friend, on the real app.

    python scripts/record_demo.py --all            # the five friends
    python scripts/record_demo.py --friend leo     # one friend again

It starts its own server in a temporary folder with the sample problems, then a headless browser works the
Digit sum problem the way a learner would: by hand, a plan with a mistake that the friend acts out, code with a
bug, a guess, the trace, and why it works. Every answer of the server and every step of the learner is written
to docs/demo/recordings/<friend>.json, and each line of the friend in their voice to docs/demo/audio/<friend>/.
The friends speak in their ElevenLabs voices: the recording takes the voices that scripts/design_voices.py made
from the app's own state folder (`.ducklet/elevenlabs_voices.json`, or --voices) and fails without all five.
Their words come from the Gemini key in the environment, or from an OpenAI-compatible service given with
--ai-url and --ai-model. Needs an ElevenLabs key in the environment (or .env), Playwright with Chromium, and
ffmpeg. Keys are never written to the recordings.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, Request, Route, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "demo"
ASSETS = ROOT / "src" / "ducklet" / "ui" / "assets"
FRIENDS = ("leo", "rin", "kai", "roxy", "mia")
BUG = "def digit_sum(n):\n    total = 0\n    while n > 0:\n        total += n % 10\n        n = n / 10\n    return total"
FIXED = BUG.replace("n = n / 10", "n = n // 10")
# The learner works the same problem with every friend and makes the same mistakes, in their own words each time:
# a plan that adds the whole number, code that divides with a single slash, a guess of 47, then why it works.
SAYS = {
    "leo": {"plan1": "Start a total at zero. While the number is above zero, add the number to the total and divide it by ten. Then return the total.",
            "plan2": "Start a total at zero. While the number is above zero, add the last digit, the number mod ten, to the total, then drop the last digit with floor division by ten. Then return the total.",
            "predict": ["I think total will be 472", "13"],
            "explain": "n % 10 gives the last digit. n // 10 drops it, so n reaches 0 and the loop ends."},
    "rin": {"plan1": "Set total to zero. Keep going while the number is bigger than zero: add the number to total, then divide the number by ten. Return total.",
            "plan2": "Set total to zero. Keep going while the number is bigger than zero: add the number mod ten, which is its last digit, to total, then floor divide the number by ten to drop that digit. Return total.",
            "predict": ["472, I think", "13"],
            "explain": "The mod ten takes off the last digit to add it. The floor division throws that digit away, so the number gets to zero and the loop stops."},
    "kai": {"plan1": "Total starts at zero. As long as the number is more than zero, add it to the total and divide it by ten. At the end give back the total.",
            "plan2": "Total starts at zero. As long as the number is more than zero, add its last digit, number mod ten, to the total, and cut that digit off with floor division by ten. At the end give back the total.",
            "predict": ["total is 472", "13"],
            "explain": "Mod ten grabs the last digit for the total. Floor dividing by ten chops it off, so n shrinks to 0 and the loop finishes."},
    "roxy": {"plan1": "Make a total of zero. While the number is over zero, add the number to the total and divide the number by ten. Return the total.",
             "plan2": "Make a total of zero. While the number is over zero, add the last digit, the number mod ten, to the total, then remove that digit by floor dividing by ten. Return the total.",
             "predict": ["472", "13"],
             "explain": "n % 10 is the last digit, so that is what gets added. n // 10 removes it, so n ends at 0 and the loop is over."},
    "mia": {"plan1": "Start a total at zero. While the number is above zero, add the number to the total, then divide it by ten. Then return the total.",
            "plan2": "Start a total at zero. While the number is above zero, add the last digit, the number mod ten, to the total, then drop that digit with floor division by ten. Then return the total.",
            "predict": ["I think total will be 472", "13"],
            "explain": "n % 10 gives the last digit to add. n // 10 drops it, so n reaches 0 and the loop ends."},
}
SECRET = re.compile(r"key|token|secret|password", re.I)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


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


class Clips:
    """Serves the MP4 clips as WebM: Playwright's Chromium cannot play H.264, and a friend's line is voiced only
    after their move (a cheer, a nod) has played."""

    def __init__(self, folder: Path):
        self.folder = folder

    def handle(self, route: Route) -> None:
        name = route.request.url.split("/assets/")[1]
        out = self.folder / name.replace("/", "_").replace(".mp4", ".webm")
        if not out.exists():
            src = ASSETS / name
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-c:v", "libvpx", "-deadline", "realtime",
                            "-cpu-used", "8", "-b:v", "1200k", "-an", str(out)], check=True)
        route.fulfill(body=out.read_bytes(), content_type="video/webm")


class Server:
    def __init__(self, root: Path, voice_ids: Path):
        lessons = root / "lessons"
        for name in ("samples", "practice"):
            shutil.copytree(ROOT / "lessons" / name, lessons / name)
        state = root / "state"
        state.mkdir()
        # the friends' own ElevenLabs voices, and ElevenLabs as the voice service (its key stays in the environment)
        shutil.copyfile(voice_ids, state / "elevenlabs_voices.json")
        (state / "partners.json").write_text(json.dumps({"voice_service": "elevenlabs"}))
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}/"
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), DUCKLET_LESSONS=str(lessons),
                   DUCKLET_STATE=str(root / "state"))
        self.proc = subprocess.Popen([sys.executable, "-m", "ducklet", "serve", "--port", str(self.port)],
                                     cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(self.url, timeout=1)
                return
            except OSError:
                time.sleep(0.2)
        raise SystemExit("The server did not start.")

    def setup(self, page: Page, ai: dict | None) -> dict:
        """The AI service for the friend's words, then a check that every friend speaks in their ElevenLabs voice."""
        token = page.locator('meta[name="page-token"]').get_attribute("content")
        def call(method, body=None):
            req = urllib.request.Request(self.url + "api/v1/settings", method=method,
                                         data=json.dumps(body).encode() if body else None,
                                         headers={"Content-Type": "application/json", "X-Page-Token": token})
            with urllib.request.urlopen(req, timeout=30) as res:
                return json.loads(res.read())
        if ai:
            call("POST", {"ai": {"provider": "openai", "base_url": ai["url"], "model": ai["model"], "api_key": ""}})
        partners = call("GET")["partners"]
        if partners["voice_service"] != "elevenlabs" or not partners["elevenlabs_ready"] \
                or set(partners["elevenlabs_voices"]) != set(FRIENDS):
            raise SystemExit("The friends would not speak in their ElevenLabs voices: set ELEVENLABS_API_KEY and give "
                             "the five designed voices (scripts/design_voices.py).")

    def stop(self) -> None:
        self.proc.terminate()
        self.proc.wait(10)


class Recorder:
    """Drives the page and writes down, in order, what the learner did and what the server answered."""

    def __init__(self, page: Page, friend: str, name: str):
        self.page, self.friend, self.name = page, friend, name
        self.items: list[dict] = []
        self.lines: dict[tuple[str, str], str] = {}  # (friend, text) -> mood
        self.open = 0
        self.last = time.time()
        self.on = False
        page.on("request", self.request)
        page.on("requestfinished", self.finished)
        page.on("requestfailed", self.finished)

    def request(self, r: Request) -> None:
        path = r.url.split("/api/v1", 1)[-1] if "/api/v1" in r.url else None
        if path is None:
            return
        self.open += 1
        self.last = time.time()
        body = {}
        if r.method == "POST":
            try:
                body = json.loads(r.post_data or "{}")
            except (ValueError, UnicodeDecodeError):
                body = {}
        if path.startswith("/voice/"):  # a line's audio as it streams: the demo plays its own copy
            return
        if path in ("/speak", "/speak/stream"):
            if body.get("text"):
                self.lines.setdefault((body.get("friend") or self.friend, body["text"]), body.get("mood", ""))
            return
        if self.on:
            item = {"x": True, "method": r.method, "path": path, "body": clean(body)}
            self.items.append(item)
            r._demo_item = item  # filled in when the answer comes

    def finished(self, r: Request) -> None:
        self.open = max(0, self.open - 1)
        self.last = time.time()
        item = getattr(r, "_demo_item", None)
        if item is None:
            return
        res = r.response()
        item["status"] = res.status if res else 0
        try:
            item["data"] = clean(res.json()) if res else {}
        except Exception:
            item["data"] = {}

    def settle(self, quiet: float = 4.0, timeout: float = 120) -> None:
        """Until no request has been open or finished for `quiet` seconds: a friend's answer can take a while, and a
        line is voiced only after the move before it (a cheer, a nod) has played."""
        end = time.time() + timeout
        while time.time() < end:
            if self.open == 0 and time.time() - self.last >= quiet:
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


def record(friend: str, keep: Path, keep_clips: Path, voice_ids: Path, ai: dict | None) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        server = Server(Path(tmp), voice_ids)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, args=["--autoplay-policy=no-user-gesture-required"])
                page = browser.new_context(viewport={"width": 1280, "height": 800}).new_page()
                page.route("**/assets/**/*.mp4", Clips(keep_clips).handle)
                page.goto(server.url + "#pick")
                server.setup(page, ai)
                page.reload()
                page.locator(f".pick-one[data-friend='{friend}']").click(force=True)
                name = page.locator(f".pick-one[data-friend='{friend}'] .pick-name").inner_text().strip()
                rec = Recorder(page, friend, name)
                page.locator("button", has_text=f"Study with {name}").click()
                page.wait_for_url("**#home")
                rec.on = True
                page.reload()
                rec.settle()
                run(rec, name)
                rec.on = False
                token = page.locator('meta[name="page-token"]').get_attribute("content")
                hello = page.evaluate(f"import('./api.js').then((m) => m.app.friends['{friend}'].hello)")
                rec.lines.setdefault((friend, hello), "warm")  # what they say on the pick screen
                for line, mood in fixed_lines(friend).items():
                    rec.lines.setdefault(line, mood)
                audio = voices(server.url, token, rec.lines, keep / "audio" / friend)
                browser.close()
        finally:
            server.stop()
    rec.items = [i for i in rec.items if not i.get("x") or i.get("status")]
    started = next(i for i in rec.items if i.get("x") and i["method"] == "POST" and i["path"] == "/code")
    return {"friend": friend, "problem": started["body"]["lesson"], "hello": hello, "items": rec.items, "audio": audio}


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
    # 3. code with a bug; the friend asks for a guess
    rec.fill("textarea.editor", BUG)
    for _ in range(3):
        rec.click("Run the tests")
        if rec.visible(".probe-input"):
            break
    rec.fill(".probe-input", "47")
    rec.click("", sel=".probe .btn")
    rec.fill("textarea.editor", FIXED)
    rec.click("Run the tests")
    # 4. the trace: predict a step, then on to the end
    rec.click("Trace it step by step")
    answers = list(says["predict"])
    for _ in range(80):
        if rec.visible(".status-line.ask textarea"):
            rec.fill(".status-line.ask textarea", answers[0] if len(answers) > 1 else answers[-1])
            answers = answers[1:] or answers
            rec.click("Show me")
        nxt = page.locator("button", has_text="Next step →")
        if not nxt.count() or nxt.first.is_disabled():
            break
        rec.click("Next step →", settle=False)
        page.wait_for_timeout(250)
    # 5. why it works
    rec.click(f"Tell {name} why it works")
    rec.fill(".say-box", says["explain"])
    rec.click("Send")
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


MURMURS = ("Mm.", "Mm-hm.", "Oh?")  # ui/reactions.js: said while the learner talks


def fixed_lines(friend: str) -> dict:
    """The fixed lines the page says when the moment comes (a murmur, "Hmm, let me think." while an answer is slow,
    a "got it" opener): whether one comes up depends on timing, so every one of them is voiced."""
    from ducklet import session
    lines = {(friend, t): "" for t in MURMURS}
    lines.update({(friend, t): "thinking" for t in session.THINK_ALOUD})
    lines.update({(friend, t): "gotit" for t in session.GOT_IT.get(friend, [])})
    return lines


def page_token(url: str) -> str:
    html = urllib.request.urlopen(url, timeout=10).read().decode()
    return re.search(r'name="page-token" content="([^"]+)"', html).group(1)


def voices(url: str, token: str, lines: dict, folder: Path, have: dict | None = None) -> dict:
    """Each line of the friend, made once with /api/v1/speak and kept as a small MP3. With `have` (the audio of a
    recording), only the lines it does not have yet are made."""
    audio: dict[str, dict[str, str]] = {k: dict(v) for k, v in (have or {}).items()}
    if have is None and folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True, exist_ok=True)
    missing = []
    for (friend, text), mood in sorted(lines.items()):
        if text in audio.get(friend, {}) and (folder.parent.parent / audio[friend][text]).exists():
            continue
        req = urllib.request.Request(url + "api/v1/speak", method="POST",
                                     data=json.dumps({"text": text, "friend": friend, "mood": mood}).encode(),
                                     headers={"Content-Type": "application/json", "X-Page-Token": token})
        try:
            with urllib.request.urlopen(req, timeout=120) as res:
                if not res.headers.get("Content-Type", "").startswith("audio/"):
                    continue
                raw = res.read()
        except OSError as e:
            missing.append(f"{text[:40]!r} ({e})")
            continue
        name = hashlib.sha1(f"{friend}\n{text}".encode()).hexdigest()[:12] + ".mp3"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", "pipe:0", "-ac", "1", "-b:a", "64k", str(folder / name)],
                       input=raw, check=True)
        audio.setdefault(friend, {})[text] = f"audio/{folder.name}/{name}"
    if missing:  # every line in the friend's voice, or the recording is not kept
        raise SystemExit(f"No voice for {len(missing)} lines: " + "; ".join(missing[:3]))
    return audio


def fill(friend: str, voice_ids: Path) -> dict:
    """Voices the fixed lines (and any other line) a recording does not have yet, without recording it again."""
    file = OUT / "recordings" / f"{friend}.json"
    rec = json.loads(file.read_text())
    with tempfile.TemporaryDirectory() as tmp:
        server = Server(Path(tmp), voice_ids)
        try:
            partners = json.loads(urllib.request.urlopen(server.url + "api/v1/settings", timeout=10).read())["partners"]
            if partners["voice_service"] != "elevenlabs" or set(partners["elevenlabs_voices"]) != set(FRIENDS):
                raise SystemExit("The friends would not speak in their ElevenLabs voices: set ELEVENLABS_API_KEY.")
            lines = {(friend, t): "" for t in rec["audio"].get(friend, {})} | fixed_lines(friend)
            rec["audio"] = voices(server.url, page_token(server.url), lines, OUT / "audio" / friend, rec["audio"])
        finally:
            server.stop()
    file.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    return rec


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="record all five friends")
    group.add_argument("--friend", choices=FRIENDS, help="record one friend")
    group.add_argument("--fill", action="store_true", help="voice the lines the five recordings lack, without recording again")
    parser.add_argument("--voices", type=Path, default=next((d / "elevenlabs_voices.json" for d in (ROOT / ".ducklet", ROOT / ".studyfriend") if d.exists()),
                                                           ROOT / ".ducklet" / "elevenlabs_voices.json"),
                        help="the friends' ElevenLabs voices (default: .ducklet/elevenlabs_voices.json)")
    parser.add_argument("--ai-url", default="", help="an OpenAI-compatible service for the friend's words, e.g. http://127.0.0.1:8089/v1")
    parser.add_argument("--ai-model", default="", help="its model, e.g. google/gemini-4-hydrogen")
    args = parser.parse_args()
    if not args.voices.is_file():
        raise SystemExit(f"No ElevenLabs voices at {args.voices}: make them with scripts/design_voices.py.")
    ai = {"url": args.ai_url, "model": args.ai_model} if args.ai_url else None
    (OUT / "recordings").mkdir(parents=True, exist_ok=True)
    clips = Path(tempfile.gettempdir()) / "ducklet-webm-clips"
    clips.mkdir(exist_ok=True)
    if args.fill:
        for friend in FRIENDS:
            rec = fill(friend, args.voices)
            print(f"{friend}: {len(rec['audio'][friend])} lines in voice")
    for friend in () if args.fill else FRIENDS if args.all else (args.friend,):
        for attempt in range(1, 4):  # a model can fail now and then: the whole session again, never a patched one
            print(f"recording {friend} ..." if attempt == 1 else f"  again ({attempt} of 3)")
            try:
                rec = record(friend, OUT, clips, args.voices, ai)
            except SystemExit as e:
                print(f"  {e}")
                continue
            failed = [i["path"] for i in rec["items"] if i.get("x") and i["status"] >= 300]
            if not failed:
                break
            print(f"  an answer went wrong: {failed}")
        else:
            raise SystemExit(f"{friend}: no clean session in three tries.")
        (OUT / "recordings" / f"{friend}.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
        posts = sum(1 for i in rec["items"] if i.get("x") and i["method"] == "POST")
        print(f"  {len(rec['items'])} steps, {posts} answers, {sum(len(v) for v in rec['audio'].values())} lines in voice")
    recorded = sorted(f.stem for f in (OUT / "recordings").glob("*.json"))
    problems = {json.loads((OUT / "recordings" / f"{f}.json").read_text())["problem"] for f in recorded}
    if len(problems) != 1:
        raise SystemExit(f"The recordings are of different problems: {sorted(problems)}. Record them all again.")
    recs = {f: json.loads((OUT / "recordings" / f"{f}.json").read_text()) for f in FRIENDS if f in recorded}
    index = {"problem": problems.pop(), "title": "Digit sum", "friend": "mia" if "mia" in recorded else recorded[0],
             "recordings": {f: f"recordings/{f}.json" for f in recs},
             # what each friend says on the pick screen, and the clip of it: any friend can be picked first
             "hello": {f: {"text": r["hello"], "file": r["audio"][f][r["hello"]]} for f, r in recs.items()}}
    (OUT / "data.json").write_text(json.dumps(index, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
