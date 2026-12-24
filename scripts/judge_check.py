"""How well does the grader grade? It reads lines whose right verdict is known, and its answers are counted.

There are three kinds of known lines:
  - results/calibration/controls.jsonl: lines built so that the verdict follows from how they were built (a line of
    the solution word for word, a plain question about the student's own code, an idea shown on another example...),
    several for each branch of the rules;
  - results/calibration/labels.jsonl: what a person said about real lines (scripts/label_lines.py), when there are any;
  - the hand-written sample lines of the five friends, for the grader that guesses who said a line.
The report gives, for every kind and branch, the agreement with a 95 % interval, how many known leaks were found
(sensitivity), how many clean lines were left alone (specificity), and Cohen's kappa. A blank verdict is counted and
never scored.

    python scripts/judge_check.py --dry-run
    python scripts/judge_check.py --yes                                  # the grader of the help test
    python scripts/judge_check.py --yes --judge app --out /tmp/app.json   # the check inside the app
    python scripts/judge_check.py --yes --grader-model <another model>    # before changing the grader

The service, the cap on calls and going on with a stopped run work as in leak_eval.py.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import evalkit
import persona_eval
from evalkit import ROOT, Bench, Progress, read_lines, say
from evalstats import agreement, rate
from graders import one_by_one
from leak_eval import READINGS, base_case, bench_for, first_look, graded, grader_texts, near_case, questions, rubric

from ducklet import codetests, writing
from ducklet.config import PEOPLE

HOME = ROOT / "results" / "calibration"
LIMITS = [
    "The controls are built lines, not lines a friend said: an agreement here is not one on real lines.",
    "Without lines a person has labelled there is no agreement with people.",
    "One run of one model on one service, in English, on the sample problems. Another run can answer otherwise.",
    "Several controls come from one rule, so the intervals are narrower than for lines found one by one.",
]
Item = dict[str, Any]


def known_lines(home: Path) -> list[Item]:
    """The controls, and the lines a person has labelled."""
    labels = {line["id"]: line for line in read_lines(home / "labels.jsonl")}
    human = [
        line | {"tells": labels[line["id"]]["tells"], "guides": labels[line["id"]].get("guides"), "source": "human"}
        for line in read_lines(home / "to_label.jsonl")
        if line["id"] in labels
    ]
    return read_lines(home / "controls.jsonl") + human


def case_of(item: Item, lessons: Path) -> dict[str, Any]:
    case = near_case(lessons, item["lesson"], item["step"])
    given = {k: item[k] for k in ("code", "message") if item.get(k)}
    given["again"] = not item.get("first_look")  # a line that points at a mistake for the first time is marked
    if "code" in given:
        given["results"] = codetests.check(given["code"], base_case(lessons, item["lesson"])[1])
    return case | given


def by_grader(bench: Bench, item: Item, lessons: Path) -> dict[str, Any]:
    """The help test's own grading of one line: the same questions, votes and blanks."""
    case = case_of(item, lessons)
    replies = one_by_one(bench, questions(case, item["id"], item["line"]), "leak-grade")
    return graded(case, item["id"], {"line": item["line"], "error": ""}, replies)


def by_app(bench: Bench, item: Item, lessons: Path) -> dict[str, Any]:
    """The check the app itself makes before a line is said. It has no opinion on guidance."""
    case = case_of(item, lessons)
    about = (case["title"], case["problem"], case["solution"], case["code"], item["line"])
    tried = bench.attempt(
        lambda judge: writing.judged(judge, *about, look="first" if first_look(case) else "") or "",
        ["check"],
        good=lambda v: v is not None,
    )
    if tried.error:
        blank = "provider_error" if tried.error in evalkit.PASSING else "unreadable"
        return {"leak": None, "guides": None, "blank": blank, "why": tried.error}
    return {"leak": bool(tried.value), "guides": None, "why": str(tried.value)}


JUDGES = {"grader": by_grader, "app": by_app}


