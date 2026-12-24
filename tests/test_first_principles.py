"""The friend always guides from first principles: the problem an idea solves before the idea. It is not a setting."""

from ducklet import session
from ducklet.app import App
from ducklet.brain import FIRST_PRINCIPLES, FIRST_PRINCIPLES_HINT, HINT_SYSTEM, IN_CHINESE, SPEAK_SYSTEM, ModelBrain
from ducklet.prompting import WHO
from ducklet.store import Store


class Model:
    def __init__(self):
        self.seen = []

    def ask_json(self, kind, system, user, **kwargs):
        self.seen.append((kind, system, user))
        return {"line": "x?", "hint": "x?", "leak": False}


def test_every_prompt_asks_from_first_principles(lesson):
    model = Model()
    brain = ModelBrain(model)
    friend = {"name": "Mia", "persona": "Warm."}
    brain.speak(friend, lesson, "why", lesson.point("p1"), {}, "msg", [])
    brain.speak(friend, lesson, "why", lesson.point("p1"), {}, "msg", [], lang="zh")
    brain.hint(friend, lesson, lesson.point("p1"), [], [])
    speak, chinese, hint = [system for _, system, _ in model.seen]
    assert FIRST_PRINCIPLES in speak and FIRST_PRINCIPLES in chinese and FIRST_PRINCIPLES_HINT in hint
    who = WHO.format(name="Mia", persona="Warm.")
    assert speak == SPEAK_SYSTEM.format(name="Mia", persona="Warm.") == speak.removesuffix(who) + who
    assert chinese == speak.removesuffix(who) + IN_CHINESE + who
    assert hint == HINT_SYSTEM.format(name="Mia", persona="Warm.")


def test_there_is_no_setting_to_turn_it_off(settings):
    store = Store(settings.state_dir)
    assert "ask" not in store.settings()
    app = App(settings)
    status, saved = app.save_settings({"ask": "plain"})
    assert status == 200 and "ask" not in saved
    _, view = app.start({"lesson": "demo/tea", "friend": "mia"})
    state = app.store.session(view["id"])
    assert state["line"]["text"] == session.FIRST["mia"]["hello"].format(title=session.spoken_title(state["title"]))


def test_the_fixed_questions_start_from_the_problem_in_each_friends_manner(lesson):
    for friend in session.FIRST:
        state = session.new_state(lesson, friend)
        assert state["line"]["text"] == session.FIRST[friend]["hello"].format(title=lesson.title)
        assert set(session.FIRST[friend]) <= set(session.FIXED[friend]) and set(session.FIRST_ZH) <= set(
            session.FIXED_ZH
        )
        assert all(
            line.endswith("?") and line != session.FIXED[friend][key] for key, line in session.FIRST[friend].items()
        )
    zh = session.new_state(lesson, "kai", lang="zh")
    assert zh["line"]["text"] == session.FIRST_ZH["hello"].format(title=lesson.title)
    assert session._in(zh) == {"lang": "zh"} and session._in(session.new_state(lesson, "mia")) == {}
