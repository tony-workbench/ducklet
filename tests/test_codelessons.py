"""Homework pages into problems: only Python that is on the page word for word is used, and nothing is written twice."""

from ducklet import codelessons, prep
from ducklet.config import load_settings
from ducklet.llm import ModelError

PROGRAM = "def total(xs):\n    s = 0\n    for x in xs:\n        s += x\n    return s"
PAGE = f"# Homework\n\nAdd the numbers.\n\n```python\n{PROGRAM}\n```\n"


class FakeModel:
    def __init__(self, *rows):
        self.rows = rows

    def ask_json(self, task, system, user, **kwargs):
        if isinstance(self.rows[0], Exception):
            raise self.rows[0]
        return {"programs": list(self.rows)}


def row(**changed):
    return {"title": "Sum a list", "problem": "Add the numbers.", "language": "python", "code": PROGRAM, **changed}


def test_only_programs_copied_from_the_page_are_kept():
    made_up = row(code=PROGRAM.replace("s += x", "s = s + abs(x)").replace("s = 0", "s = 1"))
    too_short = row(code="def total(xs):\n    return sum(xs)")
    got = codelessons.programs(FakeModel(row(), made_up, too_short, row(title=""), "not a program"), PAGE)
    assert [g["code"] for g in got] == [PROGRAM]


def run(tmp_path, monkeypatch, model, point_writer):
    homework = tmp_path / "lessons" / "mine-homework"
    homework.mkdir(parents=True, exist_ok=True)
    (homework / "week1.md").write_text(PAGE, encoding="utf-8")
    monkeypatch.setattr(codelessons, "make_model", lambda *a, **k: model)
    monkeypatch.setattr(prep, "prep", point_writer)
    said = []
    n = codelessons.make_code_lessons(load_settings(tmp_path, env={}), homework, say=said.append)
    return n, sorted(p.name for p in (tmp_path / "lessons" / "mine-code").glob("*")), said


def test_a_page_becomes_a_problem_once(tmp_path, monkeypatch):
    def points(settings, path):
        path.with_suffix(".rubric.json").write_text("{}", encoding="utf-8")
        return "5 points"

    other = row(title="In C", language="c")
    files = ["week1-sum-a-list.md", "week1-sum-a-list.rubric.json"]
    assert run(tmp_path, monkeypatch, FakeModel(row(), other), points)[:2] == (1, files)
    assert run(tmp_path, monkeypatch, FakeModel(row(), other), points)[:2] == (0, files)  # again: nothing new


def test_a_failure_says_so_and_leaves_no_half_problem(tmp_path, monkeypatch):
    def broken(settings, path):
        raise ModelError("busy")

    n, files, said = run(tmp_path, monkeypatch, FakeModel(row()), broken)
    assert (n, files) == (0, []) and any("busy" in s for s in said)
    n, files, said = run(tmp_path, monkeypatch, FakeModel(ModelError("no answer")), broken)
    assert (n, files) == (0, []) and any("no programs read" in s for s in said)


def test_a_lesson_that_was_there_before_the_run_is_never_removed(tmp_path, monkeypatch):
    def broken(settings, path):
        raise ModelError("busy")

    mine = tmp_path / "lessons" / "mine-code" / "week1-sum-a-list.md"
    mine.parent.mkdir(parents=True)
    mine.write_text("# My own edited lesson", encoding="utf-8")
    n, files, said = run(tmp_path, monkeypatch, FakeModel(row()), broken)
    assert (n, files) == (0, [mine.name]) and mine.read_text(encoding="utf-8") == "# My own edited lesson"
    assert any("kept" in s for s in said)
