"""The Explain step: a conversation on the built-in rules, what goes wrong on the way, and the summary."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import ui_fit
from ui_lessons import LESSONS, MAIN, RUBRICS, SECOND, SET, lesson_file, own_words
from uikit import IDLE, SAY_NEXT, Run, wait_for

if TYPE_CHECKING:
    from playwright.sync_api import Page, Route

POINTS = RUBRICS[MAIN]["points"]
NEW_LINE = (
    "(old) => !document.querySelector('.session').classList.contains('busy') "
    "&& document.querySelector('.speech-text').textContent !== old"
)
BUBBLE = ".thought .bubble >> nth={}"
NAMES = [
    "Starting the total at zero",
    "Skipping the missing entries",
    "Keeping every total in a list",
    "Adding each value to the total",
    "Returning the list of totals",
    "Reusing running_totals for the last",
    "An empty list gives zero",
    "The last total by index minus one",
]
STATES = ["clear", "vague", "wrong", "clear", "vague", "unseen", "clear", "unseen"]
LABELS = {
    1: "None is just left out of the…",
    2: "the list only keeps the final sum",
    4: "it gives back the totals list",
}
LINES = [[4, 4], [6, 7], [3, 9], [8, 8], [10, 10], [14, 14], [15, 16], [17, 17]]


def covered(page: Page) -> list[str]:
    """What the open note lies over that it must never cover."""
    return page.evaluate("""() => { const n = document.querySelector('.note-pop').getBoundingClientRect();
        return ['.speech', '.say'].filter((q) => { const e = document.querySelector(q); if (!e || !e.offsetParent) return false;
          const r = e.getBoundingClientRect();
          return !(n.right <= r.left || r.right <= n.left || n.bottom <= r.top || r.bottom <= n.top); }); }""")


def open_note(run: Run, n: int) -> str:
    """Presses a bubble; the note stands under it and covers neither the friend's line nor the box."""
    page = run.page
    page.click(BUBBLE.format(n), force=True)
    page.wait_for_timeout(200)
    note = page.inner_text(".note-pop")
    assert page.locator(".note-pop:visible").count() == 1 and not covered(page), f"the note covers {covered(page)}"
    assert "null" not in note and "undefined" not in note, note
    assert not run.named_too_early(), "the note names a point that is not clear: " + note
    return note


def check_words_in_sight(run: Run) -> None:
    """Explain: when it opens, while a long answer is typed, and after each of the friend's lines."""
    ui_fit.words_in_sight(run, "when Explain opens")
    for answer in (
        "I start the total at zero and add each value to it, one after another, and keep it. " * 3,
        "I don't know.",
    ):
        run.page.fill(".say-box", answer)
        ui_fit.words_in_sight(run, "while they answer")
        run.say(answer)
        ui_fit.words_in_sight(run, "after the friend's line")


def check_hello(run: Run) -> None:
    page = run.page
    wait_for(page, "document.querySelector('.s-friend .friend-img.on, .s-friend .friend-clip.on')")
    assert page.locator(".thought").count() == len(POINTS)
    run.points = [p["name"] for p in POINTS]
    assert page.inner_text(".cap-count") == f"Mia gets 0 of {len(POINTS)} points"
    assert page.locator(".bubble-words:not(:empty)").count() == 0, "a point not heard yet is a dot with no words"
    assert page.is_enabled(".s-tools .done")
    ui_fit.strip_whole(page)
    run.shot("session-hello")


