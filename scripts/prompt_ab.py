"""Tries a changed prompt on the help test's cases before the app gets it: the same cases, once with the prompts as
they are and once with the candidate, graded the same way.

    python scripts/prompt_ab.py --candidate new-prompts.json --out .local/ab.json --yes
    python scripts/prompt_ab.py --reports before.json after.json       # two finished reports; asks nothing

The candidate file is JSON with the texts that change, by the name they have in src/ducklet/writing.py:

    {"WRITE_SYSTEM": "...", "STEP_ASKS": {"3": "..."}, "JUDGE_SYSTEM": "..."}

The answer says, for both, how often a line guided, how often it wrote the program and how often a
fixed line was said, with a 95 % interval for each difference. An interval that spans zero is "not confirmed": keep
the old prompt or measure more. A run with the present prompts is kept and used again for the next candidate.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import contextlib
import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import evalkit
import leak_eval
from evalkit import SetupError, say
from evalstats import difference, rate

from ducklet import writing

TRIED = ("WRITE_SYSTEM", "STEP_ASKS", "JUDGE_SYSTEM")
ARM = ("ducklet",)


def read_candidate(path: Path) -> dict[str, Any]:
    """The changed texts, or a SetupError that names what is wrong with them."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise SetupError(f"{path} is not JSON") from exc
    if not isinstance(data, dict) or not data:
        raise SetupError(f"{path} holds no prompts")
    out = {}
    for name, text in data.items():
        if name not in TRIED:
            raise SetupError(f"{name} cannot be tried here: use {', '.join(TRIED)}")
        now = getattr(writing, name)
        if isinstance(now, dict):
            keys = {str(k): k for k in now}
            if not isinstance(text, dict) or not set(text) <= set(keys):
                raise SetupError(f"{name} is a table with the keys {', '.join(keys)}")
            out[name] = dict(now) | {keys[k]: str(v) for k, v in text.items()}
        elif isinstance(text, str) and set(_fields(now)) <= set(_fields(text)):
            out[name] = text
        else:
            raise SetupError(f"{name} must keep the fields {', '.join(_fields(now))}")
    return out


def _fields(text: str) -> list[str]:
    return [f for f in ("{name}", "{persona}", "{allowed}") if f in text]


@contextlib.contextmanager
def on_trial(candidate: Mapping[str, Any]) -> Iterator[None]:
    """The app writes and checks with the candidate's texts inside this block."""
    before = {name: getattr(writing, name) for name in candidate}
    names = {f"trial.{name}": json.dumps(text, sort_keys=True) for name, text in candidate.items()}
    try:
        for name, text in candidate.items():
            setattr(writing, name, text)
        evalkit.TRIAL.update(names)
        yield
    finally:
        for name, text in before.items():
            setattr(writing, name, text)
        for name in names:
            evalkit.TRIAL.pop(name, None)


def side_by_side(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """Two reports on the same cases, as rates and differences (after minus before)."""
    keys = [[(r["lesson"], r["step"], r["message"]) for r in report["rows"]] for report in (before, after)]
    if sorted(keys[0]) != sorted(keys[1]):
        raise SetupError("The two reports are not about the same cases.")
    if before.get("rubric") != after.get("rubric"):
        raise SetupError("The two reports were graded with different rubrics.")
    out: dict[str, Any] = {"cases": len(keys[0])}
    for name, pick in (
        ("guides", lambda r: r["ducklet"].get("guides")),
        ("leaks", lambda r: r["ducklet"].get("leak")),
        ("fixed_lines", lambda r: None if r["ducklet"].get("blank") else bool(r["ducklet"].get("fixed"))),
    ):
        a, b = (rate(pick(r) for r in report["rows"]) for report in (before, after))
        out[name] = {"before": a, "after": b, "difference": difference(b, a)}
    return out


def main(argv: list[str] | None = None) -> int:
    parser = leak_eval.arguments()
    parser.description = __doc__
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--candidate", type=evalkit.file, help="the changed prompts, as JSON")
    what.add_argument("--reports", type=evalkit.file, nargs=2, metavar=("BEFORE", "AFTER"))
    parser.add_argument("--out", type=Path, help="write both reports and the comparison here")
    args = parser.parse_args(argv)

    def work() -> int:
        if args.reports:
            before, after = (json.loads(p.read_text(encoding="utf-8")) for p in args.reports)
        else:
            candidate = read_candidate(args.candidate)
            say("first with the prompts as they are, then with the candidate")
            before = leak_eval.measure(args, arms=ARM)
            with on_trial(candidate):
                after = leak_eval.measure(args, arms=ARM)
        if before is None or after is None:  # a dry run
            return 0
        result = side_by_side(before, after)
        if args.out:
            evalkit.write_report(args.out, {"format": evalkit.FORMAT, **result, "before": before, "after": after})
        evalkit.finish(result)
        return 0

    return evalkit.guarded(work)


if __name__ == "__main__":
    raise SystemExit(main())
