"""The server end to end on the built-in rules: who may ask, every address, and what a wrong request gets."""

import json
from pathlib import Path

import pytest

from ducklet.app import App
from ducklet.config import FRIENDS
from ducklet.limits import MAX_AUDIO, MAX_BODY


@pytest.fixture
def server(page):
    return page, page.port


def call(page, path, body=None, **headers):
    path = path.removeprefix("/api/v1")
    status, got, data = page.raw("GET" if body is None else "POST", path, body, headers)
    return status, json.loads(data), got


def test_a_full_session_over_http(server):
    base, _ = server
    status, body, headers = call(base, "/api/v1/lessons")
    assert (
        status == 200 and [l["id"] for l in body["lessons"]] == ["code/average"] and body["friend"] is None
    )  # code problems only
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    status, s, _ = call(base, "/api/v1/sessions", {"lesson": "demo/tea", "friend": "leo"})
    assert status == 200 and s["friend"] == "leo" and s["line"]["clip"] == "wave"
    status, s, _ = call(base, f"/api/v1/sessions/{s['id']}/say", {"text": "It is about tannins."})
    assert status == 200 and [p["status"] for p in s["map"]] == ["unseen", "vague", "unseen"]
    assert (
        s["map"][0]["name"] is None and s["map"][1]["name"] is None and s["map"][1]["label"].startswith("It is about")
    )
    assert "Short steep" not in json.dumps(s)  # the name holds the answer's own words: not before it is explained
    status, s, _ = call(base, f"/api/v1/sessions/{s['id']}/say", {"text": "I don't know."})  # stuck: she steps in
    assert s["hint"]["level"] == 1 and s["line"]["move"] == "help"
    assert call(base, f"/api/v1/sessions/{s['id']}/hint", {})[0] == 404  # there is no help button to press
    status, s, _ = call(base, f"/api/v1/sessions/{s['id']}/finish", {})
    assert s["done"] and s["mastery"]["total"] == 3 and len(s["cards"]) == 3
    assert call(base, f"/api/v1/sessions/{s['id']}/say", {"text": "more"})[0] == 409
    status, cards, _ = call(base, "/api/v1/cards")
    assert len(cards["cards"]) == 3
    card = cards["cards"][0]
    grade = {"id": card["id"], "due": card["due"], "knew": True}
    assert call(base, "/api/v1/cards/grade", dict(grade, knew="false"))[0] == 400
    assert call(base, "/api/v1/cards/grade", grade)[1]["card"]["due"] > card["due"]
    assert call(base, "/api/v1/cards/grade", grade)[0] == 409
    current = call(base, "/api/v1/cards")[1]["cards"]
    assert next(c for c in current if c["id"] == card["id"])["due"] > card["due"]


