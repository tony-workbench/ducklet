"""The HTTP server. Standard library only. routes.py says what each address of the API does.

Who may ask, from the outside in:
- It listens on the loopback address and refuses a request whose Host header is not that address, so another
  website cannot reach it through DNS rebinding.
- The address printed in the terminal ends in a key. The page gives it to `POST /api/v1/unlock` and gets a session
  cookie that scripts cannot read. Without the cookie the API answers nothing but its health, so another program on
  this computer that only knows the port gets nothing.
- A POST must also carry the header `X-Ducklet` and, when a browser names an Origin, the server's own: another
  website can send neither.
- The Content-Security-Policy allows scripts, styles, images and media from this server only. The page puts every
  lesson and learner value on screen as text, never as HTML.

A POST with `Prefer: respond-async` is answered at once with 202 and a job; `GET /api/v1/jobs/<id>` answers 202 until
the work is done and then gives its status and body.
"""

from __future__ import annotations

import gzip
import json
import mimetypes
import re
import secrets
import sys
import time
from collections.abc import Callable
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from socketserver import TCPServer
from typing import TYPE_CHECKING, Any
from urllib.parse import SplitResult, parse_qs, urlsplit

from .app import App
from .errors import Answer, fail, not_found
from .jobs import Busy, Jobs
from .limits import MAX_AUDIO, MAX_BODY
from .log import error
from .routes import answer, find

if TYPE_CHECKING:
    from .brain import Brain
    from .config import Settings
    from .llm import Transport

ASSET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,120}$")
RANGE = re.compile(r"bytes=(\d{0,15})-(\d{0,15})")
VOICE = re.compile(r"/api/v1/voice/([A-Za-z0-9_-]{16,64})")
JOB = re.compile(r"/api/v1/jobs/([A-Za-z0-9_-]{1,64})")
SMALL = 1024  # bytes: shorter texts are sent as they are
TYPES = {".js": "text/javascript", ".woff2": "font/woff2", ".webp": "image/webp"}  # not known on every machine
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
    "connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
