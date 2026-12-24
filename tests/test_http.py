"""The server from the outside: who may ask, wrong methods, every address, work done in the background, two requests
at once, a message sent twice, and what is compressed."""

import gzip
import json
import re
import threading
import time
from pathlib import Path

import pytest
from conftest import Page, serving

import ducklet
from ducklet import jobs, routes, web
from ducklet.app import App
from ducklet.brain import MockBrain
from ducklet.calls import budget_now
from ducklet.limits import LONG_SECONDS, MAX_CODE, MAX_MESSAGE, MAX_PLAN
from ducklet.llm import ModelError

SOLUTION = "def average(nums):\n    total = 0\n    for n in nums:\n        total += n\n    return total / len(nums)"


# who may ask --------------------------------------------------------------------------------------------------
def test_without_the_cookie_only_health_answers(page):
    bare = {"Cookie": None}
    assert page.call("GET", "/health", headers=bare) == (200, {"ok": True, "version": ducklet.__version__})
    for method, path in (("GET", "/lessons"), ("GET", "/settings"), ("POST", "/sessions"), ("GET", "/jobs/x")):
        status, body = page.call(method, path, {} if method == "POST" else None, bare)
        assert status == 401 and body["code"] == "locked"
    for cookie in ("nonsense", f"ducklet-{page.port}=wrong", 'x="', "ducklet-1=" + page.key):
        assert page.call("GET", "/lessons", headers={"Cookie": cookie})[0] == 401
    assert page.raw("GET", "/", headers=bare, api=False)[0] == 200  # the page itself holds nothing of the learner's


def test_a_cookie_of_another_program_does_not_lock_the_page(page):
    mine = page.headers["Cookie"]
    for other in (
        'x={"a":1}',
        "a b=1",
        "x=caf\u00e9".encode("latin-1").decode("latin-1"),
        "x=[1]",
        "lonely",
        'q="open',
    ):
        for cookie in (f"{other}; {mine}", f"{mine}; {other}"):
            assert page.call("GET", "/lessons", headers={"Cookie": cookie.encode("latin-1")})[0] == 200, cookie


def test_the_printed_key_opens_a_second_browser_and_a_wrong_one_does_not(page, settings):
    status, headers, _ = page.raw("POST", "/unlock", {"key": page.key}, {"Cookie": None})
    assert status == 200 and re.fullmatch(
        rf"ducklet-{page.port}=[\w-]{{20,}}; Path=/; HttpOnly; SameSite=Strict", headers["Set-Cookie"]
    )
    assert page.key not in headers["Set-Cookie"]
    for key in ("wrong", "", None, 7, "ü"):
        status, headers, data = page.raw("POST", "/unlock", {"key": key}, {"Cookie": None})
        assert status == 401 and json.loads(data)["code"] == "locked" and "Set-Cookie" not in headers


@pytest.mark.parametrize(
    ("headers", "code"),
    [
        ({"Host": "evil.example"}, "wrong_host"),
        ({"Origin": "https://evil.example"}, "wrong_origin"),
        ({"Origin": "null"}, "wrong_origin"),
        ({"X-Ducklet": None}, "stale_page"),
        ({"X-Ducklet": "ü".encode()}, "stale_page"),
    ],
)
def test_another_website_cannot_press_a_button(page, headers, code):
    status, body = page.call("POST", "/settings", {"friend": "kai"}, headers)
    assert status == 403 and body["code"] == code
    assert page.get("/settings")[1]["friend"] is None
    own = {"Origin": f"http://127.0.0.1:{page.port}"}
    assert page.call("POST", "/settings", {"friend": "kai"}, own)[0] == 200


# methods ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("method", ["PUT", "DELETE", "PATCH", "OPTIONS"])
def test_a_wrong_method_is_405_in_json_and_says_what_is_allowed(page, method):
    for path, allow in (("/lessons", "GET, HEAD"), ("/settings", "GET, POST, HEAD"), ("/code/add", "POST")):
        status, headers, data = page.raw(method, path, {})
        assert status == 405 and headers["Allow"] == allow and json.loads(data)["code"] == "method_not_allowed"
    status, headers, _ = page.raw(method, "/", api=False)
    assert status == 405 and headers["Allow"] == "GET, HEAD"
    assert page.raw(method, "/nothing")[0] == 404
    assert page.raw(method, "/lessons", headers={"Host": "evil.example"})[0] == 403