def test_a_code_problem_over_http(server):
    base, _ = server
    status, a, _ = call(base, "/api/v1/code", {"lesson": "code/average", "friend": "mia"})
    assert status == 200 and a["code"] == "def average(nums):" and len(a["tests"]) == 2 and a["support"] == 0
    assert a["step"] == "understand" and "what should average(" in a["ask"]
    cid = a["id"]
    assert call(base, f"/api/v1/code/{cid}/understand", {"said": ""})[0] == 400
    status, got, _ = call(base, f"/api/v1/code/{cid}/understand", {"said": "4.0", "how": "add them, divide by three"})
    assert status == 200 and got["mark"] == "right" and got["done"]
    status, planned, _ = call(base, f"/api/v1/code/{cid}/plan", {"plan": "Add them all up and divide by how many."})
    assert status == 200 and planned["done"] and planned["act"] is None  # no AI service: the plan is kept, Write opens
    assert call(base, f"/api/v1/code/{cid}/trace", {})[0] == 409  # tests first
    assert call(base, f"/api/v1/code/{cid}/explain", {})[0] == 409
    status, ran, _ = call(base, f"/api/v1/code/{cid}/run", {"code": "def average(nums):\n    return float(nums[0])"})
    assert [r["passed"] for r in ran["results"]] == [False, True] and ran["rewards"] == ["one number"]
    for said in ("I'm stuck", "I'm still stuck"):
        call(base, f"/api/v1/code/{cid}/help", {"code": "def average(nums):\n    pass", "message": said})
    status, puzzle, _ = call(base, f"/api/v1/code/{cid}/help", {"code": "def average(nums):\n    pass", "idle": True})
    assert puzzle["step"] == 3 and "total = 0" in json.dumps(puzzle) and "id" not in puzzle["puzzle"][0]
    assert call(base, f"/api/v1/code/{cid}/puzzle", {"order": [p["key"] for p in puzzle["puzzle"]]})[0] == 200
    solution = "def average(nums):\n    total = 0\n    for n in nums:\n        total += n\n    return total / len(nums)"
    for action in ("run", "help"):
        assert call(base, f"/api/v1/code/{cid}/{action}", {"code": solution + " " * 20000})[0] == 400
    status, ran, _ = call(base, f"/api/v1/code/{cid}/run", {"code": solution})
    assert ran["rewards"] == ["three numbers"]
    status, traced, _ = call(base, f"/api/v1/code/{cid}/trace", {"test": 0})
    assert (
        status == 200 and traced["out"].strip() == "4.0" and [s["kind"] for s in traced["stops"]] == ["value", "return"]
    )
    # the steps are the learner's own run, drawn by the page; the stops carry no answer for the ask card to print
    assert "answer" not in json.dumps(traced["stops"])
    assert call(base, f"/api/v1/code/{cid}/predict", {"stop": True, "said": "4"})[0] == 400
    assert call(base, f"/api/v1/code/{cid}/predict", {"run": "stale", "stop": 1, "said": "7"})[0] == 409
    status, marked, _ = call(
        base, f"/api/v1/code/{cid}/predict", {"run": traced["run"], "stop": 1, "said": "it gives back 4"}
    )
    assert status == 200 and marked["mark"] == "right"
    status, again, _ = call(base, f"/api/v1/code/{cid}/predict", {"stop": 1, "said": "it gives back 7"})
    assert again["mark"] == "right" and again["prediction"] == "it gives back 4"  # the first answer counts
    # changing the code after the tests passed closes trace and explain again, until it passes again
    status, helped, _ = call(base, f"/api/v1/code/{cid}/help", {"code": "def average(nums):\n    return 0"})
    assert "held" not in helped and not all(r["passed"] for r in helped["results"])
    assert call(base, f"/api/v1/code/{cid}/predict", {"run": traced["run"], "stop": 0, "said": "7"})[0] == 409
    assert call(base, f"/api/v1/code/{cid}/trace", {})[0] == 409
    call(base, f"/api/v1/code/{cid}/run", {"code": solution})
    # a session straight on a problem would show its solution
    assert call(base, "/api/v1/sessions", {"lesson": "code/average"})[0] == 409
    status, back, _ = call(base, "/api/v1/code", {"lesson": "code/average", "friend": "leo"})
    assert back["id"] == cid and back["friend"] == "leo" and back["all_passed"]  # going back goes on with it
    status, made, _ = call(base, f"/api/v1/code/{cid}/explain", {})
    assert status == 200 and made["session"].startswith("s-")
    status, made2, _ = call(base, f"/api/v1/code/{cid}/explain", {})
    assert status == 200 and made2["session"] != made["session"]
    assert call(base, f"/api/v1/sessions/{made['session']}", None)[0] == 200  # the earlier one keeps its own copy
    status, s, _ = call(base, f"/api/v1/sessions/{made['session']}", None)
    assert (
        status == 200
        and s["code_attempt"]["predictions"][0]["mark"] == "right"
        and "total += n" in s["code_attempt"]["code"]
    )
    status, body, _ = call(base, "/api/v1/lessons")
    assert [l["id"] for l in body["lessons"]] == ["code/average"]  # the explained copy is not listed
    assert body["passed"] == ["code/average"] and body["skills"][0]["skill"] == "loops"
    assert call(base, "/api/v1/code/add", {"title": "", "problem": "", "code": ""})[0] == 400
    assert (
        call(base, "/api/v1/code/add", {"title": "Mine", "problem": "Add two.", "code": "print(1 + 1)"})[0] == 409
    )  # no AI service
    # a run that fails after the tests passed closes trace and explain again
    call(base, f"/api/v1/code/{cid}/run", {"code": "def average(nums):\n    return 0"})
    assert (
        call(base, f"/api/v1/code/{cid}/trace", {})[0] == 409
        and call(base, f"/api/v1/code/{cid}/explain", {})[0] == 409
    )
    # Editing the attempt must leave the prior explanation intact.
    status, previous, _ = call(base, f"/api/v1/sessions/{made['session']}", None)
    assert status == 200 and previous["code_attempt"]["code"] == solution
    assert all(t["passed"] for t in previous["code_attempt"]["tests"])
    assert previous["code_attempt"]["predictions"] == s["code_attempt"]["predictions"]
    assert "_answers" not in previous["code_attempt"]
    status, fresh, _ = call(base, "/api/v1/code", {"lesson": "code/average", "friend": "mia", "fresh": True})
    assert fresh["id"] != cid and fresh["code"] == "def average(nums):" and fresh["results"] is None


