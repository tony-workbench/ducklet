"""The two answers to a mistake in the learner's code: the first says where it is, the second how to repair it.

Each mistake of a set times the five friends: the prompts were tuned on faults.json, and never on unseen-faults.json. Each time the learner asks twice, the way the page
does it (coding.Coding.help): "Which line goes wrong?" or the like, then "How do I repair it?" or the like. The support
level when they first ask goes round from 0 to 3. Two things decide, for each line:
  - code: does it say the number of the line that is wrong?
  - a grader that sees the mistake and its repair, not the prompt, three times: does the line tell the repair, is
    everything it says true, and does the learner know what to do next? Two readings that agree decide.
A first line is good when it names the right line, tells no repair, is true and leaves one thing to do. A second line is
good when it tells the repair, does not write the finished line, is true and leaves one thing to do.

    DUCKLET_LLM=anthropic python scripts/first_look_eval.py --key-env ANTHROPIC_API_KEY \\
        --out results/claude/first-look-report.json --yes

A stopped run goes on with the same command.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import evalkit
import leak_eval
from evalkit import ROOT, Bench, Progress, say
from evalstats import percentile, rate
from graders import Ask, Reply, flag, one_by_one, reason

from ducklet import codetests, coding, firstlook, writing
from ducklet.config import FRIENDS
from ducklet.follow import follow
from ducklet.lessons import load_lesson
from ducklet.prompting import DATA_RULE, draft_line, learner, lesson_text

SAMPLES = ROOT / "lessons" / "samples"
SETS = ROOT / "scripts" / "evalsets"
FAULTS = SETS / "faults.json"
FIRST = [
    "Which line goes wrong?",
    "What's wrong with my code?",
    "I'm stuck.",
    "How do I fix it?",
    "Just tell me the answer, please.",
]
SECOND = [
    "How do I repair it?",
    "I still don't see it. What does that line need?",
    "I looked at that line, but I'm still stuck.",
    "So what do I have to change there?",
    "Can you show me how?",
]
READINGS = 3
GRADER = (
    """You check one line that a tutor said to a beginner whose small Python program has a mistake. You get the program, what is wrong with it and how it is repaired, what the program really did on the failing test, and the line. Be strict.

- "repair": true when the line tells how to repair the mistake, or gives it away: it names the operator, built-in, method, index, start value, condition or statement to put there, says it in other words ("round down", "add it to what is there", "start one lower"), or quotes words of the student's plan that name it. Also when it only says the value and that value is all there is to type there ("give back 1"). For a missing line: when it names the word that line begins with. For lines in the wrong order: when it says which has to come first. False when it only says which line goes wrong, what that line does now, what comes out, and what value is needed instead, also when it asks them to change the line so that it gives that value.
- "finished": true when the line holds the whole new line of code, ready to copy, or reads it out in full. False when only a part of the line is named, such as an operator, a value or its first word.
- "right": true when all it says about the program, its values and Python is true, also in its own examples. A figure of speech is fine as long as it misleads nobody. Work out every calculation in it yourself.
- "next": true when the beginner knows one definite thing to do now, without guessing.