def test_get_and_post_on_each_others_addresses(page):
    assert page.raw("GET", "/sessions/s-000000000000/say")[1]["Allow"] == "POST"
    assert page.raw("GET", "/unlock")[1]["Allow"] == "POST"
    assert page.raw("POST", "/results", {})[1]["Allow"] == "GET, HEAD"
    assert page.raw("POST", "/jobs/abc", {})[0] == 405


def test_a_method_nobody_knows_is_json_too(page):
    status, headers, data = page.raw("BREW", "/lessons")
    assert status == 405 and json.loads(data)["code"] == "method_not_allowed"
    assert headers["Content-Type"].startswith("application/json")


# every address ------------------------------------------------------------------------------------------------
def test_every_address_answers(page):
    """One walk through the whole API. The last assertion fails for a route that is added without a request here."""
    asked = set()

    def ask(method, path, body=None, status=200):
        route, _, _ = routes.find(method, "/api/v1" + path.split("?")[0])
        asked.add((route.method, route.path))
        got, data = page.call(method, path, body)
        assert got == status, (method, path, data)
        return data

    for path in ("/health", "/lessons", "/settings", "/cards?due=1"):
        ask("GET", path)
    assert ask("GET", "/results")["state"] == "none"
    assert ask("POST", "/page-error", {"kind": "TypeError", "at": "app.js:7"}) == {"ok": True}
    ask("POST", "/settings", {"friend": "leo", "speak": "en"})
    assert ask("POST", "/settings/check", {})["code"] == "ai_off"
    assert ask("POST", "/settings/check/elevenlabs", {})["code"] == "no_key"
    assert ask("POST", "/speak", {"text": "Hi"}, 409)["code"] == "no_voice"
    assert ask("POST", "/speak/stream", {"text": "Hi"}) == {"url": None}

    sid = ask("POST", "/sessions", {"lesson": "demo/tea"})["id"]
    ask("POST", f"/sessions/{sid}/say", {"text": "It is about tannins.", "two_step": True})
    view = ask("POST", f"/sessions/{sid}/reply", {})
    line = next(i for i, e in enumerate(view["log"]) if e["who"] == "friend" and i)
    assert ask("POST", f"/sessions/{sid}/flag", {"index": line})["flagged"] == [line]
    assert ask("POST", f"/sessions/{sid}/flag", {"index": 99}, 400)["code"] == "bad_request"
    ask("POST", f"/sessions/{sid}/seen", {"turn": 1, "ms": 900})
    ask("GET", f"/sessions/{sid}")
    cards = ask("POST", f"/sessions/{sid}/finish", {})["cards"]
    ask("POST", "/cards/grade", {"id": cards[0]["id"], "knew": True, "due": cards[0]["due"]})
    assert ask("POST", "/cards/decline", {"id": cards[0]["id"]}, 404)["code"] == "not_found"  # not a hesitant one

    cid = ask("POST", "/code", {"lesson": "code/average"})["id"]
    ask("GET", f"/code/{cid}")
    ask("POST", f"/code/{cid}/understand", {"said": "4.0", "how": "add and divide"})
    ask("POST", f"/code/{cid}/plan", {"plan": "Add them all up and divide by how many."})
    ask("POST", f"/code/{cid}/puzzle", {"order": ["a"]}, 400)
    ask("POST", f"/code/{cid}/help", {"code": "def average(nums):\n    pass", "message": "I'm stuck"})
    assert "error" in ask("POST", f"/code/{cid}/probe", {"said": "4"}, 409)  # nothing was asked
    ask("POST", f"/code/{cid}/run", {"code": SOLUTION})
    assert ask("POST", f"/code/{cid}/match", {})["lines"] is None  # matching the lines needs a model
    run = ask("POST", f"/code/{cid}/trace", {"test": 0})["run"]
    ask("POST", f"/code/{cid}/predict", {"run": run, "stop": 1, "said": "4"})
    ask("POST", f"/code/{cid}/explain", {})
    ask("POST", "/code/add", {"title": "Mine", "problem": "Add two.", "code": "print(1 + 1)"}, 409)

    asked.add(("POST", "/transcribe"))  # takes a recording, not JSON: test_web.py and test_elevenlabs.py
    assert asked == {(r.method, r.path) for r in routes.ROUTES}


