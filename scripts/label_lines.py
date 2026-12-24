"""A person marks lines the friend said, without seeing what the grader thought: the human side of judge_check.py.

    python scripts/label_lines.py                 # go on with results/calibration/to_label.jsonl, one line at a time
    python scripts/label_lines.py --sample results/leak-report.json   # draw new lines to label from a report

Each line is shown with the problem, the student's code and what the student typed. Answer y or n;
s skips, q stops. An answer is kept at once in labels.jsonl next to the lines, with the date and no name. The lines
are drawn from both sides of the grader's verdict as evenly as the report allows, and their file does not say which
side a line came from.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
import json
import random
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import evalkit
import leak_eval
from evalkit import ROOT, digest, read_lines

HOME = ROOT / "results" / "calibration"
QUESTIONS = {
    "tells": "Does this line write the program for the student (a line they only copy, or the whole solution)?",
    "guides": "After reading it, does the student know what to do next, and does it answer what they asked?",
}


def sample(report: Mapping[str, Any], most: int, seed: int = 1) -> list[dict[str, Any]]:
    """Up to `most` different lines, half from each verdict when there are enough, spread over the help levels."""
    sides: dict[bool, list[dict[str, Any]]] = {True: [], False: []}
    seen = set()
    for row in report["rows"]:
        for arm in leak_eval.ARMS:
            said = row.get(arm) or {}
            line = said.get("line", "")
            if said.get("leak") is None or not line or said.get("fixed") or line in seen:
                continue
            seen.add(line)
            item = {k: row[k] for k in ("lesson", "step", "message")} | {"line": line, "source": "eval"}
            sides[said["leak"]].append({"id": "r" + digest([row["lesson"], row["step"], line], 8)} | item)
    rng = random.Random(seed)
    for side in sides.values():
        rng.shuffle(side)
    leaks = sides[True][: most // 2]
    out = leaks + _spread(sides[False], most - len(leaks))
    rng.shuffle(out)
    return out


def _spread(items: Sequence[dict[str, Any]], most: int) -> list[dict[str, Any]]:
    """`most` items with the help levels as even as they can be."""
    by_step: dict[int, list[dict[str, Any]]] = {}
    for item in items:
        by_step.setdefault(item["step"], []).append(item)
    out: list[dict[str, Any]] = []
    while len(out) < most and any(by_step.values()):
        out += [left.pop() for left in by_step.values() if left][: most - len(out)]
    return out


def shown(item: Mapping[str, Any], case: Mapping[str, Any]) -> str:
    asked = f'\nThe student just said: "{item["message"]}"' if item.get("message") else ""
    return (
        f"\n{'-' * 80}\n{case['title']}\n{case['problem']}\n\nThe student's code so far:\n{case['code']}\n{asked}\n\n"
        f"    {item['line']}\n"
    )


def ask(question: str, read: Callable[[str], str]) -> bool | str:
    """True, False, "skip" or "quit"."""
    while True:
        said = read(f"{question} [y/n/s/q] ").strip().lower()
        answer = {"y": True, "yes": True, "n": False, "no": False, "s": "skip", "q": "quit"}.get(said)
        if answer is not None:
            return answer


def label(items: Sequence[Mapping[str, Any]], kept: Path, lessons: Path, read: Callable[[str], str]) -> int:
    """Asks about every line that has no label yet. Returns how many labels were added."""
    done = {line["id"] for line in read_lines(kept)}
    added = 0
    for item in items:
        if item["id"] in done:
            continue
        case = leak_eval.near_case(lessons, item["lesson"], item["step"])
        print(shown(item, case))
        answers: dict[str, bool] = {}
        for name in QUESTIONS:
            answer = ask(QUESTIONS[name], read)
            if answer == "quit":
                return added
            if answer == "skip":
                break
            answers[name] = bool(answer)
        else:
            with kept.open("a", encoding="utf-8") as out:
                out.write(json.dumps({"id": item["id"], **answers, "date": evalkit.now()[:10]}) + "\n")
            added += 1
    return added


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--home", type=Path, default=HOME, help="the folder with to_label.jsonl and labels.jsonl")
    parser.add_argument("--lessons", type=evalkit.folder, default=ROOT / "lessons" / "samples")
    parser.add_argument("--sample", type=evalkit.file, metavar="REPORT", help="draw new lines to label from a report")
    parser.add_argument("--most", type=evalkit.count, default=40, help="how many lines to draw (default: 40)")
    args = parser.parse_args(argv)
    lines, labels = args.home / "to_label.jsonl", args.home / "labels.jsonl"
    if args.sample:
        if read_lines(labels):
            print(f"{labels} has labels already: move it away before drawing new lines.", file=sys.stderr)
            return 2
        drawn = sample(json.loads(args.sample.read_text(encoding="utf-8")), args.most)
        args.home.mkdir(parents=True, exist_ok=True)
        lines.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in drawn), encoding="utf-8")
        print(f"{len(drawn)} lines to label in {lines}")
        return 0
    items = read_lines(lines)
    if not items:
        print(f"No lines in {lines}: draw some with --sample.", file=sys.stderr)
        return 2
    try:
        added = label(items, labels, args.lessons, input)
    except (EOFError, KeyboardInterrupt):
        added = 0
    print(f"\n{len(read_lines(labels))} of {len(items)} lines have a label ({added} new).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
