"""What the page checks and the scripts share to run the real app: the server, a client for its API, and the clips.

    from pagekit import AppServer, Client, Clips, open_browser

Standard library only. `Clips` needs ffmpeg, and says so in `.ffmpeg` when it is missing.
"""

from __future__ import annotations

import hashlib
import http.cookiejar
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "src" / "ducklet" / "ui" / "assets"
ADDRESS = re.compile(r"http://127\.0\.0\.1:\d+/(?:#key=[A-Za-z0-9_-]+)?")
WAIT = 20  # seconds a server gets to come up
# The app takes the key of an AI service from its Settings page and keeps it sealed on disk. A script hands it over in
# the environment instead: this starts the same server with the key from the variable named first, and saves nothing.
WITH_KEY = """import os, sys
from dataclasses import replace
from ducklet import __main__ as program
key, load = os.environ[sys.argv.pop(1)], program.load_settings
program.load_settings = lambda *a, **k: replace(load(*a, **k), api_key=key)
sys.exit(program.main())"""


def playwright() -> Any:
    """Playwright's sync API, loaded only when a browser is opened: a script answers `--help` without it."""
    try:
        from playwright import sync_api  # pyright: ignore[reportMissingImports]
    except ImportError:
        raise SystemExit(
            "This opens a browser and needs the package playwright, which is not installed:\n"
            "  pip install playwright==1.65.2 && python -m playwright install chromium"
        ) from None
    return sync_api


SILENT = Path(__file__).with_name("silent.js")
SOUND_BEFORE_A_PRESS = "--autoplay-policy=no-user-gesture-required"


SOUND_DEVICES = Path("/dev/snd")


def sound_card() -> bool:
    """Whether this computer can play or record. Linux without a card may still have the folder, with only its clocks."""
    return not sys.platform.startswith("linux") or any(SOUND_DEVICES.glob("pcm*"))


def open_browser(
    p: Any, name: str = "chromium", *, flags: tuple[str, ...] = (), real_sound: bool = False, stand_in: bool = True
) -> Any:
    """The only way a check or a script opens a browser. Nobody at this computer hears it, and it never listens: every
    page gets silent.js in place of the loudspeaker and the microphone. `real_sound` is for the checks that need the
    browser's own sound; they run on a Linux machine without a sound card. The film has a stand-in of its own
    (`stand_in=False`, only Chromium, which then has no sound output at all)."""
    if real_sound and sound_card():
        raise SystemExit("The browser's real sound is played only on a Linux machine without a sound card.")
    if not stand_in and name != "chromium":
        raise ValueError("only Chromium can be without a sound output")
    quiet = ("--disable-audio-output", "--use-fake-device-for-media-stream") if name == "chromium" else ()
    browser = getattr(p, name).launch(headless=True, args=[*quiet, *flags])
    if real_sound or not stand_in:
        return browser
    script = SILENT.read_text(encoding="utf-8")
    if SOUND_BEFORE_A_PRESS in flags:
        script = script.replace("NO_PRESS_NEEDED = false", "NO_PRESS_NEEDED = true")
    new_context = browser.new_context

    def silent_context(**options: Any) -> Any:
        context = new_context(**options)
        context.add_init_script(script)
        return context

    browser.new_context = silent_context
    browser.new_page = lambda **options: silent_context(**options).new_page()
    return browser


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


