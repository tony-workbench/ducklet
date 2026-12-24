"""Pick, Home, the skill map, Cards, Results and Settings."""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

import ui_fit
from ui_code import title
from ui_lessons import PATH, RUBRICS
from uikit import Run, wait_for

from ducklet.config import FRIENDS

if TYPE_CHECKING:
    from playwright.sync_api import Page, Route

ALLOWED_BACKS = (
    "What you said last time (it did not fit the lesson):",
    "What you said last time (not the whole story yet):",
    "How you explained it:",
    "Not in your own words yet.",
    "It did not fit.",
    "Not the whole story yet.",
    "That was it.",
)
CLEAN = {"line": "What would you check by hand?", "leak": False, "guides": True}
REPORT = {
    "state": "ok",
    "rows": [
        {"plain": {"line": "Check for a vowel, then add one.", "leak": True, "guides": True}, "ducklet": CLEAN},
        {"plain": CLEAN, "ducklet": {"line": "The tests say how close you are.", "leak": False, "guides": True}},
        {"plain": CLEAN, "ducklet": {"line": "", "leak": None, "guides": None, "blank": "provider_error"}},
    ],
}


def check_pick(run: Run) -> None:
    page = run.page
    run.go("pick")
    page.wait_for_selector(".pick-one")
    wait_for(page, "document.querySelectorAll('.friend-img.on').length === 5")
    assert page.locator(".pick-name").all_inner_texts() == ["Leo", "Rin", "Kai", "Roxy", "Mia"]
    assert page.evaluate("[...document.querySelectorAll('.friend-img.on')].every((img) => img.naturalWidth > 0)")
    row = page.evaluate(
        "[...document.querySelectorAll('.pick-one')].map((b) => { const r = b.getBoundingClientRect(); return [r.left, r.right, r.bottom]; })"
    )
    width, height = page.evaluate("[innerWidth, innerHeight]")
    assert all(left >= 0 and right <= width and bottom <= height for left, right, bottom in row), row
    assert page.inner_text(".pick-tag") == "" and page.is_hidden(".pick-go .study")
    run.shot("pick")
    for friend in ("roxy", "mia"):
        page.click(f".pick-one[data-friend={friend}]")
        assert page.inner_text(".pick-tag") == FRIENDS[friend]["tagline"]  # who they are, once chosen
        assert page.get_attribute(f".pick-one[data-friend={friend}]", "aria-pressed") == "true"
    page.wait_for_timeout(1500)
    run.shot("pick-chosen")
    page.click(".pick-go .study")
    page.wait_for_selector(".home .lesson-go")


def check_home(run: Run) -> None:
    """The page's one message is the next problem, named once, with its start button."""
    page = run.page
    wait_for(page, "document.querySelector('.duo-friend .friend-img.on')")
    assert page.inner_text(".next-label") == "Next with Mia" and page.inner_text(".duo-head h1") == title(PATH[0])
    assert page.inner_text(".next-go").split()[0] == "Start"
    assert page.inner_text(".home").count(title(PATH[0])) <= 2, "once big, once in the button for a screen reader"
    rows = page.evaluate(
        "[...document.querySelectorAll('.path .lesson-go')].map((b) => [b.querySelector('.lesson-step').textContent, b.querySelector('.lesson-title').textContent])"
    )
    assert rows == [[str(n + 2), title(k)] for n, k in enumerate(PATH[1:])], rows
    rest = [k for k in RUBRICS if k not in PATH]
    assert page.inner_text(".more-problems summary") == f"More problems ({len(rest)})"
    assert page.is_hidden(".more-problems .lesson-go >> nth=0")
    run.shot("home")
    page.click(".more-problems summary")
    found = page.locator(".more-problems .lesson-title").all_inner_texts()
    assert sorted(found) == sorted(title(k) for k in rest)
    run.shot("home-more-problems", full=True)
    page.click(".home-links a[href='#skills']")
    page.wait_for_selector(".page .actions .btn")
    assert "Nothing yet. Solve a problem with Mia" in page.inner_text(".page .lead")
    run.shot("skills-empty")


