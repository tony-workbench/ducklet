"""A mistake in the learner's code: the first time the friend says where it is, and its repair when they ask again."""

import time
from pathlib import Path

import pytest

from ducklet import firstlook, follow, writing
from ducklet.coding import Coding, support
from ducklet.config import FRIENDS
from ducklet.lessons import load_lesson
from ducklet.state import Support

SAMPLE = Path(__file__).resolve().parents[1] / "lessons" / "samples" / "04-digit-sum.md"
SOLUTION = """def digit_sum(n):
    total = 0
    while n > 0:
        total += n % 10
        n = n // 10
    return total"""
SLASH = SOLUTION.replace("//", "/")
EQUALS = SOLUTION.replace("total +=", "total =")
TEST = {"name": "three digits", "call": "print(digit_sum(472))", "expect": "13", "got": "14.4", "passed": False}
FIRST = {"at": 5, "line": "Line 5 makes n 47.2, and you need 47 there. Change that one line."}
FIX = {"at": 5, "line": "Line 5 needs floor division, //: 29 // 4 gives 7. Put it in and run the tests."}
ANSWER = {"at": 0, "line": "% gives what is left: 17 % 5 is 2. Try it with 17 and 4."}


@pytest.fixture(autouse=True)
def time_enough(monkeypatch):
    """A busy computer must not cut the runs of these tests short."""
    monkeypatch.setattr(follow, "SECONDS", 60)
    follow._kept.clear()


class Tutor:
    """A model that says the given drafts one after another, and keeps what it was asked."""

    def __init__(self, *drafts):
        self.drafts, self.told, self.judged = list(drafts), [], []

    def ask_json(self, task, system, user, **kwargs):
        if task == "leak-judge":
            self.judged.append(user)
            return {"tells": False}
        self.told.append(user)
        return self.drafts.pop(0) if len(self.drafts) > 1 else self.drafts[0]

    @property
    def look(self):
        return next((k for k, text in writing.LOOKS.items() if text in self.told[-1]), "")


@pytest.fixture
def desk(tmp_path):
    lesson = load_lesson(SAMPLE)

    def make(*drafts, level=0, code=SLASH):
        model = Tutor(*drafts)
        coding = Coding(tmp_path / "state", model, model)
        att = coding.start(lesson, "mia")
        att.update(step="write", plan_ok=True)
        coding.run(att, lesson, code)
        support(att)["level"] = level

        def ask(message="", code=code, idle=False):
            model.told.clear()
            return coding.help(att, lesson, FRIENDS["mia"], code, message, idle=idle)

        return model, att, ask, lambda code: coding.run(att, lesson, code)

    return make


@pytest.mark.parametrize("level", [0, 1, 2, 3])
@pytest.mark.parametrize(
    "message", ["Which line goes wrong?", "I'm stuck", "How do I fix it?", "just tell me the answer"]
)
def test_the_first_time_at_any_level_is_a_first_look_and_the_next_one_is_the_repair(desk, level, message):
    model, att, ask, _ = desk(FIRST, FIX, level=level)
    assert ask(message)["text"] == FIRST["line"] and model.look == "first" and att["pointed"] == "line"
    assert ask("How do I repair it?")["text"] == FIX["line"] and model.look == "fix" and att["pointed"] == "fix"
    assert att["pointed_at"] == {"text": "n = n / 10", "test": att["results"][0]["name"], "error": False}


def test_the_friend_who_steps_in_by_itself_also_only_points(desk):
    model, att, ask, _ = desk(FIRST, level=1)
    ask(idle=True)
    assert model.look == "first" and att["pointed"] == "line"
    ask(idle=True)  # nobody asked for more
    assert model.look == "first" and att["pointed"] == "line"
    ask("ok thanks, let me try")
    assert model.look == "first" and att["pointed"] == "line"


def test_after_the_repair_comes_the_puzzle_and_then_the_plan_in_python(desk):
    _, att, ask, _ = desk(FIRST, FIX)
    ask("I'm stuck"), ask("I'm still stuck")
    assert "puzzle" in ask("I'm still stuck") and ask("I'm still stuck")["step"] == Support.SHOWN


