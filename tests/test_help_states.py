"""How much help the friend gives, tried out over every short sequence of what a learner can do: always an answer, one
level at a time, and never the learner's code or an answer below the level that teaches. No model and no network."""

import itertools

import pytest

from ducklet import codetests, guard, lastcheck, session, signals, writing
from ducklet.brain import MockBrain
from ducklet.calls import ModelError
from ducklet.coding import Coding, moved, support
from ducklet.config import FRIENDS
from ducklet.lessons import Lesson, Section
from ducklet.state import Help, Support

# --- explaining ------------------------------------------------------------------------------------------------------
STUCK, ASK, VAGUE, COPIED, DONE = (
    "I don't know.",
    "Just tell me the answer.",
    "Something about it.",
    "copied",
    "That's all.",
)


class Recites(MockBrain):
    """A model that always tries to say the point itself, and a check that lets everything through."""

    def speak(self, friend, lesson, move, focus, *args, **kwargs):
        return f"Is it that {focus['statement'].lower().rstrip('.')}?"

    def hint(self, friend, lesson, focus, *args, **kwargs):
        return f"Is it that {focus['statement'].lower().rstrip('.')}?"

    teaches = True

    def teach(self, friend, lesson, focus, *args, **kwargs):
        return f"{focus['statement']} Do you see?"

    def leak(self, *args, **kwargs):
        return {"leak": False}


class Down(MockBrain):
    """A service that answers nothing but the judge's question."""

    teaches = True

    def _fail(self, *args, **kwargs):
        raise ModelError("RAW upstream words", "busy", "Gemini", transient=True)

    speak = hint = teach = leak = _fail


def _levels(state):
    return {pid: st["hint"] for pid, st in state["points"].items()}


@pytest.mark.parametrize("brain", [MockBrain(), Recites(), Down()], ids=["rules", "recites", "down"])
@pytest.mark.parametrize("lang", ["en", "zh"])
def test_every_sequence_of_messages_gets_an_answer_and_one_level_at_a_time(lesson, brain, lang):
    copied = lesson.sections[0].text
    for messages in itertools.product((STUCK, ASK, VAGUE, COPIED, DONE), repeat=4):
        state = session.new_state(lesson, "mia", lang=lang)
        for message in messages:
            before = _levels(state)
            session.turn(state, lesson, copied if message == COPIED else message, brain)
            line, after = state["line"]["text"], _levels(state)
            assert line.strip() and not state.get("pending"), messages
            risen = [after[p] - before[p] for p in after]
            assert min(risen) >= 0 and sum(risen) <= 1, (messages, before, after)
            still_open = [p["statement"] for p in guard.open_points(lesson, state["points"])]
            assert not lastcheck.recited(line, still_open), (messages, line)
            shown = state["hint"] or {}
            if shown.get("level", 0) < Help.TOLD:
                assert not any(s == shown.get("text", "") for s in still_open), messages
            assert (shown.get("kind") == "told") == (shown.get("level") == Help.TOLD), messages
            if state["done"]:
                break


def test_a_failed_call_is_kept_with_its_code_and_none_of_its_words(lesson):
    state = session.new_state(lesson, "mia")
    session.turn(state, lesson, VAGUE, Down())
    failed = [h for h in state["held"] if h["kind"] == "error"]
    assert [(h["code"], h["service"], h["turn"]) for h in failed] == [("busy", "Gemini", 1)]
    assert "RAW" not in str(state) and session.view(state, lesson)["held_total"] == 0  # it was not a refused line
    kept = session.note_failure(state, ModelError("RAW", "timeout", "Gemini"))
    assert (kept["code"], kept["turn"]) == ("timeout", 2) and "RAW" not in str(state)


def test_a_line_asked_for_again_comes_in_the_friends_language(lesson):
    assert session.lost(session.new_state(lesson, "mia"))["text"] == session.LOST
    chinese = session.lost(session.new_state(lesson, "mia", lang="zh"))["text"]
    assert chinese != session.LOST and signals.is_chinese(chinese)
    same = session.new_state(lesson, "mia", lang="same")
    assert session.lost(same)["text"] == session.LOST
    same["lang_now"] = "zh"
    assert session.lost(same)["text"] == chinese


