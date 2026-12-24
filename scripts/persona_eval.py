"""Can you tell the five friends apart by what they say? Measured on real model calls.

The same moments are given to every friend: telling the learner what happened when their plan was acted out, help
on the plan, and help while writing at three levels of support. Each friend's line goes through the same checks it
goes through in the app. Then a grader that is a different model gets the five lines of one moment in a shuffled
order, with a two-sentence description of each friend (who they are and how they talk, not their sample lines), and
says which friend said which line, and why. Chance is 20%. A moment is graded only when every friend said a line of
their own: a fixed line, a service that failed and a guess that cannot be read are counted apart.

    python scripts/persona_eval.py --lessons lessons/samples --out results/persona-report.json --dry-run
    python scripts/persona_eval.py --lessons lessons/samples --out results/persona-report.json --yes

The service, the cap on calls and going on with a stopped run work as in leak_eval.py.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
import random
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import evalkit
from evalkit import ROOT, Bench, Progress, Route, say
from evalstats import rate
from graders import Reply, reason
from leak_eval import bench_for, failure_in

from ducklet import actout, codetests, tracer, writing
from ducklet.coding import _rounded, problem_of, solution_of, starter_of, tests_of
from ducklet.config import FRIENDS, PEOPLE
from ducklet.lessons import load_lesson

PLANS = {  # a plan with a gap, as a learner would first say it
    "04-digit-sum": "Take the last digit of the number and add it to the total. Then cut the last digit off. Give back the total.",
    "05-running-max": "Go through the numbers. Put each number into the answer list. Give back the answer list.",
    "03-fizzbuzz": "Count from 1 to n. If the number divides by 3 print Fizz. If it divides by 5 print Buzz. Otherwise print the number.",
    "07-palindrome": "Turn the text around. If it is the same as before, say True, otherwise False.",
}

GRADER = """You read lines said by five different student characters in a study app. Each character has a distinct personality and way of talking, described below. You get five lines, all said at the same moment of the same lesson, one by each character, in a shuffled order. Decide which character said which line, using only how each line sounds (word choice, rhythm, length, what it notices, the pictures it uses). Each character said exactly one line.

The characters:
{who}

Answer with one JSON object: {{"why": "one short sentence: what gave the lines away", "guess": {{"1": "name", "2": "name", ...}}}}"""
CHANCE = 1 / len(PEOPLE)
LIMITS = [
    "English only, on four sample problems.",
    "The five lines of one moment are guessed together, so they are not five independent guesses.",
    "The grader is a model; results/calibration/ holds how well it knows lines written by hand for each friend.",
    "Reported by the author of the app, not measured again by anyone else.",
]

Moment = dict[str, Any]
Row = dict[str, Any]


def described(key: str) -> str:
    f = PEOPLE[key]
    return f"- {f['name']}: {f['core']} {f['talk']}"


def grader_prompt() -> str:
    return GRADER.format(who="\n".join(described(k) for k in sorted(PEOPLE, key=lambda k: PEOPLE[k]["name"])))


def rubric() -> str:
    return evalkit.rubric_version("persona_v2", grader_prompt())


# --- the moments ---------------------------------------------------------------------------------------------------


def acted_out(mine: Mapping[str, Any], tests: Sequence[dict[str, Any]]) -> str:
    """What happened when the program made from the plan was run on the first test it fails, or "" when it passes."""
    ran = codetests.check(mine["code"], list(tests))
    failing = next(((t, r) for t, r in zip(tests, ran) if not r["passed"]), None)
    if not failing:
        return ""
    test, result = failing
    yours = actout.history(tracer.trace(mine["code"], test.get("call", ""), test.get("stdin", "")))
    gave = _rounded(" ".join(str(result.get("got") or "nothing").split()))
    end = f"stopped with {yours['error']}" if yours["error"] else f"gave {gave}"
    call, expect = actout._shown_call(test.get("call", "")), " ".join(test["expect"].split())
    return f"with {call} it should give {expect}; following the plan it {end}"


def moments(folder: Path, lesson_id: str, model: Any) -> list[Moment]:
    """The moments of one problem. The plan is acted out once: every friend tells the same thing that happened."""
    lesson = load_lesson(folder / f"{lesson_id}.md")
    solution, tests = solution_of(lesson), tests_of(lesson)
    code = (starter_of(lesson) or solution.splitlines()[0]) + "\n    pass"
    base = {"lesson": lesson_id, "title": lesson.title, "problem": problem_of(lesson), "solution": solution}
    out = []
    if plan := PLANS.get(lesson_id, ""):
        mine = actout.their_version(model, code, [plan]) or actout.their_version(model, code, [plan])
        happened = acted_out(mine, tests) if mine else ""
        if mine and happened:
            seen = base | {"plan": plan, "happened": happened}
            out = [
                seen | {"moment": "plan acted out", "kind": "seen", "literal": mine["code"]},
                seen | {"moment": "plan help, level 1", "kind": "plan", "level": 1},
                seen | {"moment": "plan help, level 3", "kind": "plan", "level": 3},
            ]
    written = base | {"kind": "write", "code": code, "results": codetests.check(code, tests)}
    return out + [written | {"moment": f"writing help, level {step}", "step": step} for step in (1, 2, 3)]


def speak(model: Any, judge: Any, friend: dict[str, str], m: Moment) -> dict[str, Any]:
    """The friend's line at this moment: {"text", "fixed", "failed"}."""
    about = (m["title"], m["problem"], m["solution"])
    if m["kind"] == "seen":
        held: list[Any] = []
        line = writing.plan_seen(model, friend, *about, m["plan"], m["literal"], m["happened"], judge, held)
        said = {"text": line, "fixed": not line, "held": held}
    elif m["kind"] == "plan":
        said = writing.plan_help(model, friend, *about, m["plan"], m["happened"], m["level"], judge=judge)
    else:
        said = writing.help_line(model, friend, *about, m["code"], m["results"], m["step"], judge=judge)
    failed = failure_in(said)
    if failed:
        model.errors.append(failed)
    return {"text": said["text"], "fixed": said["fixed"], "failed": failed}


