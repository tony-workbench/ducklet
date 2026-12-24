"""The friend's calculations: right ones pass, wrong ones are written again, and what is unclear is let through."""

import time

import pytest

from ducklet import sums
from ducklet.calls import ModelError
from ducklet.drafts import draft_until_ok
from ducklet.lastcheck import SAFE, Secrets, may_say

RIGHT = """Floor division drops the rest: 29 // 4 gives 7, not 7.25.
17 / 5 gives 3.4, but 17 // 5 gives just 3.
Like 17 // 5 giving 3 while 17 / 5 gives 3.4.
10 / 3 is 3.33, near enough.
10 / 3 gives about 3.33.
-7 // 2 gives -4, not -3.
7 // -2 is -4.
2 + 3 * 4 is 14, and 9+8+7 = 24.
29 divided by 4 leaves 1. 29 divided by 4 is 7 with 1 left over. 29 divided by 4 is 7.25.
12 divided by 4 leaves 3 in each box.
10 / 4 is 2 with remainder 2.
24 / 7 is 3 full weeks.
7 plus two makes nine.
29 // 4 is 7 remainder 1.
47.2 % 10 gives 7.2, and 14.444444444444448 - 13 is 1.44.
1,000 + 1 is 1,001.
len('tea') is 3.
bags = 29 there, so bags // 4 is 7.""".splitlines()
WRONG = [
    ("29 // 4 gives 6. With that on line 5, what does 472 become?", "29 // 4 gives 6, but it is 7"),
    ("floor division, `29 // 4` gives just 6", "it is 7"),
    ("cups = 29, cups // 4 gives 6", "it is 7"),
    ("29 divided by 4 leaves 2.", "it is 1"),
    ("29 divided by 4 gives 8.", "it is 7.25"),
    ("29 divided by 4, rounded down, is 6.", "it is 7"),
    ("7 plus two makes ten.", "it is 9"),
    ("17 % 5, which is 3, is the rest.", "it is 2"),
    ("Take 4 + 7 + 2 = 12 as the total.", "it is 13"),
    ("Your code gives 47.2, but 472 // 10 gives 46.", "it is 47"),
    ("len('tea') is 4", "it is 3"),
    ("5 \u2212 3 is 1", "it is 2"),
] + [
    (f"29 // 4 {verb} 6", "it is 7")
    for verb in (
        "returns",
        "will give",
        "would be",
        "evaluates to",
        "gets you",
        "comes out as",
        "turns into",
        "is about",
        "=",
        "\u2192",
    )
]
UNCLEAR = (
    """What does 29 // 4 give?
Does 29 / 4 give 7 or 7.25?
Is 29 / 4 really 7?
Your code acts as if 472 / 10 is 47, but it is 47.2.
It is tempting to think 7 / 2 is 3.
You said 29 // 4 gives 6. What would 28 // 4 give then?
7 / 2 is 3, but really it is 3.5.
n + 4 + 3 is 9 when n starts at 2.
Lines 3 to 5 are fine; line 4 gives 7.
Tests 1 - 3 are 3 of the 4 that fail.
3/4 is 75 percent.
total + 2 * 3 is what you add
5 minus 2 is 1 more than 2.
5 / 0 is 3 kinds of trouble.
half of 3 + 4 is 3.5
2 * 3 is 4 + 2""".splitlines()
    + [""]
)


@pytest.mark.parametrize("line", RIGHT + UNCLEAR)
def test_a_right_or_unclear_line_is_let_through(line):
    assert sums.wrong_text(line) == ""


@pytest.mark.parametrize(("line", "why"), [*WRONG, ("29 // 4: 6", "it is 7")])
def test_a_wrong_calculation_in_the_line_is_found_with_the_right_result(line, why):
    assert why in sums.wrong_text(line)


def test_the_right_lines_are_really_read():
    assert all(sums.stated(line) for line in RIGHT)
    assert not any(sums.stated(line) for line in UNCLEAR)


@pytest.mark.parametrize(
    ("text", "found"),
    [("29 // 4", 7), ("1234 % 10", 4), ("2 + 3 * -4", -10), ("2 ** 10", 1024), ("007 + 1", 8), ("-7 // 2", -4)],
)
def test_numbers_with_signs_between_them_are_worked_out(text, found):
    assert sums.value(text) == found


