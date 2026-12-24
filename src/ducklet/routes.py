"""Every address of the API: what may be sent to it and which function of `App` answers. One place checks the shape
of what the page sends, puts one time budget around the work, and turns a failure into an error answer.

A field that is not listed for a route is passed on to its function as it is. A listed one may be missing or null; a
wrong type or a text over its limit is refused before anything is done.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field

from . import __version__
from .app import App
from .calls import Budget, within
from .config import FRIENDS
from .errors import Answer, fail, from_model, with_code
from .files import StorageError
from .limits import (
    LONG_SECONDS,
    MAX_ANSWER_TEXT,
    MAX_CODE,
    MAX_HELP_MESSAGE,
    MAX_MESSAGE,
    MAX_PLAN,
    MAX_PROBLEM,
    MAX_REQUEST_ID,
    MAX_TITLE,
    MAX_WORKING,
)
from .llm import ModelError
from .log import error, warn
from .state import SessionId
from .store import SPEAKS

Query = dict[str, list[str]]
Call = Callable[[App, re.Match, Query, dict], Answer]


@dataclass(frozen=True)
class Field:
    kind: type | tuple[type, ...]
    most: int = 0  # characters
    allowed: tuple[str, ...] = ()

    def problem(self, name: str, value: object) -> Answer | None:
        fits = isinstance(value, self.kind) and (self.kind is bool or not isinstance(value, bool))
        if not fits or (self.allowed and value not in self.allowed):
            return fail(400, f"“{name}” is not what was expected.", "bad_request")
        if self.most and isinstance(value, str) and len(value.strip()) > self.most:
            return fail(400, f"That is too long: up to {self.most:,} characters. Nothing was done.", "too_long")
        return None


@dataclass(frozen=True)
class Route:
    method: str
    path: str  # `<sid>`, `<cid>` and `<job>` stand for an id
    call: Call
    fields: Mapping[str, Field] = field(default_factory=dict)
    seconds: float = 0.0  # its time budget; 0 is the usual one
    raw: bool = False  # the body is a recording, not JSON

    def problem(self, body: dict) -> Answer | None:
        for name, wanted in self.fields.items():
            if body.get(name) is not None:
                found = wanted.problem(name, body[name])
                if found:
                    return found
        return None


IDS = {"<sid>": r"(s-[0-9a-f]{12})", "<cid>": r"(c-[0-9a-f]{12})"}
FLAG, WHOLE, TABLE = Field(bool), Field(int), Field(dict)
FRIEND = Field(str, allowed=tuple(FRIENDS))
CODE = Field(str, MAX_CODE)
LINE = {"text": Field(str, MAX_MESSAGE), "friend": FRIEND, "mood": Field(str, 40)}


def text(most: int) -> Field:
    return Field(str, most)


def page_error(body: dict) -> Answer:
    """An error of the page's own code joins the server's: its kind and its place, never its message."""
    kind, at = str(body.get("kind", "")), str(body.get("at", ""))
    error(
        "page_error",
        type=kind if re.fullmatch(r"[A-Za-z]{1,40}", kind) else "Error",
        at=at if re.fullmatch(r"[\w./-]{1,80}(:\d{1,7}){0,2}", at) else "",
    )
    return 200, {"ok": True}


ROUTES = [
    Route("GET", "/health", lambda app, m, q, b: (200, {"ok": True, "version": __version__})),
    Route("GET", "/lessons", lambda app, m, q, b: app.lessons()),
    Route(
        "POST",
        "/sessions",
        lambda app, m, q, b: app.start(b),
        {"lesson": text(200), "friend": FRIEND, "review": FLAG},
    ),
    Route("GET", "/sessions/<sid>", lambda app, m, q, b: app.get(m[1])),
    Route(
        "POST",
        "/sessions/<sid>/say",
        lambda app, m, q, b: app.say(m[1], b),
        {
            "text": text(MAX_MESSAGE),
            "two_step": FLAG,
            "spoken": Field(list),
            "request_id": text(MAX_REQUEST_ID),
        },
    ),
    Route("POST", "/sessions/<sid>/reply", lambda app, m, q, b: app.reply(m[1])),
    Route("POST", "/sessions/<sid>/finish", lambda app, m, q, b: app.finish(m[1])),
    Route("POST", "/sessions/<sid>/flag", lambda app, m, q, b: app.flag(m[1], b), {"index": WHOLE}),
    Route("POST", "/sessions/<sid>/seen", lambda app, m, q, b: app.seen(m[1], b), {"turn": WHOLE, "ms": WHOLE}),
    Route("GET", "/cards", lambda app, m, q, b: app.cards(q.get("due", ["0"])[0] == "1")),
    Route(
        "POST",
        "/cards/grade",
        lambda app, m, q, b: app.grade(b.get("id") or "", b),
        {"id": text(300), "knew": FLAG, "due": Field((int, float))},
    ),
    Route("POST", "/cards/decline", lambda app, m, q, b: app.decline(b.get("id") or ""), {"id": text(300)}),
    Route("GET", "/settings", lambda app, m, q, b: app.get_settings()),
    Route(
        "POST",
        "/settings",
        lambda app, m, q, b: app.save_settings(b),
        {"friend": FRIEND, "voice": FLAG, "speak": Field(str, allowed=SPEAKS), "ai": TABLE, "voice_settings": TABLE},
    ),
    Route("POST", "/settings/check", lambda app, m, q, b: app.check_ai()),
    Route("POST", "/settings/check/elevenlabs", lambda app, m, q, b: app.check_voice()),
    Route("POST", "/speak", lambda app, m, q, b: app.speak(b), LINE),
    Route("POST", "/speak/stream", lambda app, m, q, b: app.speak_stream(b), LINE),
    Route(
        "POST",
        "/transcribe",
        lambda app, m, q, b: app.transcribe(b["audio"], b["mime"], SessionId(q.get("session", [""])[0])),
        raw=True,
    ),
    Route("GET", "/results", lambda app, m, q, b: app.results()),
    Route("POST", "/page-error", lambda app, m, q, b: page_error(b), {"kind": Field(str), "at": Field(str)}),
    Route(
        "POST",
        "/code",
        lambda app, m, q, b: app.code_start(b),
        {"lesson": text(200), "friend": FRIEND, "fresh": FLAG},
    ),
    Route(
        "POST",
        "/code/add",
        lambda app, m, q, b: app.code_add(b),
        {"title": text(MAX_TITLE), "problem": text(MAX_PROBLEM), "code": CODE},
        seconds=LONG_SECONDS,
    ),
    Route("GET", "/code/<cid>", lambda app, m, q, b: app.code_get(m[1])),
    Route(
        "POST",
        "/code/<cid>/understand",
        lambda app, m, q, b: app.code_understand(m[1], b),
        {"said": text(MAX_ANSWER_TEXT), "how": text(MAX_WORKING)},
    ),
    Route("POST", "/code/<cid>/plan", lambda app, m, q, b: app.code_plan(m[1], b), {"plan": text(MAX_PLAN)}),
    Route("POST", "/code/<cid>/run", lambda app, m, q, b: app.code_run(m[1], b), {"code": CODE}),
    Route(
        "POST",
        "/code/<cid>/help",
        lambda app, m, q, b: app.code_help(m[1], b),
        {"code": CODE, "message": text(MAX_HELP_MESSAGE), "idle": FLAG},
    ),
    Route("POST", "/code/<cid>/puzzle", lambda app, m, q, b: app.code_puzzle(m[1], b), {"order": Field(list)}),
    Route("POST", "/code/<cid>/probe", lambda app, m, q, b: app.code_probe(m[1], b), {"said": text(MAX_ANSWER_TEXT)}),
    Route("POST", "/code/<cid>/match", lambda app, m, q, b: app.code_match(m[1], b)),
    Route("POST", "/code/<cid>/trace", lambda app, m, q, b: app.code_trace(m[1], b), {"test": WHOLE}),
    Route(
        "POST",
        "/code/<cid>/predict",
        lambda app, m, q, b: app.code_predict(m[1], b),
        {"stop": WHOLE, "said": text(MAX_WORKING), "run": text(40)},
    ),
    Route(
        "POST",
        "/code/<cid>/explain",
        lambda app, m, q, b: app.code_explain(m[1], b),
        {"friend": FRIEND},
        seconds=LONG_SECONDS,
    ),
]


def _pattern(path: str) -> re.Pattern[str]:
    for name, form in IDS.items():
        path = path.replace(name, form)
    return re.compile("/api/v1" + path)


_COMPILED = [(route, _pattern(route.path)) for route in ROUTES]


def find(method: str, path: str) -> tuple[Route | None, re.Match | None, list[str]]:
    """The route for a request, its match, and the methods this address does take."""
    takes = []
    for route, pattern in _COMPILED:
        m = pattern.fullmatch(path)
        if m and route.method == method:
            return route, m, [method]
        if m:
            takes.append(route.method)
    return None, None, takes


def answer(app: App, route: Route, m: re.Match, query: Query, body: dict) -> Answer:
    """Never raises: one bad request must not stop the server."""
    wrong = route.problem(body)
    if wrong:
        return wrong
    body = {name: value for name, value in body.items() if value is not None or name not in route.fields}
    about = m[1] if m.re.groups else ""
    traced = route.method == "POST" and route.path.startswith("/code/<cid>/")
    steps = app.tracer.request(about, route.path.rsplit("/", 1)[1]) if traced else nullcontext()
    try:
        with steps, within(Budget(route.seconds or app.settings.answer_seconds)):
            status, data = route.call(app, m, query, body)
            if traced:
                app.tracer.note(status=status)
        return status, with_code(status, data)
    except StorageError as exc:
        error(exc.code, exc, route=route.path, id=about)
        return fail(503, exc.words, exc.code)
    except ModelError as exc:
        warn(exc.code, exc, route=route.path, id=about)
        return from_model(exc)
    except Exception as exc:  # noqa: BLE001 - see above
        error("internal", exc, route=route.path, id=about)
        return fail(500, "Something went wrong. Try again.", "internal")