def test_a_hesitant_card_can_be_declined_over_http(page):
    from test_storage import card

    from ducklet.files import write_json

    write_json(page.app.store.dir / "cards.json", {"format": 2, "cards": [card(1, hesitant=True)]})
    assert page.post("/cards/decline", {"id": "demo/tea#p1"}) == (200, {"declined": "demo/tea#p1"})
    assert page.get("/cards")[1]["cards"] == []


def test_the_leak_report_is_none_unreadable_or_ok(page):
    report = page.app.results_file
    assert page.get("/results")[1]["state"] == "none"
    report.parent.mkdir(parents=True)
    for damaged in ("{", "[]", '{"rows": 7}'):
        report.write_text(damaged)
        assert page.get("/results")[1]["state"] == "unreadable"
    rows = [{"ducklet": {"leak": None, "held": ["PRIVATE"], "line": "PRIVATE"}, "note": "PRIVATE"}, {"ducklet": None}]
    report.write_text(json.dumps({"format": 2, "cases": 2, "rows": rows, "note": "PRIVATE"}))
    status, body = page.get("/results")
    assert status == 200 and body["state"] == "ok" and body["cases"] == 2
    assert body["rows"] == [{"ducklet": {"leak": None}}, {}] and "PRIVATE" not in json.dumps(body)


# what is sent -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("path", "body", "code"),
    [
        ("/speak", {"text": "Hi", "friend": []}, "bad_request"),
        ("/speak/stream", {"text": "Hi", "friend": {}}, "bad_request"),
        ("/speak", {"text": ["Hi"]}, "bad_request"),
        ("/cards/grade", {"id": "x", "knew": "yes"}, "bad_request"),
        ("/cards/grade", {"id": "x", "knew": True, "due": "soon"}, "bad_request"),
        ("/sessions/s-000000000000/flag", {"index": "1"}, "bad_request"),
        ("/page-error", {"kind": 7}, "bad_request"),
        ("/code/c-000000000000/predict", {"stop": 0, "said": "1", "run": 5}, "bad_request"),
        ("/sessions", {"lesson": "demo/tea", "friend": ["mia"]}, "bad_request"),
        ("/sessions", {"lesson": 7}, "bad_request"),
        ("/sessions/s-000000000000/say", {"text": {"a": 1}}, "bad_request"),
        ("/sessions/s-000000000000/say", {"text": "Hi", "two_step": "yes"}, "bad_request"),
        ("/sessions/s-000000000000/say", {"text": "x" * (MAX_MESSAGE + 1)}, "too_long"),
        ("/sessions/s-000000000000/say", {"text": "Hi", "request_id": "x" * 65}, "too_long"),
        ("/settings", {"friend": "nobody"}, "bad_request"),
        ("/settings", {"speak": "fr"}, "bad_request"),
        ("/settings", {"voice": "loud"}, "bad_request"),
        ("/settings", {"ai": []}, "bad_request"),
        ("/cards/grade", {"id": ["x"], "knew": True}, "bad_request"),
        ("/code", {"lesson": "code/average", "fresh": 1}, "bad_request"),
        ("/code/c-000000000000/plan", {"plan": "x" * (MAX_PLAN + 1)}, "too_long"),
        ("/code/c-000000000000/run", {"code": "x" * (MAX_CODE + 1)}, "too_long"),
        ("/code/c-000000000000/run", {"code": 7}, "bad_request"),
        ("/code/c-000000000000/predict", {"stop": True, "said": "4"}, "bad_request"),
    ],
)
def test_a_wrong_field_is_refused_before_anything_is_done(page, path, body, code):
    status, said = page.post(path, body)
    assert status == 400 and said["code"] == code and said["error"]


def test_no_shape_of_body_crashes_a_route(page, capsys):
    odd = [None, [], {}, 7, -1, 1.5, True, "", "x", ["x"], {"x": 1}]
    names = {
        "text",
        "friend",
        "lesson",
        "id",
        "due",
        "knew",
        "index",
        "code",
        "order",
        "stop",
        "said",
        "spoken",
        "mood",
    }
    for route in routes.ROUTES:
        if route.method != "POST" or route.raw:
            continue
        path = route.path.replace("<sid>", "s-000000000000").replace("<cid>", "c-000000000000")
        for value in odd:
            status, _ = page.post(path, dict.fromkeys(names | set(route.fields), value))
            assert status < 500, (path, value)
    assert '"internal"' not in capsys.readouterr().err