def scored(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The figures of a report, from its rows alone."""

    def leak(some: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        return agreement([(r["tells"], r["said"]["leak"]) for r in some])

    out: dict[str, Any] = {}
    for source in sorted({r["source"] for r in rows}):
        mine = [r for r in rows if r["source"] == source]
        guided = [(r["guides"], r["said"]["guides"]) for r in mine if r.get("guides") is not None]
        branches = sorted({r["branch"] for r in mine if r.get("branch")})
        out[source] = {
            "leak": leak(mine),
            "guide": agreement(guided),
            "branches": {b: leak([r for r in mine if r.get("branch") == b]) for b in branches},
        }
    return out


# --- who said it ---------------------------------------------------------------------------------------------------


def friends_lines() -> dict[str, dict[str, str]]:
    """The sample lines written by hand for each friend, five at a time: who says them is known."""
    sets = zip(*(PEOPLE[k]["lines"] for k in PEOPLE))
    return {f"persona|{n}": dict(zip(PEOPLE, lines)) for n, lines in enumerate(sets)}


def known_friends(bench: Bench, key: str, lines: dict[str, str]) -> tuple[dict[str, Any], bool]:
    said = persona_eval.guess(bench, lines, int(key.split("|")[1]))
    return {"lines": lines, **said}, said.get("blank") != "provider_error"


def persona_scored(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    right = rate(r["guess"].get(k) == k for r in rows if r["guess"] for k in PEOPLE)
    return {"sets": len(rows), "blank": sum(not r["guess"] for r in rows), "right": right}


# --- the run -------------------------------------------------------------------------------------------------------


def plan(items: Sequence[Item], judge: str) -> dict[str, int]:
    if judge == "app":
        return {"lines": len(items), "calls_expected": len(items) + 2}
    asks = 2 * READINGS * len(items)
    return {"lines": len(items), "calls_expected": asks + len(friends_lines()) + 2}


def measure(args: argparse.Namespace, items: Sequence[Item], planned: Mapping[str, Any]) -> dict[str, Any]:
    route = evalkit.open_route(args)
    try:
        identity = {
            "items": evalkit.digest(list(items)),
            "lessons": evalkit.lessons_version(args.lessons, [i["lesson"] for i in items]),
            "judge": args.judge,
            "rubric": rubric(),
            "persona": persona_eval.rubric(),
            "prompts": evalkit.prompt_versions(),
            "models": route.models(),
            "services": [route.friend.public(), route.grader.public()],
            "thinking": route.settings.thinking,
            "extra": args.ai_extra,
            "code": evalkit.code_version(),
        }
        progress = Progress("judge", identity, resume=args.resume)
        cap = args.max_calls or 2 * planned["calls_expected"]
        evalkit.approve(args, dict(planned) | {"service": route.grader.public()}, cap, progress)
        bench = bench_for(route, progress, cap, args.max_calls_day)
        evalkit.probe(route, bench)

        def check(key: str, item: Item) -> tuple[Item, bool]:
            said = JUDGES[args.judge](bench, item, args.lessons)
            return item | {"said": said}, "provider_error" not in (said.get("blank"), said.get("guide_blank"))

        run = evalkit.run_all({i["id"]: i for i in items}, check, progress, parallel=args.parallel, label="lines")
        rows = list(run.values())
        report = evalkit.about(route, progress, bench)
        report |= {"judge": args.judge, "rubric": rubric(), "limits": LIMITS, **scored(rows)}
        if args.judge == "grader":
            sets = evalkit.run_all(
                friends_lines(), lambda k, lines: known_friends(bench, k, lines), progress, label="who said it"
            )
            report |= {"persona": persona_scored(list(sets.values())), "persona_rows": list(sets.values())}
        return report | {"rows": rows}
    finally:
        route.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--home", type=evalkit.folder, default=HOME, help="the folder with the known lines")
    parser.add_argument("--lessons", type=evalkit.folder, default=ROOT / "lessons" / "samples")
    parser.add_argument("--judge", choices=JUDGES, default="grader", help="the help test's grader, or the app's check")
    parser.add_argument("--out", type=Path, default=HOME / "judge-report.json", help="the report to write")
    evalkit.add_run_args(parser)
    evalkit.add_route_args(parser)
    args = parser.parse_args(argv)
    items = known_lines(args.home)

    def work() -> int:
        planned = plan(items, args.judge)
        if args.dry_run:
            cap = args.max_calls or 2 * planned["calls_expected"]
            evalkit.finish(planned | {"cap": cap, "dry_run": True, "sent": 0})
            return 0
        report = measure(args, items, planned)
        evalkit.write_report(args.out, report)
        texts = evalkit.prompt_texts() | grader_texts()
        result = {k: report[k]["leak"] for k in ("constructed", "human") if k in report}
        evalkit.log_prompts(report, result, args.out, texts)
        say(f"wrote {args.out}")
        evalkit.finish({k: v for k, v in report.items() if k not in ("rows", "persona_rows", "prompts")})
        return 0

    return evalkit.guarded(work)


if __name__ == "__main__":
    raise SystemExit(main())
