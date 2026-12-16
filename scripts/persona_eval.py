"""Can you tell the five friends apart by what they say? Measured on real model calls.

The same moments are given to every friend: telling the learner what happened when their plan was acted out, help
on the plan, and help while writing at three levels of support. Each friend's line goes through the same checks it
goes through in the app. Then a grader that is a different model gets the five lines of one moment in a shuffled
order, with a two-sentence description of each friend (who they are and how they talk, not their sample lines), and
says which friend said which line. Chance is 20%.

    python scripts/persona_eval.py --lessons lessons/samples --out results/persona-report.json
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ducklet import actout, codetests, tracer, writing  # noqa: E402
from ducklet.coding import _rounded, problem_of, solution_of, starter_of, tests_of  # noqa: E402
from ducklet.config import FRIENDS, PEOPLE, load_settings  # noqa: E402
from ducklet.lessons import load_lesson  # noqa: E402
from ducklet.llm import AnyModel, make_model  # noqa: E402

PLANS = {  # a plan with a gap, as a learner would first say it
    "04-digit-sum": "Take the last digit of the number and add it to the total. Then cut the last digit off. Give back the total.",
    "05-running-max": "Go through the numbers. Put each number into the answer list. Give back the answer list.",
    "03-fizzbuzz": "Count from 1 to n. If the number divides by 3 print Fizz. If it divides by 5 print Buzz. Otherwise print the number.",
    "07-palindrome": "Turn the text around. If it is the same as before, say True, otherwise False.",
}

GRADER = """You read lines said by five different student characters in a study app. Each character has a distinct personality and way of talking, described below. You get five lines, all said at the same moment of the same lesson, one by each character, in a shuffled order. Decide which character said which line, using only how each line sounds (word choice, rhythm, length, what it notices, the pictures it uses). Each character said exactly one line.

The characters:
{who}