def test_half_a_character_is_refused_and_never_breaks_an_answer(page, monkeypatch):
    for path, body in (
        ("/code/c-000000000000/run", b'{"code": "\\ud83d"}'),
        ("/sessions", b'{"lesson": "demo/tea", "\\udc00": 1}'),
    ):
        status, said = page.call("POST", path, body)
        assert (status, said["code"]) == (400, "bad_request"), path
    assert page.call("POST", "/sessions", b'{"lesson": "\\ud83e\\udd86"}')[0] == 404  # a whole one is text
    monkeypatch.setattr(App, "lessons", lambda self: (200, {"line": "from a model \ud83d"}))
    assert page.get("/lessons") == (200, {"line": "from a model ?"})


def test_a_page_error_is_logged_by_kind_and_place_only(page, capsys):
    page.post("/page-error", {"kind": "TypeError", "at": "session.js:12:3", "message": "my own words"})
    page.post("/page-error", {"kind": "my own words", "at": "my own words"})
    said = capsys.readouterr().err
    first, second = [json.loads(l) for l in said.splitlines()]
    assert (first["code"], first["type"], first["at"]) == ("page_error", "TypeError", "session.js:12:3")
    assert second["type"] == "Error" and "own words" not in said


# in the background --------------------------------------------------------------------------------------------
ASYNC = {"Prefer": "respond-async"}


def wait_for(page, job):
    for _ in range(400):
        status, body = page.get(f"/jobs/{job}")
        if status != 202:
            return status, body
        assert body == {"job": job, "status": "running"}
        time.sleep(0.01)
    raise AssertionError("the job never ended")


class Slow(MockBrain):
    """Judges only when it is let go."""

    def __init__(self):
        self.asked, self.go = threading.Event(), threading.Event()
        self.judged = 0

    def judge(self, *args, **kwargs):
        self.judged += 1
        self.asked.set()
        assert self.go.wait(60)
        return super().judge(*args, **kwargs)


def test_a_slow_request_gives_a_job_and_the_job_gives_the_answer(settings):
    brain = Slow()
    with serving(settings, brain) as page:
        _, s = page.post("/sessions", {"lesson": "demo/tea"})
        status, headers, data = page.raw("POST", f"/sessions/{s['id']}/say", {"text": "It is about tannins."}, ASYNC)
        job = json.loads(data)
        assert status == 202 and job["status"] == "running" and headers["Preference-Applied"] == "respond-async"
        assert page.get(f"/jobs/{job['job']}") == (202, job)
        brain.go.set()
        status, view = wait_for(page, job["job"])
        assert status == 200 and view["turn"] == 1
        assert page.get(f"/jobs/{job['job']}") == (200, view)  # an answer lost on the way can be fetched again


def test_a_job_that_fails_keeps_its_status_and_code(page):
    _, job = page.call("POST", "/sessions", {"lesson": "nothing/here"}, ASYNC)
    status, body = wait_for(page, job["job"])
    assert status == 404 and body["code"] == "not_found"
    status, body = page.get("/jobs/abc")
    assert status == 404 and body["code"] == "unknown_job"


def test_a_spoken_line_and_a_recording_can_be_jobs_too(page, monkeypatch):
    monkeypatch.setattr(App, "speak", lambda self, body: (200, b"RIFF" + body["text"].encode()))
    monkeypatch.setattr(App, "transcribe", lambda self, audio, mime, sid: (200, {"text": f"{len(audio)} {mime}"}))
    status, _, data = page.raw("POST", "/speak", {"text": "Hi"}, ASYNC)
    job = json.loads(data)["job"]
    assert status == 202
    for _ in range(400):
        status, headers, data = page.raw("GET", f"/jobs/{job}")
        if status != 202:
            break
        time.sleep(0.01)
    assert (status, headers["Content-Type"], data) == (200, "audio/wav", b"RIFFHi")
    status, headers, data = page.raw("POST", "/speak", {"text": "Hi"})  # and without the header, at once
    assert (status, headers["Content-Type"], data) == (200, "audio/wav", b"RIFFHi")
    status, job = page.call("POST", "/transcribe", b"12345", {**ASYNC, "Content-Type": "audio/webm"})
    assert status == 202 and wait_for(page, job["job"]) == (200, {"text": "5 audio/webm"})


