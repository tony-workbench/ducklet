"""One request to a service: every number of its budget, every way it can go wrong, and the real provider classes
against a stand-in service on this computer."""

import http.server
import json
import socket
import threading
import time
import urllib.request
from dataclasses import replace

import pytest
from conftest import http_error, serving

from ducklet import calls, llm, pool, providers
from ducklet.calls import ATTEMPTS, Budget, DailyCap, ModelError, collecting, reason, within
from ducklet.limits import ANSWER_SECONDS
from ducklet.providers import AnthropicProvider, OpenAICompatibleProvider
from ducklet.voice import speak_elevenlabs
from ducklet.voicestream import Voices

KEY = "made-up-" * 3 + "key-77"


class Service:
    """Answers from a list of (status, body) or (status, body, headers) or a function of the request's body."""

    def __init__(self):
        self.answers, self.requests = [], []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, dict(self.headers), body))
                answer = outer.answers.pop(0) if outer.answers else (500, {})
                if callable(answer):
                    answer = answer(body)
                status, said, headers = (*answer, {})[:3]
                data = said if isinstance(said, bytes) else json.dumps(said).encode()
                self.send_response(status)
                for name, value in {"Content-Length": str(len(data)), **headers}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data)
                if headers.get("Connection") == "close":
                    self.close_connection = True

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *args: None  # a client that stops listening is part of the tests
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()


@pytest.fixture
def service():
    made = Service()
    yield made
    made.server.shutdown()
    made.server.server_close()


def budget(**given):
    """A budget that never really waits; what it would have waited is in `.waits`."""
    waits = []
    made = Budget(**{"sleep": waits.append, "jitter": lambda: 0.25, **given})
    made.waits = waits
    return made


def gemini(service, monkeypatch, **given):
    monkeypatch.setattr(llm, "GEMINI", service.url)
    return llm.Model("gemini-x", llm.GeminiTransport(KEY, **given))


def anthropic(service, monkeypatch, **given):
    made = AnthropicProvider("claude-x", KEY, **given)
    made.base_url = service.url
    return llm.ChatModel("claude-x", made)


def compatible(service, monkeypatch, **given):
    return llm.ChatModel("local-x", OpenAICompatibleProvider("local-x", service.url + "/v1", KEY, **given))


def gemini_said(text, finish="STOP"):
    usage = {"promptTokenCount": 9, "candidatesTokenCount": 2, "thoughtsTokenCount": 3, "cachedContentTokenCount": 4}
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}], "usageMetadata": usage}


def anthropic_said(text, stop="end_turn"):
    usage = {"input_tokens": 5, "cache_read_input_tokens": 4, "output_tokens": 5}
    return {"content": [{"type": "text", "text": text}], "stop_reason": stop, "usage": usage}