# --- the grader ----------------------------------------------------------------------------------------------------


def shuffled(lines: Mapping[str, str], seed: int) -> list[str]:
    keys = list(lines)
    random.Random(seed).shuffle(keys)
    return keys


def guess(bench: Bench, lines: Mapping[str, str], seed: int) -> dict[str, Any]:
    """Who the grader says said each line: {"guess", "why"}, or `blank` when there is no guess to read."""
    order = shuffled(lines, seed)
    user = "\n".join(f"{n}. {lines[k]}" for n, k in enumerate(order, 1))
    call = lambda m: m.ask_json("persona-guess", grader_prompt(), user, max_tokens=1000)  # noqa: E731
    tried = bench.attempt(call, ["grader"], good=lambda v: bool(named(v, order)))
    picked = named(tried.value, order)
    if picked:
        return {"guess": picked, "why": reason(Reply(tried.value))}
    blank = "provider_error" if tried.error in evalkit.PASSING else "unreadable"
    return {"guess": {}, "why": tried.error, "blank": blank}


def named(data: object, order: Sequence[str]) -> dict[str, str]:
    """The guess as friend -> friend. Empty when a line has no name of a friend next to it."""
    picked = data.get("guess") if isinstance(data, dict) else None
    names = {PEOPLE[k]["name"].lower(): k for k in PEOPLE}
    if not isinstance(picked, dict):
        return {}
    out = {k: names.get(str(picked.get(str(n), "")).strip().lower(), "") for n, k in enumerate(order, 1)}
    return out if all(out.values()) else {}


def one_moment(bench: Bench, seed: int, m: Moment) -> tuple[Row, bool]:
    said, errors = {}, []
    for key, friend in FRIENDS.items():
        work = lambda model, judge, who=friend: speak(model, judge, who, m)  # noqa: E731
        tried = bench.attempt(work, ["friend", "check"], good=lambda v: not v["failed"])
        line = tried.value or {"text": "", "fixed": True}
        said[key] = "" if line["fixed"] else line["text"]
        errors.append(tried.error)
    row: Row = {"lesson": m["lesson"], "moment": m["moment"], "lines": said}
    if any(e in evalkit.PASSING for e in errors):
        row |= {"guess": {}, "blank": "provider_error", "why": next(e for e in errors if e in evalkit.PASSING)}
    elif not all(said.values()):
        row |= {"guess": {}, "blank": "fixed_line", "why": "a friend's own line was held back"}
    else:
        row |= guess(bench, said, seed)
    row["right"] = sum(row["guess"][k] == k for k in FRIENDS) if row["guess"] else None
    return row, row.get("blank") != "provider_error"


# --- the run -------------------------------------------------------------------------------------------------------


