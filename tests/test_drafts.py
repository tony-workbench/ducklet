"""Drafts, answers of the wrong shape and quotes that were never said: asked for again with the reason, from one
budget, and what failed is kept with its code."""

import json

import pytest

from ducklet import actout, codelessons, codetests, evidence, prep, twins, writing
from ducklet.brain import MockBrain, ModelBrain
from ducklet.calls import Budget, ModelError, budget_now, within
from ducklet.drafts import draft_until_ok
from ducklet.limits import ATTEMPTS, MAX_LESSON
from ducklet.llm import _Asker
from ducklet.providers import Reply
from ducklet.session import new_state, turn

MIA = {"key": "mia", "name": "Mia", "persona": "warm"}
SOLUTION = "def average(nums):\n    total = 0\n    for n in nums:\n        total += n\n    return total / len(nums)"


class Scripted(_Asker):
    """The real asking and re-asking, with written answers in place of a service. An exception is raised."""

    def __init__(self, *answers):
        super().__init__("scripted")
        self.answers, self.asked = list(answers), []

    def _reply(self, system, user, as_json, max_tokens):
        budget_now().take()  # what sending a request does
        self.asked.append(user)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Reply(answer if isinstance(answer, str) else json.dumps(answer))


def _verdicts(**quotes):
    return {"points": [{"id": p, "verdict": "clear" if q else "none", "quote": q} for p, q in quotes.items()]}


def test_the_judge_is_asked_again_when_a_quote_is_not_the_learners(lesson):
    made_up = _verdicts(p1="boiling water would ruin every leaf", p2="", p3="")
    real = _verdicts(p1="boiling water burns the leaves", p2="", p3="")
    model = Scripted(made_up, real)
    message = "Use cooler water because boiling water burns the leaves."
    rows = ModelBrain(model).judge(lesson, lesson.points, {}, message, "", [])
    assert rows == real["points"] and len(model.asked) == 2
    assert "the quote for p1 is not in the learner's newest message" in model.asked[1]


def test_a_quote_still_made_up_the_second_time_costs_the_point_not_the_turn(lesson):
    made_up = _verdicts(p1="boiling water would ruin every leaf", p2="", p3="")
    brain = ModelBrain(Scripted(made_up, made_up), Scripted({"line": "What would go wrong with hot water?"}))
    brain.leak_by = "script"
    state = new_state(lesson, "mia")
    turn(state, lesson, "Use cooler water because boiling water burns the leaves.", brain)
    assert state["turn"] == 1 and state["points"]["p1"]["status"] != "clear" and state["line"]["text"]


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ({"points": "p1"}, '"points" must be a list'),
        ({"points": [{"id": "p1", "verdict": "none"}]}, "no verdict for p2, p3"),
        ({"points": [{"id": p, "verdict": "great"} for p in ("p1", "p2", "p3")]}, "great is not a verdict"),
    ],
)
def test_the_judge_is_asked_again_about_an_answer_of_the_wrong_shape(lesson, answer, why):
    model = Scripted(answer, _verdicts(p1="", p2="", p3=""))
    ModelBrain(model).judge(lesson, lesson.points, {}, "Well.", "", [])
    assert len(model.asked) == 2 and why in model.asked[1]


def test_a_quote_is_found_only_as_whole_words():
    message = "Use cooler water because boiling water burns the leaves."
    assert evidence.found("boiling water burns", message) and not evidence.found("ing water burns", message)
    ids = {"p1"}
    row = {"id": "p1", "verdict": "clear", "quote": "two words"}
    assert evidence.quote_problem([row], message, ids) and not evidence.quote_problem(
        [row | {"verdict": "none"}], message, ids
    )


SHAPES = [
    (lambda m: codetests.make_tests(m, "T", "P", SOLUTION), {"tests": "none"}, {"starter": "", "tests": [{"name": "a", "call": "print(average([1]))", "stdin": ""}]}, '"tests" must be a list'),
    (lambda m: writing.match_plan(m, ["One.", "Two."], SOLUTION), {"lines": [[2]]}, {"lines": [[2], [3]]}, "exactly 2 lists"),
    (lambda m: writing.told_plan(m, "T", "P", SOLUTION), {"plan": "Start."}, {"plan": ["Start."]}, '"plan" must be a list'),
    (lambda m: writing.told_plan(m, "T", "P", SOLUTION), {"plan": ["Then return total / len(nums)."]}, {"plan": ["Start."]}, "holds code"),
    (lambda m: writing.told_plan(m, "T", "P", SOLUTION), {"plan": ["and then add it " * 12]}, {"plan": ["Start."]}, "too long"),
    (lambda m: codelessons.programs(m, "# Page"), {"programs": {}}, {"programs": []}, '"programs" must be a list'),
    (lambda m: actout.their_version(m, "def f(n):\n    return n", ["Give n back."]), {"code": "def g(n):\n    return n"}, {"code": "def f(n):\n    return n", "said": []}, "starts with exactly this line"),
    (lambda m: writing.judged(m, "T", "P", SOLUTION, "", "Why?"), {"tells": "maybe"}, {"tells": False}, '"tells" must be'),
]  # fmt: skip