def compatible_said(text, finish="stop"):
    usage = {"prompt_tokens": 9, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": 4}}
    return {"choices": [{"message": {"content": text}, "finish_reason": finish}], "usage": usage}


ALL = pytest.mark.parametrize(
    ("make", "said", "cut"),
    [
        (gemini, gemini_said, "MAX_TOKENS"),
        (anthropic, anthropic_said, "max_tokens"),
        (compatible, compatible_said, "length"),
    ],
    ids=["gemini", "anthropic", "compatible"],
)


# every service ------------------------------------------------------------------------------------------------
@ALL
def test_an_answer_is_read_and_its_tokens_are_counted(service, monkeypatch, make, said, cut):
    model, rows = make(service, monkeypatch), []
    service.answers = [(200, said('Here: {"ok": true}'))]
    with collecting(rows):
        assert model.ask_json("judge", "Be fair.", "Judge this.") == {"ok": True}
    [row] = rows
    assert (row["input"], row["output"], row["cached"]) == (9, 5, 4) and row["outcome"] == "ok"
    assert (row["task"], row["model"], row["service"]) == ("judge", model.name, model.service)
    assert row["prompt"] == calls.prompt_hash("Be fair.") and row["attempts"] == 1 and row["seconds"] >= 0
    assert model.usage["judge"]["cached_tokens"] == 4


@ALL
def test_a_busy_service_is_tried_again_and_the_waits_are_recorded(service, monkeypatch, make, said, cut):
    model, rows, spent = make(service, monkeypatch), [], budget()
    service.answers = [(429, {}, {"Retry-After": "7"}), (502, b"<html>bad gateway</html>"), (200, said("Hi."))]
    with collecting(rows):
        assert model.ask_text("line", "s", "u", budget=spent) == "Hi."
    assert spent.waits == [7.25, 3.25]  # what the service asked for, then 1.5 s doubled, each with the jitter
    assert rows[0]["attempts"] == 3 and len(rows[0]["waits"]) == 2


@ALL
def test_three_attempts_and_no_more(service, monkeypatch, make, said, cut):
    service.answers = [(503, {})] * 9
    with pytest.raises(ModelError) as caught:
        make(service, monkeypatch).ask_text("line", "s", "u", budget=budget())
    assert len(service.requests) == ATTEMPTS == 3 and caught.value.code == "busy" and caught.value.transient


@ALL
def test_a_cut_answer_is_asked_for_again_with_more_room(service, monkeypatch, make, said, cut):
    service.answers = [(200, said('{"points": [1, 2', cut)), (200, said('{"points": [1, 2, 3]}'))]
    assert make(service, monkeypatch).ask_json("judge", "s", "u", max_tokens=100, budget=budget())["points"] == [
        1,
        2,
        3,
    ]
    first, second = [json.dumps(body) for _, _, body in service.requests]
    assert "100" in first and "200" in second and "cut off" in second


@ALL
def test_a_refused_key_is_said_at_once_and_never_shown(service, monkeypatch, make, said, cut):
    service.answers = [(401, {"error": {"message": f"invalid x-api-key {KEY}"}})] * 3
    with pytest.raises(ModelError) as caught:
        make(service, monkeypatch).ask_text("line", "s", "u", budget=budget())
    exc = caught.value
    assert exc.code == "key_refused" and not exc.transient and len(service.requests) == 1
    assert KEY not in str(exc) + exc.words and "invalid x-api-key" not in exc.words and exc.__cause__ is not None


@ALL
def test_a_silent_service_is_a_timeout_not_an_unreachable_one(service, monkeypatch, make, said, cut):
    service.answers = [lambda body: time.sleep(0.4) or (200, said("late"))] * 2
    with pytest.raises(ModelError) as caught:
        make(service, monkeypatch, timeout=0.05).ask_text("line", "s", "u", budget=budget(attempts=2))
    assert caught.value.code == "timeout" and "did not answer in" in str(caught.value) and len(service.requests) == 2


@ALL
def test_an_answer_that_is_too_large_is_refused(service, monkeypatch, make, said, cut):
    service.answers = [(200, said("x" * (calls.MAX_MODEL_ANSWER + 1)))]
    with pytest.raises(ModelError, match="too large") as caught:
        make(service, monkeypatch).ask_text("line", "s", "u", budget=budget())
    assert caught.value.code == "bad_answer" and len(service.requests) == 1


@ALL
@pytest.mark.parametrize("odd", [b"not json", [], {}, {"choices": [], "content": None, "candidates": []}])
def test_an_answer_of_another_shape_is_a_plain_error(service, monkeypatch, make, said, cut, odd):
    service.answers = [(200, odd)]
    with pytest.raises(ModelError) as caught:
        make(service, monkeypatch).ask_text("line", "s", "u", budget=budget())
    assert caught.value.code == "bad_answer"


# what each service is sent ------------------------------------------------------------------------------------
def test_what_anthropic_is_sent(service, monkeypatch):
    service.answers = [(200, anthropic_said("{}")), (200, anthropic_said("Hi."))]
    model = anthropic(service, monkeypatch)
    model.ask_json("t", "Be Mia.", "Hello", max_tokens=50)
    model.ask_text("t", "Be Mia.", "Hello")
    (path, headers, body), (_, _, plain) = service.requests
    assert path == "/v1/messages" and headers["X-api-key"] == KEY and headers["Anthropic-version"] == "2023-06-01"
    assert body["system"] == f"Be Mia.\n\n{providers.JSON_ONLY}" and plain["system"] == "Be Mia."
    assert body["messages"] == [{"role": "user", "content": "Hello"}] and body["max_tokens"] == 50


def test_what_an_openai_compatible_service_is_sent(service, monkeypatch):
    parts = [{"type": "reasoning", "text": "hm"}, {"type": "text", "text": '{"a": 1}'}]
    service.answers = [(200, compatible_said(parts))]
    model = compatible(service, monkeypatch, system_prefix="/no_think\n")
    assert model.ask_json("t", "Be Mia.", "Hello") == {"a": 1}
    path, headers, body = service.requests[0]
    assert path == "/v1/chat/completions" and headers["Authorization"] == f"Bearer {KEY}"
    assert body["messages"][0]["content"] == "/no_think\nBe Mia." and "JSON" in body["messages"][1]["content"]
    assert body["response_format"] == {"type": "json_object"}


def test_an_answer_that_fails_the_check_is_asked_for_again_with_the_reason(service, monkeypatch):
    service.answers = [(200, gemini_said('{"n": 1}')), (200, gemini_said('{"n": 2}'))]
    model, rows = gemini(service, monkeypatch), []
    with collecting(rows):
        assert model.ask_json("t", "s", "u", check=lambda d: "" if d["n"] == 2 else "n is not 2") == {"n": 2}
    assert [(r["outcome"], r.get("detail")) for r in rows] == [("unusable", "n is not 2"), ("ok", None)]
    assert "n is not 2" in json.dumps(service.requests[1][2])
    service.answers = [(200, gemini_said('{"n": 1}'))] * 3
    with pytest.raises(ModelError, match="n is not 2"):
        model.ask_json("t", "s", "u", check=lambda d: "n is not 2", reasks=5, budget=budget())
    assert not service.answers


# the budget ---------------------------------------------------------------------------------------------------
class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_the_numbers_of_a_budget():
    clock = Clock()
    b = Budget(clock=clock, sleep=clock.sleep, jitter=lambda: 1.0)
    assert b.left() == ANSWER_SECONDS == 30
    assert b.attempt_seconds(90) == pytest.approx(20.1)  # a silent service leaves time for a second attempt
    assert b.wait(4) and clock.now == 5 and b.left() == 25
    assert b.attempt_seconds(3) == 3
    assert not b.wait(24.5) and clock.now == 5  # a wait that would use up the rest is not begun
    assert [b.take("line") for _ in range(3)] == [1, 2, 3] and b.take("check") == 1
    with pytest.raises(ModelError) as caught:
        b.take("line")
    assert caught.value.code == "attempts" and not b.more("line")
    other = b.piece()
    assert other.take("line") == 1 and other.left() == b.left()  # fresh attempts, the same end
    clock.now = 30
    with pytest.raises(ModelError) as caught:
        other.take("line")
    assert caught.value.code == "timeout"


def test_the_jitter_is_up_to_a_second():
    waits = []
    b = Budget(1000, sleep=waits.append)
    for _ in range(50):
        b.wait(0)
    assert all(0 <= w <= 1 for w in waits) and len({round(w, 6) for w in waits}) > 10


def test_all_attempts_together_stay_inside_the_budget(service, monkeypatch):
    clock = Clock()

    def slow(request, timeout):
        clock.now += timeout
        raise TimeoutError

    monkeypatch.setattr(llm, "_open", slow)
    with pytest.raises(ModelError), within(Budget(clock=clock, sleep=clock.sleep)):
        gemini(service, monkeypatch).ask_text("line", "s", "u")
    assert clock.now <= ANSWER_SECONDS


def test_stopping_ends_a_call_that_is_waiting(service, monkeypatch):
    asked, answer = threading.Event(), threading.Event()
    service.answers = [lambda body: asked.set() or answer.wait(60) and (200, gemini_said("late"))]
    b, model = Budget(), gemini(service, monkeypatch)
    threading.Thread(target=lambda: asked.wait(60) and b.stop(), daemon=True).start()
    with pytest.raises(ModelError) as caught:
        model.ask_text("line", "s", "u", budget=b)
    assert caught.value.code == "stopped"  # while the service still holds its answer back
    answer.set()


def test_a_cap_on_calls_per_day(tmp_path, monkeypatch):
    cap = DailyCap(tmp_path / "usage.json", 2)
    cap.take()
    cap.take()
    with pytest.raises(ModelError) as caught:
        cap.take()
    assert caught.value.code == "daily_limit" and "DUCKLET_MAX_CALLS_PER_DAY" in caught.value.words
    monkeypatch.setattr(calls.time, "strftime", lambda form: "2031-01-01")
    cap.take()  # another day
    DailyCap(tmp_path / "none.json", 0).take()
    assert not (tmp_path / "none.json").exists()


@pytest.mark.parametrize(
    ("status", "body", "code", "again"),
    [
        (400, '{"error": {"details": [{"reason": "API_KEY_INVALID"}]}}', "key_refused", False),
        (401, "", "key_refused", False),
        (402, "", "quota", False),
        (403, '{"error": {"status": "PERMISSION_DENIED"}}', "no_access", False),
        (403, '{"error": {"details": [{"reason": "SERVICE_DISABLED"}]}}', "no_access", False),
        (403, "", "no_access", False),
        (404, "", "no_model", False),
        (422, "", "bad_request", False),
        (429, "", "busy", True),
        (429, '{"error": {"code": "insufficient_quota"}}', "quota", False),
        (429, "You exceeded your current quota", "quota", True),
        (
            429,
            '{"error": {"message": "requests per min. Add a payment method: /account/billing", "code": "rate_limit_exceeded"}}',
            "busy",
            True,
        ),
        (
            429,
            '{"error": {"message": "requests per day (RPD): Limit 200", "code": "rate_limit_exceeded"}}',
            "quota",
            False,
        ),
        (
            429,
            '{"error": {"message": "You exceeded your current quota, see billing", "status": "RESOURCE_EXHAUSTED", "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "20s"}]}}',
            "busy",
            True,
        ),
        (
            429,
            '{"error": {"status": "RESOURCE_EXHAUSTED", "details": [{"quotaId": "RequestsPerDayPerProject"}, {"retryDelay": "20s"}]}}',
            "quota",
            False,
        ),
        (
            400,
            '{"error": {"type": "invalid_request_error", "message": "Your credit balance is too low to access the API."}}',
            "quota",
            False,
        ),
        (
            400,
            '{"error": {"type": "invalid_request_error", "message": "max_tokens is too large"}}',
            "bad_request",
            False,
        ),
        (401, '{"detail": {"status": "quota_exceeded", "message": "This request exceeds your quota"}}', "quota", False),
        (500, "", "busy", True),
        (529, "", "busy", True),
    ],
)
def test_an_error_answer_is_told_apart_by_its_own_reason_first(status, body, code, again):
    assert reason(status, body) == (code, again)


def test_every_code_has_words_that_name_no_class_and_no_raw_text():
    for code in calls.WORDS:
        words = ModelError("RAW upstream text", code, "Gemini").words
        assert words and "RAW" not in words and "Error" not in words and "{" not in words


# kept connections ---------------------------------------------------------------------------------------------
def test_a_connection_is_used_again_and_replaced_when_it_was_dropped(service, monkeypatch):
    model = gemini(service, monkeypatch)
    before = pool.POOL.opened
    service.answers = [(200, gemini_said("one")), (200, gemini_said("two"))]
    model.ask_text("t", "s", "u")
    model.ask_text("t", "s", "u")
    assert pool.POOL.opened == before + 1
    [[(_, conn)]] = pool.POOL._free.values()
    conn.sock.shutdown(2)  # dropped while idle
    service.answers = [(200, gemini_said("three"))]
    assert model.ask_text("t", "s", "u") == "three" and pool.POOL.opened == before + 2
    monkeypatch.setenv("DUCKLET_KEEP_ALIVE", "0")
    service.answers = [(200, gemini_said("four"))] * 2
    model.ask_text("t", "s", "u")
    assert not any(pool.POOL._free.values())


@pytest.fixture
def cut_short():
    """The address of a service that promises 1000 bytes, sends 400 and hangs up."""
    with socket.create_server(("127.0.0.1", 0)) as server:

        def run():
            while True:
                try:
                    conn, _ = server.accept()
                except OSError:
                    return
                with conn:
                    got = b""
                    while not got.endswith(b"\r\n\r\n{}"):
                        got += conn.recv(65536)
                    conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n" + b"x" * 400)

        threading.Thread(target=run, daemon=True).start()
        yield f"http://127.0.0.1:{server.getsockname()[1]}/"


@pytest.mark.parametrize(
    "read", [calls.fetch, lambda *a, **k: b"".join(calls.stream(*a, **k))], ids=["whole", "pieces"]
)
def test_an_answer_cut_short_is_an_error_and_its_connection_is_closed(cut_short, read):
    kept = pool.Pool()
    request = urllib.request.Request(cut_short, data=b"{}")
    with pytest.raises(ModelError) as caught, within(budget()):
        read(request, lambda r, timeout: pool.open_url(r, timeout, kept), service="S", timeout=5)
    assert caught.value.transient and caught.value.code == "unreachable"
    assert not any(kept._free.values()) and kept.opened == (3 if read is calls.fetch else 1)


def test_a_voice_clip_cut_short_is_not_kept(cut_short, tmp_path):
    voices = Voices(tmp_path)
    request = urllib.request.Request(cut_short, data=b"{}")
    job = voices.get(voices.start("line", lambda: calls.stream(request, pool.open_url, service="S", timeout=5)))
    assert len(job.whole()) == 400 and job.failed and not list(tmp_path.iterdir())


def test_stopping_one_request_leaves_the_others_alone(service, monkeypatch):
    model, first, go, got = gemini(service, monkeypatch), threading.Event(), threading.Event(), []
    service.answers = [lambda body: first.set() or go.wait(60) and (200, gemini_said("a"))] * 2
    stopped = Budget()

    def ask(b):
        try:
            got.append(model.ask_text("t", "s", "u", budget=b))
        except ModelError as exc:
            got.append(exc.code)

    threads = [threading.Thread(target=ask, args=(b,)) for b in (stopped, Budget())]
    for t in threads:
        t.start()
    while len(service.requests) < 2:
        time.sleep(0.005)
    stopped.stop()
    threads[0].join(60)
    go.set()
    threads[1].join(60)
    assert got == ["stopped", "a"]


# through the app ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("answer", "code"),
    [
        ((401, {"error": {"message": "RAW no such key"}}), "key_refused"),
        ((404, {}), "no_model"),
        ((200, b"RAW"), "bad_answer"),
    ],
)
def test_the_learner_sees_what_is_wrong_and_never_the_services_text(service, settings, answer, code):
    settings = replace(settings, llm="openai", base_url=service.url + "/v1")
    with serving(settings) as page:
        form = {"provider": "openai", "base_url": service.url + "/v1", "model": "local-x", "api_key": KEY}
        assert page.post("/settings", {"ai": form})[0] == 200
        service.answers = [answer]
        status, body = page.post("/settings/check")
    assert status == 200 and body["ok"] is False and body["code"] == code
    assert "RAW" not in json.dumps(body) and KEY not in json.dumps(body)


