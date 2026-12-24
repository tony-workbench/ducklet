import http.client
import io
import json
import os
import shutil
import socket
import sys
import threading
import urllib.error
from contextlib import contextmanager
from dataclasses import replace
from email.message import Message
from pathlib import Path

import pytest

from ducklet.app import App
from ducklet.config import load_settings
from ducklet.lessons import find_lesson
from ducklet.pool import POOL
from ducklet.web import Handler, Server, make_handler

# Every wall around the learner's program but the time limit. What Windows does promise is tested there too.
walls = pytest.mark.skipif(
    sys.platform == "win32", reason="on Windows only the time limit guards the learner's program (docs/design.md)"
)
posix_modes = pytest.mark.skipif(os.name != "posix", reason="Windows has no file modes (docs/use.md, Your data)")

FIXTURES = Path(__file__).parent / "fixtures" / "lessons"


LOOPBACK = ("127.0.0.1", "::1", "localhost")


class NetworkBlocked(OSError):
    """A test tried to reach another computer."""


@pytest.fixture(autouse=True)
def alone(monkeypatch):
    """A test never sees a key or a setting of the developer's own environment, and never reaches another host."""
    for name in list(os.environ):
        if name.endswith("_API_KEY") or name.endswith("_TOKEN") or name.startswith("DUCKLET_"):
            monkeypatch.delenv(name)
    connect, look_up = socket.socket.connect, socket.getaddrinfo

    def only_here(sock, address):
        if sock.family != getattr(socket, "AF_UNIX", None) and address[0] not in LOOPBACK:
            raise NetworkBlocked(f"a test tried to connect to {address[0]}")
        return connect(sock, address)

    def look_up_here(host, *args, **kwargs):
        if host not in LOOPBACK:
            raise NetworkBlocked(f"a test tried to look up {host}")
        return look_up(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", only_here)
    monkeypatch.setattr(socket, "getaddrinfo", look_up_here)
    POOL.close()
    yield
    POOL.close()


class Page:
    """A client of a running server that has opened the printed address: it has the cookie and sends the header."""

    app: App

    def __init__(self, server, key: str):
        self.port, self.key = server.server_address[1], key
        self.headers = {"X-Ducklet": "1"}
        _, headers, _ = self.raw("POST", "/unlock", {"key": key})
        self.headers["Cookie"] = headers["Set-Cookie"].split(";")[0]

    def raw(self, method, path, body=None, headers=None, api=True):
        """(status, headers, bytes). `body` is sent as JSON unless it is bytes; a header given as None is left out."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        sent = {k: v for k, v in {**self.headers, **(headers or {})}.items() if v is not None}
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        try:
            conn.request(method, ("/api/v1" if api else "") + path, data, sent)
            answer = conn.getresponse()
            return answer.status, answer.headers, answer.read()
        finally:
            conn.close()

    def call(self, method, path, body=None, headers=None):
        """(status, parsed JSON)"""
        status, _, data = self.raw(method, path, body, headers)
        return status, json.loads(data)

    def get(self, path):
        return self.call("GET", path)

    def post(self, path, body=None):
        return self.call("POST", path, body or {})


@contextmanager
def serving(settings, brain=None, transport=None):
    """The real server on a free port, and a `Page` for it. `page.app` is the App behind it."""
    app = App(settings, brain=brain, transport=transport)
    server = Server(("127.0.0.1", 0), Handler)
    server.RequestHandlerClass = make_handler(app, "the-printed-key", server.server_address[1])
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    try:
        page = Page(server, "the-printed-key")
        page.app = app
        yield page
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def page(settings):
    with serving(settings) as made:
        yield made


class Wire:
    """Stands in for the network: keeps every request and answers from a list (bytes, a dict sent as JSON, or
    an exception to raise). Use it in place of a module's `_open`."""

    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def __call__(self, request, timeout):
        self.requests.append(request)
        answer = self.answers.pop(0) if self.answers else {}
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer if isinstance(answer, bytes) else json.dumps(answer).encode())


def http_error(code: int, body: dict | None = None):
    return urllib.error.HTTPError(
        "https://service.example/", code, "error", Message(), io.BytesIO(json.dumps(body or {}).encode())
    )


def no_network(request, timeout):
    raise AssertionError(f"a request was sent to {request.full_url}")


@pytest.fixture
def settings(tmp_path):
    lessons = tmp_path / "lessons"  # a copy: explaining a problem writes a lesson of its own
    s = replace(load_settings(root=tmp_path, env={}), lessons_dir=lessons)
    shutil.copytree(FIXTURES, s.lessons_dir)
    return s


@pytest.fixture
def lesson():
    return find_lesson(FIXTURES, "tea")


CODE_LESSON = """# Count the vowels

## The problem

Write a function that counts how many vowels a piece of text has, in upper or lower case.

## Your code

```python
def count_vowels(text):
    count = 0
    for ch in text.lower():
        if ch in "aeiou":
            count += 1
    return count
```
"""

CODE_POINTS = [
    {
        "id": "p1",
        "name": "Running count",
        "statement": "The count starts at zero and grows by one for every vowel found.",
        "why": "A counter that starts anywhere else would be off for every text.",
        "terms": ["counter", "starts at zero"],
        "keywords": [["zero", "0", "starts at"], ["counter", "count", "grows by one"]],
        "misconceptions": ["I think the count can start at one because every text has a vowel."],
        "cloze": "The ____ starts at ____ and grows by one per vowel.",
        "links": [],
        "lines": [2, 2],
    },
    {
        "id": "p2",
        "name": "Lower case first",
        "statement": "The loop walks over the text in lower case so capital vowels count too.",
        "why": "Without lower() an A or an E would not match the string of small vowels.",
        "terms": ["lower case", "capital"],
        "keywords": [["lower", "lowercase", "lower case"], ["capital", "upper", "uppercase"]],
        "misconceptions": ["I believe the in test already ignores whether a letter is a capital."],
        "cloze": "The text is turned to ____ case so ____ vowels count too.",
        "links": ["p1"],
        "lines": [3, 3],
    },
    {
        "id": "p3",
        "name": "Membership test",
        "statement": "Each character is checked with in against the five vowels.",
        "why": "The in test on a string is true only when the character is one of its letters.",
        "terms": ["membership", "five vowels"],
        "keywords": [["in", "membership", "contained"], ["aeiou", "five vowels", "vowel string"]],
        "misconceptions": ["I think in compares the whole word with aeiou at once."],
        "cloze": "Each character is checked with ____ against the ____.",
        "links": ["p2"],
        "lines": [4, 5],
    },
]


def make_code_lesson(folder: Path, name: str = "vowels"):
    """A tiny code lesson and its rubric in `folder`, the way codelessons.py and prep.code_points make them."""
    from ducklet.lessons import load_lesson

    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.md").write_text(CODE_LESSON, encoding="utf-8")
    points = [{**p, "section": "s2"} for p in CODE_POINTS]
    (folder / f"{name}.rubric.json").write_text(
        json.dumps({"lesson": name, "title": "Count the vowels", "points": points}), encoding="utf-8"
    )
    return load_lesson(folder / f"{name}.md")


@pytest.fixture
def code_lesson(tmp_path):
    return make_code_lesson(tmp_path / "lessons" / "code")


def clear_text(point):
    return point["statement"] + " " + point["why"]