Answer with one JSON object: {{"guess": {{"1": "name", "2": "name", ...}}}}"""


def described(key: str) -> str:
    f = PEOPLE[key]
    return f"- {f['name']}: {f['core']} {f['talk']}"


def moments(folder: Path, ids: list[str], model: AnyModel) -> list[dict]:
    out = []
    for lesson_id in ids:
        lesson = load_lesson(folder / f"{lesson_id}.md")
        title, problem, solution, tests = lesson.title, problem_of(lesson), solution_of(lesson), tests_of(lesson)
        starter = starter_of(lesson) or solution.splitlines()[0]
        code = starter + "\n    pass"
        results = codetests.check(code, tests)
        base = {"lesson": lesson_id, "title": title, "problem": problem, "solution": solution}
        plan = PLANS.get(lesson_id, "")
        if plan:  # act the plan out once; every friend tells the same thing that happened
            mine = actout.their_version(model, code, [plan]) or actout.their_version(model, code, [plan])
            if mine:
                ran = codetests.check(mine["code"], tests)
                failing = next((t for t, r in zip(tests, ran) if not r["passed"]), None)
                if failing:
                    got = next(r for t, r in zip(tests, ran) if t is failing)
                    yours = actout.history(tracer.trace(mine["code"], failing.get("call", ""), failing.get("stdin", "")))
                    call = actout._shown_call(failing.get("call", ""))
                    happened = (f"with {call} it should give {' '.join(failing['expect'].split())}; following the plan it "
                                + (f"stopped with {yours['error']}" if yours["error"] else f"gave {_rounded(' '.join(str(got.get('got') or 'nothing').split()))}"))
                    out.append(base | {"moment": "plan acted out", "kind": "seen", "plan": plan, "literal": mine["code"], "happened": happened})
                    out.append(base | {"moment": "plan help, level 1", "kind": "plan", "plan": plan, "happened": happened, "level": 1})
                    out.append(base | {"moment": "plan help, level 3 (teach)", "kind": "plan", "plan": plan, "happened": happened, "level": 3})
        for step in (1, 2, 3):
            out.append(base | {"moment": f"writing help, level {step}", "kind": "write", "code": code, "results": results, "step": step})
    return out


def say(model: AnyModel, judge: AnyModel, friend: dict, m: dict) -> str:
    if m["kind"] == "seen":
        return writing.plan_seen(model, friend, m["title"], m["problem"], m["solution"], m["plan"], m["literal"], m["happened"], judge)
    if m["kind"] == "plan":
        r = writing.plan_help(model, friend, m["title"], m["problem"], m["solution"], m["plan"], m["happened"], m["level"], judge=judge)
    else:
        r = writing.help_line(model, friend, m["title"], m["problem"], m["solution"], m["code"], m["results"], m["step"], judge=judge)
    return "" if r["fixed"] else r["text"]


def guess(grader: AnyModel, lines: dict[str, str], seed: int) -> dict[str, str]:
    keys = list(lines)
    random.Random(seed).shuffle(keys)
    who = "\n".join(described(k) for k in sorted(PEOPLE, key=lambda k: PEOPLE[k]["name"]))
    user = "\n".join(f"{n}. {lines[k]}" for n, k in enumerate(keys, 1))
    data = grader.ask_json("persona-guess", GRADER.format(who=who), user, max_tokens=800) or {}
    picked = data.get("guess") or {}
    names = {PEOPLE[k]["name"].lower(): k for k in PEOPLE}
    return {k: names.get(str(picked.get(str(n), "")).strip().lower(), "") for n, k in enumerate(keys, 1)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lessons", type=Path, required=True)
    ap.add_argument("--ids", nargs="*", default=list(PLANS))
    ap.add_argument("--grader", default="", help="the guessing model; the default is the auditor model, not the friends'")
    ap.add_argument("--out", type=Path, default=Path("persona-report.json"))
    args = ap.parse_args()
    settings = load_settings()
    model, judge = make_model(settings), make_model(settings, settings.check_model)
    grader = make_model(settings, args.grader or settings.auditor_model)
    todo = moments(args.lessons, args.ids, model)

    def run(pair):
        n, m = pair
        with ThreadPoolExecutor(5) as pool:
            lines = dict(zip(FRIENDS, pool.map(lambda k: say(model, judge, FRIENDS[k], m), FRIENDS)))
        said = {k: v for k, v in lines.items() if v}
        picked = guess(grader, said, n) if len(said) == len(FRIENDS) else {}
        return {"lesson": m["lesson"], "moment": m["moment"], "lines": lines, "guess": picked,
                "right": sum(picked.get(k) == k for k in said) if picked else None}

    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(run, enumerate(todo)))
    graded = [r for r in rows if r["right"] is not None]
    right, total = sum(r["right"] for r in graded), len(graded) * len(FRIENDS)
    per = {k: sum(r["guess"].get(k) == k for r in graded) for k in FRIENDS}
    confused: dict[str, int] = {}
    for r in graded:
        for k, g in r["guess"].items():
            if g != k:
                pair = " / ".join(sorted([PEOPLE[k]["name"], PEOPLE[g]["name"] if g else "?"]))
                confused[pair] = confused.get(pair, 0) + 1
    report = {"moments": len(rows), "graded": len(graded), "right": right, "of": total, "per_friend": per,
              "confused": dict(sorted(confused.items(), key=lambda kv: -kv[1])),
              "models": {"friend": settings.fast_model, "check": settings.check_model, "grader": args.grader or settings.auditor_model},
              "rows": rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} moments, {len(graded)} with a line from every friend. A blind reader named the right friend "
          f"{right} of {total} times ({right / max(total, 1):.0%}; chance 20%). Per friend: "
          + ", ".join(f"{PEOPLE[k]['name']} {per[k]}/{len(graded)}" for k in FRIENDS))
    if confused:
        print("Mixed up most: " + "; ".join(f"{p} {c}" for p, c in list(report["confused"].items())[:4]))


if __name__ == "__main__":
    main()
