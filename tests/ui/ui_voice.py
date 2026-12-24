"""Talking: the friend's voice line by line, holding the talk button, how it came out on the summary, hearing it
back, and "Too much". The voice, the microphone and the transcription are stand-ins."""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING, Any

from ui_code import solve
from ui_lessons import LESSONS, MAIN, RUBRICS, SECOND, SET, own_words
from ui_session import session_id, stored
from uikit import IDLE, Run, overlaps, until, wait_for

if TYPE_CHECKING:
    from playwright.sync_api import Route

SECONDS = [(0.6, False), (1.2, True), (2.6, False), (1.2, True), (2.4, False), (1.2, True), (3.0, False)]
BOX_IS = "want => document.querySelector('.say-box').value === want"
LOST = "Sorry, I lost my train of thought for a second. Could you say that again?"
INSIDE = """(q) => [...document.querySelectorAll(q)].every((e) => { const r = e.getBoundingClientRect();
  return r.width === 0 || (r.left >= 0 && r.right <= innerWidth); })"""


def hold(run: Run, seconds: float, want: str, send: bool = True) -> None:
    page = run.page
    page.dispatch_event(".mic", "pointerdown")
    page.wait_for_selector(".mic.recording")
    page.wait_for_timeout(int(seconds * 1000))
    page.dispatch_event(".mic", "pointerup")
    wait_for(page, BOX_IS, want)
    if send:
        page.keyboard.press("Enter")
        wait_for(page, IDLE)


def check_lines_said(run: Run) -> None:
    """Every new line is said exactly once, nothing left out: the hello, a turn, more help, a line that could not be
    judged, the last line. While a line is slow the friend says once that it is thinking."""
    page = run.page
    solve(run, MAIN)
    page.wait_for_selector(".session .mic:not([hidden])")
    page.wait_for_timeout(1500)
    run.shot("session-with-mic")
    said = [run.line()]
    for text in ("There is also something about the query.", "I'm stuck."):
        run.say(text)
        said.append(run.line())
    said.append(slow_line(run))
    said.append(lost_line(run))
    page.click(".s-tools .done")
    page.wait_for_selector(".s-ending .btn")
    said.append(run.line())
    want = " ".join(said)  # a line is voiced sentence by sentence
    assert until(page, lambda: " ".join(run.spoken).startswith(want)), f"spoken {run.spoken} but shown {said}"


def slow_line(run: Run) -> str:
    page = run.page
    aloud = page.evaluate("import('./speech.js').then((m) => m.THINK_ALOUD)")
    held: list[Route] = []
    page.route("**/reply", lambda route: held.append(route))
    before = len(run.spoken)
    page.fill(".say-box", "It compares each word with every other word.")
    page.keyboard.press("Enter")
    thought = lambda: [t for t in run.spoken[before:] if t in aloud]  # noqa: E731
    assert until(page, lambda: bool(thought()), 9), f"while the line was slow the friend said {run.spoken[before:]}"
    page.wait_for_timeout(5500)
    assert len(thought()) == 1, "the friend says it is thinking once a turn"
    held[0].continue_()
    page.unroute("**/reply")
    wait_for(page, IDLE)
    page.wait_for_timeout(700)
    run.spoken[:] = [t for t in run.spoken if t not in aloud]
    return run.line()


def lost_line(run: Run) -> str:
    """A message that could not be judged: the friend asks for it again, and the words stay in the box."""
    page = run.page
    body = run.api(f"/sessions/{session_id(page)}")
    body.update(again=True, line={"text": LOST, "move": "lost", "mood": "thinking", "clip": None})
    page.route("**/say", lambda route: route.fulfill(json=body), times=1)
    page.fill(".say-box", "Something that could not be judged.")
    page.keyboard.press("Enter")
    wait_for(page, "t => document.querySelector('.speech-text').textContent === t", LOST)
    assert page.input_value(".say-box") == "Something that could not be judged.", "the learner's words were lost"
    page.wait_for_timeout(600)
    page.fill(".say-box", "")
    return LOST


