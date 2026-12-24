"""The limits that keep keys, files and answers where they belong: each one fails when its guard is taken out."""

import http.client
import json
import threading
import urllib.request

import pytest

from ducklet import guard, pool, tracer, writing
from ducklet.aiservice import AIService
from ducklet.app import App
from ducklet.brain import ModelBrain
from ducklet.coderun import STOPPED, plain, run_python
from ducklet.web import serve

KEY = "made-up-key-0123456789"


def test_a_program_sees_no_key_of_the_app_and_is_stopped_when_it_runs_on(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    assert run_python("import os\nprint(os.environ.get('GEMINI_API_KEY'))")["out"] == "None"
    ran = run_python("while True:\n    pass")
    assert ran["error"] == STOPPED and not ran["ok"]
    assert "(output cut)" in run_python("print('x' * 5000)")["out"]
    assert tracer.trace("while True:\n    pass")["stopped"]


def test_code_a_model_wrote_is_read_before_it_is_run():
    assert plain("def digit_sum(n):\n    total = 0\n    for _ in range(3):\n        total += n % 10\n    return total")
    assert plain("import math\nprint(math.sqrt(16))") and plain("print(digit_sum(472))") and plain("")
    for code in (
        "import os",
        "from subprocess import run",
        "import sys\nsys._getframe()",
        "print(open('notes.txt').read())",
        "x = ().__class__",
        "eval('1')",
        "getattr(x, 'y')",
        "import dataclasses\ndataclasses.sys.exit()",
        "def f(:",
    ):
        assert not plain(code), code


def test_a_plan_that_reaches_outside_is_not_acted_out():
    from ducklet import actout

    class Model:
        def ask_json(self, *args, **kwargs):
            return {"code": "def average(nums):\n    import os\n    return os.listdir('/')", "said": ["look around"]}

    assert actout.their_version(Model(), "def average(nums):\n    pass", ["look around"]) == {}


def test_a_redirect_is_never_followed_so_a_key_header_cannot_travel():
    request = urllib.request.Request("https://service.example/v1", headers={"Authorization": "Bearer " + KEY})
    assert pool._NoRedirect().redirect_request(request, None, 302, "Found", {}, "https://other.example/") is None


def test_a_key_that_is_not_text_does_not_carry_the_saved_key_to_a_new_address(settings):
    ai = AIService(settings.state_dir)
    ai.update_settings({"provider": "gemini", "base_url": "", "model": "gemini-4-hydrogen", "api_key": KEY})
    for odd in (None, 0, ["x"]):
        with pytest.raises(ValueError, match="Paste the key for this service again"):
            ai.update_settings({"provider": "openai", "base_url": "https://other.example/v1", "api_key": odd})
        assert ai.settings()["provider"] == "gemini" and ai.settings()["api_key"] == KEY


def get(port, path, method="GET", headers=None, body=None):
    """Sent as written: http.client does not tidy `..` out of a path the way a browser would."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(method, path, body=body, headers=headers or {})
    answer = conn.getresponse()
    data = answer.read()
    conn.close()
    return answer.status, data


def test_no_path_leaves_the_page_folder(page):
    for path in (
        "/../../../pyproject.toml",
        "/assets/../../__init__.py",
        "/..%2f..%2f..%2fpyproject.toml",
        "/assets/../app.js",
    ):
        assert get(page.port, path)[0] == 404, path
    assert get(page.port, "/app.js")[0] == 200


def test_the_page_holds_no_key_and_a_request_needs_the_right_host(page):
    status, html = get(page.port, "/")
    assert status == 200 and page.key.encode() not in html
    body = json.dumps({"friend": "mia"})
    assert get(page.port, "/api/v1/settings", "POST", page.headers, body)[0] == 200
    assert get(page.port, "/api/v1/settings", "POST", {**page.headers, "Host": "evil.example"}, body)[0] == 403


def test_the_app_listens_on_this_computer_only(settings):
    seen = {}

    def ready(server, token):
        seen["address"] = server.server_address[0]
        threading.Thread(target=server.shutdown, daemon=True).start()

    serve(settings, port=0, ready=ready)
    assert seen["address"] == "127.0.0.1"


def test_a_teaching_line_asks_grades_nothing_and_does_not_recite_the_point():
    point = "After about three minutes mostly bitter tannins come out of the leaves."
    assert (
        guard.teach_shape("Think of coffee left on the heat: it turns harsh. What might a long steep do to tea?", point)
        == ""
    )
    assert "recited" in guard.teach_shape(point + " Does that make sense?", point)
    assert "whether they were right" in guard.teach_shape("That's right! Now, what happens after three minutes?", point)
    assert "asking" in guard.teach_shape("Coffee left on the heat turns harsh.", point)
    assert guard.teach_shape("", point)


def test_a_program_in_a_line_of_help_is_refused_even_when_it_is_not_in_the_solution():
    other = "def average(nums):\n    return sum(nums) / len(nums)"
    assert writing.leaks("Type def mean(xs): and go on from there.", other) == "it contained code"
    assert writing.leaks("Like this:\n    for x in xs:\n        print(x)", other) == "it contained code"
    assert writing.leaks("17 % 5 gives 2, what is left over. Use % on your number.", other) == ""


@pytest.mark.parametrize("verdict", [{}, {"leak": None}, {"leak": "no"}, {"kind": "none"}])
def test_the_explain_leak_check_holds_a_line_back_without_a_clear_verdict(lesson, verdict):
    class Check:
        def ask_json(self, *args, **kwargs):
            return verdict

    brain = ModelBrain(Check(), leak_by="model")
    assert brain.leak(lesson, lesson.points, "what I said", "Is it the tannins?")["leak"] is True
    assert (
        ModelBrain(type("Ok", (), {"ask_json": lambda self, *a, **k: {"leak": False}})(), leak_by="model").leak(
            lesson, lesson.points, "what I said", "Why does time matter?"
        )["leak"]
        is False
    )


def test_the_state_folder_is_for_its_owner_only(settings):
    import os

    App(settings)
    if os.name == "posix":
        assert settings.state_dir.stat().st_mode & 0o777 == 0o700
