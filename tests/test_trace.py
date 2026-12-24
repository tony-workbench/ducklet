"""The local trace: off by default, one line per step, never a key."""

import json
import time
from dataclasses import replace

import pytest
from conftest import clear_text, serving

from ducklet import trace
from ducklet.__main__ import main
from ducklet.app import App
from ducklet.brain import MockBrain
from ducklet.calls import ModelError, calling
from ducklet.config import load_settings

KEY = "made-up-service-key-0123456789"
STEP_KEYS = {
    "time",
    "session",
    "lesson",
    "friend",
    "step",
    "turn",
    "learner",
    "decided",
    "checks",
    "line",
    "tokens",
    "log_entries",
    "held_total",
    "received",
    "first_call",
    "answered",
    "seconds",
    "stages",
    "calls",
    "app",
    "prompts",
}


def used(task, tokens_in, tokens_out):
    """What one model call leaves behind."""
    with calling(task, "a-model", "Gemini", system="be a friend") as call:
        call.input, call.output, call.cached, call.attempts = tokens_in, tokens_out, tokens_in // 2, 1


class LeakyBrain(MockBrain):
    """Counts tokens like a model brain, and writes a first draft that is refused and holds a key."""

    def __init__(self):
        self.drafts = 0

    def judge(self, *args, **kwargs):
        used("judge", 100, 10)
        return super().judge(*args, **kwargs)

    def speak(self, *args, **kwargs):
        used("speak", 50, 5)
        self.drafts += 1
        if self.drafts == 1:
            return f"That is right, well done, the key is {KEY}."
        return super().speak(*args, **kwargs)

    def leak(self, *args, **kwargs):
        used("leak", 20, 2)
        return super().leak(*args, **kwargs)


def traced(settings, brain=None):
    return App(replace(settings, trace=True, trace_text=True), brain=brain)


def lines_of(settings, sid):
    return [
        json.loads(line)
        for line in (settings.state_dir / "traces" / f"{sid}.jsonl").read_text(encoding="utf-8").splitlines()
    ]


def test_the_trace_is_off_by_default(settings, tmp_path):
    assert settings.trace is False
    assert load_settings(root=tmp_path, env={"DUCKLET_TRACE": "1"}).trace is True
    assert load_settings(root=tmp_path, env={"DUCKLET_TRACE": "0"}).trace is False
    app = App(settings)
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    app.say(s["id"], {"text": "It is about tea."})
    app.say(s["id"], {"text": "I don't know."})
    app.finish(s["id"])
    assert not (settings.state_dir / "traces").exists()


def test_each_step_writes_one_line(settings, lesson):
    app = traced(settings)
    _, s = app.start({"lesson": "demo/tea", "friend": "leo"})
    sid = s["id"]
    assert not (settings.state_dir / "traces").exists(), "the hello line is no step"
    app.say(sid, {"text": "There is something about the temperature.", "two_step": True})
    assert not (settings.state_dir / "traces" / f"{sid}.jsonl").exists(), "half a turn is no step"
    app.reply(sid)
    app.reply(sid)  # asked twice: still one line
    app.say(sid, {"text": "I don't know."})
    app.say(sid, {"text": clear_text(lesson.points[0])})
    app.finish(sid)
    app.finish(sid)
    state = app.store.session(sid)
    assert state is not None
    lines = lines_of(settings, sid)
    assert [(l["step"], l.get("turn")) for l in lines] == [("turn", 1), ("turn", 2), ("turn", 3), ("end", None)]
    first, help_, second, end = lines
    assert (
        set(first) == STEP_KEYS
        and first["session"] == sid
        and first["lesson"] == "demo/tea"
        and first["friend"] == "leo"
    )
    assert first["learner"] == "There is something about the temperature."
    said = [e for e in state["log"] if e["who"] == "friend"]
    assert (
        first["line"] == said[1]["text"]
        and first["decided"]["move"] == said[1]["move"]
        and first["decided"]["focus"] == said[1]["focus"]
    )
    assert first["decided"]["about"] == state["log"][1]["about"] and set(first["decided"]["statuses"]) == set(
        state["points"]
    )
    assert first["checks"][-1]["draft"] == first["line"] and first["checks"][-1]["verdict"] in ("passed", "fixed line")
    assert (
        help_["learner"] == "I don't know."
        and help_["decided"]["help_level"] == 1
        and help_["decided"]["move"] == "help"
    )
    assert second["decided"]["about"] and second["decided"]["statuses"][lesson.points[0]["id"]] == "clear"
    assert end["turns"] == 3 and end["points"] == len(lesson.points) and end["clear"] == 1 and end["on_your_own"] <= 1
    assert first["tokens"] == {"calls": 0, "input": 0, "output": 0, "cached": 0}  # the built-in rules use no tokens


