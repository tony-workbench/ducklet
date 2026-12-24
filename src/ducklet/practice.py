"""What the learner's attempts add up to: the skill map, the practice problems that are due, and how many of them were
solved on their own later. Worked out from the attempts each time; nothing is stored."""

from __future__ import annotations

import time
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from . import skills
from .problem import solution_of
from .twins import DUE_DAYS, PRACTICE, practice_of

if TYPE_CHECKING:
    from .lessons import Lesson
    from .state import Attempt


DAY_AFTER = 1  # practice problems after this one in the order come back days later


def _latest(attempts: list[Attempt]) -> dict[str, Attempt]:
    """The last attempt at each lesson, by its id ("set/id"). `attempts` are oldest first."""
    return {att["lesson"]: att for att in attempts}


def _latest_passed(attempts: list[Attempt]) -> dict[str, Attempt]:
    """The last attempt at each lesson that passed: one begun afresh changes nothing until it passes too."""
    return _latest([att for att in attempts if _passed(att)])


def skill_map(attempts: list[Attempt], lessons: dict[str, Lesson], proven: list[Lesson] | None = None) -> list[dict]:
    """Per skill, how the learner did across every problem that uses it: tests passed, predictions right.
    `lessons` maps "set/id" to the lesson. Problems never started do not count. `proven` are the practice lessons
    solved on the learner's own two or seven days after their problem (due_practice "came", order > 1): each skill
    they use gets a "proven" count, and the skill map lights up only those skills."""
    rows: dict[str, dict[str, Any]] = {
        key: {"skill": key, "name": name, "problems": 0, "tests": [0, 0], "predictions": [0, 0], "proven": 0}
        for key, name in skills.SKILLS
    }
    for lesson in proven or []:
        for key in skills.skills_of(solution_of(lesson)):
            rows[key]["proven"] += 1
    for lesson_id, att in _latest(attempts).items():
        lesson = lessons.get(lesson_id)
        if not lesson:
            continue
        results, guesses = att.get("results") or [], att.get("predictions") or []
        for key in skills.skills_of(solution_of(lesson)):
            row = rows[key]
            row["problems"] += 1
            row["tests"][0] += sum(r["passed"] for r in results)
            row["tests"][1] += len(results)
            row["predictions"][0] += sum(p["mark"] == "right" for p in guesses)
            row["predictions"][1] += sum(p["mark"] != "guess" for p in guesses)
    return [r for r in rows.values() if r["problems"] or r["proven"]]


def _passed(att: Attempt | None) -> bool:
    """Solved at least once: every test passed on some run, even if a later edit broke it again."""
    if att is None:
        return False
    results = att.get("results")
    return bool(att.get("passed_at")) or bool(results) and all(r["passed"] for r in results or [])


def _on_their_own(att: Attempt | None) -> bool:
    """Solved without having been shown an answer."""
    return att is not None and _passed(att) and not att.get("shown")


def _owes(att: Attempt, finished: list[bool], explained: set[str]) -> list[str]:
    """What is left before a problem whose answer was shown counts as solved: "explain" and/or "practice"."""
    if not att.get("shown"):
        return []
    left = [] if att.get("session") in explained else ["explain"]
    return left + (["practice"] if finished and not any(finished) else [])


def due_practice(
    attempts: list[Attempt], lessons: list[Lesson], today: date | None = None, explained: set[str] | None = None
) -> dict:
    """The practice problems (twins.py) a learner owes, worked out from their attempts.

    A problem passed on day D brings back its practice problems on D + 0, D + 2 and D + 7 (twins.DUE_DAYS). One is
    done when the latest attempt that passes every test was not shown an answer. A problem where the learner was
    shown an answer (`shown`) is **owed** until they have explained that code (its explain session is finished: its
    id is in `explained`) and done one of its practice problems; only then it counts as solved.
    Returns {"due": practice problems to do now, oldest first, "next": the next one coming up or None,
    "owed": ids of problems still owed, "owes": {id: what is left, "explain" and/or "practice"}, "came": every
    practice problem whose day has come, with "done"; the Results page counts these}. Without practice
    problems, explaining is all a shown problem owes."""
    today, latest = today or date.today(), _latest_passed(attempts)
    by_id = {f"{l.set}/{l.id}": l for l in lessons}
    due: list[dict] = []
    coming: list[dict] = []
    came: list[dict] = []
    owes: dict[str, list[str]] = {}
    for source, att in latest.items():
        lesson = by_id.get(source)
        if lesson is None or lesson.set == PRACTICE:
            continue
        practice = practice_of(lessons, source)[: len(DUE_DAYS)]
        finished = [_on_their_own(latest.get(f"{p.set}/{p.id}")) for p in practice]
        left = _owes(att, finished, explained or set())
        if left:
            owes[source] = left
        day = date.fromtimestamp(att.get("passed_at") or att.get("created") or time.time())
        for n, (p, done) in enumerate(zip(practice, finished)):
            on = day + timedelta(days=DUE_DAYS[n])
            row = {"lesson": f"{p.set}/{p.id}", "title": p.title, "source_title": lesson.title, "order": n + 1}
            row["on"] = on.isoformat()
            if on <= today:
                came.append(row | {"done": done})
            if not done:
                required = "practice" in left and n == 0
                (due if on <= today else coming).append(row | {"source": source, "required": required})
    due.sort(key=lambda r: (not r["required"], r["on"], r["source"], r["order"]))
    coming.sort(key=lambda r: r["on"])
    came.sort(key=lambda r: (r["on"], r["source_title"], r["order"]))
    return {"due": due, "next": coming[0] if coming else None, "owed": sorted(owes), "owes": owes, "came": came}


def learned_later(practice: dict) -> dict:
    """The Results page's main measure, from due_practice: of the practice problems whose day has come, how many
    the learner solved on their own, right after the problem (day 0) and later (days 2 and 7). Solving it again
    days later, with no answer shown, is the sign it was learned, not just done once."""
    came = practice.get("came") or []

    def count(rows: list[dict]) -> list[int]:
        return [sum(r["done"] for r in rows), len(rows)]

    return {
        "later": count([r for r in came if r["order"] > DAY_AFTER]),
        "right_after": count([r for r in came if r["order"] == DAY_AFTER]),
        "rows": came,
    }