def check_two_steps(run: Run) -> None:
    """The thoughts fill in first, the friend's line follows; what is sent meanwhile goes out right after it."""
    page = run.page
    hello = run.line()

    def slow(route: Route) -> None:
        page.wait_for_timeout(2500)
        route.continue_()

    page.route("**/reply", slow, times=1)
    page.fill(".say-box", own_words(POINTS[0]))
    page.keyboard.press("Enter")
    wait_for(page, "document.querySelectorAll('.thought .bubble')[0].dataset.status === 'clear'")
    assert page.locator(".speech.waiting .think.on").count() == 1, "the map must change before the line"
    assert page.inner_text(".speech .think") == "Mia is thinking"
    assert page.inner_text(".cap-count") == f"Mia gets 1 of {len(POINTS)} points"
    assert page.is_enabled(".say-box") and page.is_enabled(".say .send"), "the box is closed while the friend thinks"
    run.shot("session-map-first")
    page.fill(".say-box", f"There is also something about the {POINTS[1]['terms'][0]}.")
    page.keyboard.press("Enter")
    assert page.inner_text(SAY_NEXT).startswith("Sent next: “There is also")
    wait_for(page, "document.querySelectorAll('.thought .bubble')[1].dataset.status === 'vague'")
    wait_for(page, NEW_LINE, hello)
    assert page.locator(f".speech.waiting, .think.on, {SAY_NEXT}").count() == 0
    assert "got it" in page.inner_text(BUBBLE.format(0))
    page.wait_for_timeout(700)
    ui_fit.answer_in_sight(run)
    run.shot("session-clear-and-vague")


def check_notes(run: Run) -> None:
    """A vague point goes by the learner's words; a bubble explains itself by mouse and by keyboard."""
    page = run.page
    said = page.inner_text(BUBBLE.format(1) + " >> .bubble-name")
    assert said.startswith("“") and POINTS[1]["name"] not in said, said
    assert page.locator(".thought.asked").count() == 1, "the question is tied to its bubble"
    note = open_note(run, 1)
    assert "Still fuzzy" in note and "Tell Mia why, or give an example." in note and said not in note, note
    pop, chip = page.evaluate(
        "[document.querySelector('.note-pop'), document.querySelectorAll('.thought .bubble')[1]].map((e) => { const r = e.getBoundingClientRect(); return [r.top, r.bottom]; })"
    )
    assert pop[0] >= chip[1], f"the note is not under its bubble: {pop} {chip}"
    run.shot("bubble-note")
    page.keyboard.press("Escape")
    assert page.is_hidden(".note-pop")
    page.focus(BUBBLE.format(0))
    page.keyboard.press("Enter")
    assert "Explained in your own words." in page.inner_text(".note-pop")
    page.keyboard.press("Escape")
    assert "You have not brought this up yet." in open_note(run, len(POINTS) - 1)
    page.click(".speech-text")  # anywhere else closes it
    assert page.is_hidden(".note-pop")
    run.say(POINTS[2]["misconceptions"][0])
    assert run.status(2) == "wrong" and "add up" in page.inner_text(BUBBLE.format(2))
    assert "question is about this one" in open_note(run, 2)
    page.keyboard.press("Escape")
    ui_fit.answer_in_sight(run)
    run.shot("session-wrong")


def check_help(run: Run) -> None:
    """More help, four levels, because the learner keeps saying they are stuck; from the second on with something to
    look at, and all on one part."""
    page = run.page
    run.say("just tell me the answer")
    point = None
    for level in range(1, 5):
        got = run.stuck("I don't know." if level % 2 else "I'm still stuck.")
        assert got.get("level") == level, f"saying stuck should bring level {level}, got {got}"
        point = point or got["point"]
        assert got["point"] == point, "more help stays on the part being talked about"
        assert page.is_visible(".hint") == (level > 1), f"level {level}: only levels 2 to 4 show a card"
        if run.size == "phone":  # on a computer the box moves down with the card
            ui_fit.answer_in_sight(run)
        run.shot(f"session-help-{level}")
    assert "Now say it your way." in page.inner_text(".hint")
    page.click(".hint-close")
    assert page.is_hidden(".hint")
    title, problem, code, _ = LESSONS[(SET[MAIN], MAIN)]
    run.say(max(lesson_file(title, problem, code).split("\n\n"), key=len).strip())  # the lesson's words, not theirs


