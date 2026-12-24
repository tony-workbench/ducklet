"""Acting a plan out: the friend turns the learner's plan into a program word for word (actout.py), code runs it on every
test, and what happened becomes the friend's words. One model call writes the program, another may say what happened;
nothing here reads or changes an attempt, so it can run without holding one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from . import actout, codetests, tracer, writing
from .problem import _rounded, problem_of, solution_of, starter_of, tests_of

if TYPE_CHECKING:
    from .lessons import Lesson
    from .llm import AnyModel
    from .state import Held

VALUES_SHOWN = 8  # of one variable, on the page
GOT_CHARS = 80

NO_SERVICE = "I can't act it out without an AI service, so let's write it in Python."
WHOLE_PROGRAM = (
    "This one is a whole program, not a function, so there's nothing for me to act out. Let's write it in Python."
)


@dataclass(frozen=True)
class Acted:
    """What came of a plan. `skipped` when it could not be acted out at all, and Write opens anyway."""

    said: str
    act: dict | None = None
    results: list[dict] = field(default_factory=list)
    code: str = ""
    held: list[Held] = field(default_factory=list)
    skipped: bool = False

    @property
    def works(self) -> bool:
        return bool(self.results) and all(r["passed"] for r in self.results)


def frame_of(lesson: Lesson) -> str:
    """The function the plan is written into: its def line with an empty body, or "" for a whole program."""
    first = starter_of(lesson) or (solution_of(lesson).splitlines() or [""])[0]
    frame = first + "\n    pass"
    return frame if actout.signature(frame)[0] else ""


def act_plan(model: AnyModel | None, judge: AnyModel | None, lesson: Lesson, friend: dict, words: str) -> Acted:
    who = friend.get("key", "")
    empty = writing.voiced(who, "plan_empty", writing.PLAN_EMPTY)
    if model is None:
        return Acted(NO_SERVICE if words else empty, skipped=True)
    frame = frame_of(lesson)
    if not frame:
        return Acted(WHOLE_PROGRAM if words else empty, skipped=True)
    mine = actout.their_version(model, frame, [words])
    if not mine:
        return Acted(empty)
    tests = tests_of(lesson)
    results = codetests.check(mine["code"], tests)
    failing = next((t for t, r in zip(tests, results) if not r["passed"]), tests[0] if tests else {})
    ran = next((r for t, r in zip(tests, results) if t is failing), {})
    act = _compare(lesson, mine, failing, ran)
    said = writing.plan_line(act, failing, results, who)
    held: list[Held] = []
    if not (results and all(r["passed"] for r in results)):  # in the friend's plain words rather than Python's
        seen = writing.plan_seen(
            model,
            friend,
            lesson.title,
            problem_of(lesson),
            solution_of(lesson),
            words,
            mine["code"],
            _happened(act),
            judge,
            held,
        )
        said = seen or said
    return Acted(said, act, results, mine["code"], held)


def _happened(act: dict) -> str:
    error = act["yours"]["error"]
    came = f"stopped with {error}" if error else f"gave {_rounded(act['got'])}"
    return f"with {act['call']} it should give {act['expect']}; following the plan it {came}"


def _compare(lesson: Lesson, mine: dict, test: dict, ran: dict) -> dict:
    """The plan's run next to the solution's on one test, for the page."""
    solution, call, stdin = solution_of(lesson), test.get("call", ""), test.get("stdin", "")
    real = actout.history(tracer.trace(solution, call, stdin))
    yours = actout.history(tracer.trace(mine["code"], call, stdin))
    split = actout.compare(real, yours, actout.signature(solution)[1])
    if yours["error"]:
        split = {"kind": "error", "name": _never_set(real, yours, mine["code"]), "at": 0}
    return {
        "call": actout._shown_call(call),
        "expect": " ".join(test.get("expect", "").split()),
        "got": " ".join(str(ran.get("got") or "").split())[:GOT_CHARS] or "nothing",
        "yours": _short(yours),
        "split": split,
        "said": mine["said"],
        "real": _short(_upto(real, split)),
        "blame": actout.blame(mine["code"], mine["said"], split, yours["line"]),
    }


def _never_set(real: dict, yours: dict, code: str) -> str:
    """The variable an error is about, when there is one."""
    error = yours["error"]
    named = next((n for n in actout.missing(real, yours) if re.search(rf"\b{re.escape(n)}\b", error)), "")
    return named or next((m for m in re.findall(r"'(\w+)'", error) if m in code), "")


def _short(h: dict, most: int = VALUES_SHOWN) -> dict:
    """A run's histories cut to `most` values each, the cut marked with an ellipsis, for the page."""
    return h | {"vars": {k: v[:most] + (["\u2026"] if len(v) > most else []) for k, v in h["vars"].items()}}


def _upto(real: dict, split: dict | None) -> dict:
    """What the real run shows next to the learner's: only up to the value where they part, so it points at the
    spot without playing out the whole answer. All of it when the plan works."""
    if not split:
        return real
    name, at = split.get("name"), split.get("at", 0)
    return {
        "vars": {name: real["vars"][name][: at + 1]} if name in real["vars"] else {},
        "ret": None,
        "out": "",
        "error": "",
        "line": None,
    }


def probe_of(plan_code: str, code: str, tests: list[dict], results: list[dict]) -> dict | None:
    """Predict, then run. When the plan works (it was acted out and passed every test) but the code fails a test
    without an error, the code does not do what the plan says: often a line of Python does something the learner
    does not expect. Code runs both on the failing test and finds the first value where they part; the learner is
    asked to predict it before seeing it. None when no value parts, or something stopped with an error."""
    failing, ran = next(((t, r) for t, r in zip(tests, results) if not r["passed"]), (None, {}))
    if failing is None or ran.get("error"):
        return None
    call, stdin = failing.get("call", ""), failing.get("stdin", "")
    plan, yours = (actout.history(tracer.trace(c, call, stdin)) for c in (plan_code, code))
    if yours["error"] or plan["error"]:
        return None
    split = actout.compare(plan, yours, actout.signature(code)[1])
    if not split or split.get("kind") != "value":
        return None
    name, at = split["name"], split["at"]
    a, b = plan["vars"].get(name) or [], yours["vars"].get(name) or []
    if at >= len(a) or at >= len(b):
        return None
    nth = writing.ORDINAL[at - 1] if 0 < at <= len(writing.ORDINAL) else f"{at}th"
    return {
        "call": actout._shown_call(call),
        "name": name,
        "at": at,
        "nth": nth,
        "real": _rounded(b[at]),
        "plan": _rounded(a[at]),
        "code": code,
    }