def test_a_post_without_the_pages_header_is_refused(server):
    base, _ = server
    assert call(base, "/api/v1/sessions", {"lesson": "demo/tea"}, **{"X-Ducklet": None})[0] == 403


def test_another_host_name_is_refused(server):
    base, _ = server
    assert call(base, "/api/v1/lessons", Host="evil.example")[0] == 403


def test_unknown_things_are_404(server):
    base, _ = server
    assert call(base, "/api/v1/sessions/s-000000000000")[0] == 404
    assert call(base, "/api/v1/sessions", {"lesson": "../../etc/passwd"})[0] == 404
    assert base.raw("GET", "/../pyproject.toml", api=False)[0] == 404


def test_settings_and_the_ai_service(server, monkeypatch):
    base, _ = server
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    status, body, _ = call(base, "/api/v1/settings", {"friend": "mia", "voice": False})
    assert status == 200 and body["friend"] == "mia" and body["voice"] is False and body["ai"]["provider"] == "none"
    assert {k: f["name"] for k, f in body["friends"].items()} == {
        "mia": "Mia",
        "leo": "Leo",
        "rin": "Rin",
        "kai": "Kai",
        "roxy": "Roxy",
    }
    assert all(set(f) == {"name", "tagline", "hello"} for f in body["friends"].values())  # no personas, no voice ids
    key = "sk-" + "local" * 5 + "WXYZ"
    status, body, _ = call(
        base,
        "/api/v1/settings",
        {"ai": {"provider": "openai", "base_url": "http://127.0.0.1:9/v1", "model": "m", "api_key": key}},
    )
    assert body["ai"]["provider"] == "openai" and body["ai"]["api_key"] == "•" * 8 + "WXYZ" and key not in str(body)
    status, check, _ = call(base, "/api/v1/settings/check", {})
    assert status == 200 and check["ok"] is False and "reach" in check["error"] and key not in str(check)
    assert call(base, "/api/v1/speak", {"text": "hi", "friend": "mia"})[0] == 409  # the voice needs the Gemini service
    status, off, _ = call(base, "/api/v1/settings", {"ai": {"provider": "none"}})
    assert off["ai"]["provider"] == "none"
    assert call(base, "/api/v1/settings/check", {})[1] == {
        "ok": False,
        "error": "AI is turned off. Choose an AI service in Settings.",
        "code": "ai_off",
    }
    status, moved, _ = call(
        base,
        "/api/v1/settings",
        {"ai": {"provider": "anthropic", "base_url": "https://api.anthropic.com", "api_key": "•" * 8 + "WXYZ"}},
    )
    assert status == 400 and "Paste the key for this service again" in moved["error"]  # the saved key does not travel
    status, bad, _ = call(
        base, "/api/v1/settings", {"ai": {"provider": "openai", "base_url": "http://far.example/v1", "api_key": ""}}
    )
    assert status == 400 and "https://" in bad["error"]