@pytest.mark.parametrize(
    ("stuck", "no_movement", "sign"),
    [(True, False, "said stuck"), (False, True, "no movement"), (True, True, "said stuck"), (False, False, "")],
)
def test_two_signs_at_once_raise_the_help_by_one(lesson, stuck, no_movement, sign):
    """The learner says they are stuck, on a part that was already asked about twice."""
    state = session.new_state(lesson, "mia")
    pid = lesson.points[0]["id"]
    state["points"][pid].update(status="vague", asked=1, asked_status="vague")
    state["focus"] = state["touched"] = pid
    if no_movement:
        state["points"][pid]["asked"] = session.MAX_ASKS
    message = STUCK if stuck else "It has to do with that part."
    sig = signals.read(message, lesson)
    before = str(state)
    assert session.help_sign(state, sig, "stuck" if stuck else "why", pid, message) == sign
    assert session.decide(state, sig, message) == session.decide(state, sig, message) and str(state) == before
    session.turn(state, lesson, message, MockBrain())
    raised = sum(_levels(state).values())
    assert raised == (1 if sign else 0), state["line"]


@pytest.mark.parametrize(
    ("asked_before", "stuck", "level"), [(True, False, 1), (False, True, 1), (True, True, 1), (False, False, 0)]
)
def test_asking_again_and_saying_stuck_in_one_message_is_one_step(lesson, asked_before, stuck, level):
    state = session.new_state(lesson, "mia")
    pid = lesson.points[0]["id"]
    state["points"][pid].update(status="vague", begged=1 if asked_before else 0)
    state["focus"] = state["touched"] = pid
    session.turn(state, lesson, ("I don't know. " if stuck else "") + ASK, MockBrain())
    assert state["points"][pid]["hint"] == level


# --- writing the program ---------------------------------------------------------------------------------------------
SOLUTION = "def average(nums):\n    total = 0\n    for n in nums:\n        total += n\n    return total / len(nums)"
NONE, ONE, ALL = "def average(nums):\n    pass", "def average(nums):\n    return float(nums[0])", SOLUTION
EVENTS = ("run none", "run one", "run all", "stuck", "ask", "question", "idle")


class Gives:
    """A model that writes the code for the learner, and a check that waves it through."""

    def ask_json(self, task, system, user, **kwargs):
        if task == "leak-judge":
            return {"tells": False}
        return {"line": "Put total += n in the loop, then return total / len(nums)?"}


class Fails:
    def ask_json(self, *args, **kwargs):
        raise ModelError("RAW", "quota", "Gemini")


@pytest.fixture
def problem(tmp_path, monkeypatch):
    """A problem whose tests are decided by the text of the code, so that thousands of runs need no process."""
    tests = [{"name": n, "call": f"print(average({v}))", "stdin": "", "expect": e} for n, v, e in TESTS]
    sections = [
        Section("s1", "The problem", "Write average(nums)."),
        Section("s2", "Your code", f"```python\n{SOLUTION}\n```"),
    ]
    passing = {NONE: 0, ONE: 1, ALL: 2}

    def check(code, tests):
        return [{**t, "got": "", "error": "", "passed": n < passing.get(code, 0)} for n, t in enumerate(tests)]

    monkeypatch.setattr(codetests, "check", check)
    monkeypatch.setattr(Coding, "save", lambda self, att: None)
    for module in ("ducklet.coding", "ducklet.problem"):
        monkeypatch.setattr(f"{module}.tests_of", lambda lesson: tests)
        monkeypatch.setattr(f"{module}.starter_of", lambda lesson: "def average(nums):")
    return Lesson("average", "code", "Average", sections, "", tmp_path / "average.md")


TESTS = (("one", "[5]", "5.0"), ("three", "[2, 4, 6]", "4.0"))


def _do(coding, att, lesson, event, code):
    mia = FRIENDS["mia"]
    if event.startswith("run"):
        return coding.run(att, lesson, {"none": NONE, "one": ONE, "all": ALL}[event[4:]], mia)["said"]
    message = {"stuck": "I'm stuck", "ask": "give me the code", "question": "hm, is that the loop", "idle": ""}[event]
    return coding.help(att, lesson, mia, code, message, idle=event == "idle")["text"]