SAFE = {"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
LOCKED = "Open the address that Ducklet printed in the terminal."


def _is_text(ctype: str) -> bool:
    return ctype.startswith(("text/", "application/json", "application/javascript", "image/svg+xml"))


def _takes_gzip(accept: str) -> bool:
    for part in accept.lower().split(","):
        name, _, rest = part.partition(";")
        if name.strip() == "gzip":
            return not re.fullmatch(r"\s*q\s*=\s*0(\.0*)?\s*", rest)
    return False


MAX_THROWN_AWAY = 4 * MAX_AUDIO  # bytes of a refused request that are still read


class Handler(BaseHTTPRequestHandler):
    """One request. `make_handler` fills in what the whole server shares."""

    server_version = "ducklet"
    timeout = 60  # seconds a silent connection is kept
    app: App
    jobs: Jobs
    key: str  # in the printed address
    session: str  # in the cookie
    cookie: str
    hosts: frozenset[str]

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - the name in the base class
        """Requests are not logged; problems are (log.py)."""

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """What the standard library refuses by itself (a method nobody knows, a malformed request) as JSON too."""
        self.close_connection = True
        if code == 501:
            self._json(*fail(405, "This address cannot be used like that."))
        else:
            self._json(*fail(code, "That request could not be read.", "bad_request"))

    # sending ------------------------------------------------------------------------------------------------
    def _send(self, status: int, body: bytes, ctype: str, cache: str = "no-store", extra: dict | None = None) -> None:
        headers = {"Content-Type": ctype, "Cache-Control": cache, **SAFE, **(extra or {})}
        asked = getattr(self, "headers", None) or {}
        if _is_text(ctype) and len(body) > SMALL and "Content-Range" not in headers:
            headers["Vary"] = "Accept-Encoding"
            if _takes_gzip(asked.get("Accept-Encoding", "")) and not asked.get("Range"):
                body = gzip.compress(body, 6, mtime=0)
                headers["Content-Encoding"] = "gzip"
                headers.pop("Accept-Ranges", None)
        self.send_response(status)
        for name, value in {**headers, "Content-Length": str(len(body))}.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, data: Any, extra: dict | None = None) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8", "replace")
        self._send(status, body, "application/json; charset=utf-8", extra=extra)

    def _answer(self, status: int, data: Any) -> None:
        if isinstance(data, (bytes, bytearray)):
            self._send(status, bytes(data), "audio/wav")
        else:
            self._json(status, data)

    def _static(self, path: str) -> None:
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        if not ASSET.match(name) or ".." in name:
            return self._json(*not_found())
        try:
            data = resources.files("ducklet").joinpath("ui", *name.split("/")).read_bytes()
        except OSError:
            return self._json(*not_found())
        ending = "." + name.rsplit(".", 1)[-1]
        ctype = TYPES.get(ending) or mimetypes.guess_type(name)[0] or "application/octet-stream"
        if _is_text(ctype):
            ctype += "; charset=utf-8"
        self._ranged(data, ctype, "no-store" if ending in (".html", ".js", ".css") else "max-age=3600")

    def _ranged(self, data: bytes, ctype: str, cache: str) -> None:
        span = RANGE.fullmatch(self.headers.get("Range", "").strip())
        if not span or not (span[1] or span[2]):
            return self._send(200, data, ctype, cache, {"Accept-Ranges": "bytes"})
        size = len(data)  # Safari asks for a video in byte ranges and will not play it otherwise
        start = int(span[1]) if span[1] else max(0, size - int(span[2]))
        end = min(int(span[2]), size - 1) if span[1] and span[2] else size - 1
        if start >= size or start > end:
            return self._send(416, b"", ctype, cache, {"Content-Range": f"bytes */{size}"})
        part = {"Content-Range": f"bytes {start}-{end}/{size}", "Accept-Ranges": "bytes"}
        return self._send(206, data[start : end + 1], ctype, cache, part)

    def _voice(self, ticket: str) -> None:
        """A line of the friend's voice while it is being made: each piece is sent as it comes. A player that
        asks for a byte range (Safari) gets it once the clip is whole."""
        job = self.app.voices.get(ticket)
        if job is None:
            return self._json(*not_found())
        if job.done or self.headers.get("Range", "").strip() not in ("", "bytes=0-"):
            data = job.whole()
            if not data:
                return self._json(*fail(502, "The voice did not answer."))
            return self._ranged(data, "audio/mpeg", "no-store")
        self.send_response(200)
        for name, value in {"Content-Type": "audio/mpeg", "Cache-Control": "no-store", **SAFE}.items():
            self.send_header(name, value)
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if self.command == "HEAD":
            return
        for piece in job.read():
            self.wfile.write(piece)
            self.wfile.flush()

    # who may ask --------------------------------------------------------------------------------------------
    def _is(self, given: str, wanted: str) -> bool:
        return secrets.compare_digest(given.encode("utf-8", "replace"), wanted.encode())

    def _has_cookie(self) -> bool:
        """Read by hand: SimpleCookie stops at the first cookie it does not understand, and every other program on
        127.0.0.1 can have left one."""
        pairs = (part.strip().partition("=") for part in self.headers.get("Cookie", "").split(";"))
        return any(name == self.cookie and self._is(value, self.session) for name, _, value in pairs)

    def _refused(self, method: str, path: str) -> Answer | None:
        """Why this request is not answered, or None. The Host has been checked."""
        if method == "POST":
            origin = self.headers.get("Origin")
            if origin is not None and origin not in {f"http://{h}" for h in self.hosts}:
                return fail(403, "Another website cannot use Ducklet.", "wrong_origin")
        if path not in ("/api/v1/health", "/api/v1/unlock") and not self._has_cookie():
            return fail(401, LOCKED, "locked")
        if method == "POST" and self.headers.get("X-Ducklet") != "1":
            return fail(403, "This page is out of date. Reload it.", "stale_page")
        return None

    # one request --------------------------------------------------------------------------------------------
    def _handle(self) -> None:
        method = "GET" if self.command == "HEAD" else self.command
        url = urlsplit(self.path)
        if self.headers.get("Host", "") not in self.hosts:
            return self._stop(fail(403, "Wrong host.", "wrong_host"))
        if not url.path.startswith("/api/"):
            return self._static(url.path) if method == "GET" else self._not_allowed(["GET"])
        refused = self._refused(method, url.path)
        if refused:
            return self._stop(refused)
        if url.path == "/api/v1/unlock":
            return self._unlock() if method == "POST" else self._not_allowed(["POST"])
        for pattern, give in ((VOICE, self._voice), (JOB, self._job)):
            asked = pattern.fullmatch(url.path)
            if asked:
                return give(asked[1]) if method == "GET" else self._not_allowed(["GET"])
        return self._route(method, url)

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _handle  # noqa: N815

    def _length(self) -> int:
        given = self.headers.get("Content-Length", "0")
        return int(given) if given.isascii() and given.isdecimal() and len(given) < 16 else -1

    def _stop(self, said: Answer, extra: dict | None = None) -> None:
        """An error before the body was read. The body is read and thrown away first: a browser that is still sending
        when the connection closes sees a broken connection and not the answer."""
        left = self._length()
        if left <= MAX_THROWN_AWAY:
            end = time.monotonic() + 10
            while left > 0 and time.monotonic() < end:
                piece = self.rfile.read(min(left, 64 * 1024))
                if not piece:
                    break
                left -= len(piece)
        self._json(*said, extra=extra)

    def _not_allowed(self, takes: list[str]) -> None:
        allow = [*takes, "HEAD"] if "GET" in takes else takes
        self._stop(fail(405, "This address cannot be used like that."), {"Allow": ", ".join(allow)})

    def _body(self) -> dict | None:
        """The JSON object that was sent, or None after an error answer."""
        length = self._length()
        if not 0 <= length <= MAX_BODY:
            self._stop(fail(413, "That is too long."))
            return None
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            json.dumps(body, ensure_ascii=False).encode("utf-8")  # half a character (a lone surrogate) is no text
        except (ValueError, RecursionError):
            body = None
        if not isinstance(body, dict):
            self._json(*fail(400, "That request could not be read."))
            return None
        return body

    def _recording(self) -> dict | None:
        length = self._length()
        if not 0 < length <= MAX_AUDIO:
            self._stop(fail(413, "The recording is empty or too long."))
            return None
        return {"audio": self.rfile.read(length), "mime": self.headers.get("Content-Type", "")}

    def _unlock(self) -> None:
        body = self._body()
        if body is None:
            return
        given = body.get("key")
        if not isinstance(given, str) or not self._is(given, self.key):
            return self._json(*fail(401, LOCKED, "locked"))
        cookie = f"{self.cookie}={self.session}; Path=/; HttpOnly; SameSite=Strict"
        self._json(200, {"ok": True}, {"Set-Cookie": cookie})

    def _job(self, job_id: str) -> None:
        job = self.jobs.get(job_id)
        if job is None:
            return self._json(*fail(404, "That answer is no longer here. Reload the page.", "unknown_job"))
        if job.outcome is None:
            return self._json(202, {"job": job.id, "status": "running"})
        self._answer(*job.outcome)

    def _route(self, method: str, url: SplitResult) -> None:
        route, m, takes = find(method, url.path)
        if route is None or m is None:
            return self._not_allowed(takes) if takes else self._stop(not_found())
        body: dict | None = {}
        if method == "POST":
            body = self._recording() if route.raw else self._body()
        if body is None:
            return
        work = partial(answer, self.app, route, m, parse_qs(url.query), body)
        if method != "POST" or "respond-async" not in self.headers.get("Prefer", "").lower():
            return self._answer(*work())
        try:
            job = self.jobs.start(work)
        except Busy:
            return self._json(*fail(503, "Ducklet is busy. Try again in a moment.", "busy"))
        self._json(202, {"job": job, "status": "running"}, {"Preference-Applied": "respond-async"})


