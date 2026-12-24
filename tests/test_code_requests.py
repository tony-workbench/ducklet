"""The requests about a problem: pressing twice, two tabs, a slow model, inputs over a limit, failures with their code,
and files that cannot be read."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from conftest import serving

from ducklet import codeapp, codetests, limits, prep, writing
from ducklet.app import App
from ducklet.calls import ModelError
from ducklet.coding import MARKED, Coding
from ducklet.lastcheck import SAFE
from ducklet.lessons import find_lesson, list_lessons, rubric_of

WRONG = "def average(nums):\n    return 0"
SOLUTION = "def average(nums):\n    total = 0\n    for n in nums:\n        total += n\n    return total / len(nums)"
START = {"lesson": "code/average", "friend": "mia"}


@pytest.fixture
def app(settings):
    return App(settings)


def _with_model(app, model):
    app.coding()
    app._coding_obj.model = app._coding_obj.judge = model


SLOW = "Line 2 gives nothing back yet. Change it, then run the tests."


class Slow:
    """A model that waits until it is let go. Every answer is one that may be said."""

    def __init__(self):
        self.asked, self.go, self.calls = threading.Event(), threading.Event(), []

    def ask_json(self, task, system, user, **kwargs):
        self.calls.append(task)
        self.asked.set()
        assert self.go.wait(60)
        return {"tells": False} if task == "leak-judge" else {"at": 2, "line": SLOW, "lines": [[2]]}


# --- pressing twice --------------------------------------------------------------------------------------------------


def test_starting_afresh_twice_at_once_makes_one_attempt(app):
    app.code_start(START)
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda _: app.code_start({**START, "fresh": True}), range(8)))
    assert {status for status, _ in got} == {200} and len({view["id"] for _, view in got}) == 1
    assert len(app.coding().attempts()) == 1


def test_starting_afresh_after_something_was_done_makes_a_new_attempt(app):
    first = app.code_start(START)[1]["id"]
    assert app.code_start({**START, "fresh": True, "friend": "leo"})[1]["id"] == first  # nothing was done in it
    assert app.code_get(first)[1]["friend"] == "leo" and "Small steps" in app.code_get(first)[1]["said"]
    app.code_understand(first, {"said": "9"})
    second = app.code_start({**START, "fresh": True})[1]["id"]
    assert second != first and app.code_start(START)[1]["id"] == second


def test_two_tabs_running_at_once_both_count(app):
    cid = app.code_start(START)[1]["id"]
    with ThreadPoolExecutor(2) as pool:
        got = list(pool.map(lambda _: app.code_run(cid, {"code": WRONG}), range(2)))
    assert [status for status, _ in got] == [200, 200]
    att = app.coding().load(cid)
    assert len(att["help"]) == 1 and att["support"]["level"] == 1  # the second run without progress brought help once


def test_a_slow_model_holds_up_nobody_else(app):
    cid = app.code_start(START)[1]["id"]
    app.code_run(cid, {"code": WRONG})
    slow = Slow()
    _with_model(app, slow)
    with ThreadPoolExecutor(1) as pool:
        help_ = pool.submit(app.code_help, cid, {"code": WRONG, "message": "I'm stuck"})
        assert slow.asked.wait(60)
        assert app.code_get(cid)[0] == 200  # the page can still be read
        assert app.code_run(cid, {"code": SOLUTION})[1]["rewards"]  # and the tests still run
        assert not help_.done()
        slow.go.set()
        status, said = help_.result(5)
    att = app.coding().load(cid)
    assert status == 200 and said["text"] == SLOW
    assert att["code"] == SOLUTION and [h["text"] for h in att["help"]] == [said["text"]]  # neither lost the other


def test_code_that_changed_while_it_was_read_is_not_explained(app, monkeypatch):
    cid = app.code_start(START)[1]["id"]
    app.code_run(cid, {"code": SOLUTION})
    read = app._explained_lesson

    def slowly(att, lesson):
        mine = read(att, lesson)
        app.code_run(cid, {"code": WRONG})
        return mine

    monkeypatch.setattr(app, "_explained_lesson", slowly)
    status, body = app.code_explain(cid, {})
    assert (status, body["code"]) == (409, "changed") and not app.store.sessions()
    assert not list((app.settings.lessons_dir / codeapp.EXPLAINED).glob("*"))


# --- what is sent ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("call", "field", "most"),
    [
        ("code_understand", "said", limits.MAX_ANSWER_TEXT),
        ("code_understand", "how", limits.MAX_WORKING),
        ("code_plan", "plan", limits.MAX_PLAN),
        ("code_run", "code", limits.MAX_CODE),
        ("code_help", "code", limits.MAX_CODE),
        ("code_help", "message", limits.MAX_HELP_MESSAGE),
        ("code_probe", "said", limits.MAX_ANSWER_TEXT),
        ("code_predict", "said", limits.MAX_WORKING),
    ],
)
def test_a_text_over_its_limit_is_refused_and_changes_nothing(app, call, field, most):
    cid = app.code_start(START)[1]["id"]
    before = app.coding()._path(cid).read_bytes()
    status, body = getattr(app, call)(cid, {"said": "4", "stop": 0, "code": "", field: "x" * (most + 1)})
    assert (status, body["code"]) == (400, "too_long") and f"{most:,}" in body["error"]
    assert app.coding()._path(cid).read_bytes() == before


@pytest.mark.parametrize(
    ("field", "most"), [("title", limits.MAX_TITLE), ("problem", limits.MAX_PROBLEM), ("code", limits.MAX_CODE)]
)
def test_an_added_problem_over_a_limit_is_refused(app, field, most):
    body = {"title": "T", "problem": "P", "code": "print(1)", field: "x" * (most + 1)}
    status, answer = app.code_add(body)
    assert (status, answer["code"]) == (400, "too_long")


def test_a_message_that_is_too_long_never_reaches_the_session(lesson):
    from ducklet import session
    from ducklet.brain import MockBrain

    state = session.new_state(lesson, "mia")
    with pytest.raises(ValueError, match="characters"):
        session.hear(state, lesson, "x" * (limits.MAX_MESSAGE + 1), MockBrain())
    assert state["turn"] == 0 and len(state["log"]) == 1


def test_the_check_of_a_line_reads_a_bounded_part_of_a_long_session():
    from ducklet.session import HEARD_CHARS, heard_so_far

    assert heard_so_far([]) == "" and heard_so_far(["one", "two"]) == "one\ntwo"
    full = "x" * limits.MAX_MESSAGE
    heard = heard_so_far(["the first"] + [full] * 9 + ["the last"])
    assert heard.startswith("(earlier messages are left out)") and heard.endswith("the last")
    assert "the first" not in heard and len(heard) < HEARD_CHARS + 100 and heard.count(full) == 2


# --- failures --------------------------------------------------------------------------------------------------------


def _fails(code):
    class Fails:
        def ask_json(self, *args, **kwargs):
            raise ModelError("RAW upstream words", code, "Gemini")

    return Fails()


def test_a_service_that_fails_keeps_its_code_and_none_of_its_words(app, capsys):
    cid = app.code_start(START)[1]["id"]
    _with_model(app, _fails("quota"))
    status, body = app.code_plan(cid, {"plan": "Add them up."})
    assert (status, body["code"]) == (503, "quota") and "RAW" not in body["error"]
    assert json.loads(capsys.readouterr().err.splitlines()[-1])["code"] == "quota"
    ran = app.code_run(cid, {"code": WRONG})[1]
    status, said = app.code_help(cid, {"code": WRONG, "message": "I'm stuck"})
    assert (
        status == 200
        and said["fixed"]
        and said["text"] == writing.help_fixed("mia", 1, ran["results"], WRONG)
        and "held" not in said
    )
    assert app.coding().load(cid)["help"][-1]["held"][0]["code"] == "quota"  # so it is not taken for a real result


def test_the_plan_that_cannot_be_told_now_does_not_count_as_shown(app):
    cid = app.code_start(START)[1]["id"]
    app.code_understand(cid, {"said": "4.0"})
    _with_model(app, _fails("busy"))
    for _ in range(4):
        status, said = app.code_help(cid, {"code": "", "message": "I'm stuck"})
    assert status == 200 and said["step"] == 4 and said["text"]
    assert not app.coding().load(cid).get("shown")


def test_a_plan_that_became_nothing_twice_is_asked_for_in_other_words(app):
    class Nothing:
        def ask_json(self, *args, **kwargs):
            raise ModelError("no function", "bad_answer")

    cid = app.code_start(START)[1]["id"]
    _with_model(app, Nothing())
    status, body = app.code_plan(cid, {"plan": "Hm."})
    assert status == 200 and not body["done"] and body["said"] == writing.VOICED["mia"]["plan_empty"]


@pytest.mark.parametrize(
    ("raised", "code"),
    [(ModelError("RAW", "timeout"), "timeout"), (SystemExit("RAW"), "bad_answer"), (AttributeError("RAW"), "internal")],
)
def test_a_problem_that_cannot_be_prepared_leaves_nothing_behind(app, monkeypatch, capsys, raised, code):
    def fails(*args, **kwargs):
        raise raised

    made = {"starter": "", "tests": [{"name": "t", "call": "", "stdin": "", "expect": "1"}]}
    monkeypatch.setattr(app, "has_service", lambda: True)
    monkeypatch.setattr(codeapp, "make_model", lambda *a, **k: None)
    monkeypatch.setattr(codetests, "make_tests", lambda *a: made)
    monkeypatch.setattr(prep, "prep", fails)
    status, body = app.code_add({"title": "T", "problem": "P", "code": "print(1)"})
    assert (status, body["code"]) == (503, code) and "RAW" not in body["error"]
    assert not list((app.settings.lessons_dir / codeapp.ADDED).glob("*"))
    assert json.loads(capsys.readouterr().err.splitlines()[-1])["code"] == code


# --- files -----------------------------------------------------------------------------------------------------------


def test_an_attempt_that_cannot_be_read_is_counted_and_reported(app, capsys):
    good = app.code_start(START)[1]["id"]
    folder = app.coding().folder
    (folder / "c-00000000000a.json").write_text("{half a file", encoding="utf-8")
    (folder / "c-00000000000b.json").write_text('{"format": 1, "results": []}', encoding="utf-8")
    (folder / "c-00000000000c.json").write_text('{"format": 99}', encoding="utf-8")
    for _ in range(2):  # the files stay counted after they were set aside
        attempts, lost = app.coding().progress()
        assert [a["id"] for a in attempts] == [good] and lost == 3
    said = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert {line["code"] for line in said} == {"damaged_file", "newer_format"}
    assert app.lessons()[1]["attempts_damaged"] == 3
    assert len(list(folder.glob("c-00000000000a.json.damaged-*"))) == 1  # kept, not thrown away


def test_a_broken_lesson_is_reported_once_and_the_others_are_listed(settings, capsys):
    folder = settings.lessons_dir / "demo"
    before = len(list_lessons(settings.lessons_dir))
    (folder / "broken.md").write_text("no title", encoding="utf-8")
    (folder / "half.md").write_text("# Half\n\n## One\n\nText.", encoding="utf-8")
    (folder / "half.rubric.json").write_text('{"points": [', encoding="utf-8")
    for _ in range(3):
        assert len(list_lessons(settings.lessons_dir)) == before
    said = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert sorted(line["file"] for line in said) == ["demo/broken.md", "demo/half.md"]


def test_a_lesson_is_read_once_until_it_changes(settings, monkeypatch):
    from ducklet import lessons

    reads = []
    load = lessons.load_lesson
    monkeypatch.setattr(lessons, "load_lesson", lambda path: reads.append(path.name) or load(path))
    first = list_lessons(settings.lessons_dir)
    seen = len(reads)
    again = list_lessons(settings.lessons_dir)
    assert len(reads) == seen and all(a is b for a, b in zip(first, again))
    lesson = find_lesson(settings.lessons_dir, "code/average")
    assert rubric_of(lesson) is rubric_of(lesson)
    lesson.path.write_text(lesson.text.replace("# ", "# New ", 1), encoding="utf-8")
    assert find_lesson(settings.lessons_dir, "code/average").title.startswith("New ") and len(reads) == seen + 1


# --- what the page may see -------------------------------------------------------------------------------------------


def test_a_private_field_added_later_is_not_sent(app, lesson):
    from ducklet import session

    cid = app.code_start(START)[1]["id"]
    app.code_run(cid, {"code": SOLUTION})
    app.code_trace(cid, {})
    app.code_predict(cid, {"stop": 0, "said": "6"})
    att = app.coding().load(cid)
    att["secret"] = "PRIVATE"
    att["help"] = [{"step": 1, "text": "t", "held": [{"draft": "PRIVATE"}], "secret": "PRIVATE"}]
    att["trace"] |= {"secret": "PRIVATE"}
    att["trace"]["stops"][0]["secret"] = att["predictions"][0]["secret"] = att["results"][0]["secret"] = "PRIVATE"
    att["probe"] = {"call": "", "name": "", "nth": "", "at": 0, "real": "PRIVATE"}
    att["act"] = {"call": "f()", "secret": "PRIVATE"}
    view = Coding.view(att, find_lesson(app.settings.lessons_dir, "code/average"))
    assert "PRIVATE" not in json.dumps(view) and view["trace"]["stops"] and view["predictions"][0]["mark"]
    state = session.new_state(lesson, "mia")
    state["secret"] = state["line"]["secret"] = state["log"][0]["secret"] = "PRIVATE"
    state["hint"] = {"level": 1, "point": "p1", "kind": "direction", "text": "", "secret": "PRIVATE"}
    assert "PRIVATE" not in json.dumps(session.view(state, lesson))


def test_every_set_ducklet_writes_to_says_whether_it_is_listed(settings):
    from ducklet import codelessons, twins

    written = {codeapp.ADDED, codeapp.EXPLAINED, twins.PRACTICE, codelessons.make_code_lessons.__defaults__[0]}
    assert written <= set(codeapp.SETS)
    assert not codeapp.SETS[codeapp.EXPLAINED] and not codeapp.SETS[twins.PRACTICE]
    names = {l.set for l in codeapp.listed(list_lessons(settings.lessons_dir))}
    assert "code" in names  # a folder of the learner's own


def test_every_step_of_a_problem_is_traced_under_its_id(settings):
    settings = replace(settings, trace=True, trace_text=True)
    with serving(settings) as page:
        cid = page.post("/code", START)[1]["id"]
        page.app.coding()
        page.app._coding_obj.model = page.app._coding_obj.judge = _fails("quota")
        page.post(f"/code/{cid}/understand", {"said": "9", "how": "added"})
        page.post(f"/code/{cid}/plan", {"plan": "Add them up."})
        page.post(f"/code/{cid}/help", {"code": WRONG, "message": "I'm stuck"})
        page.post(f"/code/{cid}/run", {"code": SOLUTION})
        page.post(f"/code/{cid}/trace", {})
    path = settings.state_dir / "traces" / f"{cid}.jsonl"
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [line["step"] for line in lines] == ["understand", "plan", "help", "run", "trace"]
    assert {line["attempt"] for line in lines} == {cid}
    helped = lines[2]
    assert helped["level"] == 1 and helped["fixed"] and helped["held"][0]["code"] == "quota"


def test_an_open_attempt_without_a_key_says_so_and_never_goes_on_with_the_built_in_rules(app, settings):
    cid = app.code_start(START)[1]["id"]
    app.settings, app._coding_obj = replace(settings, llm="anthropic"), None
    for _ in range(3):  # the learner's own tests need no service; stuck, no friend steps in
        status, ran = app.code_run(cid, {"code": WRONG})
        assert status == 200 and ran["results"] and ran["help"] is None
    app.code_run(cid, {"code": SOLUTION})
    for asked in (
        app.code_plan(cid, {"plan": "Add them up."}),
        app.code_help(cid, {"code": WRONG, "message": "I'm stuck"}),
        app.code_match(cid, {}),
        app.code_explain(cid, {}),
    ):
        assert asked[0] == 409 and asked[1]["code"] == "no_key"
    att = app.coding().load(cid)
    assert not att["help"] and not att.get("plan") and att["support"]["level"] == 0
    assert not (settings.lessons_dir / codeapp.EXPLAINED).exists()


def test_what_the_friend_says_to_a_guess_passes_the_last_check(app, settings, monkeypatch):
    cid = app.code_start(START)[1]["id"]
    coding, lesson = app.coding(), find_lesson(settings.lessons_dir, "code/average")
    app.code_run(cid, {"code": "def average(nums):\n    return sum(nums) / len(nums)"})
    att = coding.load(cid)
    att["probe"] = {"name": "x", "at": 0, "real": "return total / len(nums)", "plan": "1", "call": "", "nth": ""}
    assert coding.probe_answer(att, lesson, "1")["said"] == SAFE
    monkeypatch.setitem(MARKED, "wrong", "It is total += n.")
    monkeypatch.setitem(MARKED, "guess", "It is total += n.")
    if not app.code_trace(cid, {})[1]["stops"]:
        pytest.skip("this program has no stop")
    assert app.code_predict(cid, {"stop": 0, "said": "no idea"})[1]["said"] == SAFE


@pytest.mark.parametrize("said", ["ok", "Thanks!", "got it, thanks", "ok let me try", "Oh, I see now!"])
def test_a_thank_you_is_no_new_question(said):
    assert not writing.asks_again(said)


@pytest.mark.parametrize("said", ["why?", "ok but why", "I don't see it", "And then what?"])
def test_anything_else_asks_again(said):
    assert writing.asks_again(said)
