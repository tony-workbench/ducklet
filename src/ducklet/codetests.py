"""The tests a learner's program must pass before they explain it, made once from the lesson's own solution.

The model only proposes inputs: a few lines that call the program and print what comes out. Each is run on the
lesson's solution, and what the solution prints becomes the expected output, so a test can never be wrong
about the problem it belongs to. An input that hangs, raises, or prints nothing is dropped.

`check(code, tests)` runs a learner's program on the same inputs and compares what it prints, line by line,
with spaces at the ends of lines ignored. Code decides; no model is asked.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .coderun import plain, run_python
from .prompting import DATA_RULE, lesson_text, register

if TYPE_CHECKING:
    from .llm import AnyModel

MIN_TESTS, MAX_TESTS = 2, 6

TESTS_SYSTEM = register(
    "tests",
    """You write the tests for a programming exercise. You get the problem and a correct solution. Write 3 to 5 tests that together show whether a student's own program solves the problem: one ordinary case, one or two edge cases (an empty list, zero, one item, a tie), and one larger case.

Each test is Python lines put after the student's program that call it and print what comes out, or, for a program that reads input, the lines typed in. For a program that only runs and prints, with no function to call and nothing typed in, give one test with empty "call" and "stdin". Call only what the problem asks the student to write, by the names the problem uses. When the program uses a class or function the course defines elsewhere (such as a Link class for linked lists), the test first defines a small working version of it. A test must finish at once and must not read files or use the network.

Also give "starter": the first line or lines the student starts from, such as the `def` line with its parameters, or "" when the program starts from nothing.

Answer with one JSON object: {"starter": "...", "tests": [{"name": "2-5 plain words", "call": "Python lines", "stdin": "typed lines, or empty"}]}"""
    + DATA_RULE,
)


def _lines(text: str) -> list[str]:
    return [line.rstrip() for line in text.replace("\r\n", "\n").strip("\n").splitlines()]


def _tests_problem(data: dict) -> str:
    rows = data.get("tests")
    if not isinstance(rows, list) or not rows:
        return '"tests" must be a list of 3 to 5 tests'
    if not all(isinstance(row, dict) and isinstance(row.get("call", ""), str) for row in rows):
        return 'every test must be an object with "name", "call" and "stdin" as text'
    return ""


def make_tests(model: AnyModel, title: str, problem: str, code: str) -> dict:
    """{"starter": str, "tests": [{"name", "call", "stdin", "expect"}]} for a Python solution."""
    about = f"# {title}\n{problem.strip()}"
    user = f"The problem:\n{lesson_text(about)}\n\nA correct solution:\n{lesson_text(code)}"
    data = model.ask_json("tests", TESTS_SYSTEM, user, max_tokens=4000, check=_tests_problem) or {}
    tests = _that_run(data.get("tests") or [], code)
    return {"starter": _starter(str(data.get("starter") or "").strip("\n"), code), "tests": tests}


def _that_run(rows: list, code: str) -> list[dict]:
    """The proposed tests that run on the solution, with what it prints as the expected output."""
    tests: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        call, stdin = str(row.get("call") or "").strip(), str(row.get("stdin") or "")
        if not call and not stdin and any(not t["call"] and not t["stdin"] for t in tests):
            continue  # a program that runs on its own is tested once as it is
        if not plain(call):
            continue
        ran = run_python(code, call, stdin)
        if not ran["ok"] or not ran["out"].strip() or ran["out"].endswith("(output cut)"):
            continue
        name = " ".join(str(row.get("name") or "").split())[:40] or f"test {len(tests) + 1}"
        tests.append({"name": name, "call": call, "stdin": stdin, "expect": ran["out"]})
        if len(tests) == MAX_TESTS:
            break
    return tests


def _starter(starter: str, code: str) -> str:
    if starter and not all(
        line.strip() in {c.strip() for c in code.splitlines()} for line in starter.splitlines() if line.strip()
    ):
        starter = ""  # a starter must be lines of the solution, so it gives nothing away the problem does not
    if not starter:
        first = next(
            (line for line in code.splitlines() if line.strip() and not line.lstrip().startswith(("#", "@"))), ""
        )
        starter = first.rstrip() if re.match(r"def\s", first) else ""  # only when the program opens with its function
    return starter


def check(code: str, tests: list[dict]) -> list[dict]:
    """Each test with what the learner's program printed and whether it matches."""
    out = []
    for t in tests:
        ran = run_python(code, t.get("call", ""), t.get("stdin", ""))
        got = ran["out"] if ran["ok"] else (ran["out"] + ("\n" if ran["out"] else "") + ran["error"]).strip()
        out.append(
            {
                "name": t["name"],
                "call": t.get("call", ""),
                "stdin": t.get("stdin", ""),
                "expect": t["expect"],
                "got": got,
                "error": ran["error"],
                "passed": ran["ok"] and _lines(ran["out"]) == _lines(t["expect"]),
            }
        )
    return out
