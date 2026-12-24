""" "That gave too much": flagging a line of the friend, taking the flag back, listing and exporting the flags."""

import json

from ducklet.__main__ import main
from ducklet.app import App
from ducklet.brain import MockBrain
from ducklet.feedback import KIND, Feedback, leak_rows


class NoModel(MockBrain):
    """Fails the test if a flag asks the model anything."""

    def __getattribute__(self, name):
        if name in ("judge", "speak", "leak", "hint", "claim"):
            raise AssertionError(f"the model was asked: {name}")
        return super().__getattribute__(name)


def hinted(app):
    """A session with one message and one time the friend stepped in. Returns its id and the place of the help line in the log."""
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    app.say(s["id"], {"text": "There is something about the temperature."})
    _, s = app.say(s["id"], {"text": "I don't know."})  # stuck: she steps in with help
    assert [e["who"] for e in s["log"]][-2:] == ["hint", "friend"]
    return s["id"], len(s["log"]) - 1


def test_a_flag_holds_the_lesson_the_point_the_line_and_the_learners_line_before_it(settings):
    app = App(settings)
    sid, index = hinted(app)
    state = app.store.session(sid)
    app._brain = NoModel()
    assert app.flag(sid, {"index": index}) == (200, {"flagged": [index]})
    lines = (settings.state_dir / "feedback.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    flag = json.loads(lines[0])
    assert flag["session"] == sid and flag["lesson"] == "demo/tea" and flag["friend"] == "mia"
    assert flag["point"] == state["log"][index]["focus"] and flag["point"] in state["points"]
    assert flag["line"] == state["log"][index]["text"] and flag["move"] == "help" and flag["level"] == 1
    assert flag["learner"] == "I don't know." and flag["turn"] == 2
    assert app.get(sid)[1]["flagged"] == [index]


def test_a_second_click_takes_the_flag_away(settings):
    app = App(settings)
    sid, index = hinted(app)
    other = index - 3  # the friend's question before the learner said they were stuck
    assert app.store.session(sid)["log"][other]["who"] == "friend"
    app.flag(sid, {"index": index})
    assert app.flag(sid, {"index": other}) == (200, {"flagged": [other, index]})
    assert app.flag(sid, {"index": index}) == (200, {"flagged": [other]})
    assert [f["index"] for f in Feedback(settings.state_dir).all()] == [other]
    assert app.flag(sid, {"index": other}) == (200, {"flagged": []})
    assert (settings.state_dir / "feedback.jsonl").read_text(encoding="utf-8") == ""


def test_only_a_line_of_the_friend_can_be_flagged(settings):
    app = App(settings)
    sid, index = hinted(app)
    log = app.store.session(sid)["log"]
    you = next(i for i, e in enumerate(log) if e["who"] == "you")
    for bad in (you, index - 1, -1, len(log), "3", None, True, 1.5):
        assert app.flag(sid, {"index": bad})[0] == 400, bad
    assert app.flag("s-000000000000", {"index": 0})[0] == 404
    assert not (settings.state_dir / "feedback.jsonl").exists()


def test_flags_export_as_files(settings, lesson, tmp_path, capsys, monkeypatch):
    app = App(settings)
    sid, index = hinted(app)
    app.flag(sid, {"index": index})
    state = app.store.session(sid)
    [conv] = leak_rows(Feedback(settings.state_dir).all())
    [row] = conv["leaks"]
    assert conv["lesson"] == "demo/tea" and conv["kind"] == KIND and conv["session"] == sid
    assert row["leak"] is True and row["audited"] is True and row["text"] == state["log"][index]["text"]

    monkeypatch.setenv("DUCKLET_STATE", str(settings.state_dir))
    monkeypatch.setenv("DUCKLET_LLM", "mock")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "flagged"
    assert main(["feedback", "--export", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "demo/tea" in printed and "hint 1 of 4" in printed and state["log"][index]["text"] in printed
    assert "I don't know." in printed
    [written] = list((out / "conversations").glob("*.json"))
    assert written.name == f"tea--learner-feedback--{sid}.json"
    assert json.loads(written.read_text(encoding="utf-8")) == conv


def test_the_command_says_so_when_nothing_is_flagged(settings, tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("DUCKLET_STATE", str(settings.state_dir))
    monkeypatch.chdir(tmp_path)
    assert main(["feedback"]) == 0
    assert capsys.readouterr().out.strip() == "No line has been flagged."


def test_a_line_that_cannot_be_read_stays_in_the_file(settings, capsys):
    app = App(settings)
    sid, index = hinted(app)
    file = settings.state_dir / "feedback.jsonl"
    file.write_text('{"session": "s-0\n\n[1]\n', encoding="utf-8")
    assert app.flag(sid, {"index": index}) == (200, {"flagged": [index]})
    assert app.flag(sid, {"index": index}) == (200, {"flagged": []})
    assert file.read_text(encoding="utf-8").splitlines() == ['{"session": "s-0', "[1]"]
    said = json.loads(capsys.readouterr().err.splitlines()[-1])
    assert (said["code"], said["lines"]) == ("damaged_line", 2)