KEPT_CLIPS = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ducklet" / "webm-clips"
TO_WEBM = ("-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "1200k", "-an")


class Clips:
    """The MP4 clips as WebM: Playwright's Chromium cannot play H.264 (real browsers and WebKit play the MP4s). Each clip
    is converted once on a computer: the folder stays, and a clip is found by its content and by how it is converted."""

    def __init__(self, folder: Path | None = None, assets: Path = ASSETS) -> None:
        self.folder = folder or KEPT_CLIPS
        self.found: dict[str, Path] = {}
        self.assets = assets
        self.ffmpeg = shutil.which("ffmpeg")
        self.lock = threading.Lock()

    def webm(self, name: str) -> Path:
        with self.lock:
            if name not in self.found:
                src = self.assets / name
                key = hashlib.sha256(src.read_bytes() + " ".join(TO_WEBM).encode()).hexdigest()[:16]
                out = self.folder / f"{name.replace('/', '_').removesuffix('.mp4')}-{key}.webm"
                if not out.exists():
                    self._convert(src, out)
                self.found[name] = out
            return self.found[name]

    def _convert(self, src: Path, out: Path) -> None:
        if not self.ffmpeg:
            raise RuntimeError("ffmpeg is needed to play the clips in Chromium")
        self.folder.mkdir(parents=True, exist_ok=True)
        # a stopped conversion must not look like a finished one, and two checks at once each write their own
        half = out.with_suffix(f".{os.getpid()}.part.webm")
        threads = ["-threads", "2"]  # reading and writing: other work goes on beside it
        command = [self.ffmpeg, "-v", "error", "-y", *threads, "-i", str(src), *TO_WEBM, *threads, str(half)]
        try:
            subprocess.run(command, check=True)
            half.replace(out)
        finally:
            half.unlink(missing_ok=True)

    def prepare(self) -> None:
        """Converts every clip before a page opens, so that no conversion uses up the wait for a button."""
        for src in sorted(self.assets.rglob("*.mp4")):
            self.webm(src.relative_to(self.assets).as_posix())

    def handle(self, route: Any) -> None:
        out = self.webm(route.request.url.split("/assets/")[1].split("?")[0])
        route.fulfill(body=out.read_bytes(), content_type="video/webm")


class AppServer:
    """`ducklet serve` on a free loopback port. What it prints goes to `log`, and a server that does not come up
    fails with the end of that log and its path."""

    def __init__(
        self,
        state: Path,
        *,
        lessons: Path | None = None,
        rules: bool = True,
        key_env: str = "",
        env: Mapping[str, str] | None = None,
        log: Path | None = None,
        wait: float = WAIT,
    ) -> None:
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}/"
        self.log = log or state / "server.log"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        full = dict(os.environ if env is None else env)
        full.update(PYTHONPATH=str(ROOT / "src"), DUCKLET_STATE=str(state), PYTHONUNBUFFERED="1")
        if lessons:
            full["DUCKLET_LESSONS"] = str(lessons)
        program = ["-c", WITH_KEY, key_env] if key_env else ["-m", "ducklet"]
        command = [sys.executable, *program, "serve", "--port", str(self.port), *(["--rules"] if rules else [])]
        with self.log.open("wb") as out:
            self.proc = subprocess.Popen(command, cwd=ROOT, env=full, stdout=out, stderr=subprocess.STDOUT)
        try:
            self.open_url = self._ready(wait)
        except BaseException:
            self.stop()
            raise

    def said(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")

    def _ready(self, wait: float) -> str:
        end = time.monotonic() + wait
        while time.monotonic() < end and self.proc.poll() is None:
            found = ADDRESS.search(self.said())
            try:
                with urllib.request.urlopen(self.url, timeout=2):
                    if found:
                        return found[0]
            except urllib.error.HTTPError as exc:
                raise RuntimeError(f"the server answers its page with {exc.code}; see {self.log}") from exc
            except OSError:
                pass
            time.sleep(0.1)
        tail = "\n".join(self.said().splitlines()[-5:])
        raise RuntimeError(f"the server did not start; see {self.log}\n{tail}")

    def stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(10)

    def __enter__(self) -> AppServer:
        return self

    def __exit__(self, *_: object) -> None:
        self.stop()


@dataclass
class Answer:
    status: int
    data: Any
    first: float  # seconds until the first byte of the answer
    whole: float  # seconds until all of it was read
    kind: str = ""


class Client:
    """The page's side of the API: opens the printed address once, keeps the cookie, sends the header a POST needs."""

    def __init__(self, open_url: str, timeout: float = 120) -> None:
        self.url, _, key = open_url.partition("#key=")
        self.timeout = timeout
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        if key:
            answer = self.call("POST", "/unlock", {"key": key})
            if answer.status != 200:
                raise RuntimeError(f"the server did not take the key it printed ({answer.status})")

    def call(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Answer:
        request = urllib.request.Request(
            f"{self.url}api/v1{path}",
            method=method,
            data=json.dumps(body or {}).encode() if method == "POST" else None,
            headers={"Content-Type": "application/json", "X-Ducklet": "1"},
        )
        start = time.monotonic()
        try:
            response = self.opener.open(request, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            head = response.read(1)
            first = time.monotonic() - start
            raw = head + response.read()
            kind = response.headers.get("Content-Type", "")
            status = response.status or 0
        data = json.loads(raw) if kind.startswith("application/json") and raw else raw
        return Answer(status, data, first, time.monotonic() - start, kind)