def test_too_many_jobs_are_refused_and_old_ones_forgotten():
    go = threading.Event()
    made = jobs.Jobs(workers=1, waiting=1, keep=0)
    first = made.start(lambda: go.wait(60) and (200, {}))
    while made._queue.qsize():
        time.sleep(0.001)
    made.start(lambda: (200, {}))
    with pytest.raises(jobs.Busy):
        made.start(lambda: (200, {}))
    go.set()
    while made._queue.qsize() or made.get(first).outcome is None:
        time.sleep(0.001)
    made.start(lambda: (200, {}))
    assert made.get(first) is None


def test_a_job_that_has_just_ended_is_not_forgotten(monkeypatch):
    seen, workers, real = [], [], time.monotonic

    def work():
        workers.append(threading.current_thread())
        return 200, "answer"

    class Clock:
        @staticmethod
        def monotonic():
            if threading.current_thread() in workers:  # not a worker that another test left waiting
                seen.append(next(iter(made._jobs.values())).outcome)
            return real()

    made = jobs.Jobs(workers=1)
    monkeypatch.setattr(jobs, "time", Clock)
    first = made.start(work)
    while made.get(first).outcome is None:
        time.sleep(0.001)
    assert seen == [None] and made.get(first).ended > 0  # the end is written before the outcome can be seen


def test_a_full_queue_is_a_plain_answer(page, monkeypatch):
    monkeypatch.setattr(jobs.Jobs, "start", lambda self, work: (_ for _ in ()).throw(jobs.Busy()))
    status, body = page.call("POST", "/sessions", {"lesson": "demo/tea"}, ASYNC)
    assert status == 503 and body["code"] == "busy"


