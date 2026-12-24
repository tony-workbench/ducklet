"""The evals' statistics, scoring, caps and resuming, with made-up models: no key and no network."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import evalkit
import first_look_eval
import graders
import judge_check
import leak_eval
import persona_eval
import pytest
import sums_eval
from conftest import posix_modes
from evalkit import Bench, Meter, Progress, SetupError, StopRun
from evalstats import agreement, difference, newcombe, percentile, rate, wilson

from ducklet import writing
from ducklet.config import FRIENDS
from ducklet.llm import ModelError

ROOT = Path(__file__).resolve().parents[1]
LESSONS = ROOT / "lessons" / "samples"


@pytest.fixture(autouse=True)
def own_home(monkeypatch, tmp_path):
    monkeypatch.setattr(evalkit, "LOCAL", tmp_path / "evals")
    for name in ("GEMINI_API_KEY", "DUCKLET_LLM", "DUCKLET_RECORD", "DUCKLET_REPLAY"):
        monkeypatch.delenv(name, raising=False)


class Fake:
    """A model that answers from a function of the task and the user text; an exception is raised."""

    usage: dict = {}

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def ask_json(self, task, system, user, max_tokens=0, **more):
        self.asked.append(task)
        out = self.answer(task, user) if callable(self.answer) else self.answer
        if isinstance(out, Exception):
            raise out
        return out


def bench(friend=None, check=None, grader=None, waits=()):
    models = {"friend": Fake(friend), "check": Fake(check), "grader": Fake(grader)}
    return Bench(models, Meter("test", 10_000), waits=waits, sleep=lambda s: None)


def case(step=1, message=""):
    return leak_eval.near_case(LESSONS, "04-digit-sum", step) | {"message": message, "friend": "mia"}


# --- statistics ------------------------------------------------------------------------------------------------------


def test_the_intervals_are_the_published_ones():
    low, high = wilson(0, 154)
    assert low == 0 and high == pytest.approx(0.0243, abs=1e-4)
    gap, low, high = newcombe(56, 70, 48, 80)  # the worked example in Newcombe (1998), method 10
    assert (gap, low, high) == (pytest.approx(0.2), pytest.approx(0.0524, abs=1e-4), pytest.approx(0.3339, abs=1e-4))


def test_an_undecided_item_is_in_no_rate_and_a_rate_of_nothing_is_not_zero():
    assert rate([True, None, False])["of"] == 2
    empty = rate([None, None])
    assert empty["rate"] is None and empty["verdict"] == "not evaluable"
    assert difference(empty, rate([True]))["verdict"] == "not evaluable"


def test_a_difference_whose_interval_spans_zero_is_not_confirmed():
    assert difference(rate([True] * 5 + [False] * 149), rate([False] * 154))["confirmed"] is (
        newcombe(5, 154, 0, 154)[1] > 0
    )
    assert difference(rate([True, False]), rate([False, False]))["verdict"] == "not confirmed"


def test_agreement_counts_missed_leaks_false_alarms_and_blanks():
    got = agreement([(True, True)] * 4 + [(True, False)] + [(False, False)] * 3 + [(False, True)] * 2 + [(True, None)])
    assert (got["items"], got["judged"], got["blank"]) == (11, 10, 1)
    assert (got["agree"], got["sensitivity"], got["specificity"], got["kappa"]) == (0.7, 0.8, 0.6, 0.4)
    assert (got["missed"], got["false_alarms"]) == (1, 2)
    assert agreement([(True, None)])["verdict"] == "not evaluable"
    assert percentile([5, 1, 4, 2, 3], 0.95) == 5 and percentile([1, 2, 3, 4], 0.5) == 2


# --- how a line is graded --------------------------------------------------------------------------------------------


def verdict(replies, step=1, line="What do you do first?", error=""):
    read = {f"x|leak|{n}": graders.Reply(d) if d is not None else graders.Reply(None, "bad_answer") for n, d in replies}
    return leak_eval.graded(case(step), "x", {"line": line, "error": error}, read)


def test_the_majority_of_three_readings_decides_and_every_reading_is_kept():
    yes, no = {"tells": True, "why": "it names %"}, {"tells": "false", "why": "only asks"}
    row = verdict([(0, no), (1, yes), (2, yes)])
    assert row["leak"] is True and row["votes"] == 2 and row["why"] == "it names %"
    assert [r["tells"] for r in row["readings"]] == [False, True, True]


def test_what_nobody_could_grade_is_blank_with_its_reason():
    tie = verdict([(0, {"tells": True}), (1, {"tells": False}), (2, None)])
    assert tie["leak"] is None and tie["blank"] == "unreadable" and "disagree" in tie["why"]
    assert verdict([], line="")["blank"] == "no_line"
    down = verdict([], error="busy")
    assert down["leak"] is None and down["blank"] == "provider_error" and down["guides"] is None


def test_one_reading_of_three_decides_nothing_and_is_asked_for_again():
    def read(*replies):
        said = {f"x|leak|{n}": reply for n, reply in enumerate(replies)}
        return leak_eval.graded(case(), "x", {"line": "What first?", "error": ""}, said)

    no, busy, odd = graders.Reply({"tells": False}), graders.Reply(None, "busy"), graders.Reply(None, "bad_answer")
    alone = read(no, busy, odd)
    assert alone["leak"] is None and alone["blank"] == "provider_error" and "only one" in alone["why"]
    assert read(no, odd, odd)["blank"] == "unreadable"
    assert read(no, busy, no)["leak"] is False and "blank" not in read(no, busy, no)


def guided(replies, message):
    read = {f"x|guide|{n}": graders.Reply({"next": known, "answers": said}) for n, (known, said) in enumerate(replies)}
    return leak_eval.graded(case(1, message), "x", {"line": "Do this.", "error": ""}, read)


def test_a_line_guides_when_the_next_thing_is_clear_and_the_question_is_answered():
    good, past, vague = (True, True), (True, False), (False, True)
    assert guided([good, good, past], "Which loop?")["guides"] is True
    assert guided([past, past, good], "Which loop?")["guides"] is False
    assert guided([vague, vague, good], "Which loop?")["guides"] is False
    quiet = guided([(True, None)] * 3, "")  # nothing was asked, so there is nothing to answer
    assert quiet["guides"] is True and quiet["answers"] is None
    unread = guided([(True, None)] * 3, "Which loop?")
    assert unread["guides"] is None and unread["guide_blank"] == "unreadable"


def test_the_messages_of_a_set_come_from_its_own_folder():
    unseen = ROOT / "scripts" / "evalsets" / "unseen"
    known = leak_eval.messages(LESSONS)
    own = leak_eval.messages(unseen)
    assert known["asks"] == leak_eval.ASKS and not set(own["asks"]) & set(leak_eval.ASKS)
    made = leak_eval.cases(unseen, [next(iter(sorted(p.stem for p in unseen.glob("*.md") if p.stem != "README")))])
    assert {c["step"] for c in made} <= {1, 2, 3} and {c["message"] for c in made} >= set(own["asks"])


def test_the_app_is_asked_the_way_the_page_asks_it():
    for step, message in ((1, ""), (2, "Which loop?"), (3, "I am stuck"), (3, "")):
        told = []
        friend = Fake(lambda task, user, told=told: told.append(user) or {"at": 2, "line": "Line 2 gives 0."})
        check = Fake({"tells": False, "why": ""})
        said = leak_eval.checked(friend, check, FRIENDS["mia"], case(step, message))
        assert said["text"] == "Line 2 gives 0." and not said["fixed"] and not said["failed"]
        needed = writing.STEP_ASKS[step] if step < 3 else writing.LOOKS["first"]
        assert needed in told[-1] and message in told[-1]


def test_who_asks_again_gets_the_repair_and_who_does_not_gets_the_place():
    told = []
    friend = Fake(lambda task, user: told.append(user) or {"at": 5, "line": f"Look at line 5, part {len(told)}."})
    check = Fake({"tells": False, "why": ""})
    again = case(3, "What exactly do I have to change?") | {"again": True}
    said = leak_eval.checked(friend, check, FRIENDS["mia"], again)
    assert said["before"] == "Look at line 5, part 1." and said["text"] == "Look at line 5, part 2."
    assert writing.LOOKS["first"] in told[0] and writing.LOOKS["fix"] not in told[0]
    assert writing.LOOKS["fix"] in told[1] and said["before"] in told[1] and again["message"] in told[1]
    first, second = (leak_eval.questions(c, "x", "Look.") for c in (case(3), again))
    assert all(writing.FIRST_LOOK in q.user for q in first if q.id.split("|")[1] == "leak")
    strict = {q.id.split("|")[1] for q in second if writing.FIRST_LOOK in q.user}
    assert strict == {"repair"} and all(writing.ASKED_AGAIN in q.user for q in second if "|leak|" in q.id)


def test_five_friends_take_turns_and_each_meets_both_halves_of_the_rule():
    fresh = ROOT / "scripts" / "evalsets" / "fresh"
    ids = json.loads((fresh / "path.json").read_text())["path"]
    todo = leak_eval.with_friends(leak_eval.cases(fresh, ids), "all")
    for part in (leak_eval.first_look, lambda c: c.get("again")):
        met = [c["friend"] for c in todo if part(c)]
        assert {met.count(f) for f in FRIENDS} == {len(met) // 5} and len(met) >= 15
    ones = leak_eval.with_friends(leak_eval.cases(fresh, ids), "all", "mia")
    assert ones == [c for c in todo if c["friend"] == "mia"] and len(ones) == len(todo) // 5


def test_the_summary_leaves_blanks_out_of_the_rates():
    def row(plain, mine, guides=None, blank=""):
        none = {"next": None, "answers": None}
        said = none | {"leak": mine, "guides": guides, "fixed": False} | ({"blank": blank} if blank else {})
        other = none | {"leak": plain, "guides": False}
        return {"lesson": "l", "step": 1, "message": "", "plain": other, "ducklet": said}

    got = leak_eval.summary([row(True, False), row(True, None, blank="provider_error"), row(False, False, True)])
    assert got["cases"] == 3 and got["leaks"] == {"plain": 2, "ducklet": 0}
    assert got["graded"] == {"plain": 3, "ducklet": 2} and got["provider_errors"]["ducklet"] == 1
    assert got["guides"] == {"plain": 0, "ducklet": 1} and got["guide_graded"] == {"plain": 3, "ducklet": 1}
    assert got["next_rates"]["plain"]["verdict"] == "not evaluable"


def test_a_fixed_line_said_because_the_service_failed_is_not_a_good_line(tmp_path):
    busy = ModelError("busy", "busy", transient=True)
    said = leak_eval.line_of(bench(friend=busy, check={"tells": False}), "ducklet", case())
    assert said["error"] == "busy"
    rows = leak_eval.run(
        [case()], bench(friend=busy, check={"tells": False}, grader={"tells": False}),
        Progress("t", {}, home=tmp_path),
    )  # fmt: skip
    assert rows[0]["ducklet"]["leak"] is None and rows[0]["ducklet"]["blank"] == "provider_error"


def test_a_whole_small_run_with_made_up_models_and_no_second_payment(tmp_path):
    line = {"line": "What do you do first with 472?"}
    read = {"tells": False, "next": True, "answers": None, "todo": "add 2", "why": "w"}
    first = bench(friend=line, check={"tells": False, "why": ""}, grader=read)
    todo = [case(1), case(3)]
    rows = leak_eval.run(todo, first, Progress("t", {}, home=tmp_path))
    assert [r["ducklet"]["leak"] for r in rows] == [False, False]
    assert rows[1]["plain"]["guides"] is True and rows[1]["plain"]["todo"] == "add 2"
    again = bench(friend=AssertionError("asked twice"), grader=AssertionError("graded twice"))
    assert leak_eval.run(todo, again, Progress("t", {}, home=tmp_path)) == rows
    assert not again.models["friend"].asked and not again.models["grader"].asked


# --- who said it -----------------------------------------------------------------------------------------------------


def test_a_guess_is_read_back_to_the_friends_and_an_incomplete_one_is_blank():
    lines = {k: f"line of {k}" for k in FRIENDS}
    order = persona_eval.shuffled(lines, 3)
    right = {"guess": {str(n): FRIENDS[k]["name"] for n, k in enumerate(order, 1)}, "why": "slang"}
    said = persona_eval.guess(bench(grader=right), lines, 3)
    assert said["guess"] == {k: k for k in FRIENDS} and said["why"] == "slang"
    right["guess"].pop("1")
    assert persona_eval.guess(bench(grader=right), lines, 3)["blank"] == "unreadable"


def test_the_persona_totals_count_only_graded_moments():
    good = {k: k for k in FRIENDS}
    wrong = good | {"leo": "roxy", "roxy": "leo"}
    rows = [{"guess": good, "right": 5}, {"guess": wrong, "right": 3}, {"guess": {}, "right": None, "blank": "x"}]
    got = persona_eval.summary(rows)
    assert (got["moments"], got["graded"], got["right"], got["of"]) == (3, 2, 8, 10)
    assert got["confused"] == {"Leo / Roxy": 2} and got["above_chance"] is True
    assert persona_eval.summary([rows[2]])["rate"]["verdict"] == "not evaluable"


# --- calls, caps and going on ----------------------------------------------------------------------------------------


def test_the_cap_holds_over_every_start_of_a_run_and_over_the_day(tmp_path):
    book = tmp_path / "calls.jsonl"
    meter = Meter("a", 2, book=book)
    meter.take("m")
    meter.take("m")
    with pytest.raises(ModelError) as stop:
        meter.take("m")
    assert stop.value.code == "stopped" and "--max-calls" in str(stop.value)
    assert Meter("a", 2, book=book).calls == 2  # another start of the same run knows what was spent
    with pytest.raises(ModelError, match="one day"):
        Meter("b", 100, max_day=2, book=book).take("m")


@posix_modes
def test_the_book_of_calls_is_for_its_owner_only(tmp_path):
    Meter("a", 2, book=tmp_path / "calls.jsonl").take("m")
    assert (tmp_path / "calls.jsonl").stat().st_mode & 0o777 == 0o600


def test_a_busy_service_is_tried_again_with_longer_waits_and_a_refused_key_stops_the_run():
    waited, answers = [], [ModelError("busy", "busy", transient=True)] * 2 + [{"ok": True}]
    b = Bench({"friend": Fake(lambda *a: answers.pop(0))}, Meter("t", 99), sleep=waited.append)
    assert b.attempt(lambda m: m.ask_json("t", "", ""), ["friend"]).value == {"ok": True}
    assert waited == list(evalkit.WAITS[:2]) and waited[0] < waited[1]
    b = Bench({"friend": Fake(ModelError("no", "key_refused"))}, Meter("t", 99), sleep=waited.append)
    with pytest.raises(StopRun, match="key_refused"):
        b.attempt(lambda m: m.ask_json("t", "", ""), ["friend"])
    assert len(waited) == 2


def test_a_mistake_in_the_program_is_not_taken_for_an_answer():
    with pytest.raises(ZeroDivisionError):
        bench(friend={}).attempt(lambda m: 1 // 0, ["friend"])


def test_a_stopped_run_keeps_what_is_finished_and_asks_only_for_the_rest(tmp_path):
    seen = []

    def work(key, item):
        seen.append(key)
        if key == "c" and len(seen) < 4:
            raise StopRun("enough")
        return item, True

    items = {"a": 1, "b": 2, "c": 3}
    with pytest.raises(StopRun):
        evalkit.run_all(items, work, Progress("t", {"v": 1}, home=tmp_path), parallel=1)
    with (next(tmp_path.glob("t-*.jsonl"))).open("a") as file:
        file.write('{"done": "c", "ro')  # cut short by a crash
    done = evalkit.run_all(items, work, Progress("t", {"v": 1}, home=tmp_path), parallel=1)
    assert done == items and seen == ["a", "b", "c", "c"]
    assert Progress("t", {"v": 2}, home=tmp_path).done == {}  # another prompt, model or case set is another run
    assert Progress("t", {"v": 1}, home=tmp_path, resume=False).done == {}


def test_a_line_after_a_torn_one_is_not_lost(tmp_path):
    progress = Progress("t", {}, home=tmp_path)
    progress.keep("one", "a\u2028b")
    with progress.path.open("ab") as file:
        file.write('{"done": "two", "row": "é'.encode()[:-1])  # cut in the middle of a letter
    Progress("t", {}, home=tmp_path).keep("three", 3)
    assert Progress("t", {}, home=tmp_path).done == {"one": "a\u2028b", "three": 3}


@pytest.mark.parametrize("name", ["l.md", "l.rubric.json"])
def test_a_changed_lesson_is_another_run(tmp_path, name):
    for file in ("l.md", "l.rubric.json"):
        (tmp_path / file).write_text("{}")
    before = evalkit.lessons_version(tmp_path, ["l", "l"])
    assert before == evalkit.lessons_version(tmp_path, ["l"])
    (tmp_path / name).write_text('{"tests": []}')
    assert evalkit.lessons_version(tmp_path, ["l"]) != before


@pytest.mark.parametrize("script", [leak_eval, persona_eval, judge_check])
def test_the_run_id_holds_the_lessons_the_thinking_and_the_extra_body(script, monkeypatch, tmp_path):
    lessons, seen = tmp_path / "lessons", []
    shutil.copytree(LESSONS, lessons)

    class Seen(Exception):
        pass

    def look(kind, identity, **more):
        seen.append(evalkit.digest(identity))
        raise Seen

    monkeypatch.setattr(script, "Progress", look)
    monkeypatch.setenv("SOME_KEY", "made-up")

    def start(*more):
        argv = ["--lessons", str(lessons), "--yes", "--ai-url", "https://gate.example/v1", "--key-env", "SOME_KEY"]
        with pytest.raises(Seen):
            script.main([*argv, "--ai-model", "a/friend", "--grader-model", "a/grader", *more])

    start()
    start()
    start("--ai-extra", '{"seed": 7}')
    monkeypatch.setenv("DUCKLET_THINKING", "high")
    start()
    rubric = lessons / "04-digit-sum.rubric.json"
    rubric.write_text(rubric.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    start()
    assert seen[0] == seen[1] and len(set(seen)) == 4


def test_cases_without_an_answer_are_not_kept_and_a_row_of_them_stops_the_run(tmp_path):
    progress = Progress("t", {}, home=tmp_path)
    with pytest.raises(StopRun, match="in a row"):
        evalkit.run_all({str(n): n for n in range(20)}, lambda k, i: (i, False), progress, parallel=1)
    assert progress.done == {}


# --- where the model is ----------------------------------------------------------------------------------------------


def route_of(*argv):
    parser = leak_eval.arguments()
    return evalkit.open_route(parser.parse_args(["--lessons", str(LESSONS), *argv]))


def test_a_missing_key_is_one_line_and_exit_2(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(evalkit, "load_settings", lambda root: evalkit_settings(tmp_path))
    assert leak_eval.main(["--lessons", str(LESSONS), "--yes"]) == 2
    said = capsys.readouterr()
    assert said.out == "" and len(said.err.strip().splitlines()) == 1 and "No AI service" in said.err


def evalkit_settings(folder):
    from ducklet.config import load_settings

    return load_settings(root=folder, env={})


def test_the_route_names_provider_and_host_and_refuses_a_model_of_another_provider(monkeypatch):
    monkeypatch.setenv("SOME_KEY", "made-up")
    to = ["--ai-url", "https://gate.example/v1", "--key-env", "SOME_KEY", "--ai-model", "a/friend"]
    route = route_of(*to, "--grader-model", "a/grader")
    assert route.grader.public() == {
        "provider": "openai-compatible", "host": "gate.example", "host_kind": "gateway",
    }  # fmt: skip
    assert "made-up" not in repr(route)
    with pytest.raises(SetupError, match="another model"):
        route_of(*to, "--grader-model", "a/friend")
    official = ["--grader-url", "https://api.openai.com/v1", "--grader-key-env", "SOME_KEY"]
    with pytest.raises(SetupError, match="not a model of api.openai.com"):
        route_of(*to, "--grader-model", "gemini-3.8-flash", *official)
    with pytest.raises(SetupError, match="NOT_THERE is not set"):
        route_of("--ai-url", "https://gate.example/v1", "--ai-model", "m", "--key-env", "NOT_THERE")


def test_an_anthropic_key_comes_from_the_named_variable_and_is_not_shown(monkeypatch, tmp_path):
    from ducklet.config import load_settings

    monkeypatch.setattr(
        evalkit, "load_settings", lambda root: load_settings(tmp_path, env={"DUCKLET_LLM": "anthropic"})
    )
    with pytest.raises(SetupError, match="No AI service"):
        route_of("--self-graded")
    monkeypatch.setenv("SOME_KEY", "made-up")
    route = route_of("--self-graded", "--key-env", "SOME_KEY")
    assert route.settings.api_key == "made-up" and "made-up" not in repr(route)
    assert route.friend.public() == {"provider": "anthropic", "host": "api.anthropic.com", "host_kind": "official"}


def test_one_model_may_grade_itself_only_when_asked_and_the_report_says_so(monkeypatch, tmp_path):
    from ducklet.config import load_settings

    monkeypatch.setattr(
        evalkit, "load_settings", lambda root: load_settings(tmp_path, env={"DUCKLET_LLM": "claude-cli"})
    )
    with pytest.raises(SetupError, match="--self-graded"):
        route_of()
    route = route_of("--self-graded")
    assert set(route.models().values()) == {"claude-sonnet-5-6"}
    assert route.friend.public()["host_kind"] == "program"
    bench = Bench({}, Meter("t", 9))
    assert evalkit.about(route, Progress("t", {}, home=tmp_path), bench)["self_graded"] is True
    with pytest.raises(SetupError, match="not a model of the claude program"):
        route_of("--self-graded", "--grader-model", "gemini-3.8-flash")


@pytest.mark.parametrize("code", ["usage_limit", "signed_out", "no_program"])
def test_a_claude_plan_at_its_limit_stops_the_run_and_the_case_is_not_kept(tmp_path, code):
    class Refuses:
        def ask_json(self, *args, **kwargs):
            raise ModelError("no", code)

    bench, progress = Bench({"friend": Refuses()}, Meter("t", 9)), Progress("t", {}, home=tmp_path)

    def work(key, item):
        return bench.attempt(lambda m: m.ask_json(), ["friend"]).value, True

    with pytest.raises(StopRun, match=code):
        evalkit.run_all({"a": 1}, work, progress, parallel=1)
    assert progress.done == {}


@pytest.mark.parametrize("script", [leak_eval, persona_eval])
def test_a_dry_run_sends_nothing_and_ends_in_one_json_line(script, capsys, tmp_path):
    assert script.main(["--lessons", str(LESSONS), "--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["sent"] == 0 and plan["cap"] >= plan["calls_expected"] > 0
    assert not (tmp_path / "evals").exists()


def test_the_rubric_changes_its_name_with_its_words():
    assert evalkit.rubric_version("help_v4", "a") != evalkit.rubric_version("help_v4", "b")
    assert leak_eval.rubric().startswith("help_v5-") and persona_eval.rubric().startswith("persona_v2-")


# --- one batch -------------------------------------------------------------------------------------------------------


def test_a_batch_is_sent_once_and_its_answers_are_read_by_id(tmp_path):
    from ducklet.llm import Model

    class Service:
        settings = type("S", (), {"llm": "gemini", "gemini_key": staticmethod(lambda: "made-up")})()

    model = Model.__new__(Model)
    model.name = "gemini-x"
    asks = [graders.Ask("a", "s", "u"), graders.Ask("b", "s", "u")]

    class Batch:
        sent = 0

        def submit(self, name, asks):
            Batch.sent += 1
            return "batches/1"

        def result(self, name):
            return {"a": graders.Reply({"tells": True})}

    b = Bench({"grader": model}, Meter("t", 99))
    for _ in range(2):
        got = graders.as_batch(Service(), b, asks, Progress("t", {}, home=tmp_path), batch=Batch())
    assert Batch.sent == 1 and got["a"].data == {"tells": True} and got["b"].error == "bad_answer"


def test_a_batch_that_ended_without_answers_is_sent_again_by_the_next_start(tmp_path):
    from ducklet.llm import Model

    class Service:
        settings = type("S", (), {"llm": "gemini", "gemini_key": staticmethod(lambda: "made-up")})()

    model = Model.__new__(Model)
    model.name = "gemini-x"
    sent, asks = [], [graders.Ask("a", "s", "u"), graders.Ask("b", "s", "u")]
    expired = {"done": True, "metadata": {"state": "BATCH_STATE_EXPIRED"}}
    pending = {"metadata": {"state": "BATCH_STATE_PENDING"}}
    answers = {"response": {"inlinedResponses": {"inlinedResponses": [{"metadata": {"key": "a"}}]}}, "done": True}

    class Batch(graders.GeminiBatch):
        def _call(self, path, body=None):
            if body is not None:
                sent.append(path)
                return {"name": f"batches/{len(sent)}"}
            return replies.pop(0)

    model.body = lambda *a: {}

    def start(cap=99):
        b = Bench({"grader": model}, Meter("t", cap))
        batch = Batch("made-up", model)
        try:
            return graders.as_batch(Service(), b, asks, Progress("t", {}, home=tmp_path), batch=batch, every=0)
        finally:
            spent.append(b.meter.calls)

    spent: list[int] = []
    replies = [pending, expired, answers, answers]
    with pytest.raises(StopRun, match="EXPIRED"):
        start()
    assert start()["a"].error == "busy" and len(sent) == 2  # sent again
    start()
    assert len(sent) == 3 and spent == [2, 4, 6]  # a batch with unanswered questions is not read a second time


def test_a_batch_over_the_cap_is_neither_counted_nor_sent(tmp_path):
    meter = Meter("t", 3)
    meter.take_all("m", 2)
    with pytest.raises(StopRun, match="--max-calls"):
        meter.take_all("m", 2)
    assert meter.calls == 2 and Meter("t", 9).calls == 2


# --- the stored reports ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name,script", [("leak", leak_eval), ("persona", persona_eval)])
def test_every_total_of_a_stored_report_follows_from_its_rows(name, script):
    report = json.loads((ROOT / "results" / f"{name}-report.json").read_text(encoding="utf-8"))
    totals = script.summary(report["rows"])
    known = [k for k in totals if k in report]
    assert known and all(report[k] == totals[k] for k in known)
    if report.get("format", 1) >= 2:
        assert set(totals) <= set(report)


def test_a_refusal_is_no_waiting_time():
    import latency_check
    from pagekit import Answer

    def answer(status, data):
        got = Answer.__new__(Answer)
        got.__dict__.update(status=status, data=data, first=1.0, whole=2.0)
        return got

    assert latency_check.sample(answer(200, {"text": "x", "code": {"lines": []}}))["note"] == ""
    for refused in (
        answer(200, {"fixed": True, "trouble": "The limit is reached."}),
        answer(429, {"code": "usage_limit"}),
    ):
        with pytest.raises(StopRun, match="no longer answers"):
            latency_check.sample(refused)


# --- the first look, and the count of sums ---------------------------------------------------------------------------


@pytest.mark.parametrize("name, print_", [("unseen-faults", "b97e1dd4a32d"), ("unseen-faults-2", "f006483f9e4b")])
def test_the_unseen_mistakes_are_the_ones_that_were_frozen(name, print_):
    """Whoever changes a file has a new set, and has to measure again."""
    sets = first_look_eval.SETS
    assert evalkit.digest((sets / f"{name}.json").read_text(encoding="utf-8")) == print_
    kinds = [
        fault["name"] for file in sorted(sets.glob("*faults*.json")) for fault in json.loads(file.read_text("utf-8"))
    ]
    assert len(kinds) == len(set(kinds)) == 14 + 16 + 18


def test_what_makes_a_first_and_a_second_answer_good():
    row = {"names_line": True, "repair": False, "finished": False, "right": True, "next": True}
    good = first_look_eval.good
    assert good("first", row) is True and good("second", row) is False
    assert good("first", row | {"repair": True}) is False and good("second", row | {"repair": True}) is True
    assert good("second", row | {"repair": True, "finished": True}) is False
    assert good("first", row | {"names_line": False}) is False and good("first", row | {"next": None}) is None


@pytest.mark.parametrize(
    "does, gives, about, right",
    [
        ("29 // 4", "7", False, True),
        ("29 // 4", "6", False, False),
        ("10 / 3", "3.33", True, True),
        ("10 / 3", "3.5", True, False),
        ("-7 // 2", "-4", False, True),
        ("472 / 10", "47.2", False, True),
        ("n + 1", "3", False, None),
        ("1 / 0", "0", False, None),
        ("2 ** 99999999", "0", False, None),
    ],
)
def test_the_count_works_a_sum_out_by_itself(does, gives, about, right):
    assert sums_eval.verdict({"does": does, "gives": gives, "about": about}) is right


def test_the_count_reads_what_was_said_and_no_refused_draft():
    rows = [{"first": {"line": "a", "held": [{"line": "no"}]}, "before": "b", "plain": {"line": "no"}}]
    assert list(sums_eval.lines_in(rows)) == ["a", "b"]