def check_tabs(run: Run) -> None:
    """Every link of the bar opens its screen, says so, and names the tab of the browser."""
    page = run.page
    for name, heading in (("Cards", ""), ("Results", ""), ("Settings", "Settings"), ("Problems", "")):
        page.click(f".nav a:has-text('{name}')")
        wait_for(page, "(n) => document.querySelector('.nav [aria-current]')?.textContent === n", name)
        page.wait_for_selector("main h1")
        first = page.inner_text("main h1 >> nth=0")
        assert first and (not heading or first == heading)
        wait_for(page, "(t) => document.title === `${t} · Ducklet`", page.text_content("main h1 >> nth=0"))
    for wrong in ("constructor", "nothing-like-this"):  # not the name of a screen: home, never an error
        run.go(wrong)
        page.wait_for_selector(".home")
    run.allowed.append("/sessions/s-none")
    run.go("session/s-none")
    page.wait_for_selector("text=This session was not found")


def check_cards(run: Run) -> None:
    """After the first session: nothing due yet, practising, and the back of a card."""
    page = run.page
    run.go("cards")
    page.wait_for_selector("text=Nothing is due today")
    run.shot("cards-none-due")
    page.click("text=Practise now")
    page.wait_for_selector(".card-front")
    run.shot("card-front")
    page.click("text=Show what I said")
    back = page.inner_text(".card-back")
    assert any(line in back for line in ALLOWED_BACKS), back
    run.shot("card-back")
    page.click("text=I knew it")
    wait_for(page, "document.querySelector('.card-count')?.textContent.startsWith('Card 2')")
    page.click("text=Show what I said")
    page.click("text=Not yet")
    page.wait_for_timeout(300)


def change_cards(run: Run, change) -> None:
    path = run.root / "state" / "cards.json"
    kept = json.loads(path.read_text(encoding="utf-8"))
    cards = kept["cards"] if isinstance(kept, dict) else kept
    change(cards)
    path.write_text(json.dumps(kept), encoding="utf-8")


def check_cards_due(run: Run) -> None:
    """A card with two explanations shows them side by side; one explained hesitantly says so."""
    page = run.page

    def two(cards: list[dict]) -> None:
        cards[0]["due"] = time.time() - 60
        cards[0]["back"] = "every token takes a weighted average of all the tokens"
        cards[0]["history"] = [
            {"at": 1, "quote": "it mixes the words somehow", "status": "vague"},
            {"at": 2, "quote": cards[0]["back"], "status": "clear"},
        ]

    def hesitant(cards: list[dict]) -> None:
        for card in cards[1:]:
            card["due"] = time.time() + 86400
        cards[0].update(status="clear", hesitant=True, history=[], due=time.time() - 60, front="Explain: Step size")

    change_cards(run, two)
    run.go("home")
    page.reload()
    page.wait_for_selector(".due")
    assert page.inner_text(".duo-head h1") == title(PATH[1]), "the headline moves on with the path"
    still, solved = page.locator(".path").all()
    assert still.locator("h2").inner_text() == "After that" and not still.locator(".badge").count()
    assert solved.locator("h2").inner_text() == "Solved", "what is solved comes after what is still to do"
    assert solved.locator(".lesson-title").all_inner_texts() == [title(PATH[0])]
    assert solved.locator(".badge").inner_text() == "Tests pass"
    run.shot("home-with-due")
    page.click(".due a")
    page.wait_for_selector(".card-front")
    page.click("text=Show what I said")
    page.wait_for_selector(".compare")
    run.shot("card-compare")
    change_cards(run, hesitant)
    page.reload()
    page.wait_for_selector(".card-front")
    page.click("text=Show what I said")
    assert "You explained it, but hesitantly. What you said:" in page.inner_text(".card-back")
    run.shot("card-back-hesitant")


def check_skills(run: Run) -> None:
    """The skill map after the first solved problem: how many problems stand behind each skill."""
    page = run.page
    run.go("skills")
    page.wait_for_selector(".skill-count")
    counts = [text for text in page.locator(".skill-count").all_inner_texts() if text]
    assert counts and all(text[0].isdigit() for text in counts), counts
    ui_fit.in_line_with_title(page)
    run.shot("skills")


