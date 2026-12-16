"""The local trace: off by default, one line per step, never a key."""

import json

from conftest import clear_text

from ducklet import trace
from ducklet.__main__ import main
from ducklet.app import App
from ducklet.brain import MockBrain
from ducklet.config import load_settings

KEY = "made-up-service-key-0123456789"
STEP_KEYS = {"time", "session", "lesson", "friend", "step", "turn", "learner", "decided", "checks", "line", "tokens",
             "log_entries", "held_total"}


class Counted:
    """Stands in for a model: only its usage count is read."""

    def __init__(self):
        self.usage = {}

    def used(self, task, tokens_in, tokens_out):
        row = self.usage.setdefault(task, {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0})
        row["calls"], row["input_tokens"], row["output_tokens"] = row["calls"] + 1, row["input_tokens"] + tokens_in, row["output_tokens"] + tokens_out


class LeakyBrain(MockBrain):
    """Counts tokens like a model brain, and writes a first draft that is refused and holds a key."""

    def __init__(self):
        self.model = self.fast = Counted()
        self.check = Counted()
        self.drafts = 0

    def judge(self, *args, **kwargs):
        self.model.used("judge", 100, 10)
        return super().judge(*args, **kwargs)

    def speak(self, *args, **kwargs):
        self.fast.used("speak", 50, 5)
        self.drafts += 1
        if self.drafts == 1:
            return f"That is right, well done, the key is {KEY}."
        return super().speak(*args, **kwargs)

    def leak(self, *args, **kwargs):
        self.check.used("leak", 20, 2)
        return super().leak(*args, **kwargs)


def traced(settings, brain=None):
    settings.trace = True
    return App(settings, brain=brain)


def lines_of(settings, sid):
    return [json.loads(line) for line in (settings.state_dir / "traces" / f"{sid}.jsonl").read_text(encoding="utf-8").splitlines()]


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
    lines = lines_of(settings, sid)
    assert [(l["step"], l.get("turn")) for l in lines] == [("turn", 1), ("turn", 2), ("turn", 3), ("end", None)]
    first, help_, second, end = lines
    assert set(first) == STEP_KEYS and first["session"] == sid and first["lesson"] == "demo/tea" and first["friend"] == "leo"
    assert first["learner"] == "There is something about the temperature."
    said = [e for e in state["log"] if e["who"] == "friend"]
    assert first["line"] == said[1]["text"] and first["decided"]["move"] == said[1]["move"] and first["decided"]["focus"] == said[1]["focus"]
    assert first["decided"]["about"] == state["log"][1]["about"] and set(first["decided"]["statuses"]) == set(state["points"])
    assert first["checks"][-1]["draft"] == first["line"] and first["checks"][-1]["verdict"] in ("passed", "fixed line")
    assert help_["learner"] == "I don't know." and help_["decided"]["help_level"] == 1 and help_["decided"]["move"] == "help"
    assert second["decided"]["about"] and second["decided"]["statuses"][lesson.points[0]["id"]] == "clear"
    assert end["turns"] == 3 and end["points"] == len(lesson.points) and end["clear"] == 1 and end["on_your_own"] <= 1
    assert first["tokens"] == {"calls": 0, "input": 0, "output": 0}  # the built-in rules use no tokens


def test_the_checks_and_the_tokens_of_a_turn(settings):
    app = traced(settings, LeakyBrain())
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    app.say(s["id"], {"text": "There is something about the temperature.", "two_step": True})
    app.reply(s["id"])
    [line] = lines_of(settings, s["id"])
    refused, passed = line["checks"]
    assert refused["verdict"] == "refused" and refused["kind"] in ("no_question", "grade") and refused["ran"] == ["shape"]
    assert passed == {"by": "friend", "draft": line["line"], "ran": ["shape", "terms", "leak"], "verdict": "passed"}
    # one judgement, two drafts, one leak check on the draft that got that far: counted across both halves of the turn
    assert line["tokens"] == {"calls": 4, "input": 100 + 2 * 50 + 20, "output": 10 + 2 * 5 + 2}
    app.say(s["id"], {"text": "And the leaves."})
    assert lines_of(settings, s["id"])[1]["tokens"]["calls"] < 4 + 4, "a step counts only its own tokens"


def test_no_key_is_ever_written(settings, monkeypatch):
    settings.api_key = KEY
    monkeypatch.setenv("GEMINI_API_KEY", "made-up-environment-key")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "made-up-voice-key")
    app = traced(settings, LeakyBrain())
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    app.say(s["id"], {"text": f"Is the answer {KEY} or made-up-environment-key or made-up-voice-key?",
                      "spoken": [{"speaking_ms": 4000, "pauses": [], "transcript": f"Is the answer {KEY} or made-up-environment-key or made-up-voice-key?"}]})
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
    assert "learner: There is something about the temperature." in out and "move:" in out and "said:" in out and "end: 1 turns" in out
    assert main(["trace", "s-000000000000"]) == 1
    assert main(["trace", "../settings"]) == 1



def test_settings_made_under_the_apps_first_name_still_work(tmp_path):
    assert load_settings(root=tmp_path, env={"STUDYFRIEND_TRACE": "1"}).trace is True
    assert load_settings(root=tmp_path, env={}).state_dir == tmp_path / ".ducklet"
    (tmp_path / ".studyfriend").mkdir()
    assert load_settings(root=tmp_path, env={}).state_dir == tmp_path / ".studyfriend"
    (tmp_path / ".ducklet").mkdir()
    assert load_settings(root=tmp_path, env={}).state_dir == tmp_path / ".ducklet"
