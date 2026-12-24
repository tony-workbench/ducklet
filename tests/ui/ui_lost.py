"""An answer lost on the way while the server is still at work. The server of this check judges and writes only when the
check lets it go, so the page always asks too early: it says that it asks again, and one message stays one turn."""

from __future__ import annotations

import contextlib
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import ui_code
from ui_lessons import MAIN
from uikit import IDLE, ROOT, Place, Run, until, wait_for

sys.path.insert(0, str(ROOT / "src"))

from ducklet.app import App  # noqa: E402
from ducklet.brain import MockBrain  # noqa: E402
from ducklet.config import load_settings  # noqa: E402
from ducklet.web import Handler, Server, make_handler  # noqa: E402

if TYPE_CHECKING:
    from playwright.sync_api import Page, Route

ASKING = ".s-panel .say-next:has-text('Asking again')"
RETRY = ".s-panel button:has-text('Try again')"
KEY = "the-key-of-this-check"
WATCH_STATUS = """(() => {
  window.wordsPutIn = 0;
  window.lineWasThere = [...document.querySelectorAll('.s-panel [role=status]')].some((el) => el.checkVisibility());
  window.watching?.disconnect();
  window.watching = new MutationObserver((all) => {
    for (const { addedNodes } of all)
      for (const node of addedNodes) window.wordsPutIn += node.textContent.startsWith('No answer yet') ? 1 : 0;
  });
  document.querySelectorAll('.s-panel [role=status]').forEach((el) => window.watching.observe(el, { childList: true }));
})()"""
AT_WORK_MS = 2500  # the server is still at work this long after the answer was lost
GIVEN_UP_S = 90  # by then the page has stopped asking and offers "Try again"
MOST_LOOKS = 7  # for its message in the 20 s before that


class Held(MockBrain):
    """The built-in rules, which wait for `go` before they judge a message or write a line, and count both."""

    def __init__(self) -> None:
        self.go = threading.Event()
        self.judged = self.written = 0

    def judge(self, *args: Any, **kwargs: Any) -> list[dict]:
        go = self.go  # before it counts: the check may hand over another one then
        self.judged += 1
        assert go.wait(60), "never let go"
        return super().judge(*args, **kwargs)

    def speak(self, *args: Any, **kwargs: Any) -> str:
        go = self.go  # before it counts: the check may hand over another one then
        self.written += 1
        assert go.wait(60), "never let go"
        return super().speak(*args, **kwargs)