def check_failures(run: Run) -> None:
    """What goes wrong between the page and the server never stops the learner."""
    page = run.page

    def with_held(route: Route) -> None:
        body = route.fetch().json()
        held = [{"turn": body.get("turn", 0), "reason": "It would have given away a point."}]
        route.fulfill(json={**body, "held": held})

    page.route("**/api/v1/jobs/*", with_held)  # a refused draft: the note by the friend
    run.say(own_words(POINTS[3]))
    assert page.inner_text(".held-note") == "Mia held back a spoiler"
    run.shot("session-held")
    page.unroute("**/api/v1/jobs/*")

    # an error of the service, in its own words, and the message is back in the box
    words = "The AI service did not answer. Your message was not counted; try again."
    run.allowed.append("/say")
    page.route("**/say", lambda route: route.fulfill(status=503, json={"error": words, "code": "service"}), times=1)
    run.say("One more thing about it.")
    assert page.inner_text(".s-panel .error") == words and page.input_value(".say-box") == "One more thing about it."
    assert not page.locator(".speech.waiting, .think.on").count(), "the dots are left after a failed message"
    assert page.is_visible(".s-panel button:has-text('Try again')")
    run.shot("session-error")
    page.fill(".say-box", "")
    page.keyboard.type("x")
    page.fill(".say-box", "")

    # the answer to a message is lost on the way: the server has it, so the page goes on from there
    turn = run.api(f"/sessions/{session_id(page)}")["turn"]
    page.route("**/say", lambda route: (route.fetch(), route.abort()), times=1)
    page.fill(".say-box", "And one more thing about it.")
    page.keyboard.press("Enter")
    wait_for(page, IDLE + " && !document.querySelector('.speech.waiting')", timeout=20)
    assert run.api(f"/sessions/{session_id(page)}")["turn"] == turn + 1, "a lost answer counted twice or not at all"
    assert page.is_hidden(".s-panel .error") and page.input_value(".say-box") == ""

    # the line does not arrive: the words of the error and "Try again", which asks for the line again
    run.allowed.append("/reply")
    page.route("**/reply", lambda route: route.fulfill(status=503, json={"error": "No line.", "code": "x"}), times=1)
    page.fill(".say-box", "A last thing about it.")
    page.keyboard.press("Enter")
    page.wait_for_selector(".s-panel button:has-text('Try again')")
    assert page.inner_text(".s-panel .error") == "No line." and not page.locator(".think.on").count()
    page.click(".s-panel button:has-text('Try again')")
    wait_for(page, IDLE + " && !document.querySelector('.speech.waiting')")
    assert not run.api(f"/sessions/{session_id(page)}")["pending"], "the line was not fetched again"
    assert page.is_hidden(".s-panel .error")
    too_long(run)


def session_id(page: Page) -> str:
    return page.evaluate("location.hash.split('/')[1]")


def too_long(run: Run) -> None:
    page = run.page
    page.fill(".say-box", "a" * 4001)
    page.keyboard.press("Enter")
    assert "1 character too long" in page.inner_text(".s-panel .error")
    assert len(page.input_value(".say-box")) == 4001, "nothing is cut away silently"
    page.fill(".say-box", "")
    wait_for(page, IDLE)


def check_drawer(run: Run) -> None:
    """Earlier lines in a drawer, and a reload keeps the session."""
    page = run.page
    page.click(".s-tools >> text=Earlier messages")
    page.wait_for_selector(".drawer[open]")
    assert not run.named_too_early(), "the drawer names a point that is not clear"
    ui_fit.drawer_details(page)
    run.shot("session-earlier")
    page.keyboard.press("Escape")
    address = page.url
    page.reload()
    page.wait_for_selector(".session .speech-text")
    assert page.url == address and run.status(0) == "clear"


def crowd(body: dict[str, Any]) -> dict[str, Any]:
    """The hardest case for the layout: eight long names about the code on screen and a 45-word question."""
    points = [
        {
            "id": f"p{i + 1}",
            "status": status,
            "hint": 2 if i == 2 else 0,
            "name": NAMES[i] if status == "clear" else None,
            "label": LABELS.get(i, ""),
            "quote": "",
            "lines": LINES[i],
        }
        for i, status in enumerate(STATES)
    ]
    text = " ".join(["Wait, you said totals only keeps the final sum, so what is in it after line 9 runs?"] * 3)
    return {**body, "map": points, "focus": "p3", "line": {**body["line"], "move": "challenge", "text": text}}