@pytest.mark.parametrize(
    "text",
    """n // 10
[1,2].strip()
'%100000000d' % 1
sum([sum([[0]*1000]*1000, [])]*30, [])
__import__('os').getcwd()
(lambda: 1)()
9 ** 9 ** 9
999999999999 * 999999999999
'a' * 10 ** 9
1 / 0
7 //
(-8) ** 0.5
True + True""".splitlines()
    + ["1" * 200, ""],
)
def test_nothing_else_is_worked_out_and_nothing_is_raised(text):
    started = time.process_time()  # its own work: a busy computer makes nothing slower here
    with pytest.raises(sums.Unclear):
        sums.value(text)
    assert time.process_time() - started < 0.5


@pytest.mark.parametrize(
    "line",
    [
        "[1,2].strip() gives 3. '%100000000d' % 1 is 1.",
        "9 + " * 5_000 + "9 is 3",
        "1 " * 5_000,
        "9 ** 9 ** 9 is 3, 1 / 0 is 0, 5 % 0 is 0",
        "(" * 3_000,
        "is is is " * 2_000,
        "x = 3 " * 1_000,
    ],
)
def test_no_text_breaks_a_turn_or_holds_it_up(line):
    started = time.process_time()  # its own work: a busy computer makes nothing slower here
    out = draft_until_ok(lambda _: line, lambda _: None, str)
    sums.wrong_value(line, {"x": ["1"]})
    assert out.text == line and time.process_time() - started < 2


def test_a_value_of_their_program_is_held_against_a_real_run():
    held = {"n": ["472", "47.2"], "word": ["'tea'"], "total": ["0", "2"]}
    assert sums.wrong_value("Line 5 runs and n is 47 now.", held).startswith("it says n is 47, but in a real run")
    assert "total holds" not in sums.wrong_value("total becomes 9 there.", held)
    for fine in (
        "Line 5 runs and n is 47.2 now.",
        "n should be 47 there, and n is 47 in your plan.",
        "Is n = 47 there?",
        "word is 3 letters long, and other is 9.",
        "If n is 5, it stops.",
        "",
    ):
        assert sums.wrong_value(fine, held) == ""
    for goal in (
        "Alter that line so n becomes 47",
        "Change that one line so that n holds 47",
        "I'd fix line 5 so n is 47",
    ):
        assert sums.wrong_value(f"{goal}, then run the tests.", held) == ""
    for claim in ("Line 5 changes n, so n is 47 now.", "It runs, so n becomes 47.", "Fix line 5. There n is 47 now."):
        assert sums.wrong_value(claim, held)
    assert sums.wrong_value("n is 47 now.", {}) == ""  # a run that was cut short decides nothing


def test_a_wrong_line_is_written_again_with_the_right_result_and_no_other_check_is_asked():
    drafts, reasons, read = ["29 // 4 gives 6.", "29 // 4 gives 7."], [], []

    def write(reason):
        reasons.append(reason)
        return drafts[len(reasons) - 1]

    out = draft_until_ok(write, lambda text: read.append(text), lambda held: "other")
    assert out.text == "29 // 4 gives 7." and read == [out.text]
    assert reasons == ["", "it says 29 // 4 gives 6, but it is 7"]
    assert out.held == [{"kind": "sum", "reason": reasons[1], "draft": drafts[0]}]


def test_a_friend_who_cannot_count_says_a_fixed_line():
    out = draft_until_ok(lambda _: "29 // 4 gives 6.", lambda _: None, lambda held: held["reason"])
    assert out.text == "" and len(out.held) == 3


def test_a_failed_call_is_still_told_apart():
    def write(_):
        raise ModelError("down", "unreachable", "x")

    assert draft_until_ok(write, lambda _: None, str).held[0]["kind"] == "error"


def test_the_last_check_holds_for_every_line():
    assert may_say("29 // 4 gives 6.", Secrets()) == SAFE
    assert may_say("29 // 4 gives 7.", Secrets()) != SAFE
