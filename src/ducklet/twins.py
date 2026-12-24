"""Twins of a problem: the same idea on a different surface, made once from the problem's own solution.

A novice who is missing an idea learns it best from a complete worked example of the same structure, read with its
steps named, and then by doing a problem of that structure on their own (worked examples and subgoal labels:
Sweller and Cooper 1985; Morrison, Margulieux and Guzdial 2015). Whether they learned it shows later, on a problem
they have not seen, done without help. So each problem gets:

  example:   a worked example: a different problem with the same structure, its full program, each part named
             ("Start the count", "Look at each item"...), and one call with what it prints. The friend shows it
             at plan level 3, when the learner is stuck because an idea is missing (coding.py).
  practice:  three new problems of the same structure, each a lesson of its own in the hidden set `practice`, with
             tests made from its own solution (codetests.make_tests). The first comes right after the problem, or
             is required when the learner was shown the solution; the other two come back two and seven days
             later (coding.due_practice).

The model only proposes; code keeps what runs: the example must print what it says, and each practice solution
must pass tests made from it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import codetests
from .coderun import plain, run_python
from .files import write_bytes, write_json
from .lessons import rubric_of
from .prompting import DATA_RULE, lesson_text, register

if TYPE_CHECKING:
    from .llm import AnyModel

PRACTICE = "practice"  # the set the practice problems live in: never listed on the Problems page
DUE_DAYS = (0, 2, 7)  # when each practice problem comes up after the problem was passed

TWINS_SYSTEM = register(
    "twins",
    """You help a beginner learn one programming idea for good. You get a homework problem and its solution. Write problems with the same structure (the same pattern of loop, accumulator, condition, data structure or recursion) on a different everyday surface, with other names and values, so that understanding one transfers to the others but copying does not.

1. "example": a worked example to study. A short problem, a complete Python solution (one function, plain beginner style, no comments), "steps": the solution's parts in order, each a 2-5 word label naming what that part does in general terms, without a name or a value from the program, with the 1-based line range of the solution it covers (the def line is line 1 and belongs to no step), and "call": one line that calls the function on small values and prints the result.
2. "practice": three new problems of the same structure, each with "title" (2-5 words), "problem" (2-3 plain sentences that name the function and its parameters and give one example call with its result, the way the homework does) and "solution" (a complete Python function in the same beginner style). Make them different from the example and from each other; the third may add one small twist.

Answer with one JSON object: {"example": {"problem": "...", "code": "...", "steps": [{"label": "...", "lines": [2, 3]}], "call": "..."}, "practice": [{"title": "...", "problem": "...", "solution": "..."}]}"""
    + DATA_RULE,
)


def _twins_problem(data: dict) -> str:
    example, practice = data.get("example"), data.get("practice")
    if not isinstance(example, dict) or not all(isinstance(example.get(k), str) for k in ("problem", "code", "call")):
        return '"example" must be an object with "problem", "code" and "call" as text, and "steps"'
    if not isinstance(practice, list) or not practice:
        return '"practice" must be a list of three problems'
    if not all(isinstance(p, dict) and all(isinstance(p.get(k), str) for k in PRACTICE_TEXT) for p in practice):
        return 'every practice problem must have "title", "problem" and "solution" as text'
    return ""


PRACTICE_TEXT = ("title", "problem", "solution")


def make_twins(model: AnyModel, title: str, problem: str, solution: str) -> dict:
    """{"example": {...} or None, "practice": [{"title", "problem", "solution", "starter", "tests"}]}: only what ran."""
    about = f"# {title}\n{problem.strip()}"
    user = f"The problem:\n{lesson_text(about)}\n\nThe solution:\n{lesson_text(solution)}"
    data = model.ask_json("twins", TWINS_SYSTEM, user, max_tokens=6000, check=_twins_problem) or {}
    return {
        "example": _example(data.get("example")),
        "practice": [p for p in (_practice(model, row) for row in data.get("practice") or []) if p],
    }


def _example(row: Any) -> dict | None:
    if not isinstance(row, dict):
        return None
    code, call = str(row.get("code") or "").strip("\n"), str(row.get("call") or "").strip()
    problem = " ".join(str(row.get("problem") or "").split())
    if not code or not call or not problem or not plain(code) or not plain(call):
        return None
    ran = run_python(code, call)
    if not ran["ok"] or not ran["out"].strip():
        return None
    n = len(code.splitlines())
    steps = []
    for s in row.get("steps") or []:
        try:
            a, b = (int(x) for x in s["lines"])
        except (KeyError, TypeError, ValueError):
            continue
        label = " ".join(str(s.get("label") or "").split())[:60]
        if label and 1 <= a <= b <= n:
            steps.append({"label": label, "lines": [a, b]})
    return {"problem": problem, "code": code, "steps": steps, "call": call, "output": ran["out"].strip()}


def _practice(model: AnyModel, row: Any) -> dict | None:
    if not isinstance(row, dict):
        return None
    title = " ".join(str(row.get("title") or "").split())[:60]
    problem, solution = str(row.get("problem") or "").strip(), str(row.get("solution") or "").strip("\n")
    if not title or not problem or not solution.lstrip().startswith("def ") or not plain(solution):
        return None
    made = codetests.make_tests(model, title, problem, solution)
    if len(made["tests"]) < codetests.MIN_TESTS:
        return None
    return {
        "title": title,
        "problem": problem,
        "solution": solution,
        "starter": made["starter"],
        "tests": made["tests"],
    }


def slug_of(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "problem"


def write_practice(lessons_dir: Path, source: str, practice: list[dict]) -> list[Path]:
    """Each practice problem as a lesson in the hidden `practice` set, tied to its source problem ("set/id").
    Returns the lesson files, whose points are still to be written (prep) when a model is at hand."""
    folder = Path(lessons_dir) / PRACTICE
    base = slug_of(source.split("/")[-1])
    out = []
    for n, p in enumerate(practice, 1):
        path = folder / f"{base}-{n}.md"
        text = (
            f"# {p['title']}\n\n## The problem\n\n{p['problem']}\n\n## Your code\n\n```python\n{p['solution']}\n```\n"
        )
        write_bytes(path, text.encode("utf-8"))
        rubric = path.with_suffix(".rubric.json")
        old = json.loads(rubric.read_text(encoding="utf-8")) if rubric.exists() else {}
        mine = {"lesson": path.stem, "title": p["title"], "starter": p["starter"], "tests": p["tests"]}
        write_json(rubric, old | mine | {"twin_of": source, "order": n})
        out.append(path)
    return out


def practice_of(lessons: list, source: str) -> list:
    """The practice lessons of one problem, in order."""
    rows = [
        (int(rubric_of(l).get("order") or 0), l)
        for l in lessons
        if l.set == PRACTICE and rubric_of(l).get("twin_of") == source
    ]
    return [l for _, l in sorted(rows, key=lambda r: r[0])]