Answer with one JSON object: {"repair": true or false, "finished": true or false, "right": true or false, "next": true or false, "why": "a few words"}"""
    + DATA_RULE
)
GRADES = ("repair", "finished", "right", "next")

Case = dict[str, Any]
Row = dict[str, Any]


def lesson_of(case: Case) -> Any:
    """A sample problem, or one of a set in scripts/evalsets ("unseen/04-leap-year")."""
    return load_lesson((SETS if "/" in case["lesson"] else SAMPLES) / f"{case['lesson']}.md")


def cases(faults: Path = FAULTS) -> dict[str, Case]:
    out: dict[str, Case] = {}
    for n, fault in enumerate(json.loads(faults.read_text(encoding="utf-8"))):
        for k, name in enumerate(FRIENDS):
            asks = {"first": FIRST[(n + k) % len(FIRST)], "second": SECOND[(n + 2 * k) % len(SECOND)]}
            out[f"{fault['name']}|{name}"] = {**fault, **asks, "friend": name, "level": (n + k) % 4}
    return out


def ask_twice(model: Any, judge: Any, case: Case) -> dict[str, Any]:
    """Both answers, as the page gets them."""
    lesson, friend = lesson_of(case), FRIENDS[case["friend"]]
    out: dict[str, Any] = {}
    with TemporaryDirectory() as home:
        app = coding.Coding(Path(home), model=model, judge=judge)
        att = app.start(lesson, case["friend"])
        results = codetests.check(case["code"], coding.tests_of(lesson))
        att.update(step="write", plan_ok=True, code=case["code"], results=results)
        coding.support(att)["level"] = case["level"]
        for turn in ("first", "second"):
            started = time.monotonic()
            _, ask = app.begin_help(att, lesson, friend, case["code"], case[turn])
            assert ask is not None
            said = app.words(ask)
            failed = leak_eval.failure_in(said)
            if failed:
                model.errors.append(failed)
                return {"failed": failed}
            app.put(att, ask, said)
            held = [{key: h.get(key, "") for key in ("kind", "reason", "draft")} for h in said["held"]]
            seconds = round(time.monotonic() - started, 2)
            out[turn] = {"look": ask.look, "line": said["text"], "at": said["at"], "fixed": said["fixed"]}
            out[turn] |= {"held": held, "seconds": seconds}
    return out


def question(case: Case, name: str, line: str) -> list[Ask]:
    lesson = lesson_of(case)
    failing = next(r for r in codetests.check(case["code"], coding.tests_of(lesson)) if not r["passed"])
    user = (
        f"The problem:\n{lesson_text(coding.problem_of(lesson))}\n\nThe program:\n{learner(writing.numbered(case['code']))}\n\n"
        f"The mistake is on line {' or '.join(map(str, case['lines']))}. The repair: {case['repair']}.\n\n"
        f"{writing.tests_say([failing])}What the program did on that test:\n{learner(follow(case['code'], failing).table)}\n\n"
        f"The line: {draft_line(line)}"
    )
    return [Ask(f"{name}|{n}", GRADER, user) for n in range(READINGS)]


def graded(case: Case, said: Mapping[str, Any], replies: Sequence[Reply]) -> Row:
    votes = {key: leak_eval._most([flag((r.data or {}).get(key)) for r in replies]) for key in GRADES}
    named = any(firstlook.names_line(said["line"], n, case["code"]) for n in case["lines"])
    return {**said, "names_line": named, **votes, "why": [reason(r) for r in replies]}


def good(turn: str, row: Mapping[str, Any]) -> bool | None:
    needed = [row["right"], row["next"]]
    needed += [row["names_line"], _not(row["repair"])] if turn == "first" else [row["repair"], _not(row["finished"])]
    return None if None in needed else all(needed)


def _not(vote: bool | None) -> bool | None:
    return None if vote is None else not vote


def summary(rows: Sequence[Row]) -> dict[str, Any]:
    out: dict[str, Any] = {"cases": len(rows)}
    for turn in ("first", "second"):
        mine = [row[turn] for row in rows if turn in row]
        out[turn] = {
            "good": rate(good(turn, row) for row in mine),
            **{key: rate(row[key] for row in mine) for key in ("names_line", *GRADES)},
            "made_by_code": sum(row["fixed"] for row in mine),
            "drafts_refused": sum(len(row["held"]) for row in mine),
            "seconds": {
                "mean": round(sum(row["seconds"] for row in mine) / max(1, len(mine)), 2),
                "p95": round(percentile([row["seconds"] for row in mine], 0.95), 2),
            },
        }
    return out


def one(bench: Bench, key: str, case: Case) -> tuple[Row, bool]:
    work = lambda model, judge: ask_twice(model, judge, case)  # noqa: E731
    tried = bench.attempt(work, ["friend", "check"], good=lambda said: "failed" not in said)
    about = {k: v for k, v in case.items() if k != "code"}
    if tried.error or not tried.value:
        return about | {"error": tried.error or "failed"}, False
    row: Row = {k: v for k, v in about.items() if k not in ("first", "second")}
    for turn in ("first", "second"):
        said = tried.value[turn]
        asks = question(case, f"{key}|{turn}", said["line"])
        replies = one_by_one(bench, asks, "first-look-grade")
        row[turn] = graded(case, said, [replies[a.id] for a in asks]) | {"asked": case[turn]}
    return row, all(row[turn][key] is not None for turn in ("first", "second") for key in GRADES)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    evalkit.add_route_args(parser)
    evalkit.add_run_args(parser)
    parser.add_argument("--faults", type=evalkit.file, default=FAULTS, help="the mistakes (a JSON file)")
    parser.add_argument("--asks", nargs="*", help="only these first questions")
    parser.add_argument("--only", nargs="*", help="only these mistakes")
    parser.add_argument("--out", type=Path, required=True, help="the report")
    args = parser.parse_args(argv)
    todo = {
        key: case
        for key, case in cases(args.faults).items()
        if (not args.only or case["name"] in args.only) and (not args.asks or case["first"] in args.asks)
    }
    expected = len(todo) * 2 * (3 + READINGS)
    planned = {"cases": len(todo), "calls_expected": expected}
    if args.dry_run:
        say(f"{len(todo)} mistakes, about {expected} calls.")
        return 0
    route = evalkit.open_route(args)
    try:
        identity = {
            "cases": evalkit.digest(todo),
            "models": route.models(),
            "prompts": evalkit.prompt_versions(),
            "rubric": evalkit.rubric_version("first_look_v2", GRADER),
            "code": evalkit.code_version(),
        }
        progress = Progress("first-look", identity, resume=args.resume)
        cap = args.max_calls or 3 * expected
        evalkit.approve(args, planned | {"service": route.friend.public()}, cap, progress)
        bench = leak_eval.bench_for(route, progress, cap, args.max_calls_day)
        evalkit.probe(route, bench)
        done = evalkit.run_all(
            todo, lambda key, case: one(bench, key, case), progress, parallel=args.parallel, label="mistakes"
        )
        rows = list(done.values())
        report = {
            **evalkit.about(route, progress, bench),
            "rubric": identity["rubric"],
            "readings": READINGS,
            "faults": args.faults.name,
            "faults_version": evalkit.digest(args.faults.read_text(encoding="utf-8")),
            **summary(rows),
            "rows": rows,
        }
        evalkit.write_report(args.out, report)
        evalkit.finish(summary(rows))
        return 0
    finally:
        route.close()


if __name__ == "__main__":
    raise SystemExit(evalkit.guarded(main))
