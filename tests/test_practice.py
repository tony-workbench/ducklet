"""Practice problems come back 0, 2 and 7 days after a problem is passed, and a problem where an answer was shown
counts only once one of them is done on the learner's own (coding.due_practice, twins.py)."""

from datetime import date, datetime
from pathlib import Path

from ducklet.coding import due_practice
from ducklet.lessons import list_lessons

# only the sets that come with Ducklet: a set of the developer's own must not change a result
LESSONS = [l for l in list_lessons(Path(__file__).resolve().parents[1] / "lessons") if l.set in ("samples", "practice")]
PASS = [{"name": "t", "passed": True}]
DAY = datetime(2026, 12, 1, 9).timestamp()


def attempt(lesson, results=PASS, **more):
    solved = {"passed_at": DAY} if all(r["passed"] for r in results) else {}
    return {"lesson": lesson, "code": "", "results": results, "created": DAY, **solved, **more}


def test_the_practice_problems_come_back_on_day_0_2_and_7():
    tried = [attempt("samples/06-word-counts")]
    first = due_practice(tried, LESSONS, date(2026, 12, 1))
    assert [p["lesson"] for p in first["due"]] == ["practice/06-word-counts-1"]
    assert first["next"]["lesson"] == "practice/06-word-counts-2" and first["next"]["on"] == "2026-12-03"
    assert not first["owed"] and not first["due"][0]["required"]
    later = due_practice(tried + [attempt("practice/06-word-counts-1")], LESSONS, date(2026, 12, 8))
    assert [p["lesson"] for p in later["due"]] == ["practice/06-word-counts-2", "practice/06-word-counts-3"]
    assert later["next"] is None


def test_nothing_is_due_before_the_problem_passes():
    tried = [attempt("samples/06-word-counts", results=[{"name": "t", "passed": False}])]
    assert due_practice(tried, LESSONS, date(2026, 12, 9)) == {
        "due": [],
        "next": None,
        "owed": [],
        "owes": {},
        "came": [],
    }


def test_a_shown_answer_is_owed_until_it_is_explained_and_a_practice_problem_is_done_without_one():
    tried = [attempt("samples/04-digit-sum", shown="code", session="s-000000000001")]
    owed = due_practice(tried, LESSONS, date(2026, 12, 1))
    assert owed["owes"] == {"samples/04-digit-sum": ["explain", "practice"]} and owed["due"][0]["required"]
    helped = tried + [attempt("practice/04-digit-sum-1", shown="plan")]  # shown again on the practice: not yet
    assert due_practice(helped, LESSONS, date(2026, 12, 1))["owes"]["samples/04-digit-sum"] == ["explain", "practice"]
    alone = tried + [attempt("practice/04-digit-sum-1")]
    practised = due_practice(alone, LESSONS, date(2026, 12, 1))
    assert practised["owes"] == {"samples/04-digit-sum": ["explain"]} and practised["due"] == []
    after = due_practice(alone, LESSONS, date(2026, 12, 1), explained={"s-000000000001"})
    assert after["owed"] == [] and after["owes"] == {}


def test_solved_again_later_is_counted_apart_from_right_after():
    from ducklet.coding import learned_later

    tried = [
        attempt("samples/06-word-counts"),
        attempt("practice/06-word-counts-1"),
        attempt("practice/06-word-counts-2"),
        attempt("practice/06-word-counts-3", results=[{"name": "t", "passed": False}]),
    ]
    seen = learned_later(due_practice(tried, LESSONS, date(2026, 12, 8)))
    assert seen["right_after"] == [1, 1] and seen["later"] == [1, 2]
    assert [r["done"] for r in seen["rows"]] == [True, True, False]
    assert learned_later(due_practice(tried, LESSONS, date(2026, 12, 2)))["later"] == [0, 0]  # day 2 has not come


