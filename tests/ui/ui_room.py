"""Room to answer: on every step the box and its button stay whole in the window, unscrolled, while the friend says the
longest line they may say and a card of help is open."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ui_code import ACTED, PLAN, run_tests, source, start, work_by_hand
from ui_lessons import MAIN
from ui_session import crowd
from uikit import SETTLED, Place, Run, wait_for

if TYPE_CHECKING:
    from playwright.sync_api import Page

WINDOWS = {"desktop": ((1280, 800), (1280, 720), (1440, 900)), "phone": ((390, 844), (375, 667))}
# A line of help may have 70 words (writing.py); models write up to about 60.
LONGEST = (
    "Nice try, but I can't write the whole thing for you! On line 9, your program puts the new number over the old total "
    "instead of keeping both. When value is 2, total was 1 and becomes 2, but the test needs 3 there, because it wants "
    "every number so far. Change line 9 so that it keeps what was already in total and brings in value too, then run "
    "the tests again."
)
TOLD = ["Start the total at zero.", "Go through the numbers one after the other.", "Leave out a missing entry."]
TOLD += ["Add each number to the total and put the new total on the list.", "Give back the list."]
CARD = {"kind": "section", "heading": "Keeping every total", "point": "p3", "level": 3}
CARD_TEXT = "The list holds the total after every number, not only the last one. " * 8
BOXES = """([box, go]) => {
  const seen = (q) => { const e = [...document.querySelectorAll(q)].find((x) => x.offsetParent), r = e.getBoundingClientRect();
    const hit = [r.top + 3, r.bottom - 3].every((y) => { const t = document.elementFromPoint(r.left + r.width / 2, y);
      return t && (e.contains(t) || t.contains(e)); });
    return { top: Math.round(r.top), bottom: Math.round(r.bottom), hit }; };
  const text = [...document.querySelectorAll('.speech')].find((x) => x.offsetParent), t = text?.getBoundingClientRect();
  const face = document.querySelector('.code-friend, .s-friend').getBoundingClientRect();
  return { box: seen(box), go: seen(go), height: innerHeight, scrolled: scrollY, face: Math.round(face.height),
    text: t && { top: Math.round(t.top), bottom: Math.round(t.bottom), cut: text.scrollHeight > text.clientHeight + 1 } }; }"""


class Room:
    """Measures one state after another in every window; each fault is kept, so one run shows them all."""

    def __init__(self, run: Run) -> None:
        self.run = run
        self.faults: list[str] = []

    def at(self, name: str, box: str, go: str) -> None:
        page = self.run.page
        usual = page.viewport_size
        assert usual
        for width, height in WINDOWS[self.run.size]:
            page.set_viewport_size({"width": width, "height": height})
            page.evaluate("scrollTo(0, 0)")
            page.wait_for_timeout(200)
            page.evaluate(SETTLED)
            self.judge(f"{name} at {width}x{height}", page.evaluate(BOXES, [box, go]))
            page.screenshot(path=str(self.run.out / f"room-{name}-{width}x{height}.png"), scale="css")
        page.set_viewport_size(usual)
        page.wait_for_timeout(200)

    def judge(self, where: str, seen: dict[str, Any]) -> None:
        text, height = seen["text"], seen["height"]
        line = f", line {text['top']} to {text['bottom']}" if text else ""
        spots = [f"{part} {seen[part]['top']} to {seen[part]['bottom']}" for part in ("box", "go")]
        print(f"  room: {where}: {', '.join(spots)} of {height}{line}, friend {seen['face']}")
        for part, called in (("box", "the box"), ("go", "its button")):
            spot = seen[part]
            if spot["top"] < 0 or spot["bottom"] > height:
                self.faults.append(f"{where}: {called} is outside the window: {spot['top']} to {spot['bottom']}")
            elif not spot["hit"]:
                self.faults.append(f"{where}: something lies over {called}")
        if text and text["cut"]:
            self.faults.append(f"{where}: the friend's line is cut")
        if self.run.size == "desktop" and text and text["bottom"] > height:
            self.faults.append(f"{where}: the friend's line ends below the window: {text['bottom']}")
        if 0 < seen["face"] < 80:  # 0: on a phone the friend steps aside for the question of a trace
            self.faults.append(f"{where}: the friend is only {seen['face']} px high")


def friend_says(run: Run, extra: dict[str, Any]) -> None:
    """The learner asks, and the friend answers with the longest line and what `extra` puts beside it."""
    page = run.page
    body = {"text": LONGEST, "step": 3, "why": "asked", "results": None, **extra}
    page.route("**/help", lambda route: route.fulfill(json=body), times=1)
    page.fill(".code-side .say-box", "I'm stuck")
    page.click(".code-side .say .send")
    wait_for(page, "(t) => document.querySelector('.code-side .speech-text').textContent === t", LONGEST)


def pieces() -> list[dict[str, Any]]:
    lines = [line for line in source(MAIN).split("\n") if line.strip()][:9]
    return [
        {"key": f"k{n}", "text": line.strip(), "indent": (len(line) - len(line.lstrip())) // 4}
        for n, line in enumerate(lines)
    ]


def plan_room(run: Run, room: Room) -> None:
    page, talk = run.page, (".code-side .say-box", ".code-side .send")
    friend_says(run, {"told": TOLD})
    room.at("plan-help", *talk)
    said = {"act": ACTED, "results": [{"name": "a", "passed": False}], "said": LONGEST, "done": False, "help": None}
    page.route("**/plan", lambda route: route.fulfill(json=said), times=1)
    page.fill(".plan-box", PLAN)
    page.click(".plan-form .btn")
    page.wait_for_selector(".stage .bead.off")
    room.at("plan-acted", *talk)


def write_room(run: Run, room: Room) -> None:
    talk = (".code-side .say-box", ".code-side .send")
    run_tests(run, source(MAIN).split("\n", 1)[0] + "\n    return None\n", "fail")
    friend_says(run, {"puzzle": pieces()})
    room.at("write-puzzle", *talk)
    friend_says(run, {"code": source(MAIN)})
    room.at("write-code", *talk)
    friend_says(run, {"probe": {"call": "running_totals([1, 2])", "name": "total", "at": 5, "nth": 2}})
    room.at("write-guess", *talk)
    run.page.fill(".code-side .say-box", "I still do not see it. " * 12)  # a long message: the box grows
    room.at("write-long-message", *talk)
    run.page.fill(".code-side .say-box", "")


def trace_room(run: Run, room: Room) -> None:
    page = run.page
    page.click("text=Trace it step by step")
    page.wait_for_selector(".trace-view .code-line")
    for _ in range(60):
        if page.is_visible(".status-line.ask .say-box"):
            break
        page.click(".trace-nav [class*=btn]:has-text('Next step')")
    room.at("trace-asks", ".status-line .say-box", ".status-line .say .btn")


def crowded_with_card(body: dict[str, Any]) -> dict[str, Any]:
    return {**crowd(body), "hint": {**CARD, "text": CARD_TEXT}}


def explain_room(run: Run, room: Room) -> None:
    page = run.page
    page.reload()  # out of the trace: the last step opens from the strip
    page.click(".code-step .step-go:has-text('Explain')")
    page.wait_for_selector(".session .speech-text")
    page.route(
        "**/api/v1/sessions/s-*", lambda route: route.fulfill(json=crowded_with_card(route.fetch().json())), times=1
    )
    page.reload()
    page.wait_for_selector(".hint:not([hidden])")
    room.at("explain", ".s-panel .say-box", ".s-panel .send")


def check_room(place: Place) -> None:
    run = place.run("room", reduced_motion="reduce")
    room = Room(run)
    page: Page = run.page
    start(run, MAIN)
    page.fill(".hand-input.big", "not it")
    page.click(".work-by-hand .btn")
    page.wait_for_selector(".hand-result.fail")
    # this step has no message box; on a phone its form is read from top to bottom, and the button is its end
    room.at("understand", ".hand-input.big", ".work-by-hand .btn" if run.size == "desktop" else ".hand-input.big")
    work_by_hand(run, MAIN)
    plan_room(run, room)
    page.click("text=Change the plan")
    page.fill(".plan-box", PLAN)
    page.click(".plan-form .btn")
    page.click("text=Next: write it in Python")
    page.wait_for_selector(".code-page .editor")
    write_room(run, room)
    run_tests(run, source(MAIN), "pass")
    trace_room(run, room)
    explain_room(run, room)
    page.context.close()
    place.problems += [f"{place.size}: {fault}" for fault in room.faults]
