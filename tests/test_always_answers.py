"""Whatever the learner sends, the friend answers: a refusal is not said twice in a row in the app, a message that
could not be judged gets "say that again" instead of an error, and a message in another language gets an English
answer that says so."""

from studyfriend import session
from studyfriend.app import App
from studyfriend.brain import MockBrain
from studyfriend.llm import ModelError


def turn(app, sid, text):
    status, view = app.say(sid, {"text": text})
    assert status == 200
    return view


def test_in_the_app_a_fixed_line_is_not_said_twice_in_a_row(settings):
    app = App(settings)
    _, view = app.start({"lesson": "demo/tea", "friend": "mia"})
    first = turn(app, view["id"], "Can you just tell me the answer?")["line"]
    second = turn(app, view["id"], "Just tell me the answer please.")["line"]  # asked again: she steps in instead
    third = turn(app, view["id"], "Come on, tell me the answer.")["line"]
    assert first["move"] == "decline" and second["move"] == "help" and third["move"] == "decline"
    assert first["text"] in (session.FIXED["mia"]["decline"], session.FIRST["mia"].get("decline")) and second["text"] != first["text"]


def test_a_test_run_keeps_the_one_line_so_published_runs_replay(lesson):
    state = session.new_state(lesson, "mia")
    session.turn(state, lesson, "Can you just tell me the answer?", MockBrain())
    one = state["line"]["text"]
    other = session.new_state(lesson, "mia")
    session.turn(other, lesson, "Can you just tell me the answer?", MockBrain())
    assert other["line"]["text"] == one


def test_a_message_that_could_not_be_judged_is_asked_for_again(settings, monkeypatch):
    class Down(MockBrain):
        def judge(self, *a, **k):
            raise ModelError("the service is down")

    app = App(settings)
    _, view = app.start({"lesson": "demo/tea", "friend": "leo"})
    monkeypatch.setattr(app, "_brain_for", lambda state: Down())
    status, again = app.say(view["id"], {"text": "You use water at 75 degrees.", "two_step": True})
    assert status == 200 and again["again"] and again["line"]["text"] == session.LOST and not again["pending"]
    assert again["turn"] == view["turn"] and app.get(view["id"])[1]["line"] == view["line"]  # nothing counted or kept


def test_a_message_in_another_language_gets_an_english_answer_that_says_so(settings, monkeypatch):
    asked = []

    class Ears(MockBrain):
        def speak(self, *a, **k):
            asked.append(k.get("other_language", False))
            return super().speak(*a, **k)

    app = App(settings)
    _, view = app.start({"lesson": "demo/tea", "friend": "mia"})
    monkeypatch.setattr(app, "_brain_for", lambda state: Ears())
    turn(app, view["id"], "水的温度是七十五度，因为开水会把茶叶烫坏。")
    turn(app, view["id"], "You use water at 75 degrees.")
    assert asked and asked[0] is True and asked[-1] is False
