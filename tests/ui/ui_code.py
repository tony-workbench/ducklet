"""The code screens: Understand, Plan, Write, Trace. `solve` takes a problem from the home page to its Explain step the
way a learner does; `check_steps` looks closely at every step on the way."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

import ui_fit
from ui_lessons import LESSONS, RUBRICS, SET
from uikit import Run, overlaps, wait_for

if TYPE_CHECKING:
    from playwright.sync_api import Page

PLAN = "Start the total at zero. For each number add the number to the total and keep it. Give back the totals."
# One acted-out plan, as the server sends it when following the learner's words went wrong on the first test.
ACTED = {
    "call": "running_totals([1, 2])",
    "expect": "[1, 3]",
    "got": "[1, 2]",
    "blame": "add the number",
    "yours": {
        "vars": {"numbers": ["[1, 2]"], "total": ["0", "1", "2"]},
        "ret": "[1, 2]",
        "out": "",
        "error": "",
        "line": None,
    },
    "real": {
        "vars": {"numbers": ["[1, 2]"], "total": ["0", "1", "3"]},
        "ret": "[1, 3]",
        "out": "",
        "error": "",
        "line": None,
    },
    "split": {"kind": "value", "name": "total", "at": 2},
    "said": ["Start at zero", "add the number"],
}
NEXT_STEP = ".trace-nav [class*=btn]:has-text('Next step')"
EXPLAIN = ".status-act .btn:has-text('why it works')"


def source(lesson: str) -> str:
    return LESSONS[(SET[lesson], lesson)][2]


def title(lesson: str) -> str:
    return RUBRICS[lesson]["title"]


def start(run: Run, lesson: str) -> None:
    page = run.page
    run.go("home")
    page.wait_for_selector(".home .lesson-go")
    row = page.locator(f".lesson-go:has-text('{title(lesson)}')").first
    if not row.is_visible():
        page.click(".more-problems summary")
    row.click()
    page.wait_for_selector(".work-by-hand, .plan-box, .code-page .editor")
    assert page.inner_text(".code-page h1") == title(lesson)


def work_by_hand(run: Run, lesson: str) -> None:
    page = run.page
    shown = page.inner_text(".eq-call") if page.locator(".eq-call").count() else ""
    tests = RUBRICS[lesson]["tests"]
    test = next((t for t in tests if shown and shown in t["call"]), tests[0])
    page.fill(".hand-input.big", test["expect"].strip())
    page.fill(".work-by-hand textarea", "by hand")
    page.click(".work-by-hand .btn")
    page.wait_for_selector(".hand-result.pass")
    page.click("text=Next: say your plan")
    page.wait_for_selector(".plan-box")


def say_plan(run: Run) -> None:
    """Without an AI service the plan is kept as it is and Write opens."""
    run.page.fill(".plan-box", PLAN)
    run.page.click(".plan-form .btn")
    run.page.click("text=Next: write it in Python")
    run.page.wait_for_selector(".code-page .editor")


def act_out(run: Run, lesson: str, said: str, told: Sequence[str] = ()) -> None:
    """The friend acts the plan out and it goes wrong: an answer routed in. `told`: with a plan said plainly."""
    page = run.page
    results = [{"name": t["name"], "passed": i > 0} for i, t in enumerate(RUBRICS[lesson]["tests"])]
    aid = {"told": list(told), "step": 3} if told else None
    answer = {"act": ACTED, "results": results, "said": said, "done": False, "help": aid}
    page.route("**/plan", lambda route: route.fulfill(json=answer), times=1)
    page.fill(".plan-box", PLAN)
    page.click(".plan-form .btn")
    page.wait_for_selector(".stage .bead.off")


def run_tests(run: Run, code: str, want: str) -> None:
    run.page.fill(".code-page .editor", code)
    run.page.click("text=Run the tests")
    run.page.wait_for_selector(f".status-line.{want}")


def answer_or_jump(page: Page) -> None:
    if page.is_visible(".status-line.ask .say-box"):
        page.fill(".status-line .say-box", "0")
        page.click(".status-line .say .btn")
        page.wait_for_selector(".status-line.reveal")
    else:
        page.click(".trace-nav .link")  # "the next question" while one is left, else "the end"


def explain(run: Run, lesson: str) -> None:
    """From the trace to the session about this code."""
    page = run.page
    page.wait_for_selector(".trace-view .code-line")
    for _ in range(40):
        if page.locator(EXPLAIN).count():
            break
        answer_or_jump(page)
    page.click(EXPLAIN)
    page.wait_for_selector(".session .speech-text")
    assert page.url.split("#")[1].startswith("session/")
    assert page.locator(".s-code .code-line").count() == len(source(lesson).split("\n")), "the session shows the code"


def plan_words_in_sight(run: Run, lesson: str) -> None:
    """Plan: what the friend says of a run that went wrong, also while the plan is changed and when help comes with it."""
    page, said = run.page, "I added the whole number every time, and got [1, 2]. " * 3
    act_out(run, lesson, said)
    ui_fit.words_in_sight(run, "after the plan was acted out")
    outside = ui_fit.hints_outside(page)
    assert not outside, f"outside the window: {outside}"
    ui_fit.words_stay_when_the_box_grows(run)
    page.click("text=Change the plan")
    ui_fit.words_in_sight(run, "while the plan is changed")
    act_out(run, lesson, said, ["Start at zero.", "Go through the numbers.", "Add each one to the total."])
    ui_fit.words_in_sight(run, "when a plan is told")
    run.shot("words-plan-told")
    page.click("text=Change the plan")


def check_words_in_sight(run: Run, lesson: str) -> None:
    """Write, with a program that fails: after the run, after help, and while a long question is typed."""
    page, wrong = run.page, source(lesson).split("\n")[0] + "\n    return 0"
    start(run, lesson)
    if page.locator(".work-by-hand").count():
        work_by_hand(run, lesson)
        plan_words_in_sight(run, lesson)
        say_plan(run)
    elif not page.locator(".code-page .editor").count():
        page.click(".code-step .step-go:has-text('Write')")
        page.wait_for_selector(".code-page .editor")
    run_tests(run, wrong, "fail")
    ui_fit.words_in_sight(run, "after the tests ran")
    for ask in ("I'm stuck, I don't know what to do.", "Which line goes wrong? " * 6):
        page.fill(".side-slot .say-box", ask)
        ui_fit.words_in_sight(run, "while they type")
        page.keyboard.press("Enter")
        wait_for(page, "document.querySelector('.side-slot .say-box').value === ''")
        ui_fit.words_in_sight(run, "after an answer")
    run_tests(run, source(lesson), "pass")
    ui_fit.words_in_sight(run, "when every test passes")
    page.click("text=Trace it step by step")
    explain(run, lesson)


def solve(run: Run, lesson: str) -> None:
    page = run.page
    start(run, lesson)
    if page.locator(".work-by-hand").count() and not page.locator(".hand-result.pass").count():
        work_by_hand(run, lesson)
        say_plan(run)
    elif not page.locator(".code-page .editor").count():
        page.click(".code-step .step-go:has-text('Write')")
        page.wait_for_selector(".code-page .editor")
    run_tests(run, source(lesson), "pass")
    page.click("text=Trace it step by step")
    explain(run, lesson)


# --- a close look at each step ------------------------------------------------------------------------------------


def primaries(page: Page) -> list[str]:
    """The main buttons on show: at most one at a time asks to be pressed."""
    return page.evaluate(
        "[...document.querySelectorAll('.code-page [class*=btn-][class*=-primary]')].filter((b) => b.offsetParent).map((b) => b.textContent)"
    )


def steps(page: Page) -> list[str]:
    return page.locator(".code-step").all_inner_texts()


def marks(page: Page) -> list[tuple[str, str]]:
    found = page.evaluate(
        "[...document.querySelectorAll('.tests .test-mark')].map((m) => [m.textContent, m.getAttribute('aria-label')])"
    )
    return [(mark, label) for mark, label in found]


def look_at_understand(run: Run, lesson: str) -> None:
    page = run.page
    assert page.get_attribute(".code-step >> nth=0", "aria-current") == "step"
    # the friend asks for it in their own words; the card only names the task, so nothing is said twice
    assert page.inner_text(".ask-title") == "Work it out by hand"
    assert page.inner_text(".eq-call") in page.inner_text(".code-side .speech-text")
    page.fill(".hand-input.big", "not it")
    page.click(".work-by-hand .btn")
    page.wait_for_selector(".hand-result.fail")
    run.shot("code-understand-wrong")
    page.fill(".hand-input.big", "9" * 201)
    page.click(".work-by-hand .btn")
    page.wait_for_selector(".code-page .error:not([hidden])")
    assert "1 character too long" in page.inner_text(".code-page .error"), (
        "an answer over the limit is not cut silently"
    )
    work_by_hand(run, lesson)
    assert page.is_hidden(".code-page .error")


def look_at_plan(run: Run, lesson: str) -> None:
    """An acted-out plan is routed in: the one bright bead with the learner's words, marked in the script too."""
    page, tests = run.page, RUBRICS[lesson]["tests"]
    ui_fit.nothing_cut(run)
    act_out(run, lesson, "I kept the old total.")
    assert page.inner_text(".bead.off .bead-tag") == "“add the number”"
    assert page.inner_text(".script li.blamed mark").lower() == "add the number"
    assert page.inner_text(".res.real .res-v") == "[1, 3]"
    assert page.locator(".stage-tally .dot").count() == len(tests)
    run.shot("code-plan-acted", full=True)
    page.click("text=Change the plan")
    say_plan(run)