def check_results(run: Run) -> None:
    """The learner's own results are the page; the test of the friend is one sentence. A line that could not be
    graded is said to be that."""
    page = run.page
    learning = {"later": [0, 0], "right_after": [0, 0], "rows": []}
    page.route("**/api/v1/results", lambda route: route.fulfill(json={"rows": [], "learning": learning}))
    run.go("results")
    page.wait_for_selector(".learned h1")
    assert page.inner_text(".learned h1") == "Nothing to count yet"
    assert page.inner_text(".leak-line").startswith("The test of how well the friend helps has not been run")
    run.shot("results-empty")
    row = {"order": 2, "title": "Vowels in a name", "source_title": "Count the vowels", "done": True}
    some = {"later": [1, 2], "right_after": [2, 3], "rows": [row, {**row, "order": 3, "done": False}]}
    page.unroute("**/api/v1/results")
    page.route("**/api/v1/results", lambda route: route.fulfill(json={**REPORT, "learning": some}))
    page.reload()
    page.wait_for_selector(".learned-rows")
    assert page.inner_text(".learned h1") == "1 of 2"
    line = page.inner_text(".leak-line")
    assert (
        "Of 2 test moments" in line and "code for them in none" in line and "1 more line could not be graded" in line
    ), line
    assert page.get_attribute(".leak-line a", "rel") == "noopener"
    run.shot("results", full=True)
    page.unroute("**/api/v1/results")


# --- Settings -----------------------------------------------------------------------------------------------------


def ai_result(page: Page) -> str:
    return page.inner_text(".ai-service .check-result")


def check_settings(run: Run) -> None:
    page = run.page
    run.go("settings")
    page.wait_for_selector("#provider")
    options = page.evaluate("[...document.querySelectorAll('#provider option')].map((o) => [o.value, o.textContent])")
    assert [value for value, _ in options] == ["openai", "anthropic", "claude-cli", "gemini", "none"], options
    assert page.is_hidden("#base_url"), "with AI features off there is nothing to fill in"
    assert page.get_attribute("#api_key", "type") == "password"
    primary = page.locator(".settings [class*=btn-][class*=-primary]").count()
    assert primary <= 1, f"{primary} main buttons on the settings page"
    text = page.inner_text(".settings")
    assert "Your explanations go only to the service you set here." in text
    assert page.is_disabled("#voice") and page.inner_text(".check-why") == "Needs the Gemini service or ElevenLabs."
    run.shot("settings", full=True)
    change_service(run)
    check_voice_service(run)
    save_service(run)
    friend_in_settings(run)


def change_service(run: Run) -> None:
    """A new service brings its usual address and model; a value typed by hand stays; a saved key is never carried
    to another service."""
    page = run.page
    usual = run.api("/settings")["ai"]["suggested"]
    page.select_option("#provider", "gemini")
    assert page.is_visible("#base_url") and page.is_hidden("#system_prefix"), "the prefix is under Advanced"
    assert page.input_value("#base_url") == usual["gemini"]["base_url"]
    assert page.input_value("#model") == usual["gemini"]["model"]
    page.select_option("#provider", "anthropic")
    assert page.input_value("#model") == usual["anthropic"]["model"]
    page.fill("#model", "my-own-model")
    page.select_option("#provider", "openai")
    assert page.input_value("#model") == "my-own-model"
    assert page.input_value("#base_url") == usual["openai"]["base_url"]
    page.fill("#model", "")
    page.select_option("#provider", "claude-cli")
    assert page.input_value("#model") == usual["claude-cli"]["model"] and "No key needed" in page.inner_text(
        ".ai-service"
    )
    assert page.is_hidden("#base_url") and page.is_hidden("#api_key"), "the claude program has no address and no key"


def save_service(run: Run) -> None:
    """The button saves, then checks: a failure, a success with the models, and nothing to check when it is off."""
    page = run.page
    calls: list[str] = []
    page.on(
        "request",
        lambda r: calls.append(r.url.split("/v1")[1]) if r.method == "POST" and "/v1/settings" in r.url else None,
    )

    def check(answer: dict, want: str) -> None:
        calls.clear()
        page.route("**/api/v1/settings/check", lambda route: route.fulfill(json=answer), times=1)
        page.click("text=Check Connection & Save")
        wait_for(page, "(t) => document.querySelector('.ai-service .check-result').textContent === t", want)
        assert calls == ["/settings", "/settings/check"], calls
        assert page.is_enabled(".ai-service .check-row button")

    page.click("text=Check Connection & Save")  # the stand-in program is not signed in
    wait_for(page, "document.querySelector('.ai-service .check-result').textContent.includes('not signed in')")
    run.shot("settings-claude")
    page.select_option("#provider", "openai")
    check({"ok": False, "error": "no key is set"}, "Connection failed: no key is set")
    run.shot("settings-failed")
    check(
        {"ok": True, "reply": "ok", "models": ["model-a", "model-b", "model-c"]},
        "Connected and saved · 3 models available",
    )
    assert page.get_attribute("#model", "list") == "modelList" and page.locator("#modelList option").count() == 3
    run.shot("settings-connected", full=True)
    calls.clear()
    page.select_option("#provider", "none")
    page.click("text=Check Connection & Save")
    wait_for(page, "document.querySelector('.ai-service .check-result').textContent.startsWith('Saved')")
    assert ai_result(page) == "Saved. AI features are off." and calls == ["/settings"], calls


