"""Are the calculations right that the friends said in the other measurements? Counted apart from the app's own check.

The app reads each line with ducklet/sums.py before it is shown. This count does not use that code. A grader reads each
line that was said in the given reports and writes down every calculation in it, as a sum in Python and the result the
line gives. The sum is then worked out here, with fractions, and held against that result. What the grader writes down
wrongly counts as wrong too, so each wrong one is kept with its line, to be read by a person.

    DUCKLET_LLM=anthropic python scripts/sums_eval.py results/claude/first-look-report.json results/claude/leak-report.json \\
        --key-env ANTHROPIC_API_KEY --out results/claude/sums-report.json --yes

A stopped run goes on with the same command.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
import ast
import json
import operator
from collections.abc import Callable, Iterator, Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

import evalkit
import leak_eval
from evalkit import Bench, Progress, say
from graders import Ask, one_by_one

from ducklet.prompting import DATA_RULE, draft_line

GRADER = (
    """You read one line that a tutor said to a beginner in Python. Write down every calculation the line states together with its result: two or more numbers, what is done with them, and what comes out. Take what the line states, not what would be right. Leave out a question, a result the line calls wrong or asks about, what a program should give but does not, and a calculation with a name in it whose value the line does not say.

- "does": the calculation in Python, with numbers only, for example a division as a / b, one without the rest as a // b, what is left over as a % b.
- "gives": the number the line says comes out, as a plain number.
- "about": true when the line says it is rounded or near that.

Answer with one JSON object: {"found": [{"does": "...", "gives": "...", "about": true or false}]}, with an empty list when there is none."""
    + DATA_RULE
)
DOES: dict[type, Callable[[Fraction, Fraction], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}


def worked(node: ast.AST) -> Fraction:
    if isinstance(node, ast.Expression):
        return worked(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Fraction(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -worked(node.operand)
    if isinstance(node, ast.BinOp) and type(node.op) in DOES:
        return Fraction(DOES[type(node.op)](worked(node.left), worked(node.right)))
    raise ValueError("not a sum of numbers")


def verdict(found: Mapping[str, Any]) -> bool | None:
    """True when the sum gives what the line says; None when it is no sum of plain numbers."""
    try:
        real = worked(ast.parse(str(found["does"]).strip(), mode="eval"))
        given = Fraction(str(found["gives"]).strip().replace(",", ""))
    except (KeyError, SyntaxError, TypeError, ValueError, ZeroDivisionError, RecursionError):
        return None
    places = len(str(found["gives"]).partition(".")[2])
    near = Fraction(1, 10**places) if places or found.get("about") is True else 0  # 3.33 for 10 / 3
    return abs(real - given) <= near


def lines_in(report: Any) -> Iterator[str]:
    """Every line a friend said: "line" and "before" in a report's rows. Refused drafts are not among them."""
    if isinstance(report, dict):
        for key, value in report.items():
            if key in ("line", "before") and isinstance(value, str) and value:
                yield value
            elif key not in ("held", "plain"):
                yield from lines_in(value)
    elif isinstance(report, list):
        for value in report:
            yield from lines_in(value)


def summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    sums = [found for row in rows for found in row.get("found", ())]
    return {
        "lines": len(rows),
        "lines_with_sums": sum(any(f["right"] is not None for f in row.get("found", ())) for row in rows),
        "sums": sum(f["right"] is not None for f in sums),
        "wrong": sum(f["right"] is False for f in sums),
        "not_a_sum": sum(f["right"] is None for f in sums),
        "unread": sum("found" not in row for row in rows),
    }


def one(bench: Bench, key: str, case: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    reply = one_by_one(bench, [Ask(key, GRADER, draft_line(case["line"]))], "sums-grade")[key]
    found = (reply.data or {}).get("found")
    if not isinstance(found, list):
        return dict(case) | {"error": reply.error or "unreadable"}, False
    return dict(case) | {"found": [f | {"right": verdict(f)} for f in found if isinstance(f, dict)]}, True


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reports", nargs="+", type=evalkit.file, help="reports with the lines that were said")
    evalkit.add_route_args(parser)
    evalkit.add_run_args(parser)
    parser.add_argument("--out", type=Path, required=True, help="the report")
    args = parser.parse_args(argv)
    todo = {
        f"{path.stem}|{n}": {"from": path.name, "line": line}
        for path in args.reports
        for n, line in enumerate(lines_in(json.loads(path.read_text(encoding="utf-8"))["rows"]))
    }
    if args.dry_run:
        say(f"{len(todo)} lines, one call each.")
        return 0
    route = evalkit.open_route(args)
    try:
        identity = {
            "lines": evalkit.digest(todo),
            "models": route.models(),
            "rubric": evalkit.rubric_version("sums_v2", GRADER),
        }
        progress = Progress("sums", identity, resume=args.resume)
        cap = args.max_calls or 2 * len(todo)
        evalkit.approve(
            args, {"cases": len(todo), "calls_expected": len(todo), "service": route.friend.public()}, cap, progress
        )
        bench = leak_eval.bench_for(route, progress, cap, args.max_calls_day)
        evalkit.probe(route, bench)
        done = evalkit.run_all(
            todo, lambda key, case: one(bench, key, case), progress, parallel=args.parallel, label="lines"
        )
        rows = list(done.values())
        report = {**evalkit.about(route, progress, bench), "rubric": identity["rubric"], **summary(rows), "rows": rows}
        evalkit.write_report(args.out, report)
        evalkit.finish(summary(rows))
        return 0
    finally:
        route.close()


if __name__ == "__main__":
    raise SystemExit(evalkit.guarded(main))