def test_a_turn_in_two_steps_shows_the_map_before_the_line(server):
    base, _ = server
    _, s, _ = call(base, "/api/v1/sessions", {"lesson": "demo/tea", "friend": "mia"})
    hello = s["line"]["text"]
    status, s, _ = call(base, f"/api/v1/sessions/{s['id']}/say", {"text": "It is about tannins.", "two_step": True})
    assert status == 200 and s["pending"] and s["map"][1]["status"] == "vague" and s["line"]["text"] == hello
    assert call(base, f"/api/v1/sessions/{s['id']}/say", {"text": "more"})[0] == 409  # one message at a time
    status, s, _ = call(base, f"/api/v1/sessions/{s['id']}/reply", {})
    assert status == 200 and not s["pending"] and s["line"]["move"] == "why" and s["focus"] == "p2"
    status, again, _ = call(base, f"/api/v1/sessions/{s['id']}/reply", {})
    assert again["line"] == s["line"]  # asking twice changes nothing


def test_odd_requests_get_a_plain_answer_not_a_crash(page):
    deep = ("[" * 20000 + "]" * 20000).encode()
    for body, status, code in (
        (deep, 400, "bad_request"),
        (b"[1]", 400, "bad_request"),
        (b"\xff", 400, "bad_request"),
        (b"x" * (MAX_BODY + 1), 413, "too_long"),
    ):
        got, _, data = page.raw("POST", "/sessions", body)
        assert (got, json.loads(data)["code"]) == (status, code)
    status, _, data = page.raw("POST", "/transcribe", b"RIFF", {"Content-Type": "text/plain"})
    assert status == 409 and json.loads(data)["code"] == "no_voice"  # nothing was sent anywhere
    assert page.raw("POST", "/transcribe", b"")[0] == 413


def test_what_is_too_long_is_refused_in_words_even_when_it_is_far_too_long(page):
    big = b"x" * (MAX_AUDIO + MAX_BODY)
    for path, said in (
        ("/sessions", (413, "too_long")),
        ("/transcribe", (413, "too_long")),
        ("/nothing", (404, "not_found")),
    ):
        status, _, data = page.raw("POST", path, big)
        assert (status, json.loads(data)["code"]) == said


def test_the_start_does_not_wait_for_a_look_up_of_this_computers_name(monkeypatch):
    from ducklet import web

    monkeypatch.setattr("socket.getfqdn", lambda *_: pytest.fail("the name of this computer was looked up"))
    server = web.Server(("127.0.0.1", 0), web.Handler)
    assert server.server_port == server.server_address[1] > 0
    server.server_close()


def test_a_review_with_nothing_due_and_a_finish_while_pending(server):
    base, _ = server
    assert call(base, "/api/v1/sessions", {"lesson": "demo/tea", "review": True})[0] == 409
    _, s, _ = call(base, "/api/v1/sessions", {"lesson": "demo/tea", "friend": "mia"})
    _, s, _ = call(base, f"/api/v1/sessions/{s['id']}/say", {"text": "It is about tannins.", "two_step": True})
    assert s["pending"]
    status, s, _ = call(base, f"/api/v1/sessions/{s['id']}/finish", {})
    assert status == 200 and s["done"] and not s["pending"] and s["line"]["move"] == "wrap"
    status, s, _ = call(base, f"/api/v1/sessions/{s['id']}/reply", {})
    assert status == 200 and s["done"] and s["line"]["move"] == "wrap"


