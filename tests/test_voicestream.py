"""The friend's voice played while it is being made (voicestream.py, App.speak_stream, GET /api/v1/voice/...)."""

import threading

import pytest
from conftest import serving

from ducklet import session
from ducklet.voicestream import Voices


def test_a_clip_is_read_while_it_is_made_and_kept_once_whole(tmp_path):
    second = threading.Event()
    made = []

    def make():
        made.append(1)
        yield b"one-"
        second.wait(60)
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
    fake = FakeEleven()
    with serving(settings) as page:
        app = page.app
        monkeypatch.setattr(app, "eleven", lambda: fake)
        monkeypatch.setattr(app, "can_talk", lambda: True)
        voices = {f: "v" * 20 for f in ("mia", "leo", "rin", "kai", "roxy")}
        monkeypatch.setattr(app.voice_settings, "voices", lambda: voices)
        yield app, fake, page


def test_the_page_gets_a_url_that_plays_the_line(served):
    _, _, page = served
    status, data = page.post("/speak/stream", {"text": "What happens next?", "friend": "leo", "mood": "curious"})
    assert status == 200 and data["url"].startswith("api/v1/voice/")
    path = data["url"].removeprefix("api/v1")
    status, headers, body = page.raw("GET", path)
    assert status == 200 and headers["Content-Type"] == "audio/mpeg"
    assert body.startswith(b"ID3-") and body.endswith(b"What happens next?")
    assert page.raw("GET", path, headers={"Range": "bytes=0-3"})[2] == b"ID3-"  # Safari asks for ranges
    assert page.raw("GET", path, headers={"Cookie": None})[0] == 401
    assert page.raw("GET", f"/voice/{'a' * 24}")[0] == 404


def test_without_elevenlabs_the_page_falls_back_to_the_whole_clip(served, monkeypatch):
    app, _, page = served
    monkeypatch.setattr(app, "eleven", lambda: None)
    assert page.post("/speak/stream", {"text": "Hi?", "friend": "mia"}) == (200, {"url": None})


def test_a_session_start_makes_the_friends_openers(served, lesson):
    app, fake, _ = served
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

    js = (Path(__file__).resolve().parents[1] / "src/ducklet/ui/strings-session.js").read_text(encoding="utf-8")
    line = re.search(r"thinkAloud: \[(.*?)\]", js, re.S).group(1)
    assert re.findall(r"'([^']*)'", line) == session.THINK_ALOUD
