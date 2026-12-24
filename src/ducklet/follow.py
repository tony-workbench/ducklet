"""What the learner's program does with one test, line by line, from a real run: for the model that writes a line about
it, for the check of the values that line says, and for the line code writes when no model line may be said.

One run per question, with a time limit of its own. A run that was cut short (a loop without an end, a slow program) still
shows its first rounds, but decides nothing: what it did not get to is not known.
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from . import tracer

SECONDS = 3
STEPS = 3000  # dividing by ten with a single slash goes on for about 1000
KEEP = 32  # runs
AGAIN = 30  # seconds
ROWS = 14  # things that happen, told to the model
CHARS = 60  # of one value


@dataclass(frozen=True)
class Followed:
    rows: list[str] = field(default_factory=list)
    values: dict[str, list[str]] = field(default_factory=dict)  # empty when the run was cut short
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def table(self) -> str:
        more = ["..."] if len(self.rows) > ROWS else []
        return "\n".join([*self.rows[:ROWS], *more])


@dataclass(frozen=True)
class Spot:
    """Where a run goes wrong, when code can tell for certain. `kind`: "start" (the first value of a name is wrong),
    "value" (a later one is, or it does not change when it should) or "error"."""

    kind: str
    line: int
    name: str = ""
    real: str = ""
    need: str = ""


def _short(text: str) -> str:
    return text if len(text) <= CHARS else text[:CHARS] + "\u2026"


_kept: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}  # a run, and until when it counts


def _run(code: str, test: Mapping[str, Any]) -> dict[str, Any]:
    """One run for all the drafts of a turn. One that the time limit cut short may only have met a busy computer, so it
    counts for AGAIN seconds and is then tried anew."""
    what, now = (code, test.get("call") or "", test.get("stdin") or ""), time.monotonic()
    if what in _kept and _kept[what][0] > now:
        return _kept[what][1]
    data = tracer.trace(*what, SECONDS, STEPS)
    cut = data.get("stopped") and not data.get("steps")
    _kept.pop(what, None)
    for old in list(_kept)[: max(0, len(_kept) - KEEP + 1)]:
        _kept.pop(old, None)
    _kept[what] = (time.monotonic() + AGAIN if cut else float("inf"), data)
    return data


def follow(code: str, test: Mapping[str, Any]) -> Followed:
    data = _run(code, test)
    steps, rows = data.get("steps") or [], []
    for a, b in zip(steps, steps[1:]):
        rows += _changes(a, b)
    if data.get("error") and steps and steps[-1]["event"] == "error":
        rows.append(f"line {steps[-1]['line']}: stops with {_short(data['error'])}")
    return Followed(rows, {} if data.get("stopped") else tracer.values(data), data)


def _changes(a: dict, b: dict) -> list[str]:
    """What the line of step `a` did, as far as the next step shows it."""
    out = []
    if len(a["frames"]) == len(b["frames"]) and a["event"] == "line" and a["frames"]:
        before, after = a["frames"][-1]["vars"], b["frames"][-1]["vars"]
        for name, value in after.items():
            new = tracer.render(value, b["heap"])
            old = tracer.render(before[name], a["heap"]) if name in before else None
            if new != old and not new.startswith("<function"):
                out.append(f"line {a['line']}: {name} = {_short(new)}")
    if b["event"] == "return" and len(b["frames"]) > 1 and "ret" in b["frames"][-1]:
        given = _short(tracer.render(b["frames"][-1]["ret"], b["heap"]))
        out.append(f"line {b['line']}: {b['frames'][-1]['name']} gives back {given}")
    return out


def spot(code: str, solution: str, test: Mapping[str, Any], run: Followed) -> Spot | None:
    """The line where the program first does something the solution does not. None when code cannot tell: the two are
    built differently, or what is wrong is a condition or a missing line."""
    stopped = re.search(r"(\w+(?:Error|Exception))\b.*\(line (\d+)\)\s*$", str(test.get("error") or ""), re.S)
    if stopped:
        return Spot("error", int(stopped[2]), real=stopped[1])
    yours, real = _histories(run.data), _histories(_run(solution, test))
    if not yours or set(yours) != set(real):
        return None
    found = [spot for name in yours if (spot := _parts(name, yours[name], real[name], run.data, code))]
    return min(found, key=lambda one: one[0])[1] if found else None


def _histories(data: dict) -> dict[str, list[tuple[str, int]]]:
    """Each name of the first call with its values in order, repeats folded, and the step that first shows each."""
    out: dict[str, list[tuple[str, int]]] = {}
    for n, step in enumerate(data.get("steps") or []):
        if len(step["frames"]) < 2:
            continue
        for name, value in step["frames"][1]["vars"].items():
            shown, seen = tracer.render(value, step["heap"]), out.setdefault(name, [])
            if not seen or seen[-1][0] != shown:
                seen.append((shown, n))
    return out


def _parts(
    name: str, yours: list[tuple[str, int]], real: list[tuple[str, int]], data: dict, code: str
) -> tuple[int, Spot] | None:
    """The step and the spot where a name stops being what it is in the solution."""
    at = next((n for n, (a, b) in enumerate(zip(yours, real)) if a[0] != b[0]), min(len(yours), len(real)))
    if at >= len(real):
        return None
    steps, need = data["steps"], _short(real[at][0])
    setting = re.compile(rf"\s*{re.escape(name)}\s*(?:[-+*/%]|//|\*\*)?=(?!=)")
    lines, until = code.splitlines(), yours[at][1] if at < len(yours) else len(steps)
    for n in range(yours[at - 1][1], until - 1) if at else ():  # it is set again, and stays what it was
        line = steps[n]["line"]
        if steps[n]["event"] == "line" and line <= len(lines) and setting.match(lines[line - 1]):
            return n, Spot("value", line, name, _short(yours[at - 1][0]), need)
    line = _line_before(steps, until) if at < len(yours) else 0
    return (until, Spot("value" if at else "start", line, name, _short(yours[at][0]), need)) if line else None


def _line_before(steps: list[dict], at: int) -> int:
    """The line of the first call that ran just before step `at`."""
    ran = (s["line"] for s in reversed(steps[:at]) if len(s["frames"]) == 2 and s["event"] == "line")
    return next(ran, 0)