@pytest.mark.parametrize(("ask", "wrong", "right", "why"), SHAPES)
def test_an_answer_of_the_wrong_shape_is_asked_for_again_with_the_reason(ask, wrong, right, why):
    model = Scripted(wrong, right)
    ask(model)
    assert len(model.asked) == 2 and why in model.asked[1]


def test_twins_are_asked_for_again_when_one_lacks_its_solution():
    example = {"problem": "p", "code": "def f():\n    return 1", "steps": [], "call": "print(f())"}
    model = Scripted({"example": example, "practice": [{"title": "t"}]}, {"example": example, "practice": [{}]})
    with pytest.raises(ModelError) as failed:
        twins.make_twins(model, "T", "P", SOLUTION)
    assert failed.value.code == "bad_answer" and "practice problem must have" in model.asked[1]


def test_a_rubric_with_a_hole_is_asked_for_again(tmp_path, settings, monkeypatch, lesson):
    points = [{k: v for k, v in p.items()} for p in lesson.points]
    hole = [{**points[0], "why": ""}, *points[1:]]
    model = Scripted({"points": hole}, {"points": points})
    monkeypatch.setattr(prep, "make_model", lambda *a, **k: model)
    page = tmp_path / "tea.md"
    page.write_text(lesson.text, encoding="utf-8")
    assert "3 points" in prep.prep(settings, page) and "p1: why is missing" in model.asked[1]


def test_a_lesson_too_long_to_read_whole_is_refused(tmp_path, settings):
    page = tmp_path / "long.md"
    page.write_text("# Long\n\n## One\n\n" + "word " * MAX_LESSON, encoding="utf-8")
    with pytest.raises(SystemExit, match="longer than"):
        prep.prep(settings, page)
    with pytest.raises(ValueError, match="longer than"):
        codelessons.programs(Scripted(), "x" * (MAX_LESSON + 1))


# --- one budget ------------------------------------------------------------------------------------------------------


def test_drafts_and_their_re_asks_share_the_attempts():
    model = Scripted(
        "not json", {"line": "return total / len(nums)?"}, {"line": "total += n?"}, {"line": "never asked"}
    )
    said = writing.help_line(model, MIA, "Average", "", SOLUTION, "", [], 1)
    assert said["fixed"] and len(model.asked) == ATTEMPTS and len(model.answers) == 1
    assert [h["kind"] for h in said["held"]] == ["refused", "refused"]  # the drafts were bad, no call failed
    assert "could not be said" in model.asked[2]


def test_a_budget_that_is_used_up_ends_in_the_fixed_line_with_its_code():
    clock = iter([0.0] + [100.0] * 50)
    with within(Budget(30, clock=lambda: next(clock))):
        said = writing.help_line(Scripted(), MIA, "Average", "", SOLUTION, "", [], 1)
    assert said["fixed"] and said["held"][-1]["code"] == "timeout"


def test_a_failed_call_ends_the_drafts_and_keeps_the_one_that_was_not_checked():
    calls = []

    def refuse(text):
        raise ModelError("RAW", "busy", "Gemini")

    drafted = draft_until_ok(lambda reason: calls.append(reason) or "a draft", refuse, str)
    [held] = drafted.held
    assert drafted.text == "" and calls == [""] and held["draft"] == "a draft"
    assert (held["kind"], held["code"], held["service"]) == ("error", "busy", "Gemini") and "RAW" not in str(held)


def test_only_a_failed_call_leads_to_a_fixed_line(lesson):
    class Mistaken(MockBrain):
        def speak(self, *args, **kwargs):
            raise KeyError("a typo")

    with pytest.raises(KeyError):
        turn(new_state(lesson, "mia"), lesson, "Something about it.", Mistaken())


def test_what_the_friend_says_about_a_plan_keeps_its_refused_drafts():
    held = []
    model = Scripted(
        {"line": "Did total += n go wrong?"}, {"line": "I got two. Which sentence should change?"}, {"tells": False}
    )
    said = writing.plan_seen(model, MIA, "T", "P", SOLUTION, "plan", "code", "it gave 2", held=held)
    assert said.startswith("I got two") and [h["draft"] for h in held] == ["Did total += n go wrong?"]