def test_the_checks_and_the_tokens_of_a_turn(settings):
    app = traced(settings, LeakyBrain())
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    app.say(s["id"], {"text": "There is something about the temperature.", "two_step": True})
    app.reply(s["id"])
    [line] = lines_of(settings, s["id"])
    refused, passed = line["checks"]
    assert (
        refused["verdict"] == "refused" and refused["kind"] in ("no_question", "grade") and refused["ran"] == ["shape"]
    )
    assert passed == {"by": "friend", "draft": line["line"], "ran": ["shape", "terms", "leak"], "verdict": "passed"}
    # one judgement, two drafts, one leak check on the draft that got that far: counted across both halves of the turn
    assert line["tokens"] == {"calls": 4, "input": 100 + 2 * 50 + 20, "output": 10 + 2 * 5 + 2, "cached": 110}
    app.say(s["id"], {"text": "And the leaves."})
    assert lines_of(settings, s["id"])[1]["tokens"]["calls"] < 4 + 4, "a step counts only its own tokens"


def test_no_key_is_ever_written(settings, monkeypatch):
    settings = replace(settings, api_key=KEY)
    monkeypatch.setenv("GEMINI_API_KEY", "made-up-environment-key")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "made-up-voice-key")
    app = traced(settings, LeakyBrain())
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    app.say(
        s["id"],
        {
            "text": f"Is the answer {KEY} or made-up-environment-key or made-up-voice-key?",
            "spoken": [
                {
                    "speaking_ms": 4000,
                    "pauses": [],
                    "transcript": f"Is the answer {KEY} or made-up-environment-key or made-up-voice-key?",
                }
            ],
        },
    )
    app.say(s["id"], {"text": "I don't know."})
    app.finish(s["id"])
    text = (settings.state_dir / "traces" / f"{s['id']}.jsonl").read_text(encoding="utf-8")
    assert "***" in text, "the refused draft and the message are in the trace, with the keys taken out"
    for secret in (KEY, "made-up-environment-key", "made-up-voice-key"):
        assert secret not in text
    for never in ("speaking_ms", "pauses", "delivery", "audio", "camera", "marked", "api_key"):
        assert never not in text, never
    shown = trace.show(lines_of(settings, s["id"]))
    assert KEY not in shown and "refused" in shown


def test_the_command_prints_a_readable_view(settings, tmp_path, capsys, monkeypatch):
    app = traced(settings)
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    app.say(s["id"], {"text": "There is something about the temperature."})
    app.finish(s["id"])
    monkeypatch.setenv("DUCKLET_STATE", str(settings.state_dir))
    monkeypatch.chdir(tmp_path)
    assert main(["trace"]) == 0
    assert capsys.readouterr().out.strip() == s["id"]
    assert main(["trace", s["id"]]) == 0
    out = capsys.readouterr().out
    assert f"session {s['id']}  lesson demo/tea  friend mia" in out
    assert (
        "learner: There is something about the temperature." in out
        and "move:" in out
        and "said:" in out
        and "end: 1 turns" in out
    )
    assert main(["trace", "s-000000000000"]) == 1
    assert main(["trace", "../settings"]) == 1


def test_a_turn_shows_its_calls_its_stages_and_the_versions(settings):
    app = traced(settings, LeakyBrain())
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    app.say(s["id"], {"text": "There is something about the temperature.", "two_step": True})
    app.reply(s["id"])
    app.seen(s["id"], {"turn": 1, "ms": 1234})
    line, seen = lines_of(settings, s["id"])
    assert [c["task"] for c in line["calls"]] == ["judge", "speak", "speak", "leak"]
    assert line["calls"][0]["cached"] == 50 and line["calls"][0]["prompt"] and line["calls"][0]["outcome"] == "ok"
    assert [p["name"] for p in line["stages"]] == ["hear", "reply"]
    assert line["received"] <= line["first_call"] <= line["answered"]
    assert line["app"] == trace.app_version() and line["prompts"].startswith("code:")
    assert (seen["step"], seen["turn"], seen["ms"]) == ("seen", 1, 1234)
    shown = trace.show([line, seen])
    assert "call:    judge a-model" in shown and "50 cached" in shown and "on screen after 1234 ms" in shown