def look_at_write(run: Run, lesson: str) -> None:
    page, code, tests = run.page, source(lesson), RUBRICS[lesson]["tests"]
    assert page.input_value(".code-page .editor") == RUBRICS[lesson]["starter"]
    assert steps(page) == ["✓ Understand", "✓ Plan", "Write", "Trace", "Explain"], steps(page)
    assert page.get_attribute(".code-step >> nth=2", "aria-current") == "step"
    assert marks(page) == [("", "not run")] * len(tests) and page.is_hidden("text=Trace it step by step")
    assert page.inner_text(".status-line.todo .status-text") == "Make both tests pass"
    assert page.locator(".code-step .step-go").all_inner_texts() == ["✓ Understand", "✓ Plan"], (
        "before the tests pass only the steps done can be gone back to"
    )
    ui_fit.nothing_cut(run)
    run.shot("code-write")
    # no help button: saying you are stuck makes the friend step in, one level of support
    before = page.inner_text(".code-side .speech-text")
    page.fill(".write-side .say-box", "I'm stuck")
    page.keyboard.press("Enter")
    wait_for(page, "(old) => document.querySelector('.write-side .speech-text').textContent !== old", before)
    assert run.api(f"/code/{page.url.rsplit('/', 1)[1]}")["help"][-1]["step"] == 1
    # a wrong program: every test fails, says what it printed, and Trace stays closed
    run_tests(run, code.split("\n", 1)[0] + "\n    return None\n", "fail")
    assert marks(page) == [("✗", "failed")] * len(tests) and "Yours printed" in page.inner_text(".tests")
    assert page.is_hidden("text=Trace it step by step")
    assert page.inner_text(".status-line.fail .status-text").endswith("2 of 2 tests fail")
    ui_fit.whole_values(run)
    run.shot("code-tests-fail")
    run_tests(run, code, "pass")
    assert marks(page) == [("✓", "passed")] * len(tests) and steps(page)[2] == "✓ Write"
    assert primaries(page) == ["Trace it step by step"], primaries(page)
    run.shot("code-tests-pass")
    # a fresh edit takes the old pass back at once, a Tab as well
    page.focus(".code-page .editor")
    page.keyboard.press("Tab")
    assert not page.locator(".tests .test.pass, .status-line.pass").count()
    assert not page.locator("text=Trace it step by step").count()
    run_tests(run, code, "pass")