@contextlib.contextmanager
def slow_server(place: Place) -> Iterator[tuple[App, Held, str]]:
    """A second server on the same saved work: the app, its slow brain and its address."""
    held = Held()
    settings = replace(load_settings(root=place.root, env={}), lessons_dir=place.root / "lessons")
    app = App(replace(settings, state_dir=place.root / "state"), brain=held)
    server = Server(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    server.RequestHandlerClass = make_handler(app, KEY, port)
    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    try:
        yield app, held, f"http://127.0.0.1:{port}/"
    finally:
        held.go.set()
        server.shutdown()
        server.server_close()


class Session:
    """The open session: what the page sent, and what the server saved of it."""

    def __init__(self, page: Page, app: App, held: Held) -> None:
        self.page, self.app, self.held = page, app, held
        self.id = page.evaluate("location.hash.split('/')[1]")
        self.sent: list[dict[str, Any]] = []
        page.on("request", lambda r: self.sent.append(r.post_data_json or {}) if r.url.endswith("/say") else None)

    def saved(self) -> tuple[int, int, int]:
        """Turns, messages of the learner, lines of the friend."""
        state: Any = self.app.store.session(self.id)
        who = [entry["who"] for entry in state["log"]]
        return state["turn"], who.count("you"), who.count("friend")

    def messages(self) -> list[str]:
        state: Any = self.app.store.session(self.id)
        return [entry["text"] for entry in state["log"] if entry["who"] == "you"]

    def send(self, text: str) -> None:
        self.sent.clear()
        self.held.go.clear()
        self.held.judged = self.held.written = 0
        self.page.evaluate(WATCH_STATUS)
        self.page.fill(".say-box", text)
        self.page.keyboard.press("Enter")

    def still_asking(self) -> None:
        """The learner sees that the page is at it, and no error."""
        page = self.page
        page.wait_for_timeout(AT_WORK_MS)
        error = page.inner_text(".s-panel .error") if page.is_visible(".s-panel .error") else ""
        assert not error and page.is_hidden(RETRY), f"an error while the server is still at work: {error}"
        assert page.evaluate("window.lineWasThere"), "the line for a screen reader came only with its words"
        assert page.evaluate("window.wordsPutIn") == 1, "a screen reader hears only words that are put in, not shown"
        assert page.is_visible(ASKING) and page.locator(".speech.waiting").count(), "nothing shows that the page waits"
        assert page.input_value(".say-box") == "", "the message is back in the box"

    def one_more_than(self, before: tuple[int, int, int]) -> None:
        """The answer is in, and all of it happened once."""
        page = self.page
        wait_for(page, f"{IDLE} && !document.querySelector('.speech.waiting')", timeout=GIVEN_UP_S)
        assert not page.locator(ASKING).count(), "the words are left in the hidden line"
        assert page.is_hidden(".s-panel .error") and page.input_value(".say-box") == ""
        assert self.saved() == tuple(n + 1 for n in before), f"{before} became {self.saved()}"
        assert self.held.judged == 1, f"judged {self.held.judged} times"
        assert len({body["request_id"] for body in self.sent}) == 1, "a repeat went out as another message"


def lose(page: Page, path: str, reached: bool = True) -> None:
    """The next answer to `path` never arrives; the server has the request when `reached`."""

    def drop(route: Route) -> None:
        if reached:
            route.fetch()
        route.abort()

    page.route(f"**/api/v1{path}", drop, times=1)


def gone_after(route: Route, path: str, held: Held) -> None:
    """The first request to `path` arrives, and nothing is answered from then on."""
    if route.request.url.endswith(path) and not held.judged:
        route.fetch()
    route.abort()


def check_lost(place: Place) -> None:
    place.pick()
    run = place.run("lost")
    ui_code.solve(run, MAIN)
    address = run.page.evaluate("location.hash")
    with slow_server(place) as (app, held, url):
        run.allowed += ["ERR_FAILED", "Failed to load resource", "due to access control checks"]
        page = run.page
        page.goto(f"{url}#key={KEY}")
        page.wait_for_selector(".home")
        page.goto(url + address)
        page.wait_for_selector(".session .speech-text")
        session = Session(page, app, held)
        judgement_lost(run, session)
        looking_lost(session)
        line_lost(session)
        server_gone(run, session)
        changed_text(run, session)
        another_window(run, session)
        ended_elsewhere(run, session)


def judgement_lost(run: Run, session: Session) -> None:
    """The answer to the message itself is lost while the friend still judges it."""
    before = session.saved()
    lose(session.page, "/sessions/*/say")
    session.send("It has to begin somewhere.")
    session.still_asking()
    run.shot("asking-again")
    assert session.saved() == before, "the turn was saved too early for this check"
    session.held.go.set()
    session.one_more_than(before)
    assert len(session.sent) > 1, "the message was not sent again"


def looking_lost(session: Session) -> None:
    """The server took the message, and a look at how far it is gets lost."""
    before = session.saved()
    lose(session.page, "/jobs/*", reached=False)
    session.send("And then it goes on.")
    session.still_asking()
    session.held.go.set()
    session.one_more_than(before)


def line_lost(session: Session) -> None:
    """The message was judged, and the answer with the friend's line is lost while it is being written."""
    page, held, before = session.page, session.held, session.saved()
    lose(page, "/sessions/*/reply")
    session.send("That is all there is to it.")
    assert until(page, lambda: held.judged == 1)
    real, held.go = held.go, threading.Event()  # the judgement may end, the line may not
    real.set()
    session.still_asking()
    assert held.written == 1, f"the line was written {held.written} times"
    held.go.set()
    session.one_more_than(before)


def server_gone(run: Run, session: Session) -> None:
    """The message arrived, then nothing answers any more: after a while the page offers to try again. That sends the
    same message, and the turn that the server finished meanwhile is not counted a second time."""
    page, before = session.page, session.saved()
    looks: list[str] = []
    page.on("request", lambda r: looks.append(r.url) if r.url.endswith(f"/sessions/{session.id}") else None)
    page.route("**/api/v1/**", lambda route: gone_after(route, "/say", session.held))
    began = time.monotonic()
    session.send("One last thing.")
    session.still_asking()
    session.held.go.set()
    page.wait_for_selector(RETRY, timeout=GIVEN_UP_S * 1000)
    assert time.monotonic() - began > 10, "the page gave up too early"
    # after 1, 2 and 4 seconds and then every 4, for 20 seconds: a slow computer looks less often, never more
    assert 3 <= len(looks) <= MOST_LOOKS, f"the page looked {len(looks)} times before it gave up"
    assert page.is_hidden(ASKING) and page.input_value(".say-box") == "One last thing."
    assert page.inner_text(".s-panel .error").startswith("Ducklet is not answering")
    run.shot("asked-long-enough")
    assert until(page, lambda: session.saved()[0] == before[0] + 1), "the server did not finish the turn"
    page.unroute("**/api/v1/**")
    page.click(RETRY)
    session.one_more_than(before)


def changed_text(run: Run, session: Session) -> None:
    """The message was taken, and the learner changes the text before pressing "Try again". The first turn is shown with
    its line, and the changed text goes out after it as a message of its own."""
    page, held, before = session.page, session.held, session.saved()
    page.route("**/api/v1/**", lambda route: gone_after(route, "/say", held))
    session.send("The first way to put it.")
    held.go.set()
    page.wait_for_selector(RETRY, timeout=GIVEN_UP_S * 1000)
    assert until(page, lambda: session.saved()[0] == before[0] + 1), "the server did not finish the turn"
    page.unroute("**/api/v1/**")
    page.fill(".say-box", "A better way to put it.")
    page.click(RETRY)
    both = (before[0] + 2, before[1] + 2, before[2] + 2)
    assert until(page, lambda: session.saved() == both), f"{before} became {session.saved()}, not {both}"
    wait_for(page, f"{IDLE} && !document.querySelector('.speech.waiting')", timeout=GIVEN_UP_S)
    assert session.messages()[-2:] == ["The first way to put it.", "A better way to put it."]
    assert held.judged == 2 and page.input_value(".say-box") == "" and page.is_hidden(".s-panel .error")
    run.shot("changed-text")


def another_window(run: Run, session: Session) -> None:
    """Another window has sent a message whose line is not written yet: this one says so at once, and "Try again" shows
    that turn first."""
    page, before = session.page, session.saved()
    other = {"text": "From another window.", "two_step": True, "request_id": "another"}
    session.held.go.set()
    assert session.app.say(session.id, other)[0] == 200
    run.allowed.append("/say")
    sent: list[str] = []
    page.on("request", lambda r: sent.append(r.url) if r.url.endswith("/say") else None)
    session.send("From this window.")
    session.held.go.set()
    page.wait_for_selector(".s-panel .error:has-text('still answering')", timeout=GIVEN_UP_S * 1000)
    assert len(sent) == 1 and page.is_hidden(ASKING), f"the page asked again instead of saying so: {sent}"
    assert page.input_value(".say-box") == "From this window."
    page.click(RETRY)
    both = (before[0] + 2, before[1] + 2, before[2] + 2)
    assert until(page, lambda: session.saved() == both), f"{before} became {session.saved()}, not {both}"
    assert session.messages()[-2:] == ["From another window.", "From this window."]
    wait_for(page, f"{IDLE} && !document.querySelector('.speech.waiting')", timeout=GIVEN_UP_S)


def ended_elsewhere(run: Run, session: Session) -> None:
    """The first message was taken, its text was changed, and another window ends the session just then. The turn is
    shown, and the changed text stays on show although it can no longer be sent."""
    page, held, before = session.page, session.held, session.saved()
    page.route("**/api/v1/**", lambda route: gone_after(route, "/say", held))
    session.send("Before the end.")
    held.go.set()
    page.wait_for_selector(RETRY, timeout=GIVEN_UP_S * 1000)
    assert until(page, lambda: session.saved()[0] == before[0] + 1), "the server did not finish the turn"
    page.unroute("**/api/v1/**")

    def ended(route: Route) -> None:
        assert session.app.finish(session.id)[0] == 200
        route.continue_()

    page.route(f"**/sessions/{session.id}", ended, times=1)
    page.fill(".say-box", "Better words before the end.")
    page.click(RETRY)
    page.wait_for_selector(".s-ending button")
    assert page.is_visible(".say-box") and page.input_value(".say-box") == "Better words before the end."
    assert "over before this could be sent" in page.inner_text(".s-panel .error")
    assert session.messages()[-1] == "Before the end." and session.saved()[0] == before[0] + 1
    run.shot("ended-elsewhere")