def check_spoken_summary(run: Run) -> None:
    """Holding the talk button times the sound and the silences; the numbers go with the turn, and the summary says
    how each spoken part came out."""
    page, points = run.page, RUBRICS[SECOND]["points"]
    heard = own_words(points[0])
    steady = [own_words(points[1]), own_words(points[2])]
    sent: list[dict[str, Any]] = []

    def with_timings(route: Route) -> None:
        """A typed message goes out as if it had been said steadily: the stand-in has only one recording."""
        body = route.request.post_data_json or {}
        if "spoken" not in body and body["text"] in steady:
            pause = {"start_ms": 4000, "length_ms": 500}
            body["spoken"] = [{"speaking_ms": 9000, "pauses": [pause], "transcript": body["text"]}]
        sent.append(body)
        route.continue_(post_data=json.dumps(body))

    page.route("**/api/v1/transcribe*", lambda route: route.fulfill(json={"text": heard}))
    page.route("**/say", with_timings)
    solve(run, SECOND)
    page.wait_for_selector(".session .mic:not([hidden])")
    hold(run, 9.3, heard)
    [measured] = sent[0]["spoken"]
    lengths = [p["length_ms"] for p in measured["pauses"] if p["length_ms"] >= 1000]
    assert len(lengths) == 2 and abs(lengths[0] - 2600) <= 300 and abs(lengths[1] - 2400) <= 300, measured
    assert abs(measured["speaking_ms"] - 8600) <= 400 and measured["transcript"] == heard, measured
    assert set(measured) == {"speaking_ms", "pauses", "transcript"}, "only timings and the words go with a turn"
    hold(run, 2.5, heard, send=False)  # its words are deleted again: what follows is a typed message
    page.fill(".say-box", "")
    for text in [*steady, own_words(points[3])]:
        run.say(text)
    assert [("spoken" in body) for body in sent] == [True, True, True, False], sent
    assert len({body["request_id"] for body in sent}) == len(sent), "every message has an id of its own"
    run.finish()
    look_at_delivery(run, points)
    page.unroute("**/say")
    page.unroute("**/api/v1/transcribe*")


def look_at_delivery(run: Run, points: list[dict[str, Any]]) -> None:
    page = run.page
    rows = page.evaluate("""[...document.querySelectorAll('.parts .part')].filter((li) => li.querySelector('.part-said')).map((li) =>
        [li.dataset.verdict, [...li.querySelectorAll('.part-name')].map((n) => n.textContent).join(' · '), li.querySelector('.part-verdict').textContent])""")
    assert rows == [
        ["hesitant", points[0]["name"], "Hesitant · two pauses over 2 s"],
        ["fluent", points[1]["name"], "Fluent"],
        ["fluent", points[2]["name"], "Fluent"],
    ], rows
    words = page.inner_text(".parts-block").lower()
    assert not any(word in words for word in ("accent", "voice quality", "pronunciation"))
    made = len(points) - 4 + 1  # the parts not explained, and the one explained hesitantly
    assert page.inner_text(".made h2") == f"{made} cards made"
    offered = page.locator(".made-list li.offered")
    assert offered.count() == 1 and points[0]["name"] in offered.inner_text()
    assert page.evaluate(INSIDE, ".parts-block *, .made *"), "the parts or the cards leave the screen"
    run.shot("summary-delivery", full=True)
    page.click(".made-list .offered .link")
    wait_for(page, "document.querySelectorAll('.made-list .offered').length === 0")
    assert page.inner_text(".made h2") == f"{made - 1} cards made"
    page.reload()
    page.wait_for_selector(".part-said")
    assert page.locator(".made-list li").count() == made - 1 and page.locator(".part-said").count() == 3


def timed_words(sentences: list[str], gap: float) -> list[dict[str, Any]]:
    """Word times for the sentences, a long silence before the second."""
    out, at = [], 0.4
    for n, sentence in enumerate(sentences):
        at += gap if n else 0
        for word in sentence.split():
            out.append({"word": word, "start": round(at, 2), "end": round(at + 0.1, 2)})
            at += 0.12
    return out