def test_the_home_page_counts_an_owed_problem_only_after_its_practice(settings):
    import shutil

    from ducklet import session
    from ducklet.app import App
    from ducklet.lessons import find_lesson

    shutil.copytree(Path(__file__).resolve().parents[1] / "lessons", settings.lessons_dir, dirs_exist_ok=True)
    app = App(settings)
    coding = app.coding()
    for lesson, shown in (("samples/04-digit-sum", "code"), ("samples/06-word-counts", None)):
        att = attempt(
            lesson, id=f"c-{abs(hash(lesson)) % 16**12:012x}", friend="mia", shown=shown, session="s-0000000000ab"
        )
        coding.save(att)
    _, body = app.lessons()
    assert "samples/06-word-counts" in body["passed"] and "samples/04-digit-sum" not in body["passed"]
    assert body["practice"]["owed"] == ["samples/04-digit-sum"]
    assert body["practice"]["due"][0]["lesson"] == "practice/04-digit-sum-1"  # the required one leads
    done = attempt("practice/04-digit-sum-1", id="c-0000000000aa", friend="mia")
    coding.save(done)
    _, body = app.lessons()
    assert body["practice"]["owes"] == {"samples/04-digit-sum": ["explain"]}  # practised, not yet explained
    explained = session.new_state(find_lesson(settings.lessons_dir, "samples/04-digit-sum"), "mia")
    app.store.save_session({**explained, "id": "s-0000000000ab", "lesson": "mine-explained/x", "done": True})
    _, body = app.lessons()
    assert "samples/04-digit-sum" in body["passed"] and body["practice"]["owed"] == []
    later = attempt("practice/06-word-counts-2", id="c-0000000000bb", friend="mia")  # solved again two days on
    coding.save(later)
    _, body = app.lessons()
    lit = {row["skill"] for row in body["skills"] if row["proven"]}
    assert lit and lit <= {row["skill"] for row in body["skills"]} and "dicts" in lit, body["skills"]
    _, results = app.results()
    assert results["learning"]["later"][0] >= 1


def test_the_day_a_problem_first_passes_is_kept(tmp_path):
    from ducklet.coding import Coding, solution_of
    from ducklet.lessons import find_lesson

    lesson = find_lesson(Path(__file__).resolve().parents[1] / "lessons", "samples/04-digit-sum")
    coding = Coding(tmp_path)
    att = coding.start(lesson, "leo")
    coding.run(att, lesson, "def digit_sum(n):\n    return 0")
    assert "passed_at" not in att
    coding.run(att, lesson, solution_of(lesson))
    first = att["passed_at"]
    coding.run(att, lesson, solution_of(lesson))
    assert att["passed_at"] == first


SLASH = """def digit_sum(n):
    total = 0
    while n > 0:
        total += n % 10
        n = n / 10
    return total
"""


def test_a_working_plan_with_code_that_misreads_python_gets_guess_then_see(tmp_path):
    from ducklet.coding import Coding, solution_of
    from ducklet.config import FRIENDS
    from ducklet.lessons import find_lesson

    lesson = find_lesson(Path(__file__).resolve().parents[1] / "lessons", "samples/04-digit-sum")
    coding = Coding(tmp_path)
    att = coding.start(lesson, "leo")
    att.update(
        plan="Start a total at zero. While the number is above zero, add its last digit and cut the last digit off.",
        plan_ok=True,
        _plan_code=solution_of(lesson),
        step="write",
    )
    ran = {"help": None}
    for _ in range(3):  # stuck: the friend steps in at level 1
        ran = coding.run(att, lesson, SLASH, FRIENDS["leo"])
        if ran["help"]:
            break
    assert ran["help"]["step"] == 1, att["results"]
    probe = ran["help"]["probe"]
    assert probe["name"] in ("total", "n") and "probe" in Coding.view(att, lesson)
    assert "real" not in probe and ran["help"]["text"].startswith("Before you touch it")  # Leo's voice; no answer shown
    asked = dict(att["probe"])
    real = asked["real"]
    said = coding.probe_answer(att, lesson, real)
    assert said["mark"] == "right" and said["real"] != said["plan"] and said["real"] in said["said"]
    assert coding.probe_answer(att, lesson, "1")["error"]  # asked once
    att["probe"] = asked  # not answered yet, then the code changes
    coding.run(att, lesson, SLASH.replace("n / 10", "n // 10"), FRIENDS["leo"])
    assert "probe" not in att and Coding.view(att, lesson)["probe"] is None  # the old guess no longer fits


def test_no_guess_then_see_without_a_working_plan(tmp_path):
    from ducklet.coding import Coding
    from ducklet.config import FRIENDS
    from ducklet.lessons import find_lesson

    lesson = find_lesson(Path(__file__).resolve().parents[1] / "lessons", "samples/04-digit-sum")
    coding = Coding(tmp_path)
    att = coding.start(lesson, "leo")
    helps = [coding.run(att, lesson, SLASH, FRIENDS["leo"])["help"] for _ in range(3)]
    assert any(helps) and not any("probe" in (h or {}) for h in helps)