def test_a_session_left_pending_by_a_restart_still_gets_its_reply(settings):
    from ducklet.app import App

    app = App(settings)
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    _, s = app.say(s["id"], {"text": "It is about tannins.", "two_step": True})
    again = App(settings)  # a new process reading the same folder
    status, s = again.reply(s["id"])
    assert status == 200 and not s["pending"] and s["line"]["move"] == "why"


def test_a_video_can_be_fetched_in_byte_ranges(page):
    def video(span=None):
        return page.raw("GET", "/assets/mia/idle.mp4", headers={"Range": span}, api=False)

    status, headers, data = video("bytes=0-99")
    assert status == 206 and len(data) == 100 and headers["Content-Range"].startswith("bytes 0-99/")
    status, _, data = video("bytes=-50")
    assert status == 206 and len(data) == 50
    status, headers, _ = video()
    assert status == 200 and headers["Accept-Ranges"] == "bytes"
    assert video("bytes=" + "9" * 5000 + "-")[0] == 200  # a range that is no range gets the whole file, not a crash
    assert video("bytes=99999999999-")[0] == 416


def test_every_friend_has_the_same_sprites_and_clips():
    assets = Path(__file__).resolve().parents[1] / "src" / "ducklet" / "ui" / "assets"
    names = {
        friend: sorted(f.name for f in (assets / friend).iterdir() if not f.name.startswith(".")) for friend in FRIENDS
    }
    assert (
        len(names["mia"]) == 38
        and "card.webp" in names["mia"]
        and "cheer.mp4" in names["mia"]
        and "oops.mp4" in names["mia"]
        and all(files == names["mia"] for files in names.values())
    ), names


def test_adding_a_problem_that_fails_leaves_nothing_behind(settings, monkeypatch):
    from ducklet import codeapp, codetests, prep
    from ducklet.llm import ModelError

    app = App(settings)
    monkeypatch.setattr(App, "has_service", lambda self: True)
    monkeypatch.setattr(codeapp, "make_model", lambda *a, **k: None)
    body = {"title": "Add two", "problem": "Print 1 + 1.", "code": "print(1 + 1)"}
    monkeypatch.setattr(codetests, "make_tests", lambda *a: (_ for _ in ()).throw(ModelError("down")))
    assert app.code_add(body)[0] == 503
    monkeypatch.setattr(codetests, "make_tests", lambda *a: {"tests": [], "starter": ""})
    assert app.code_add(body)[0] == 422
    monkeypatch.setattr(
        codetests,
        "make_tests",
        lambda *a: {"tests": [{"name": "t", "call": "", "stdin": "", "expect": "2\n"}], "starter": ""},
    )
    monkeypatch.setattr(prep, "prep", lambda *a: (_ for _ in ()).throw(AttributeError("odd answer")))
    status, out = app.code_add(body)
    assert status == 503 and "odd answer" not in out["error"]
    folder = Path(settings.lessons_dir) / codeapp.ADDED
    assert not folder.exists() or not list(folder.iterdir())


def test_saving_a_new_ai_service_reaches_the_write_step(settings):
    app = App(settings)
    first = app.coding()
    app.save_settings({"ai": {"provider": "off"}})
    assert app.coding() is not first


def test_a_failure_inside_is_one_line_without_the_learners_words(server, monkeypatch, capsys):
    base, _ = server

    def broken(self, sid, body):
        raise RuntimeError(f"could not read {body['text']}")

    monkeypatch.setattr(App, "say", broken)
    status, body, _ = call(base, "/api/v1/sessions/s-0123456789ab/say", {"text": "my own words"})
    assert status == 500 and body == {"error": "Something went wrong. Try again.", "code": "internal"}
    said = capsys.readouterr().err
    [line] = [json.loads(l) for l in said.splitlines()]
    assert line["level"] == "error" and line["code"] == "internal" and line["type"] == "RuntimeError"
    assert line["route"] == "/sessions/<sid>/say" and line["id"] == "s-0123456789ab" and line["time"].endswith("Z")
    assert line["at"].startswith("test_web.py:") and "my own words" not in said