def make_handler(app: App, token: str, port: int) -> type[Handler]:
    """The handler of one server. `token` is the key in the printed address. The cookie is named after the port:
    browsers send a cookie to every port of a host, and two servers would overwrite each other's."""
    shared = {
        "app": app,
        "jobs": Jobs(),
        "key": token,
        "session": secrets.token_urlsafe(24),
        "cookie": f"ducklet-{port}",
        "hosts": frozenset({f"127.0.0.1:{port}", f"localhost:{port}"}),
    }
    return type("Handler", (Handler,), shared)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # a page asks for its scripts, pictures and clips at once: the usual 5 waiting connections refuses some
    request_queue_size = 64

    def server_bind(self) -> None:
        """As HTTPServer does it, without looking up this computer's name: on some networks that takes half a minute,
        and nothing here uses the name."""
        TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name, self.server_port = str(host), int(port)

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A page that went away is no problem; anything else is one line, not a traceback."""
        exc = sys.exc_info()[1]
        if not isinstance(exc, (ConnectionError, TimeoutError)):
            error("connection", exc)


def serve(
    settings: Settings,
    port: int = 8765,
    brain: Brain | None = None,
    transport: Transport | None = None,
    ready: Callable[[Server, str], object] | None = None,
) -> None:
    """Runs until Ctrl-C. Port 0 takes any free one. `ready(server, key)` is called before the first request."""
    app = App(settings, brain=brain, transport=transport)
    key = secrets.token_urlsafe(24)
    server = Server(("127.0.0.1", port), Handler)
    port = server.server_address[1]
    server.RequestHandlerClass = make_handler(app, key, port)
    if ready:
        ready(server, key)
    print(f"Ducklet is at http://127.0.0.1:{port}/#key={key}  (Ctrl-C stops it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