def look_at_trace(run: Run, lesson: str) -> None:
    page = run.page
    page.click("text=Trace it step by step")
    page.wait_for_selector(".trace-view .code-line")
    assert page.get_attribute(".code-step >> nth=3", "aria-current") == "step"
    assert page.locator(".code-step .step-go").all_inner_texts() == ["✓ Understand", "✓ Plan", "✓ Write", "Explain"]
    assert not page.locator(EXPLAIN).count(), "the way on shows once the trace is seen"
    assert page.locator(".trace-view .code-line").count() == len(source(lesson).split("\n"))
    assert page.locator(".trace-test option").count() == len(RUBRICS[lesson]["tests"])
    for _ in range(60):  # step through: a stop asks first, then shows what happened
        if page.is_visible(".status-line.ask .say-box") or page.is_disabled(NEXT_STEP):
            break
        page.click(NEXT_STEP)
    if page.is_visible(".status-line.ask .say-box"):
        assert page.is_hidden(".trace-side .speech"), "the question is on the screen once"
        assert primaries(page) == ["Show me"], primaries(page)
        run.shot("code-trace-asks")
        answer_or_jump(page)
        assert page.inner_text(".status-sub") == "You said: 0"
    ui_fit.strip_whole(page)
    ui_fit.arrows_and_names(page)
    assert not overlaps(page, ".trace-stage, .trace-code, .code-side"), overlaps(page, ".trace-stage, .trace-code")
    run.shot("code-trace", full=True)


def check_steps(run: Run, lesson: str) -> None:
    """The five steps of one problem, each looked at closely; ends on the Explain step."""
    start(run, lesson)
    look_at_understand(run, lesson)
    look_at_plan(run, lesson)
    look_at_write(run, lesson)
    look_at_trace(run, lesson)
    explain(run, lesson)


def check_add_code(run: Run) -> None:
    """ "Add your own code" says what is wrong with what was typed, and Tab indents the program."""
    page = run.page
    run.go("add")
    page.wait_for_selector(".add-code")
    page.fill("#add-title", "x" * 81)
    page.fill("#add-problem", "Give back twice the number.")
    page.click("#add-program")
    page.keyboard.type("def twice(n):")
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    page.keyboard.type("return n * 2")
    assert page.input_value("#add-program") == "def twice(n):\n    return n * 2"
    ui_fit.in_line_with_title(page)
    page.click(".add-code .btn")
    page.wait_for_selector(".add-code .error:not([hidden])")
    assert "1 character too long" in page.inner_text(".add-code .error")
    run.shot("add-code")
    page.click("text=Cancel")
    page.wait_for_selector(".home")
