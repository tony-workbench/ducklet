"""How a busy Gemini is waited for, and that every setting the code reads is written down."""
import email.message
import io
import re
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from ducklet import llm

ROOT = Path(__file__).resolve().parents[1]


class Opener:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), 0

    def open(self, request, timeout):
        assert timeout
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, bytes):
            return io.BytesIO(answer)
        status, wait = answer
        headers = email.message.Message()
        if wait:
            headers["Retry-After"] = wait
        raise urllib.error.HTTPError("https://x", status, "", headers, io.BytesIO(b"{}"))


def transport(monkeypatch, *answers):
    opener, waits = Opener(answers), []
    monkeypatch.setattr(urllib.request, "build_opener", lambda *a: opener)
    return llm.GeminiTransport("k", sleep=waits.append), opener, waits


def test_a_busy_service_is_waited_for_as_long_as_it_asks_up_to_a_limit(monkeypatch):
    t, opener, waits = transport(monkeypatch, (429, "7"), (503, None), (429, "9000"), b"{}")
    assert t.post("m", {}) == {} and opener.calls == 4
    assert waits == [7, 3.0, llm.MAX_WAIT]


def test_a_refused_request_is_sent_once(monkeypatch):
    t, opener, waits = transport(monkeypatch, (400, "5"))
    with pytest.raises(llm.ModelError, match="400"):
        t.post("m", {})
    assert opener.calls == 1 and waits == []


def test_every_setting_is_written_down():
    code = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "ducklet").glob("*.py"))
    docs = "".join((ROOT / f).read_text(encoding="utf-8") for f in (".env.example", "docs/use.md", "docs/design.md"))
    missing = {n for n in re.findall(r'"(DUCKLET_[A-Z_]+[A-Z])"', code) if n not in docs}
    assert not missing
