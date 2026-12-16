"""The HTTP server. Standard library only.

It listens on the loopback address and refuses a request whose Host header is not that address, so another
website cannot reach it through DNS rebinding. Every POST must carry a token that is created when the
server starts and is only written into the page, so another website cannot press a button for you. The
Content-Security-Policy allows scripts, styles, images and media from this server only. The page puts every
lesson and learner value on screen as text, never as HTML.
"""

from __future__ import annotations

import json
import mimetypes
import re
import secrets
import sys
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

from .app import App
from .voice import MAX_AUDIO

if TYPE_CHECKING:
    from .brain import Brain
    from .config import Settings
    from .llm import Transport

MAX_BODY = 64 * 1024
ASSET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,120}$")
RANGE = re.compile(r"bytes=(\d{0,15})-(\d{0,15})")
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
       "connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
ROUTES = [
    ("GET", r"/api/v1/lessons", lambda app, m, q, b: app.lessons()),
    ("POST", r"/api/v1/sessions", lambda app, m, q, b: app.start(b)),
    ("GET", r"/api/v1/sessions/(s-[0-9a-f]{12})", lambda app, m, q, b: app.get(m[1])),
    ("POST", r"/api/v1/sessions/(s-[0-9a-f]{12})/say", lambda app, m, q, b: app.say(m[1], b)),
    ("POST", r"/api/v1/sessions/(s-[0-9a-f]{12})/reply", lambda app, m, q, b: app.reply(m[1])),
    ("POST", r"/api/v1/sessions/(s-[0-9a-f]{12})/finish", lambda app, m, q, b: app.finish(m[1])),
    ("POST", r"/api/v1/sessions/(s-[0-9a-f]{12})/flag", lambda app, m, q, b: app.flag(m[1], b)),
    ("GET", r"/api/v1/cards", lambda app, m, q, b: app.cards(q.get("due", ["0"])[0] == "1")),
    ("POST", r"/api/v1/cards/grade", lambda app, m, q, b: app.grade(str(b.get("id", "")), b)),
    ("POST", r"/api/v1/cards/decline", lambda app, m, q, b: app.decline(str(b.get("id", "")))),
    ("GET", r"/api/v1/settings", lambda app, m, q, b: app.get_settings()),
    ("POST", r"/api/v1/settings", lambda app, m, q, b: app.save_settings(b)),
    ("POST", r"/api/v1/settings/check", lambda app, m, q, b: app.check_ai()),
    ("POST", r"/api/v1/settings/check/(elevenlabs)", lambda app, m, q, b: app.check_partner(m[1])),
    ("POST", r"/api/v1/speak", lambda app, m, q, b: app.speak(b)),
    ("POST", r"/api/v1/speak/stream", lambda app, m, q, b: app.speak_stream(b)),
    ("GET", r"/api/v1/results", lambda app, m, q, b: app.results()),
    ("POST", r"/api/v1/code", lambda app, m, q, b: app.code_start(b)),
    ("POST", r"/api/v1/code/add", lambda app, m, q, b: app.code_add(b)),
    ("GET", r"/api/v1/code/(c-[0-9a-f]{12})", lambda app, m, q, b: app.code_get(m[1])),
    ("POST", r"/api/v1/code/(c-[0-9a-f]{12})/understand", lambda app, m, q, b: app.code_understand(m[1], b)),
    ("POST", r"/api/v1/code/(c-[0-9a-f]{12})/plan", lambda app, m, q, b: app.code_plan(m[1], b)),
    ("POST", r"/api/v1/code/(c-[0-9a-f]{12})/run", lambda app, m, q, b: app.code_run(m[1], b)),
    ("POST", r"/api/v1/code/(c-[0-9a-f]{12})/help", lambda app, m, q, b: app.code_help(m[1], b)),
    ("POST", r"/api/v1/code/(c-[0-9a-f]{12})/puzzle", lambda app, m, q, b: app.code_puzzle(m[1], b)),
    ("POST", r"/api/v1/code/(c-[0-9a-f]{12})/probe", lambda app, m, q, b: app.code_probe(m[1], b)),
    ("POST", r"/api/v1/code/(c-[0-9a-f]{12})/match", lambda app, m, q, b: app.code_match(m[1], b)),
    ("POST", r"/api/v1/code/(c-[0-9a-f]{12})/trace", lambda app, m, q, b: app.code_trace(m[1], b)),
    ("POST", r"/api/v1/code/(c-[0-9a-f]{12})/predict", lambda app, m, q, b: app.code_predict(m[1], b)),
    ("POST", r"/api/v1/code/(c-[0-9a-f]{12})/explain", lambda app, m, q, b: app.code_explain(m[1], b)),
]


def _failed(path: str, exc: Exception) -> None:
    """One line for whoever started the server: where it broke and the kind of error, never the learner's words or a key."""
    at = exc.__traceback__
    while at and at.tb_next:
        at = at.tb_next
    where = f" ({Path(at.tb_frame.f_code.co_filename).name}:{at.tb_lineno})" if at else ""
    print(f"{path}: {type(exc).__name__}{where}", file=sys.stderr, flush=True)