def test_a_turn_that_could_not_be_judged_is_traced(settings):
    class Down(MockBrain):
        def judge(self, *args, **kwargs):
            with calling("judge", "a-model", "Gemini"):
                raise ModelError("no answer", "timeout", "Gemini")

    app = traced(settings, Down())
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    assert app.say(s["id"], {"text": "my own words"})[1]["again"]
    [line] = lines_of(settings, s["id"])
    assert (line["step"], line["turn"], line["code"]) == ("failed", 1, "timeout")
    assert line["calls"][0]["outcome"] == "timeout" and "my own words" not in json.dumps(line)


def test_a_trace_that_cannot_be_written_never_stops_an_answer(settings, monkeypatch, capsys):
    app = traced(settings)
    settings.state_dir.mkdir(exist_ok=True)
    (settings.state_dir / "traces").write_text("a file where the folder should be")
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    assert app.say(s["id"], {"text": "It is about tannins."})[0] == 200
    assert app.finish(s["id"])[1]["done"]
    monkeypatch.setattr(trace, "step_line", lambda *a: 1 / 0)
    assert app.reply(s["id"])[0] == 200
    assert "trace_not_written" in capsys.readouterr().err


def test_code_steps_and_server_errors_join_one_timeline(settings, monkeypatch, tmp_path, capsys):
    settings = replace(settings, trace=True)
    with serving(settings) as page:
        _, attempt = page.post("/code", {"lesson": "code/average"})
        cid = attempt["id"]
        page.post(f"/code/{cid}/run", {"code": "def average(nums):\n    return 0  # my own words"})
        page.post("/page-error", {"kind": "TypeError", "at": "app.js:7"})
        _, s = page.post("/sessions", {"lesson": "demo/tea"})
        page.post(f"/sessions/{s['id']}/say", {"text": "It is about tannins."})
    [line] = lines_of(settings, cid)
    assert (line["step"], line["status"], line["attempt"]) == ("run", 200, cid) and line["seconds"] > 0
    assert "my own words" not in json.dumps(line)
    monkeypatch.setenv("DUCKLET_STATE", str(settings.state_dir))
    monkeypatch.chdir(tmp_path)
    capsys.readouterr()
    assert main(["trace", "--all"]) == 0
    rows = capsys.readouterr().out.splitlines()
    assert rows == sorted(rows) and len(rows) == 3
    assert any("page_error" in r and "app.js:7" in r for r in rows) and any(cid in r and "run" in r for r in rows)
    assert main(["trace", "--since", "5"]) == 0 and len(capsys.readouterr().out.splitlines()) == 3
    assert main(["trace", cid]) == 0 and f"attempt {cid}" in capsys.readouterr().out


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="the time zone can be set on POSIX only")
def test_times_are_shown_on_this_computers_clock_with_the_offset(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Kolkata")
    time.tzset()
    try:
        assert trace._local("2026-12-21T20:00:00Z") == "2026-12-22 01:30:00 +0530"
        assert trace._local("odd") == "odd"
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_trace_without_texts_says_what_was_decided_and_not_what_was_said(settings):
    app = App(replace(settings, trace=True), brain=LeakyBrain())
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    _, s = app.say(s["id"], {"text": "There is something about the temperature."})
    app.finish(s["id"])
    lines = lines_of(settings, s["id"])
    kept = json.dumps(lines)
    assert "temperature" not in kept and s["line"]["text"] not in kept and "well done" not in kept
    refused, passed = lines[0]["checks"]
    assert (refused["verdict"], refused["kind"], passed["verdict"]) == ("refused", "no_question", "passed")
    assert lines[0]["decided"]["statuses"] and lines[0]["tokens"]["calls"]
    assert "not written" in trace.show(lines) and "refused" in trace.show(lines)