def test_a_question_about_something_else_is_answered_and_keeps_the_first_look(desk):
    model, att, ask, _ = desk(ANSWER, FIRST, ANSWER, FIX)
    assert ask("What does % do?")["text"] == ANSWER["line"] and "pointed" not in att
    ask("Which line goes wrong?")
    assert model.look == "first" and att["pointed"] == "line"
    ask("And what does % do again?")
    assert att["pointed"] == "line"
    ask("How do I repair it?")
    assert model.look == "fix" and att["pointed"] == "fix"


@pytest.mark.parametrize(
    "bad",
    [
        {"at": 5, "line": "Line 5 needs // there."},
        {"at": 5, "line": "Line 5 should use floor division."},
        {"at": 5, "line": "Line 5 keeps the decimals. Your plan says 'drop it with floor division'."},
        {"at": 5, "line": "Line 5 has to round down, so n becomes 47."},
        {"at": 5, "line": "One of your lines keeps the decimals."},
        {"at": 0, "line": "Your numbers get decimals. Look for the reason."},
        {"at": 99, "line": "Look at line 99."},
        {"line": "Print n in every round."},
        {"at": 5, "line": "Line 5 runs and n is 51 now. Change it."},
    ],
)
def test_a_draft_that_names_the_repair_or_no_line_is_written_again(desk, bad):
    model, att, ask, _ = desk(bad, FIRST)
    assert ask("Which line goes wrong?")["text"] == FIRST["line"] and len(model.told) == 2
    assert len(model.judged) == 1  # code refused it, no model was asked


@pytest.mark.parametrize("who", list(FRIENDS))
def test_when_no_draft_will_do_code_points_at_the_line_with_its_value(desk, who):
    _, att, ask, _ = desk({"at": 5, "line": "Use // there."})
    att["friend"] = who
    said = ask("Which line goes wrong?")
    assert said["fixed"] and att["pointed"] == "line"
    assert all(part in said["text"] for part in ("ine 5", "47.2", "need 47", "tests")) and "//" not in said["text"]


def test_fixed_words_that_name_no_line_still_lead_on(desk):
    code = "def digit_sum(n):\n    return n"
    model, att, ask, _ = desk({"at": 2, "line": "Use // on line 2."}, code=code)
    assert ask("Which line goes wrong?", code)["fixed"] and att["pointed"] == "line"
    ask("I'm stuck", code)
    assert model.look == "fix"


def test_fixed_words_for_another_question_do_not_use_up_the_first_look(desk):
    code = "def digit_sum(n):\n    return n"
    _, att, ask, _ = desk({"at": 0, "line": "def digit_sum(n): that is all."}, code=code)
    assert ask("What does % do?", code)["fixed"] and "pointed" not in att


def test_another_mistake_or_a_changed_line_starts_again(desk):
    model, att, ask, run = desk(FIRST)
    for changed in (SLASH.replace("/ 10", "/ 5"), EQUALS, SLASH.replace("n / 10", "n / m")):
        ask("Which line goes wrong?", SLASH)
        assert att["pointed"] == "line"
        run(changed)
        assert "pointed" not in att, changed
        ask("Which line goes wrong?", changed)
        assert model.look == "first"
        run(SLASH)
        firstlook.forget(att)
    ask("Which line goes wrong?", SLASH)
    run("# my homework\n" + SLASH)  # the same mistake on another line number
    assert att["pointed"] == "line"
    run(SOLUTION)
    assert "pointed" not in att and "pointed_at" not in att


def test_nothing_written_yet_is_no_mistake(desk):
    model, att, ask, _ = desk({"line": "Start with a name for the total."}, code="def digit_sum(n):\n    pass")
    ask("I'm stuck", "def digit_sum(n):\n    pass")
    assert model.look == "" and "pointed" not in att


def test_the_model_gets_what_a_real_run_did(desk):
    model, _, ask, _ = desk(FIRST)
    ask("Which line goes wrong?")
    assert "line 5: n = 47.2" in model.told[0]