def make_handler(app: App, token: str, port: int) -> type[BaseHTTPRequestHandler]:
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        server_version = "ducklet"

        def log_message(self, *args):  # quiet
            pass

        def _send(self, status: int, body: bytes, ctype: str, cache: str = "no-store", extra: dict | None = None) -> None:
            self.send_response(status)
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, data) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _ok_host(self) -> bool:
            if self.headers.get("Host", "") in hosts:
                return True
            self._json(403, {"error": "Wrong host."})
            return False

        def _static(self, path: str) -> None:
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            if not ASSET.match(name) or ".." in name:
                return self._json(404, {"error": "Not found."})
            try:
                data = resources.files("ducklet").joinpath("ui", *name.split("/")).read_bytes()
            except (OSError, IsADirectoryError):
                return self._json(404, {"error": "Not found."})
            if name == "index.html":
                data = data.replace(b"__TOKEN__", token.encode())
            ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            cache = "no-store" if name.endswith((".html", ".js", ".css")) else "max-age=3600"
            self._ranged(data, ctype, cache)

        def _ranged(self, data: bytes, ctype: str, cache: str) -> None:
            span = RANGE.fullmatch(self.headers.get("Range", "").strip())
            if span and (span[1] or span[2]):  # Safari asks for a video in byte ranges and will not play it otherwise
                size = len(data)
                start = int(span[1]) if span[1] else max(0, size - int(span[2]))
                end = min(int(span[2]), size - 1) if span[1] and span[2] else size - 1
                if start >= size or start > end:
                    return self._send(416, b"", ctype, cache, {"Content-Range": f"bytes */{size}"})
                return self._send(206, data[start:end + 1], ctype, cache, {"Content-Range": f"bytes {start}-{end}/{size}", "Accept-Ranges": "bytes"})
            self._send(200, data, ctype, cache, {"Accept-Ranges": "bytes"})

        def _voice(self, ticket: str) -> None:
            """A line of the friend's voice while it is being made: each piece is sent as it comes. A player that
            asks for a byte range (Safari) gets it once the clip is whole."""
            job = app.voices.get(ticket)
            if job is None:
                return self._json(404, {"error": "Not found."})
            if job.done or self.headers.get("Range", "").strip() not in ("", "bytes=0-"):
                data = job.whole()
                return self._ranged(data, "audio/mpeg", "no-store") if data else self._json(502, {"error": "The voice did not answer."})
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            if self.command == "HEAD":
                return
            try:
                for piece in job.read():
                    self.wfile.write(piece)
                    self.wfile.flush()
            except OSError:  # the page stopped listening
                pass

        def do_GET(self):  # noqa: N802
            if not self._ok_host():
                return
            url = urlsplit(self.path)
            voice = re.fullmatch(r"/api/v1/voice/([A-Za-z0-9_-]{16,64})", url.path)
            if voice:
                return self._voice(voice[1])
            if url.path.startswith("/api/"):
                return self._route("GET", url, {})
            self._static(url.path)

        do_HEAD = do_GET  # noqa: N815

        def do_POST(self):  # noqa: N802
            if not self._ok_host():
                return
            if not secrets.compare_digest(self.headers.get("X-Page-Token", "").encode("utf-8", "replace"), token.encode()):
                return self._json(403, {"error": "This page is out of date. Reload it."})
            url = urlsplit(self.path)
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if url.path == "/api/v1/transcribe":
                if not 0 < length <= MAX_AUDIO:
                    return self._json(413, {"error": "The recording is empty or too long."})
                try:
                    status, data = app.transcribe(self.rfile.read(length), self.headers.get("Content-Type", ""),
                                                  parse_qs(url.query).get("session", [""])[0])
                except Exception as exc:  # noqa: BLE001 - one bad request must not stop the server
                    _failed(url.path, exc)
                    status, data = 500, {"error": "Something went wrong. Try again."}
                return self._json(status, data)
            if not 0 <= length <= MAX_BODY:
                return self._json(413, {"error": "That is too long."})
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except (ValueError, RecursionError):
                return self._json(400, {"error": "That request could not be read."})
            self._route("POST", url, body)

        def _route(self, method, url, body) -> None:
            for verb, pattern, fn in ROUTES:
                m = re.fullmatch(pattern, url.path)
                if m and verb == method:
                    try:
                        status, data = fn(app, m, parse_qs(url.query), body)
                    except Exception as exc:  # noqa: BLE001 - one bad request must not stop the server
                        _failed(url.path, exc)
                        return self._json(500, {"error": "Something went wrong. Try again."})
                    if isinstance(data, (bytes, bytearray)):
                        return self._send(status, bytes(data), "audio/wav")
                    return self._json(status, data)
            self._json(404, {"error": "Not found."})

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64  # a page asks for its scripts, pictures and clips at once: the usual 5 waiting connections refuses some


def serve(settings: Settings, port: int = 8765, brain: Brain | None = None, transport: Transport | None = None,
          ready: Callable[[Server, str], object] | None = None) -> None:
    app = App(settings, brain=brain, transport=transport)
    token = secrets.token_urlsafe(24)
    server = Server(("127.0.0.1", port), make_handler(app, token, port))
    if ready:
        ready(server, token)
    print(f"Ducklet is at http://127.0.0.1:{port}/  (Ctrl-C stops it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