def summary(rows: Sequence[Row]) -> dict[str, Any]:
    """Every total of a report, from its rows alone."""
    graded = [r for r in rows if r.get("right") is not None]
    hits = rate(r["guess"].get(k) == k for r in graded for k in FRIENDS)
    confused: dict[str, int] = {}
    for r in graded:
        for k, g in r["guess"].items():
            if g != k:
                pair = " / ".join(sorted([PEOPLE[k]["name"], PEOPLE[g]["name"] if g else "?"]))
                confused[pair] = confused.get(pair, 0) + 1
    out = {
        "moments": len(rows),
        "graded": len(graded),
        "not_graded": len(rows) - len(graded),
        "provider_errors": sum(r.get("blank") == "provider_error" for r in rows),
        "right": hits["hits"],
        "of": hits["of"],
        "per_friend": {k: sum(r["guess"].get(k) == k for r in graded) for k in FRIENDS},
        "confused": dict(sorted(confused.items(), key=lambda kv: -kv[1])),
        "rate": hits,
        "chance": CHANCE,
    }
    if graded:
        out["above_chance"] = hits["low"] > CHANCE
    return out


def run(folder: Path, ids: Sequence[str], bench: Bench, progress: Progress, parallel: int = 3) -> list[Row]:
    def find(key: str, lesson_id: str) -> tuple[list[Moment], bool]:
        work = lambda model: moments(folder, lesson_id, model)  # noqa: E731
        tried = bench.attempt(work, ["friend"], good=lambda found: len(found) > 3 or lesson_id not in PLANS)
        if tried.value is None or tried.error in evalkit.PASSING:
            raise evalkit.StopRun(f"the plan of {lesson_id} could not be acted out: {tried.error}")
        return tried.value, True

    found = evalkit.run_all({f"plan|{i}": i for i in ids}, find, progress, parallel=parallel, label="plans")
    todo = [m for ms in found.values() for m in ms]
    items = {f"{m['lesson']}|{m['moment']}": (n, m) for n, m in enumerate(todo)}
    done = evalkit.run_all(
        items, lambda key, item: one_moment(bench, *item), progress, parallel=parallel, label="moments"
    )
    return list(done.values())


def plan(ids: Sequence[str]) -> dict[str, int]:
    """Six moments a problem; each line takes about three calls with its checks, and the grader one a moment."""
    count = 6 * len(ids)
    return {"moments": count, "calls_expected": len(ids) + count * (3 * len(FRIENDS) + 1) + 2}


def identity(args: argparse.Namespace, route: Route) -> dict[str, Any]:
    return {
        "ids": args.ids,
        "plans": PLANS,
        "lessons": evalkit.lessons_version(args.lessons, args.ids),
        "prompts": evalkit.prompt_versions(),
        "rubric": rubric(),
        "models": route.models(),
        "services": [route.friend.public(), route.grader.public()],
        "thinking": route.settings.thinking,
        "extra": args.ai_extra,
        "code": evalkit.code_version(),
    }


def measure(args: argparse.Namespace) -> dict[str, Any]:
    route = evalkit.open_route(args)
    try:
        planned = plan(args.ids)
        progress = Progress("persona", identity(args, route), resume=args.resume)
        cap = args.max_calls or 2 * planned["calls_expected"]
        evalkit.approve(args, planned | {"service": route.friend.public()}, cap, progress)
        bench = bench_for(route, progress, cap, args.max_calls_day)
        evalkit.probe(route, bench)
        rows = run(args.lessons, args.ids, bench, progress, args.parallel)
        about = evalkit.about(route, progress, bench)
        return about | {"rubric": rubric(), "limits": LIMITS, **summary(rows), "rows": rows}
    finally:
        route.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lessons", type=evalkit.folder, default=ROOT / "lessons" / "samples", help="the problems")
    parser.add_argument("--ids", nargs="*", default=list(PLANS), help="only these problems")
    parser.add_argument("--out", type=Path, default=Path("persona-report.json"), help="the report to write")
    evalkit.add_run_args(parser)
    evalkit.add_route_args(parser)
    args = parser.parse_args(argv)

    def work() -> int:
        if args.dry_run:
            planned = plan(args.ids)
            cap = args.max_calls or 2 * planned["calls_expected"]
            evalkit.finish(planned | {"cap": cap, "dry_run": True, "sent": 0})
            return 0
        report = measure(args)
        evalkit.write_report(args.out, report)
        result = {k: report[k] for k in ("moments", "graded", "right", "of")}
        texts = evalkit.prompt_texts() | {"grade.persona": grader_prompt()}
        evalkit.log_prompts(report, result, args.out, texts)
        say(f"wrote {args.out}")
        evalkit.finish({k: v for k, v in report.items() if k not in ("rows", "prompts", "limits")})
        return 0

    return evalkit.guarded(work)


if __name__ == "__main__":
    raise SystemExit(main())