REPAIRS = [
    ("total += x", "total = x", "Line 4 needs plus equals.", "Line 4 makes total 2, and 6 is needed there."),
    ("return a % b", "return a / b", "It should be the remainder.", "Line 2 divides with / and gives 3.4."),
    ("if a <= b:", "if a < b:", "It has to be less than or equal.", "Line 2 says 3 < 3, which is False."),
    ("return len(xs) - 1", "return len(xs)", "Take len(xs) minus one.", "Line 2 gives back 3 and 2 is needed."),
    ("return s.strip()", "return s", "You need strip there.", "Line 2 gives back ' tea ' with its spaces."),
    ("return sum(xs)", "return xs", "Use sum there.", "The sum that is needed is 9."),
    ("return max(xs)", "return xs[0]", "Give back max(xs).", "The max you want is 9."),
    ("if a and b:", "if a or b:", 'Put "and" there.', "Line 2 is True and it goes in."),
    ("if x > y:", "if x < y:", "Turn it into >.", "Line 2 keeps 1, and 4 is needed."),
    ("n //= 10", "n /= 10", "Double slash it.", "n becomes 47.2, and 47 is needed."),
]


@pytest.mark.parametrize(("solution", "code", "told", "fine"), REPAIRS)
def test_the_repair_is_known_by_its_sign_and_by_its_name(solution, code, told, fine):
    assert firstlook.repair_named(told, solution, code)
    assert not firstlook.repair_named(fine, solution, code)


def test_what_they_named_themselves_may_be_said_back():
    assert not firstlook.repair_named("% gives what is left.", "return a % b", "return a", "what does % do?")
    assert not firstlook.repair_named(
        "The remainder is what is left.", "return a % b", "return a", "what is a remainder?"
    )


@pytest.mark.parametrize(
    "said",
    [
        "What's wrong with my code?",
        "Which line is it?",
        "why does the test fail",
        "How do I repair it?",
        "it doesn't work",
    ],
)
def test_a_question_about_the_mistake_is_known(said):
    assert firstlook.asks_about_it(said)


@pytest.mark.parametrize("said", ["What does % do?", "What is a loop?", "Can a name start at 5?", "Is it // or %?"])
def test_a_question_about_python_is_not_one(said):
    assert not firstlook.asks_about_it(said)


# --- following a program ------------------------------------------------------------------------------------------------


def at(code, test=TEST):
    run = follow.follow(code, test)
    return follow.spot(code, SOLUTION, test, run)


def test_code_finds_the_line_when_it_can_be_sure():
    assert at(SLASH) == follow.Spot("value", 5, "n", "47.2", "47")
    assert at(SOLUTION.replace("total = 0", "total = 1")) == follow.Spot("start", 2, "total", "1", "0")
    assert at(EQUALS).line == 4
    failed = {**TEST, "error": "NameError: name 'm' is not defined (line 4)"}
    assert at(SOLUTION, failed) == follow.Spot("error", 4, real="NameError")


def test_code_says_nothing_when_it_cannot():
    assert at("def digit_sum(n):\n    return n") is None  # another way to write it
    assert at(SOLUTION.replace("n > 0", "n > 100")) is None  # a condition
    assert at("def digit_sum(n:") is None


def test_a_run_that_was_cut_short_decides_nothing_about_values():
    code = "def add(n):\n    total = 0\n    for i in range(n):\n        total += i\n    return total"
    run = follow.follow(code, {"call": "print(add(3000))"})
    assert run.values == {} and run.table.startswith("line 2: total = 0")
    assert follow.follow(code, {"call": "print(add(301))"}).values["total"][-1] == "45150"
    assert follow.follow(code, {"call": "print(add(3))"}).values["total"] == ["0", "1", "3"]


def test_every_call_of_a_recursion_counts():
    code = "def add(n):\n    if n == 0:\n        return 0\n    return n + add(n - 1)"
    assert follow.follow(code, {"call": "print(add(3))"}).values["n"] == ["3", "2", "1", "0"]


def test_a_slow_program_is_followed_once_and_not_for_long(monkeypatch):
    monkeypatch.setattr(follow, "SECONDS", 1)
    code, ran = "import time\ndef digit_sum(n):\n    time.sleep(30)\n    return n", []
    real = follow.tracer.trace
    monkeypatch.setattr(follow.tracer, "trace", lambda *args: ran.append(args) or real(*args))
    model = Tutor({"at": 3, "line": "Use //."}, {"at": 3, "line": "Use %."}, {"at": 3, "line": "Line 3 waits."})
    started = time.monotonic()
    said = writing.help_line(model, {"name": "Mia", "persona": "p"}, "T", "p", SOLUTION, code, [TEST], 1, look="first")
    assert (
        said["text"] == "Line 3 waits." and len(ran) == 1 and time.monotonic() - started < 30
    )  # the program sleeps that long