def test_each_plan_sentence_is_matched_to_real_lines_only(tmp_path):
    from ducklet import writing
    from ducklet.coding import Coding

    class Maps:
        calls = 0

        def ask_json(self, kind, system, user, **kwargs):
            Maps.calls += 1
            return {"lines": [[2], [3, 4, 99, 1], []]}  # 99 is no line, 1 is the def line

    coding = Coding(tmp_path, Maps())
    att = {
        "id": "c-000000000001",
        "friend": "leo",
        "code": SLASH,
        "plan": "Start a total at zero.\nAdd each last digit. Then give back the total.",
    }
    assert writing.plan_sentences(att["plan"]) == [
        "Start a total at zero.",
        "Add each last digit.",
        "Then give back the total.",
    ]
    assert coding.match(att)["lines"] == [[2], [3, 4], []]
    coding.match(att)
    assert Maps.calls == 1  # kept for the same code and plan
    assert Coding(tmp_path).match(att)["lines"] is None or Coding(tmp_path).match(att)["lines"] == [[2], [3, 4], []]


def test_explain_asks_why_it_works():
    from ducklet import prep, session

    assert "why it works" in session.CODE_FIXED["hello"] and "walk me through" not in session.CODE_FIXED["hello"]
    assert "Never a point that only says what a line does" in prep.CODE_SYSTEM


def test_a_problem_solved_once_still_brings_its_practice_back_after_a_later_edit_breaks_it():
    broken = [
        attempt("samples/06-word-counts", results=[{"name": "t", "passed": False}], passed_at=DAY)
    ]  # solved before
    later = due_practice(broken, LESSONS, date(2026, 12, 8))
    assert [p["lesson"] for p in later["due"]] == [f"practice/06-word-counts-{n}" for n in (1, 2, 3)]
    assert len(later["came"]) == 3


def test_a_whole_program_with_no_function_opens_write_without_acting_out(tmp_path):
    from ducklet.coding import Coding
    from ducklet.config import FRIENDS
    from ducklet.lessons import find_lesson

    class NoCalls:
        def ask_json(self, *a, **k):
            raise AssertionError("nothing to act out")

    lesson = find_lesson(Path(__file__).resolve().parents[1] / "lessons", "samples/01-greeting")
    coding = Coding(tmp_path, NoCalls())
    att = coding.start(lesson, "mia")
    said = coding.plan(att, lesson, FRIENDS["mia"], "Ask for the name, then print hello and the name.")
    assert said["done"] and att["plan_ok"] and att["step"] == "write"


def test_plan_match_ignores_numbers_that_are_not_lines(tmp_path):
    from ducklet import writing

    class Odd:
        def ask_json(self, *a, **k):
            return {"lines": [[float("nan"), float("inf"), True, 2]]}

    assert writing.match_plan(Odd(), ["Start a total at zero."], SLASH) == [[2]]


def test_an_attempt_begun_afresh_does_not_wipe_what_is_owed(settings):
    import shutil

    from ducklet.app import App

    shown = attempt("samples/04-digit-sum", id="c-000000000001", friend="mia", shown="code", session="s-000000000001")
    fresh = attempt("samples/04-digit-sum", results=[], id="c-000000000002", friend="mia", created=DAY + 60)
    del fresh["passed_at"]
    today = date(2026, 12, 1)
    assert due_practice([shown, fresh], LESSONS, today) == due_practice([shown], LESSONS, today)
    alone = [shown, attempt("practice/04-digit-sum-1"), fresh | {"lesson": "practice/04-digit-sum-1"}]
    assert due_practice(alone, LESSONS, today)["owes"] == {"samples/04-digit-sum": ["explain"]}
    shutil.copytree(Path(__file__).resolve().parents[1] / "lessons", settings.lessons_dir, dirs_exist_ok=True)
    app = App(settings)
    app.coding().save(shown)
    app.coding().save(fresh)
    _, body = app.lessons()
    assert body["practice"]["owed"] == ["samples/04-digit-sum"] and "samples/04-digit-sum" not in body["passed"]