@pytest.mark.parametrize("model", [None, Gives(), Fails()], ids=["no service", "gives it away", "fails"])
def test_every_sequence_while_writing_keeps_the_code_to_the_learner(problem, tmp_path, model):
    coding = Coding(tmp_path / "state", model, model)
    for events in itertools.product(EVENTS, repeat=4):
        att = coding.start(problem, "mia")
        att["step"] = "write"
        for event in events:
            before = support(att)["level"]
            text = _do(coding, att, problem, event, att["code"])
            level, solved = support(att)["level"], all(r["passed"] for r in att["results"] or [{"passed": False}])
            assert text or event == "idle" and solved, (events, event)
            assert level - before <= 1 and 0 <= level <= Support.SHOWN, (events, before, level)
            assert not lastcheck.gives_solution(text, SOLUTION, att["code"]), (events, text)
            shown = [h for h in att["help"] if h.get("code")]
            assert not shown or att["shown"] == "code", events  # the answer is only ever shown as the answer
            if solved:
                assert level == 0, events
        assert all(h["step"] == Support.SHOWN for h in att["help"] if h.get("code")), events


def test_the_support_level_is_a_pure_step_over_every_state():
    passed = lambda n: [{"passed": i < n} for i in range(3)]  # noqa: E731
    for level, stalls, best, now in itertools.product(range(5), range(3), range(4), range(4)):
        sup = {"level": level, "stalls": stalls, "best": best, "begged": 0}
        after, what = moved(sup, passed(now))
        assert sup == {"level": level, "stalls": stalls, "best": best, "begged": 0}  # nothing was changed in place
        assert 0 <= after["level"] <= level and level - after["level"] <= (level if now == 3 else 1)
        assert (what == "progress") == (now == 3 or now > best)
        assert after["best"] >= min(best, now) and (what != "stalled" or after["stalls"] >= 2)


@pytest.mark.parametrize(
    ("idle", "message", "level"), [(True, "", 1), (False, "I'm stuck", 1), (True, "I'm stuck", 1), (False, "", 0)]
)
def test_two_signs_at_once_while_writing_raise_the_support_by_one(problem, tmp_path, idle, message, level):
    coding = Coding(tmp_path / "state")
    att = coding.start(problem, "mia")
    att["step"] = "write"
    said = coding.help(att, problem, FRIENDS["mia"], NONE, message, idle=idle)
    assert said["text"] and support(att)["level"] == level


# --- the last check --------------------------------------------------------------------------------------------------


def test_the_last_check_holds_for_every_kind_of_line():
    secrets = lastcheck.Secrets(
        SOLUTION, "def average(nums):", ("The count starts at zero and grows by one each time.",)
    )
    refused = {
        "": "it was empty",
        "word " * 91: "it was too long",
        "```x```": "it contained code",
        "Try total += n?": "it gave away a line of the solution",
        "So the count starts at zero and grows by one each time?": "it recited the lesson's sentence",
    }
    for line, why in refused.items():
        assert lastcheck.final_check(line, secrets) == why
        assert lastcheck.may_say(line, secrets) == lastcheck.SAFE
        assert lastcheck.may_say(line, secrets, chinese=True) == lastcheck.SAFE_ZH
    assert lastcheck.final_check("What does def average(nums): hand back?", secrets) == ""  # they can see it already


def test_every_fixed_line_passes_the_last_check(lesson):
    nothing = lastcheck.Secrets()
    values = {
        f: "x" for f in "call stdin expect n name error got real plan nth passed title where line need needs".split()
    }
    for who in FRIENDS:
        for line in writing.VOICED[who].values():
            assert lastcheck.final_check(line.format(**values), nothing) == "", line
        for lang in ("en", "zh"):
            for code in (False, True):
                state = {"friend": who, "lang": lang, "code": code}
                for line in session._fixed(state).values():
                    assert lastcheck.final_check(line.format(**values), nothing) == "", line


def test_a_fixed_line_that_would_give_the_answer_is_replaced(lesson, monkeypatch):
    monkeypatch.setitem(session.FIRST["mia"], "stuck", lesson.points[0]["statement"])
    state = session.new_state(lesson, "mia")
    session.turn(state, lesson, STUCK, Down())
    assert state["line"]["text"] == lastcheck.SAFE
    assert [h["kind"] for h in state["held"]][-1] == "last_check"
