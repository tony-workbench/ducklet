"""An answer that takes long, and a learner who does not wait for it: they go to another step or screen, type on, or let
go of a key somewhere else. Every request here is held back until the check lets it go."""

from __future__ import annotations

import contextlib
import json
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from ui_code import ACTED, EXPLAIN, PLAN, answer_or_jump, run_tests, say_plan, source, start, title, work_by_hand
from ui_lessons import MAIN, PATH, RUBRICS, own_words
from uikit import IDLE, SAY_NEXT, Run, until, wait_for

if TYPE_CHECKING:
    from playwright.sync_api import Page, Route

HELD_MS = 600  # long enough for an answer to be drawn where it should not be
STEP_NOW = "document.querySelector(\".code-step[aria-current='step']\").textContent"


class Held:
    """The requests that wait. `let_go` answers the oldest one, with the server's answer or with one given here."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.routes: list[Route] = []

    def wait(self, count: int = 1) -> None:
        assert until(self.page, lambda: len(self.routes) >= count), "the request was never made"

    def let_go(self, answer: dict[str, Any] | None = None) -> None:
        self.wait()
        route = self.routes.pop(0)
        route.fulfill(json=answer) if answer is not None else route.continue_()
        self.page.wait_for_timeout(HELD_MS)


@contextlib.contextmanager
def held_back(page: Page, path: str) -> Iterator[Held]:
    held = Held(page)

    def keep(route: Route) -> None:
        held.routes.append(route)

    page.route(f"**/api/v1{path}", keep)
    yield held
    page.unroute(f"**/api/v1{path}", keep)


def to_step(page: Page, name: str) -> None:
    page.click(f".code-step .step-go:has-text('{name}')")
    wait_for(page, f"(name) => {STEP_NOW}.includes(name)", name)


# --- the code steps -----------------------------------------------------------------------------------------------


def check_code_steps(run: Run) -> None:
    start(run, MAIN)
    work_by_hand(run, MAIN)
    queued_messages(run)
    pressed_while_busy(run)
    failed_and_again(run)
    plan_left_and_back(run)
    run.page.click("text=Change the plan")
    say_plan(run)
    help_on_older_code(run)
    run_tests(run, source(MAIN), "pass")
    trace_left(run)
    explain_left(run)


def queued_messages(run: Run) -> None:
    """Several messages sent while the friend is busy go out together: none is lost."""
    page = run.page
    with held_back(page, "/code/*/help") as held:
        for text in ("First question.", "Second question.", "Third question."):
            page.fill(".code-side .say-box", text)
            page.keyboard.press("Enter")
        held.wait()
        assert (held.routes[0].request.post_data_json or {})["message"] == "First question."
        assert "Second question. Third question." in page.inner_text(SAY_NEXT)
        held.let_go()
        held.wait()
        assert (held.routes[0].request.post_data_json or {})["message"] == "Second question. Third question."
        assert not page.locator(SAY_NEXT).count()
        held.let_go()
    wait_for(page, "document.querySelector('.code-side .send').textContent === 'Send'")


def pressed_while_busy(run: Run) -> None:
    """A button pressed while the friend is busy with a message says that it comes next, and does."""
    page = run.page
    page.fill(".plan-box", PLAN)
    with held_back(page, "/code/*/help") as help_held, held_back(page, "/code/*/plan") as plan_held:
        page.fill(".code-side .say-box", "Is that a good start?")
        page.keyboard.press("Enter")
        help_held.wait()
        page.click(".plan-form .btn")
        page.click(".plan-form .btn")
        assert page.inner_text(".plan-form .btn") == "Next in line…" and not plan_held.routes
        help_held.let_go()
        plan_held.wait()
        assert len(plan_held.routes) == 1, "pressed twice, asked once"
        run.allowed.append("/plan")
        plan_held.routes.pop(0).fulfill(status=503, json={"error": "Try later.", "code": "x"})
        page.wait_for_selector(".code-page .error:not([hidden])")


def failed_and_again(run: Run) -> None:
    """A step that failed says so with "Try again", which asks once more and takes the words away."""
    page = run.page
    assert page.inner_text(".code-page .error").startswith("Try later.")
    with held_back(page, "/code/*/plan") as held:
        page.click(".code-page .error button:has-text('Try again')")
        held.wait()
        assert page.is_hidden(".code-page .error")
        held.let_go({"act": ACTED, "results": [], "said": "I kept the old total.", "done": False, "help": None})
    page.click("text=Change the plan")


def plan_left_and_back(run: Run) -> None:
    """The plan is being acted out while the learner looks at another step. The answer is not drawn there, and it is
    on the Plan step when they come back, whether they come back before it or after it."""
    page = run.page
    results = [{"name": t["name"], "passed": i > 0} for i, t in enumerate(RUBRICS[MAIN]["tests"])]
    answer = {"act": ACTED, "results": results, "said": "I kept the old total.", "done": False, "help": None}
    acting = "Mia is acting it out"
    with held_back(page, "/code/*/plan") as held:
        page.fill(".plan-box", PLAN)
        page.click(".plan-form .btn")
        held.wait()
        to_step(page, "Understand")
        before = page.inner_text(".code-page")
        held.let_go(answer)
        assert page.inner_text(".code-page") == before, "the answer of Plan was drawn over Understand"
        to_step(page, "Plan")
        assert page.locator(".stage .bead.off").count() == 1 and page.is_enabled(".plan-form .btn")

        page.click("text=Change the plan")
        page.click(".plan-form .btn")
        held.wait()
        to_step(page, "Understand")
        to_step(page, "Plan")
        assert acting in page.inner_text(".code-page") and page.is_disabled(".plan-form .btn")
        assert page.input_value(".plan-box") == PLAN
        run.shot("slow-plan-again")
        held.let_go(answer)
        assert acting not in page.inner_text(".code-page"), "the friend acts it out for ever"
        assert page.locator(".stage .bead.off").count() == 1 and page.is_enabled(".plan-form .btn")


def help_on_older_code(run: Run) -> None:
    """The learner types on while the friend thinks: the words still arrive, the results of the older code do not."""
    page = run.page
    old = {"results": [{"name": t["name"], "passed": False, "got": "old"} for t in RUBRICS[MAIN]["tests"]]}
    with held_back(page, "/code/*/help") as held:
        page.fill(".write-side .say-box", "Why does it stop here?")
        page.keyboard.press("Enter")
        held.wait()
        page.click(".code-page .editor")
        page.keyboard.type("# ")
        real = held.routes[0].fetch().json()
        held.let_go({**real, **old, "text": "Look at the very first line."})
        assert page.inner_text(".write-side .speech-text") == "Look at the very first line."
        assert page.locator(".tests .test.fail").count() == 0, "results of the older code are shown"


def trace_left(run: Run) -> None:
    page = run.page
    with held_back(page, "/code/*/trace") as held:
        page.click("text=Trace it step by step")
        held.wait()
        to_step(page, "Write")
        held.let_go()
        assert page.locator(".code-page .editor").count() == 1, "Write is gone"
        assert page.locator(".trace-view").count() == 0, "the trace was drawn over Write"
    run_tests(run, source(MAIN), "pass")


def explain_left(run: Run) -> None:
    """Going to another screen while a session is being made: the learner stays where they went."""
    page = run.page
    page.click("text=Trace it step by step")
    page.wait_for_selector(".trace-view .code-line")
    for _ in range(40):
        if page.locator(EXPLAIN).count():
            break
        answer_or_jump(page)
    address = page.url
    with held_back(page, "/code/*/explain") as held:
        page.click(EXPLAIN)
        held.wait()
        run.go("settings")
        page.wait_for_selector(".settings")
        held.let_go()
        assert page.url.endswith("#settings"), "a late answer took the learner to another screen"
    page.goto(address)
    page.wait_for_selector(".code-page")
    if not page.locator(EXPLAIN).count():
        to_step(page, "Trace")
        while not page.locator(EXPLAIN).count():
            answer_or_jump(page)
    page.click(EXPLAIN)
    page.wait_for_selector(".session .speech-text")


# --- the session --------------------------------------------------------------------------------------------------


def check_session(run: Run) -> None:
    """The session is open, with a microphone."""
    page = run.page
    page.wait_for_selector(".session .mic:not([hidden])")
    wait_for(page, IDLE)
    key_let_go_elsewhere(run)
    finishing(run)


def key_let_go_elsewhere(run: Run) -> None:
    """The talk button is held with the space bar while a reply arrives: the focus stays, and letting go ends the
    recording. So does leaving the window, and letting go once something else has the focus."""
    page = run.page
    words = "And then it goes on."
    page.route("**/api/v1/transcribe*", lambda route: route.fulfill(json={"text": words}))
    recording = "document.querySelector('.mic').classList.contains('recording')"
    with held_back(page, "/sessions/*/reply") as held:
        page.fill(".say-box", own_words(RUBRICS[MAIN]["points"][0]))
        page.keyboard.press("Enter")
        held.wait()
        page.focus(".mic")
        page.keyboard.down(" ")
        wait_for(page, recording)
        held.let_go()
        wait_for(page, IDLE)
        assert page.evaluate("document.activeElement.classList.contains('mic')"), "the reply took the focus away"
        page.keyboard.up(" ")
    wait_for(page, f"!{recording}")
    wait_for(page, "(t) => document.querySelector('.say-box').value === t", words)
    for let_go in ("document.querySelector('.say-box').focus()", "window.dispatchEvent(new Event('blur'))"):
        page.fill(".say-box", "")
        page.focus(".mic")
        page.keyboard.down(" ")
        wait_for(page, recording)
        page.wait_for_timeout(HELD_MS)
        page.evaluate(let_go)
        if "focus" not in let_go:
            wait_for(page, f"!{recording}")
        page.keyboard.up(" ")
        wait_for(page, f"!{recording}")
        wait_for(page, "(t) => document.querySelector('.say-box').value.trim() === t", words)
    page.unroute("**/api/v1/transcribe*")


def finishing(run: Run) -> None:
    """While the session is being ended nothing can be sent, and what is typed stays in the box."""
    page = run.page
    said: list[str] = []
    page.on("request", lambda r: said.append(r.url) if r.url.endswith("/say") else None)
    with held_back(page, "/sessions/*/finish") as held:
        page.click(".s-tools .done")
        held.wait()
        assert page.inner_text(".s-tools .done") == "Finishing…" and page.is_disabled(".say .send")
        page.fill(".say-box", "One more thing.")
        page.keyboard.press("Enter")
        assert page.input_value(".say-box") == "One more thing." and not page.locator(SAY_NEXT).count()
        run.allowed.append("/finish")
        held.wait()
        held.routes.pop(0).fulfill(status=503, json={"error": "Try later.", "code": "x"})
        page.wait_for_selector(".s-panel button:has-text('Try again')")
        assert page.input_value(".say-box") == "One more thing." and page.is_enabled(".say .send")
        page.click(".s-panel button:has-text('Try again')")
        held.let_go()
    page.wait_for_selector(".s-ending .btn")
    assert not said, "a message went out while the session was being ended"
    page.click(".s-ending .btn")
    page.wait_for_selector(".parts")


# --- the other screens --------------------------------------------------------------------------------------------


def check_screens(run: Run) -> None:
    """The summary of a solved problem is open."""
    practice_left(run)
    friend_left(run)
    practice_on_home(run)
    keys_typed_meanwhile(run)


def practice(due: bool) -> dict[str, Any]:
    return {
        "id": "twin",
        "lesson": PATH[0],
        "title": "Running difference",
        "source": PATH[0],
        "source_title": title(PATH[0]),
        "order": 1,
        "required": False,
        "on": "2026-12-21" if due else "2026-12-23",
    }


def practice_left(run: Run) -> None:
    page = run.page

    def with_practice(route: Route) -> None:
        body = route.fetch().json()
        route.fulfill(json={**body, "code_attempt": {**body["code_attempt"], "practice": practice(due=True)}})

    page.route("**/api/v1/sessions/s-*", with_practice)
    page.reload()
    page.wait_for_selector(".practice-next .btn")
    with held_back(page, "/code") as held:
        page.click(".practice-next .btn")
        held.wait()
        run.go("settings")
        page.wait_for_selector(".settings")
        held.let_go()
        assert page.url.endswith("#settings"), "a late answer took the learner to another screen"
    page.unroute("**/api/v1/sessions/s-*", with_practice)


def friend_left(run: Run) -> None:
    page = run.page
    run.go("pick")
    page.click(".pick-one[data-friend=mia]")
    with held_back(page, "/settings") as held:
        page.click(".pick-go .study")
        held.wait()
        run.go("results")
        page.wait_for_selector("main h1:not(.pick h1)")
        while held.routes:
            held.let_go()
        assert page.url.endswith("#results"), "a late answer took the learner to another screen"


def practice_on_home(run: Run) -> None:
    """With a practice problem in the big panel, what is left on the path is still what is left, not "solved"."""
    page = run.page

    def with_practice(route: Route) -> None:
        body = route.fetch().json()
        route.fulfill(json={**body, "practice": {**body["practice"], "due": [practice(due=True)]}})

    page.route("**/api/v1/lessons", with_practice)
    run.go("home")
    page.reload()
    page.wait_for_selector(".home .path")
    assert page.inner_text(".duo-head h1") == "Running difference"
    assert path_blocks(page) == [["After that", [title(k) for k in PATH[1:]]], ["Solved", [title(PATH[0])]]]
    run.shot("home-practice")
    page.unroute("**/api/v1/lessons", with_practice)


def path_blocks(page: Page) -> list[list[Any]]:
    """The groups of the path on Home: their names and the problems in each."""
    return page.evaluate(
        "[...document.querySelectorAll('.path')].map((s) => [s.querySelector('h2').textContent, "
        "[...s.querySelectorAll('.lesson-title')].map((t) => t.textContent)])"
    )


def keys_typed_meanwhile(run: Run) -> None:
    """A key typed while another service is being checked stays, and what was found is not shown for the new one.
    The keys are made up and every check is answered here."""
    page = run.page
    no = {"ok": False, "error": "no such key"}
    run.go("settings")
    page.wait_for_selector("#provider")
    page.select_option("#provider", "openai")
    page.fill("#api_key", "made-up-first-1111")
    with held_back(page, "/settings/check") as held:
        page.click("text=Check Connection & Save")
        held.wait()
        page.select_option("#provider", "gemini")
        page.fill("#api_key", "made-up-second-2222")
        held.let_go(no)
        assert page.input_value("#api_key") == "made-up-second-2222", "the key typed meanwhile is gone"
        assert "no such key" not in page.inner_text(".ai-service .check-result")
        page.select_option("#provider", "openai")
        page.fill("#api_key", "made-up-third-3333")
        page.click("text=Check Connection & Save")
        held.let_go(no)
        assert page.input_value("#api_key") == "•" * 8 + "3333", "the key just saved comes back masked"
    card = ".settings-card:not(.ai-service)"
    page.select_option("#voice_service", "elevenlabs")
    page.fill("#elevenlabs_key", "el-made-up-first-1111")
    with held_back(page, "/settings") as held:
        page.route("**/api/v1/settings/check/elevenlabs", lambda route: route.fulfill(json={"ok": True}), times=1)
        page.click(f"{card} >> text=Check & Save")
        held.wait()
        page.fill("#elevenlabs_key", "el-made-up-second-2222")
        held.let_go()
        assert page.input_value("#elevenlabs_key") == "el-made-up-second-2222", "the key typed meanwhile is gone"
    assert "1111" not in json.dumps(run.api("/settings")["ai"]), "a key of one service went to another"