def check_hear_it_back(run: Run) -> None:
    """One turn with word times from the speech service, one with the microphone's own timing, one typed, and one
    line of help that gave too much."""
    page, points = run.page, RUBRICS[SECOND]["points"]
    first = [own_words(points[0]), own_words(points[1])]
    answers = [
        {"text": " ".join(first), "words": timed_words(first, 2.6)},
        {"text": own_words(points[2]), "words": None},
    ]
    heard: list[bytes] = []
    binary: list[str] = []
    page.on(
        "request",
        lambda r: (
            binary.append(r.url.split("/api/v1")[-1].split("?")[0])
            if r.method == "POST" and (r.post_data_buffer or b"{")[:1] != b"{"
            else None
        ),
    )

    def transcribed(route: Route) -> None:
        heard.append(route.request.post_data_buffer or b"")
        route.fulfill(json=answers[len(heard) - 1])

    page.route("**/api/v1/transcribe*", transcribed)
    solve(run, SECOND)
    page.wait_for_selector(".session .mic:not([hidden])")
    hold(run, 5.2, answers[0]["text"])
    assert not page.is_visible(".speech-flag"), "only a line said as help has the flag under it"
    hold(run, 9.3, answers[1]["text"])
    run.say("And that is all I remember.")
    line = check_flag(run)
    run.finish()
    look_at_turns(run)
    play_back(run)
    # a line that was flagged is flagged here too; a press takes the flag back, on the server as well
    flags = run.root / "state" / "feedback.jsonl"
    assert page.inner_text(".hints-list .hints-line") == line
    for want in ("false", "true"):
        page.click(".hints-list .flag")
        wait_for(page, "(v) => document.querySelector('.hints-list .flag').getAttribute('aria-pressed') === v", want)
        assert (flags.read_text(encoding="utf-8") != "") == (want == "true")
    assert len(heard) == 2 and set(binary) == {"/transcribe"}, "a recording went somewhere else"
    nothing_kept(run)
    page.reload()
    page.wait_for_selector(".part.spoken")
    assert page.locator(".parts-block button").count() == 0 and page.locator("span.sentence").count() == 3
    assert "Recording gone" in page.inner_text(".parts-block")
    run.shot("summary-replay-after-reload", full=True)
    page.unroute("**/api/v1/transcribe*")


def check_flag(run: Run) -> str:
    """One press on a line of help says it gave too much; a second takes it back. The drawer has the flag too."""
    page, path = run.page, run.root / "state" / "feedback.jsonl"
    pressed = "(v) => document.querySelector('.speech-flag .flag').getAttribute('aria-pressed') === v"
    run.say("I'm stuck.")
    page.wait_for_selector(".speech-flag .flag")
    assert page.inner_text(".speech-flag .flag") == "Too much"
    line = run.line()
    page.click(".speech-flag .flag")
    wait_for(page, pressed, "true")
    [flag] = [json.loads(row) for row in path.read_text(encoding="utf-8").splitlines()]
    assert flag["line"] == line and flag["level"] == 1 and flag["learner"] == "I'm stuck." and flag["point"], flag
    run.shot("session-hint-flagged")
    page.click(".speech-flag .flag")
    wait_for(page, pressed, "false")
    assert path.read_text(encoding="utf-8") == ""
    page.click(".s-tools >> text=Earlier messages")
    page.wait_for_selector(".drawer[open]")
    rows = page.evaluate(
        "[...document.querySelectorAll('.log li')].map((li) => [li.className, !!li.querySelector('.flag')])"
    )
    assert rows[0] == ["log-friend", False] and all(has == (kind == "log-friend") for kind, has in rows[1:]), rows
    page.click(".log li:last-child .flag")
    wait_for(page, "document.querySelector('.log li:last-child .flag').getAttribute('aria-pressed') === 'true'")
    page.click(".drawer .close")
    wait_for(page, pressed, "true")
    return line


def look_at_turns(run: Run) -> None:
    turns = run.page.evaluate("""[...document.querySelectorAll('.part.spoken')].map((li) => ({ verdict: li.dataset.verdict,
        play: !!li.querySelector('.replay-play'), strip: !!li.querySelector('.said-strip'),
        buttons: li.querySelectorAll('button.sentence').length,
        marks: [...li.querySelectorAll('.stuck-mark')].map((m) => m.firstChild.textContent),
        stuck: [...li.querySelectorAll('.sentence')].map((s) => s.classList.contains('stuck')) }))""")
    assert turns == [
        {"verdict": "fluent", "play": True, "strip": False, "buttons": 2, "marks": ["2.6 s"], "stuck": [False, True]},
        {"verdict": "hesitant", "play": True, "strip": True, "buttons": 1, "marks": [], "stuck": [False]},
    ], turns
    text = run.page.inner_text(".parts-block")
    assert "And that is all I remember." not in text and "Recording gone" not in text
    assert run.page.evaluate(INSIDE, ".parts-block *, .hints-got *"), "the replay or the hints leave the screen"


def play_back(run: Run) -> None:
    """A sentence plays the recording from where it was said, and lights up while it plays."""
    page = run.page
    playing = "(n) => document.querySelectorAll('.part.spoken')[n].querySelectorAll('.sentence.playing').length > 0"
    silent = "document.querySelectorAll('.sentence.playing').length === 0"
    page.locator(".part.spoken").first.locator("button.sentence").nth(1).click()
    wait_for(page, playing, 0)
    lit = page.evaluate(
        "[...document.querySelectorAll('.part.spoken')[0].querySelectorAll('.sentence')].map((s) => s.classList.contains('playing'))"
    )
    assert lit == [False, True], f"playing from the second sentence lit {lit}"
    assert page.get_attribute(".replay-play >> nth=0", "aria-pressed") == "true"
    run.shot("summary-replay-playing", full=True)
    wait_for(page, silent)  # it ends with the recording
    page.click(".replay-play >> nth=1")  # without word times the whole turn plays
    wait_for(page, playing, 1)
    page.click(".replay-play >> nth=1")  # and the same button stops it
    wait_for(page, silent)