def check_crowded(run: Run) -> None:
    page = run.page
    page.route("**/api/v1/sessions/s-*", lambda route: route.fulfill(json=crowd(route.fetch().json())), times=1)
    page.reload()
    page.wait_for_selector(".session .speech-text")
    page.wait_for_timeout(1000)
    if run.size == "phone":
        ui_fit.answer_in_sight(run)
        page.evaluate("scrollTo(0, document.documentElement.scrollHeight)")  # the end: nothing is left under the box
    clash = page.evaluate("""() => {
      const hit = (a, b) => !(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top);
      const parts = ['.s-lesson', '.cap-count', '.thought .bubble', '.speech', '.say', '.s-tools']
        .flatMap((q) => [...document.querySelectorAll(q)].filter((e) => e.offsetParent).map((e, i) => [q + i, e.getBoundingClientRect()]));
      return parts.flatMap(([a, r], i) => parts.slice(i + 1).filter(([, t]) => hit(r, t)).map(([b]) => `${a} over ${b}`)); }""")
    assert not clash, f"overlap: {clash}"
    assert page.evaluate(
        "[...document.querySelectorAll('.thought .bubble')].every((b) => { const r = b.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; })"
    ), "a bubble leaves the screen"
    assert page.locator(".bubble-name.said").count() == 3
    # the margin of the code takes each part's colour; a line in several parts takes the worst
    margin = page.evaluate("[...document.querySelectorAll('.s-code .code-line')].map((r) => r.dataset.status)")
    assert [margin[i] for i in (3, 9, 13, 14, 11)] == ["wrong", "vague", "unseen", "clear", ""], margin
    run.shot("session-crowded", full=True)
    page.reload()
    page.wait_for_selector(".session .speech-text")


def check_summary(run: Run) -> None:
    page = run.page
    page.click(".s-tools .done")
    page.wait_for_selector(".s-ending .btn")  # the friend's last line first
    run.shot("session-last-line")
    page.click(".s-ending .btn")
    page.wait_for_selector(".parts")
    assert "explained on your own" in page.inner_text("h1")
    names = page.locator(".parts .part-name").all_inner_texts()
    assert sorted(names) == sorted(p["name"] for p in POINTS), f"each part once: {names}"
    assert page.locator(".part-said").count() == 0, "typed turns say nothing about delivery"
    texts = page.evaluate(
        "[...document.querySelectorAll('.duo p, .duo blockquote, .duo li')].filter((e) => !e.querySelector('p, li, blockquote')).map((e) => e.textContent.trim())"
    )
    long = [t for t in texts if len(t) > 24]
    assert len(long) == len(set(long)), [t for t in long if long.count(t) > 1]
    ui_fit.names_in_a_line(page)
    run.shot("summary", full=True)
    page.reload()
    page.wait_for_selector(".parts")
    assert page.locator(".made-list li").count(), "the cards are missing after a reload"


def check_help_follows(run: Run) -> None:
    """More help is always about the point the friend is on: once that one is explained and the friend moves on,
    being stuck again starts at level 1 there. The session is already open."""
    points = RUBRICS[SECOND]["points"]
    run.points = []
    run.say(f"There is something about the {points[0]['terms'][0]}.")
    first = None
    for level in (1, 2, 3):
        got = run.stuck("I'm stuck." if level != 2 else "I still don't get it.")
        first = first or got["point"]
        assert (got.get("level"), got["point"]) == (level, first), got
    run.say(own_words(points[0]))
    run.say("That is the part I remember best.")
    got = run.stuck()
    assert got.get("level") == 1 and got["point"] != first, f"the friend should help on another point, not {got}"
    run.shot("help-on-the-new-point")


def stored(run: Run) -> dict[str, Any]:
    """The session on show, as the server keeps it on disk."""
    path = run.root / "state" / "sessions" / f"{session_id(run.page)}.json"
    return json.loads(path.read_text(encoding="utf-8"))