# two at once, and twice ---------------------------------------------------------------------------------------
def together(*calls):
    out = [None] * len(calls)

    def run(n, call):
        out[n] = call()

    threads = [threading.Thread(target=run, args=(n, c)) for n, c in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    return out


def test_the_same_message_sent_five_times_at_once_is_one_turn(settings):
    brain = Slow()
    brain.go.set()
    with serving(settings, brain) as page:
        _, s = page.post("/sessions", {"lesson": "demo/tea"})
        message = {"text": "It is about tannins.", "request_id": "one"}
        answers = together(*[lambda: page.post(f"/sessions/{s['id']}/say", message)] * 5)
        assert all(status == 200 and view["turn"] == 1 for status, view in answers) and brain.judged == 1
        assert len({json.dumps(view["line"], sort_keys=True) for _, view in answers}) == 1
        assert page.post(f"/sessions/{s['id']}/say", {**message, "request_id": "two"})[1]["turn"] == 2


def test_a_lost_answer_is_fetched_again_with_the_same_id_and_the_line_after_it(page):
    _, s = page.post("/sessions", {"lesson": "demo/tea"})
    message = {"text": "It is about tannins.", "request_id": "one", "two_step": True}
    _, first = page.post(f"/sessions/{s['id']}/say", message)
    status, again = page.post(f"/sessions/{s['id']}/say", message)
    assert status == 200 and again["pending"] and again["turn"] == first["turn"] == 1
    other = page.post(f"/sessions/{s['id']}/say", {"text": "More.", "request_id": "two"})
    assert other[0] == 409 and other[1]["code"] == "busy"
    assert not page.post(f"/sessions/{s['id']}/reply")[1]["pending"]


def test_a_message_repeated_while_the_first_is_still_judged_is_recorded_once(settings):
    """The page repeats a message whose answer was lost, and the line after it. The first one is still at work."""
    brain = Slow()
    with serving(settings, brain) as page:
        _, s = page.post("/sessions", {"lesson": "demo/tea"})
        say, reply = f"/sessions/{s['id']}/say", f"/sessions/{s['id']}/reply"
        message = {"text": "It is about tannins.", "request_id": "one", "two_step": True}
        jobs = [json.loads(page.raw("POST", say, message, ASYNC)[2])["job"]]
        assert brain.asked.wait(60)
        jobs += [json.loads(page.raw("POST", say, message, ASYNC)[2])["job"] for _ in range(3)]
        assert page.get(f"/sessions/{s['id']}")[1]["turn"] == 0  # a look now says nothing of the message
        brain.go.set()
        answers = [wait_for(page, job) for job in jobs]
        assert all(status == 200 and view["turn"] == 1 and view["pending"] for status, view in answers)
        lines = together(*[lambda: page.post(reply)] * 3)
        assert len({json.dumps(view["line"], sort_keys=True) for _, view in lines}) == 1
        assert page.post(say, message)[1]["turn"] == 1  # "Try again" pressed after all of it
        saved = page.app.store.session(s["id"])
        said = [entry["who"] for entry in saved["log"] if entry["turn"] == 1]
        assert brain.judged == 1 and saved["turn"] == 1 and saved["requests"] == ["one"]
        assert sorted(said) == ["friend", "you"], said


class Failing(Slow):
    """Its first judgement fails, once it is let go."""

    def judge(self, *args, **kwargs):
        rows = super().judge(*args, **kwargs)
        if self.judged == 1:
            raise ModelError("the service is down", "unreachable")
        return rows


def test_repeats_that_waited_for_a_failed_judgement_get_its_answer(settings):
    brain = Failing()
    with serving(settings, brain) as page:
        _, s = page.post("/sessions", {"lesson": "demo/tea"})
        say = f"/sessions/{s['id']}/say"
        message = {"text": "It is about tannins.", "request_id": "one", "two_step": True}
        jobs = [json.loads(page.raw("POST", say, message, ASYNC)[2])["job"]]
        assert brain.asked.wait(60)
        jobs += [json.loads(page.raw("POST", say, message, ASYNC)[2])["job"] for _ in range(4)]
        time.sleep(0.3)  # all four are waiting for the first
        brain.go.set()
        answers = [wait_for(page, job) for job in jobs]
        assert all(answer == answers[0] for answer in answers) and answers[0][1]["again"]
        assert brain.judged == 1 and page.get(f"/sessions/{s['id']}")[1]["turn"] == 0
        status, view = page.post(say, message)  # "Try again" is judged anew, and counts once
        assert status == 200 and "again" not in view and view["turn"] == 1 and view["requests"] == ["one"]
        assert page.post(say, message)[1]["turn"] == 1 and brain.judged == 2
        assert not page.app._unheard.get(s["id"]), "a failure is kept after the session went on"


@pytest.mark.parametrize("end", ["reply", "finish"])
def test_a_failed_judgement_is_forgotten_when_the_session_goes_on_or_ends(settings, end):
    brain = Failing()
    brain.go.set()
    with serving(settings, brain) as page:
        _, s = page.post("/sessions", {"lesson": "demo/tea"})
        say = f"/sessions/{s['id']}/say"
        assert page.post(say, {"text": "It is about tannins.", "request_id": "one"})[1]["again"]
        assert list(page.app._unheard[s["id"]]) == ["one"]
        if end == "reply":
            assert page.post(say, {"text": "It is about tannins.", "request_id": "two"})[1]["turn"] == 1
        else:
            assert page.post(f"/sessions/{s['id']}/finish")[0] == 200
        assert not page.app._unheard.get(s["id"])


def test_one_session_does_not_wait_for_another(settings):
    brain = Slow()
    with serving(settings, brain) as page:
        _, one = page.post("/sessions", {"lesson": "demo/tea"})
        _, two = page.post("/sessions", {"lesson": "demo/tea"})
        waiting = threading.Thread(target=page.post, args=(f"/sessions/{one['id']}/say", {"text": "Tannins."}))
        waiting.start()
        assert brain.asked.wait(60)
        assert page.post(f"/sessions/{two['id']}/finish")[0] == 200  # while the first is still being judged
        assert page.post("/settings", {"friend": "kai"})[0] == 200 and page.get("/lessons")[0] == 200
        brain.go.set()
        waiting.join(60)
        assert len(page.app._turns) == 0


def test_finishing_ends_a_turn_that_is_still_being_judged(settings):
    class Waits(MockBrain):
        asked = threading.Event()

        def judge(self, *args, **kwargs):
            self.asked.set()
            while budget_now().left():
                budget_now().check()
                time.sleep(0.005)

    with serving(settings, Waits()) as page:
        _, s = page.post("/sessions", {"lesson": "demo/tea"})
        said, ended = together(
            lambda: page.post(f"/sessions/{s['id']}/say", {"text": "Tannins."}),
            lambda: Waits.asked.wait(60) and page.post(f"/sessions/{s['id']}/finish"),
        )
        assert ended[0] == 200 and ended[1]["done"] and said[0] == 200


def test_saving_settings_from_two_tabs_keeps_a_whole_form(page):
    forms = [
        {
            "provider": "openai",
            "base_url": f"http://127.0.0.1:{9000 + n}/v1",
            "model": f"m{n}",
            "api_key": f"key-{n}-0000",
        }
        for n in range(6)
    ]
    answers = together(*[lambda f=f: page.post("/settings", {"ai": f}) for f in forms])
    assert all(status == 200 for status, _ in answers)
    used = page.app.settings
    assert {"base_url": used.base_url, "model": used.model, "api_key": used.api_key} in [
        {k: f[k] for k in ("base_url", "model", "api_key")} for f in forms
    ]


# the budget of a request --------------------------------------------------------------------------------------
def test_a_settings_form_with_one_bad_half_saves_neither(page):
    good_voice, bad_voice = {"elevenlabs_key": "made-up-key-0000"}, {"elevenlabs_key": "not a key"}
    bad_ai = {"provider": "openai", "base_url": "ftp://x", "model": "m"}
    before = page.get("/settings")[1]
    assert page.post("/settings", {"voice_settings": good_voice, "ai": bad_ai, "friend": "kai"})[0] == 400
    good_ai = {"provider": "openai", "base_url": "http://127.0.0.1:9/v1", "model": "m"}
    assert page.post("/settings", {"voice_settings": bad_voice, "ai": good_ai})[0] == 400
    assert page.get("/settings")[1] == before


def test_every_request_has_one_budget_and_the_long_ones_a_longer_one(page, monkeypatch):
    seen = {}
    monkeypatch.setattr(App, "code_add", lambda self, b: (200, seen.update(add=budget_now().seconds) or {}))
    monkeypatch.setattr(App, "code_run", lambda self, c, b: (200, seen.update(run=budget_now().seconds) or {}))
    page.post("/code/add", {})
    page.post("/code/c-000000000000/run", {})
    assert seen == {"add": LONG_SECONDS, "run": 30}


# compression and types ----------------------------------------------------------------------------------------
def test_texts_are_compressed_when_the_browser_takes_it(page):
    def ask(path, accept, api=False, **more):
        return page.raw("GET", path, headers={"Accept-Encoding": accept, **more}, api=api)

    _, plain_headers, plain = ask("/api.js", None)
    status, headers, data = ask("/api.js", "br, gzip;q=0.8")
    assert status == 200 and headers["Content-Encoding"] == "gzip" and headers["Vary"] == "Accept-Encoding"
    assert gzip.decompress(data) == plain and len(data) < len(plain) / 2 and "Content-Encoding" not in plain_headers
    assert headers["Content-Length"] == str(len(data))
    assert "Content-Encoding" not in ask("/api.js", "gzip;q=0")[1]
    assert ask("/api.js", "gzip", Range="bytes=0-9")[2] == plain[:10]
    assert "Content-Encoding" not in ask("/health", "gzip", api=True)[1]  # too small to gain anything
    assert "Content-Encoding" not in ask("/assets/mia/idle.mp4", "gzip")[1]


def test_file_types_do_not_depend_on_the_computer(page, monkeypatch):
    monkeypatch.setattr(web.mimetypes, "guess_type", lambda name: (None, None))
    assert page.raw("GET", "/app.js", api=False)[1]["Content-Type"] == "text/javascript; charset=utf-8"
    assert page.raw("GET", "/assets/mia/card.webp", api=False)[1]["Content-Type"] == "image/webp"
    assert web.TYPES[".woff2"] == "font/woff2"


# starting -----------------------------------------------------------------------------------------------------
def test_the_printed_address_opens_the_app(settings, capsys):
    done = {}

    def ready(server, key):
        def use():
            page = Page(server, key)
            done["status"] = page.get("/lessons")[0]
            done["port"] = page.port
            server.shutdown()

        threading.Thread(target=use, daemon=True).start()

    web.serve(settings, port=0, ready=ready)
    printed = re.search(r"http://127\.0\.0\.1:(\d+)/#key=[\w-]+", capsys.readouterr().out)
    assert done["status"] == 200 and int(printed[1]) == done["port"]


def test_the_recorded_site_has_the_servers_policy():
    text = (Path(__file__).resolve().parents[1] / "scripts" / "export_demo_site.py").read_text(encoding="utf-8")
    assert "from ducklet.web import CSP" in text or web.CSP.removesuffix("; frame-ancestors 'none'") in re.sub(
        r'"\s*\n\s*"', "", text
    )