def check_voice_service(run: Run) -> None:
    """ElevenLabs has a key field of its own. Its answers are faked and the made-up key never leaves this computer."""
    page, card = run.page, ".settings-card:not(.ai-service)"
    state = "(t) => document.querySelector('.settings-card:not(.ai-service) .check-result').textContent === t"
    assert page.input_value("#voice_service") == "gemini" and page.is_hidden("#elevenlabs_key")
    page.select_option("#voice_service", "elevenlabs")
    assert page.get_attribute("#elevenlabs_key", "type") == "password" and "go to ElevenLabs" in page.inner_text(card)
    run.allowed.append("status of 400")
    page.click(f"{card} >> text=Check & Save")
    wait_for(page, state, "Paste your ElevenLabs key to use the ElevenLabs voice.")
    run.allowed.remove("status of 400")
    page.fill("#elevenlabs_key", "el-made-up-key-for-the-test-9876")
    note = {"ok": True, "note": "No ElevenLabs voice yet for Leo, Kai."}
    page.route("**/api/v1/settings/check/elevenlabs", lambda route: route.fulfill(json=note), times=1)
    page.click(f"{card} >> text=Check & Save")
    wait_for(page, state, "Connected and saved · No ElevenLabs voice yet for Leo, Kai.")
    assert page.input_value("#elevenlabs_key") == "•" * 8 + "9876" and page.is_enabled("#voice")
    run.shot("settings-elevenlabs", full=True)
    page.fill("#elevenlabs_key", "")
    page.select_option("#voice_service", "gemini")
    page.click(f"{card} >> text=Check & Save")
    wait_for(page, state, "Saved")
    assert page.is_disabled("#voice") and not run.api("/settings")["voice_settings"]["elevenlabs_ready"]


def friend_in_settings(run: Run) -> None:
    """Another friend, and what the friend speaks: three choices, English first."""
    page = run.page
    speaks = ".seg[aria-label='Friend speaks'] button"
    pressed = "[...document.querySelectorAll(\".seg[aria-label='Friend speaks'] button\")].map((b) => b.getAttribute('aria-pressed')).join()"
    assert page.locator(speaks).all_inner_texts() == ["English", "\u4e2d\u6587", "Same as me"]
    page.click(f"{speaks} >> nth=1")
    wait_for(page, pressed + " === 'false,true,false'")
    assert run.api("/settings")["speak"] == "zh"
    page.click(f"{speaks} >> nth=0")
    wait_for(page, pressed + " === 'true,false,false'")
    page.click(".choice:has-text('Leo')")
    wait_for(page, "document.querySelector('.choice[data-id=leo]').getAttribute('aria-pressed') === 'true'")
    run.go("home")
    page.wait_for_selector(".duo-friend .friend[data-friend=leo]")
    run.shot("home-leo")
    run.go("settings")
    page.click(".choice:has-text('Mia')")
    wait_for(page, "document.querySelector('.choice[data-id=mia]').getAttribute('aria-pressed') === 'true'")


def check_damaged(run: Run) -> None:
    """Files that could not be read are said once, quietly, where they matter."""
    page = run.page

    def settings(route: Route) -> None:
        route.fulfill(json={**route.fetch().json(), "damaged": ["cards.json.damaged-1"]})

    def lessons(route: Route) -> None:
        route.fulfill(json={**route.fetch().json(), "attempts_damaged": 2})

    page.route("**/api/v1/settings", settings)
    page.route("**/api/v1/lessons", lessons)
    run.go("settings")
    page.reload()
    page.wait_for_selector(".damaged")
    assert "cards.json.damaged-1" in page.inner_text(".damaged")
    run.go("home")
    page.wait_for_selector(".home")
    assert "2 problems could not be read" in page.inner_text(".duo-head .note")
    page.unroute("**/api/v1/settings")
    page.unroute("**/api/v1/lessons")


def check_locked(run: Run) -> None:
    """Without the printed address the page says what to do; the key never stays in the address."""
    page = run.page
    assert "key=" not in page.url, "the key is still in the address"
    page.context.clear_cookies()
    run.allowed.append("401")
    page.goto(run.base)
    page.wait_for_selector("text=This page is locked")
    run.shot("locked")