def nothing_kept(run: Run) -> None:
    """No recording is on disk, and the words' times became timings."""
    sound = (".webm", ".ogg", ".mp4", ".wav", ".m4a")
    state = run.root / "state"
    audio = [p.name for p in state.rglob("*") if p.suffix in sound and "audio" not in p.relative_to(state).parts]
    assert not audio, audio
    kept = next(e for e in stored(run)["log"] if e["who"] == "you")["delivery"]
    assert set(kept) == {"speaking_ms", "voiced_ms", "words", "pace_wpm", "pauses", "fillers"}, kept


def check_recap(run: Run) -> None:
    """At the end the friend says the last line, then the recap in the same bubble; on the summary both the recap
    and a card's question can be heard, never the card's answer."""
    page, points = run.page, RUBRICS[MAIN]["points"]
    solve(run, MAIN)
    run.say(own_words(points[0]))
    before = len(run.spoken)
    page.click(".s-tools .done")
    page.wait_for_selector(".s-ending .btn")
    last = run.api(f"/sessions/{session_id(page)}")
    recap = last["recap"]
    assert recap.startswith(f"You explained {points[0]['name']} on your own."), recap
    secrets = [p[key].rstrip(".").lower() for p in points[1:] for key in ("statement", "why")]
    assert not any(secret in recap.lower() for secret in secrets), f"the recap says a point not explained: {recap}"
    wait_for(page, "(t) => document.querySelector('.speech-text').textContent === t", recap, timeout=20)
    assert until(page, lambda: run.spoken[before:][-2:] == [last["line"]["text"], recap]), run.spoken[before:]
    run.shot("recap-said")
    page.click(".s-ending .btn")
    page.wait_for_selector(".made-list li")
    look_at_end(run, points, recap)


def look_at_end(run: Run, points: list[dict[str, Any]], recap: str) -> None:
    page = run.page
    assert page.inner_text(".duo-head h1") == f"1 of {len(points)} explained on your own"
    assert "Tests: 2 of 2 pass" in page.inner_text(".code-end")
    assert page.locator(".code-end .code-line").count() == len(LESSONS[(SET[MAIN], MAIN)][2].split("\n"))
    fronts = [c["front"] for c in run.api(f"/sessions/{session_id(page)}")["cards"]]
    assert page.locator(".made-list .say-it").count() == len(fronts) == len(points) - 1
    before = len(run.spoken)
    page.click(".recap .say-it")
    assert page.inner_text(".recap-line") == recap
    page.click(".made-list .say-it >> nth=1")
    assert until(page, lambda: run.spoken[before:] == [recap, fronts[1]]), run.spoken[before:]
    assert not overlaps(page, ".made-list li, .recap .say-it, .recap-line")
    run.shot("summary-heard", full=True)
    # without a voice the recap still shows on a press, and the cards have no button
    run.without_voice()
    page.reload()
    page.wait_for_selector(".recap .say-it")
    assert page.locator(".made-list .say-it").count() == 0
    page.click(".recap .say-it")
    assert page.inner_text(".recap-line") == recap


def check_left_while_asked(run: Run) -> None:
    """The page is left while the browser still asks about the microphone: when the answer comes, the microphone is
    let go at once. The session with a microphone is open."""
    page = run.page
    page.evaluate("""() => { window.tracks = 0; const real = navigator.mediaDevices.getUserMedia;
      navigator.mediaDevices.getUserMedia = async () => { await new Promise((r) => setTimeout(r, 1200));
        const stream = await real(); window.tracks = stream.getTracks().filter((t) => t.readyState === 'live');
        return stream; }; }""")
    page.dispatch_event(".mic", "pointerdown")
    page.wait_for_timeout(200)
    run.go("home")
    page.wait_for_selector(".home")
    end = time.monotonic() + 5
    while time.monotonic() < end and not page.evaluate("Array.isArray(window.tracks)"):
        page.wait_for_timeout(100)
    page.wait_for_timeout(200)
    assert page.evaluate("window.tracks.every((t) => t.readyState === 'ended')"), "the microphone stays open"