def test_a_failed_turn_costs_nothing_and_the_whole_path_works_after_it(service, settings, capsys):
    settings = replace(settings, llm="openai", base_url=service.url + "/v1", model="local-x")
    with serving(settings) as page:
        _, s = page.post("/sessions", {"lesson": "demo/tea", "friend": "mia"})
        service.answers = [(401, {"error": "RAW"})]
        status, body = page.post(f"/sessions/{s['id']}/say", {"text": "It is about tannins.", "request_id": "r1"})
        assert status == 200 and body["again"] and body["turn"] == 0 and "RAW" not in json.dumps(body)
        logged = json.loads(capsys.readouterr().err.splitlines()[0])
        assert logged["code"] == "key_refused" and logged["session"] == s["id"] and logged["service"]
        said = {"p2": {"verdict": "partial", "quote": "It is about tannins."}}
        nothing = {"verdict": "none", "quote": ""}
        judged = {"points": [{"id": p, "claim": "", **said.get(p, nothing)} for p in ("p1", "p2", "p3")]}
        service.answers = [(200, compatible_said(json.dumps(judged)))]
        status, body = page.post(
            f"/sessions/{s['id']}/say", {"text": "It is about tannins.", "request_id": "r1", "two_step": True}
        )
        assert status == 200 and body["turn"] == 1 and body["pending"] and "again" not in body


def test_a_wrong_status_never_carries_the_body_into_the_key(service):
    exc = http_error(403, {"error": {"message": "x" * 190 + KEY}})
    failed = calls._refused(exc, "Gemini", (KEY,))
    assert KEY[:9] not in str(failed)


def test_a_warm_start_opens_every_connection_that_is_kept_and_no_more():
    with socket.create_server(("127.0.0.1", 0)) as server:
        kept = pool.Pool()
        for _ in range(2):  # the second time they are there already
            kept.warm(f"http://127.0.0.1:{server.getsockname()[1]}/")
            for _ in range(500):
                if sum(map(len, kept._free.values())) == pool.KEEP:
                    break
                time.sleep(0.01)
            assert (kept.opened, sum(map(len, kept._free.values()))) == (pool.KEEP, pool.KEEP)
        kept.close()


def test_a_voice_that_sends_no_audio_is_named(settings):
    class Broken:
        def speak(self, *args):
            return b"RIFF nothing"

    with pytest.raises(ModelError) as caught:
        speak_elevenlabs(settings, Broken(), "voice", "Hi")
    assert (caught.value.code, caught.value.service) == ("bad_answer", "ElevenLabs")
