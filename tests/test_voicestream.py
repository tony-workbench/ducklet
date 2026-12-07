"""The friend's voice played while it is being made (voicestream.py, App.speak_stream, GET /api/v1/voice/...)."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from studyfriend import session
from studyfriend.app import App
from studyfriend.voicestream import Voices
from studyfriend.web import make_handler
from http.server import ThreadingHTTPServer


def test_a_clip_is_read_while_it_is_made_and_kept_once_whole(tmp_path):
    second = threading.Event()
    made = []

    def make():
        made.append(1)
        yield b"one-"
        second.wait(5)
        yield b"two"

    voices = Voices(tmp_path)
    ticket = voices.start("line", make)
    pieces = voices.get(ticket).read()
    assert next(pieces) == b"one-"  # the first piece plays before the rest exists
    second.set()
    assert next(pieces) == b"two" and list(pieces) == []
    assert voices.start("line", make) == ticket and len(made) == 1  # asked again: the same clip, made once
    assert [p.read_bytes() for p in tmp_path.glob("*.mp3")] == [b"one-two"]
    fresh = Voices(tmp_path)  # later, from the cache on disk, with no call
    assert fresh.get(fresh.start("line", lambda: pytest.fail("made again"))).whole() == b"one-two"


def test_a_clip_that_fails_ends_and_is_not_kept(tmp_path):
    def make():
        yield b"half"
        raise RuntimeError("cut off")

    voices = Voices(tmp_path)
    job = voices.get(voices.start("line", make))
    assert job.whole() == b"half" and job.failed and not list(tmp_path.glob("*.mp3"))


class FakeEleven:
    def __init__(self):
        self.said = []

    def stream(self, voice_id, text, model, audio_format="mp3_44100_128"):
        self.said.append(text)
        yield b"ID3-"
        yield text.encode()


@pytest.fixture
def served(settings, monkeypatch):
    app = App(settings)
    fake = FakeEleven()
    monkeypatch.setattr(app, "eleven", lambda: fake)
    monkeypatch.setattr(app, "can_talk", lambda: True)
    monkeypatch.setattr(app.partners, "voices", lambda: {f: "v" * 20 for f in ("mia", "leo", "rin", "kai", "roxy")})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), None)
    srv.RequestHandlerClass = make_handler(app, "tok", srv.server_address[1])
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield app, fake, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def post(base, path, body, token="tok"):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "X-Page-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def test_the_page_gets_a_url_that_plays_the_line(served):
    app, fake, base = served
    status, data = post(base, "/api/v1/speak/stream", {"text": "What happens next?", "friend": "leo", "mood": "curious"})
    assert status == 200 and data["url"].startswith("api/v1/voice/")
    with urllib.request.urlopen(f"{base}/{data['url']}", timeout=10) as r:
        assert r.headers["Content-Type"] == "audio/mpeg"
        body = r.read()
    assert body.startswith(b"ID3-") and body.endswith(b"What happens next?")
    assert post(base, "/api/v1/speak/stream", {"text": "x"}, token="wrong")[0] == 403  # a ticket needs the page's token
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(f"{base}/api/v1/voice/{'a' * 24}", timeout=10)


def test_without_elevenlabs_the_page_falls_back_to_the_whole_clip(served, monkeypatch):
    app, _, base = served
    monkeypatch.setattr(app, "eleven", lambda: None)
    assert post(base, "/api/v1/speak/stream", {"text": "Hi?", "friend": "mia"}) == (200, {"url": None})


def test_a_session_start_makes_the_friends_openers(served, lesson):
    app, fake, base = served
    status, view = app.start({"lesson": f"{lesson.set}/{lesson.id}", "friend": "leo"})
    assert status == 200
    for _ in range(50):
        if len(fake.said) >= len(session.GOT_IT["leo"]):
            break
        threading.Event().wait(0.05)
    assert {" ".join(t.split()) for t in session.GOT_IT["leo"]} <= {t.split("] ", 1)[-1] for t in fake.said}


def test_the_page_and_the_server_have_the_same_think_aloud_lines():
    import re
    from pathlib import Path

    js = (Path(__file__).resolve().parents[1] / "src/studyfriend/ui/session.js").read_text(encoding="utf-8")
    line = re.search(r"export const THINK_ALOUD = \[(.*?)\];", js).group(1)
    assert re.findall(r"'([^']*)'", line) == session.THINK_ALOUD