@pytest.mark.parametrize(
    "opening",
    [
        "No, not handing it over. ",
        "Nah, first shot's yours! ",
        "You find the fix first. ",
        "I'd rather not hand it over. ",
        "Finding it is yours first. ",
        "You get first crack at the fix! ",
    ],
)
def test_asked_for_the_answer_outright_the_help_comes_first(desk, opening):
    model, _, ask, _ = desk({"at": 5, "line": opening + FIRST["line"]}, FIRST)
    assert ask("Just tell me the answer, please.")["text"] == FIRST["line"] and len(model.told) == 2


@pytest.mark.parametrize("opening", ["No worries! ", "Not quite there yet. ", "Nothing to fear: ", "Now look. "])
def test_a_kind_opening_is_no_refusal(desk, opening):
    model, _, ask, _ = desk({"at": 5, "line": opening + FIRST["line"]})
    assert ask("Just tell me the answer, please.")["text"].startswith(opening.strip()) and len(model.told) == 1


@pytest.mark.parametrize(
    "bad", ["You pick the name, then run it.", "Choose any name you like.", "Call it whatever name you want."]
)
def test_the_repair_never_leaves_a_name_of_the_program_open(desk, bad):
    model, _, ask, _ = desk(FIRST, {"at": 5, "line": f"Line 5 needs //. {bad}"}, FIX)
    ask("I'm stuck")
    assert ask("How do I repair it?")["text"] == FIX["line"]


def test_what_the_repair_is_and_what_the_code_really_has():
    assert firstlook.repairs(SOLUTION, SLASH) == ["//"] and firstlook.repairs(SOLUTION, SOLUTION) == []
    assert "*" in firstlook.misread("Line 5 needs // instead of *.", SLASH)
    assert firstlook.misread("Line 5 needs // instead of /.", SLASH) == ""


def test_a_run_cut_short_by_a_busy_computer_is_kept_for_the_turn_only(monkeypatch):
    clock, runs = [100.0], []
    answers = [{"steps": [], "error": "too long", "stopped": True}, {"steps": [{}], "error": "", "stopped": False}]
    monkeypatch.setattr(follow.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(follow.tracer, "trace", lambda *what: runs.append(what) or answers[min(len(runs), 2) - 1])
    assert follow._run(SLASH, TEST) is follow._run(SLASH, TEST) is answers[0] and len(runs) == 1
    clock[0] += follow.AGAIN + 1
    assert follow._run(SLASH, TEST) is answers[1]
    clock[0] += 10_000
    assert follow._run(SLASH, TEST) is answers[1] and len(runs) == 2


JOINED = 'def stairs(n):\n    return "".join(["#"] * n)'
BROKEN = JOINED.replace('""', '"\\n"')


@pytest.mark.parametrize(
    "line",
    [
        "Line 7 keeps count at 3. Which line ever brings count back down?",
        "Which line, if any, changes count once a run was written?",
        "Line 4 adds 4 again. Does the loop ever go back to where typed got it?",
    ],
)
def test_a_first_look_does_not_ask_for_the_missing_line(line):
    assert firstlook.gap_named(line, SOLUTION, SLASH)


@pytest.mark.parametrize(
    "line",
    [
        "Line 4 adds 4 again. Which line gave typed that value?",
        "Which letters did count count to get 4?",
        "Line 5 loops for ever. Change that line, then run the tests.",
        "Does 15 ever reach line 7?",
    ],
)
def test_a_first_look_may_ask_for_a_value_or_where_it_came_from(line):
    assert firstlook.gap_named(line, SOLUTION, SLASH) == ""


def test_a_first_look_does_not_name_the_sign_that_is_missing():
    said = "Line 2 puts them in one row. You need a {} between them."
    assert firstlook.gap_named(said.format("line break"), BROKEN, JOINED)
    assert firstlook.gap_named(said.format("line break"), BROKEN, JOINED, asked="Is a line break missing?") == ""
    assert firstlook.gap_named(said.format("space"), BROKEN, JOINED) == ""  # not what is missing
    assert firstlook.gap_named(said.format("line break"), BROKEN, BROKEN) == ""
    assert firstlook.gap_named(said.format("line break"), BROKEN, "def stairs(n:") == ""  # code that cannot be read
    assert firstlook.gap_named("You need # on its own line and ## under it.", BROKEN, JOINED) == ""
