"""A problem to write a program for, read from its lesson: the text, the solution, the tests, the starter line, the
worked example, and the test to work out by hand first."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .lessons import rubric_of
from .writing_lines import _call_shown

if TYPE_CHECKING:
    from .lessons import Lesson

BY_HAND = 36  # characters of a call that is still short enough to work out in your head


def problem_of(lesson: Lesson) -> str:
    return next(
        (s.text.strip() for s in lesson.sections if s.heading.strip().lower() in ("the problem", "problem")), ""
    )


def solution_of(lesson: Lesson) -> str:
    return (lesson.code or {}).get("text", "")


def tests_of(lesson: Lesson) -> list[dict]:
    return [t for t in rubric_of(lesson).get("tests") or [] if isinstance(t, dict) and t.get("expect")]


def _rounded(text: str) -> str:
    """Long decimals in a value cut to five significant digits, the way the stage shows them: 524.4444444444446 -> 524.44."""
    return re.sub(r"-?\d+\.\d{5,}", lambda m: f"{float(m.group()):.5g}", text)


def hand_shown(test: dict) -> str:
    """The input of the hand-worked test as the learner reads it: the call, or what is typed in."""
    call = _call_shown(test.get("call", ""))
    return call or (f'typing "{test.get("stdin", "").strip()}"' if test.get("stdin", "").strip() else "")


def hand_test(lesson: Lesson) -> dict:
    """The test to work out by hand first: one whose answer the problem does not already give away (the problem
    often shows its first example with the result), else the first."""
    tests = tests_of(lesson)
    text = " ".join(problem_of(lesson).split())
    fresh = [t for t in tests if t.get("call") and _call_shown(t["call"]) not in text]
    # of those, the richest one still short enough to do in your head (an empty or one-item case teaches little)
    trivial = {"", "0", "1", "[]", "{}", "''", "None", "False", "True"}
    short = [
        t
        for t in fresh
        if len(_call_shown(t["call"])) <= BY_HAND
        and "\n" not in t["call"].strip()
        and t["expect"].strip() not in trivial
    ]
    if short:
        return max(short, key=lambda t: len(_call_shown(t["call"])))
    return (fresh or tests or [{}])[0]


def starter_of(lesson: Lesson) -> str:
    return str(rubric_of(lesson).get("starter") or "")


def example_of(lesson: Lesson) -> dict | None:
    """The problem's worked example (twins.py), or None when it has none."""
    ex = rubric_of(lesson).get("example")
    return ex if isinstance(ex, dict) and ex.get("code") else None


def is_code_lesson(lesson: Lesson) -> bool:
    return bool(solution_of(lesson) and tests_of(lesson))
