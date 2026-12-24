"""Which of the learner's words the page lights up, and which test they work out by hand first."""

from types import SimpleNamespace

from ducklet import actout, problem, writing

CODE = """def digit_sum(n):
    total = 0
    while n > 0:
        total = total + n
        n = n / 10
    return total"""
SAID = [
    "Start a total at zero",
    "While the number is above zero",
    "add the number to the total",
    "divide the number by ten",
    "return the total",
]


def test_a_value_that_goes_wrong_later_blames_the_line_inside_the_loop():
    assert actout.blame(CODE, SAID, {"kind": "value", "name": "n", "at": 1}) == "divide the number by ten"


def test_a_first_value_that_is_wrong_blames_where_it_was_set_up():
    assert actout.blame(CODE, SAID, {"kind": "value", "name": "total", "at": 0}) == "Start a total at zero"


def test_an_error_blames_the_line_it_stopped_on_and_a_wrong_result_the_return():
    assert (
        actout.blame(CODE, SAID, {"kind": "error", "name": "", "at": 0}, error_line=4) == "add the number to the total"
    )
    assert actout.blame(CODE, SAID, {"kind": "result", "name": "", "at": 0}) == "return the total"
    assert actout.blame(CODE, SAID, None) == ""


def test_the_hand_worked_test_is_one_the_problem_does_not_already_answer(monkeypatch):
    tests = [
        {"call": "print(digit_sum(472))", "expect": "13"},
        {"call": "print(digit_sum(0))", "expect": "0"},
        {"call": "print(digit_sum(9))", "expect": "9"},
        {"call": "print(digit_sum(987654321))", "expect": "45"},
    ]
    monkeypatch.setattr(problem, "tests_of", lambda lesson: tests)
    monkeypatch.setattr(problem, "problem_of", lambda lesson: "Write digit_sum(n). digit_sum(472) is 13.")
    picked = problem.hand_test(SimpleNamespace())
    assert picked["call"] == "print(digit_sum(987654321))"
    assert problem.hand_shown(picked) == "digit_sum(987654321)"
    assert problem.hand_shown({"call": "", "stdin": "Ada\n"}) == 'typing "Ada"'


def test_each_friend_says_the_fixed_lines_in_their_own_voice():
    from ducklet.config import FRIENDS

    for key in ("understand_ask", "understand_right", "understand_wrong", "plan_all", "ran_all", "write_start"):
        said = {
            who: writing.voiced(who, key, "plain {call}{n}{expect}", call="f(2)", n=4, expect="13") for who in FRIENDS
        }
        assert len(set(said.values())) == len(FRIENDS), key  # five different ways of saying it
    assert writing.voiced("nobody", "understand_right", writing.UNDERSTAND_RIGHT) == writing.UNDERSTAND_RIGHT
    for who in FRIENDS:  # every voiced line keeps the facts it has to carry
        assert "13" in writing.voiced(who, "understand_shown", writing.UNDERSTAND_SHOWN, expect="13")
        assert "f(2)" in writing.voiced(who, "understand_wrong", writing.UNDERSTAND_WRONG, call="f(2)")
        assert "4" in writing.voiced(who, "plan_all", writing.PLAN_ALL, n=4)
        assert "4" in writing.voiced(who, "ran_all", writing.RAN_ALL, n=4)


def test_every_fallback_line_is_in_each_friends_voice_and_keeps_its_facts():
    import string

    from ducklet import writing_lines
    from ducklet.config import FRIENDS

    plain = {
        **writing_lines.HELP,
        "plan_fixed_1": writing.PLAN_FIXED[1],
        "plan_fixed_2": writing.PLAN_FIXED[2],
        "plan_fixed_3": writing.PLAN_FIXED[3],
        "ran_some": writing.RAN_SOME,
        "ran_error": writing.RAN_ERROR,
        "ran_none": writing.RAN_NONE,
        "plan_stuck": writing.PLAN_STUCK,
        "plan_error": writing.PLAN_ERROR,
        "plan_value": writing.PLAN_VALUE,
        "plan_result": writing.PLAN_RESULT,
    }
    fields = lambda text: {f for _, f, _, _ in string.Formatter().parse(text) if f}  # noqa: E731
    for key, line in plain.items():
        for who in FRIENDS:
            mine = writing.VOICED[who][key]
            assert mine != line and fields(mine) >= fields(line) - {"passed", "n"}, (
                who,
                key,
            )  # the same facts, their words
        assert len({writing.VOICED[w][key] for w in FRIENDS}) == len(FRIENDS), key


def test_the_fallback_is_said_in_the_friends_voice():
    from ducklet.config import FRIENDS

    class Refuses:  # every draft gives the code away, so the fixed line is said
        def ask_json(self, kind, system, user, **kwargs):
            return {"line": "def f(n): return n % 10", "tells": True}

    solution = "def f(n):\n    return n % 10\n"
    failing = [{"name": "one", "call": "print(f(12))", "expect": "2", "got": "None", "passed": False, "error": ""}]
    kai = writing.help_line(Refuses(), FRIENDS["kai"], "A", "", solution, "def f(n):\n    pass", failing, 1)
    assert kai["fixed"] and kai["text"] == writing.VOICED["kai"]["help_start"].format(call="f(12)", expect="2")
    asked = writing.help_line(
        Refuses(), FRIENDS["roxy"], "A", "", solution, "", failing, 2, message="just give me the code"
    )
    assert asked["text"] == writing.VOICED["roxy"]["help_paper"].format(call="f(12)", expect="2")
    nobody = writing.help_line(Refuses(), {"name": "X", "persona": "p"}, "A", "", solution, "", [], 1)
    assert nobody["text"] == "Run the tests now. The first one that fails is where we start."


def test_every_line_made_by_code_says_the_failing_test_and_one_thing_to_do():
    long = {"name": "big", "call": f"print(f({'7' * 60}))", "expect": "9" * 50, "got": "", "passed": False, "error": ""}
    typed = {"name": "hi", "stdin": "Ada\n", "expect": "Hi Ada", "got": "Hi", "passed": False, "error": ""}
    begun = "def f(n):\n    return n"
    assert "Ada typed in" in writing.help_fixed("", 1, [typed], begun) and "Hi Ada" in writing.help_fixed(
        "", 1, [typed], begun
    )
    for level in (1, 2, 3):
        for code in ("def f(n):\n    pass", begun):
            said = writing.help_fixed("", level, [long], code)
            assert 'the test "big"' in said and "999" not in said and len(said.split()) < 50
            assert not said.rstrip().endswith("?")  # a thing to do, not a question left open
