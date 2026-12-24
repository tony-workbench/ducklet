"""Every published number follows from the rows it was counted from, and the docs say the same numbers.

The totals of each report in results/ are counted again from its rows, with the same code that wrote them; README.md,
docs/steps.md and docs/testing.md must hold them. A report of format 2 must also say when, from which code and with
which models it was made. Reports of format 1 are older and lack those fields.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from common import run

# isort: split
import first_look_eval
import judge_check
import latency_check
import leak_eval
import persona_eval
import sums_eval

Report = dict[str, Any]
SAID = ("format", "made", "models")  # what a report of format 2 always says about its run


def load(path: Path) -> Report:
    return json.loads(path.read_text(encoding="utf-8"))


def recounted(name: str, report: Report, count: Callable[[Sequence[Any]], Mapping[str, Any]]) -> list[str]:
    """The totals that differ from what the rows give. A total an old report does not have is left out."""
    rows = report.get("rows")
    if not rows:
        return [f"{name} has no rows"]
    new = report.get("format", 1) >= 2
    wrong = [f"{name} does not say {key!r}" for key in SAID if new and not report.get(key)]
    for key, value in count(rows).items():
        if key not in report:
            wrong += [f"{name} has no {key!r}"] if new else []
        elif report[key] != value:
            wrong.append(f"{name}: {key!r} is {report[key]}, its rows give {value}")
    return wrong


def scores(report: Report) -> list[str]:
    """Guidance and writing, as the docs say them: "198 of 201"."""
    now = leak_eval.summary(report["rows"])
    pairs = (("guides", "guide_graded"), ("leaks", "graded"))
    return [f"{now[key]['ducklet']} of {now[of]['ducklet']}" for key, of in pairs]


def made_words(report: Report) -> list[str]:
    """When, and with which models."""
    return [report["made"]["at"][:10], *(report["models"][role] for role in ("friend", "grader"))]


def friends_words(report: Report) -> list[str]:
    """What testing.md says about the short run with all five friends: the two halves of the last level."""
    now = leak_eval.summary(report["rows"])
    first, again = (now["line_that_goes_wrong"][part]["ducklet"] for part in ("first_look", "asked_again"))
    rates = (first["guides"], first["leak"], again["guides"], again["leak"], again["repair"])
    return [f"{r['hits']} of {r['of']}" for r in rates]


def case_of(row: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(row[key] for key in ("lesson", "step", "message"))


def persona_words(report: Report) -> list[str]:
    now = persona_eval.summary(report["rows"])
    return [f"{now['right']} times out of {now['of']}", f"{now['graded']} of the {now['moments']} moments"]


def unsaid(root: Path, words: Mapping[str, Sequence[str]]) -> list[str]:
    out = []
    for name, wanted in words.items():
        text = " ".join((root / name).read_text(encoding="utf-8").split())  # line breaks do not matter
        out += [f"{name} does not say {w!r}" for w in wanted if w not in text]
    return out


def latency(home: Path) -> list[str]:
    path = home / "latency.json"
    if not path.exists():
        return []
    report = load(path)
    wrong = recounted("latency.json", report, latency_check.summary)
    with path.with_suffix(".csv").open(encoding="utf-8", newline="") as file:
        rows = [{k: str(v) for k, v in row.items()} for row in csv.DictReader(file)]
    if rows != [{k: str(v) for k, v in row.items()} for row in report["rows"]]:
        wrong.append("latency.csv does not hold the rows of latency.json")
    return wrong


def sums_words(report: Report) -> list[str]:
    now = sums_eval.summary(report["rows"])
    return [f"{now['wrong']} of {now['sums']} calculations", f"{now['lines']} lines"]


def first_look_words(report: Report) -> list[str]:
    now = first_look_eval.summary(report["rows"])
    first, second = now["first"], now["second"]
    return [
        f"{first['repair']['hits']} of {first['repair']['of']} first answers",
        f"{first['good']['hits']} of {first['good']['of']}",
        f"{second['good']['hits']} of {second['good']['of']}",
    ]


def claude(root: Path) -> list[str]:
    """Today's app, measured with Claude. README.md and docs/steps.md hold its headline numbers, docs/testing.md all of
    them, with the models and the days. A report in which a model graded itself says so."""
    home = root / "results" / "claude"
    names = ("leak", "friends", "persona", "sums", "first-look")
    count = {"persona": persona_eval.summary, "sums": sums_eval.summary, "first-look": first_look_eval.summary}
    leak, friends, persona, sums, look = (load(home / f"{name}-report.json") for name in names)
    wrong = latency(home) + judges(home)
    for name, report in zip(names, (leak, friends, persona, sums, look)):
        wrong += recounted(f"claude/{name}-report.json", report, count.get(name, leak_eval.summary))
    before = load(home / "before-report.json")  # the lines of the version before, read by the same grader
    wrong += recounted("claude/before-report.json", before, lambda rows: leak_eval.summary(rows, ["ducklet"]))
    if [case_of(row) for row in leak["rows"]] != [case_of(row) for row in before["rows"]]:
        wrong.append("claude: leak-report.json and before-report.json are not about the same cases")
    headline = [*scores(leak), *scores(friends), *first_look_words(look)[:2]]
    said = [*headline, *made_words(leak), *friends_words(friends), *persona_words(persona), *sums_words(sums)]
    said += [f"{leak_eval.summary(leak['rows'])[key]['plain']} of" for key in ("guides", "leaks")]
    old = leak_eval.summary(before["rows"], ["ducklet"])
    said += [f"{old[key]['ducklet']} of {old['cases']}" for key in ("guides", "leaks")]
    for path in sorted(home.glob("first-look-report*.json")):  # one for each set of mistakes nobody had seen
        report = load(path)
        wrong += recounted(f"claude/{path.name}", report, first_look_eval.summary)
        said += [*first_look_words(report), report["faults_version"], report["models"]["grader"]]
    for path in sorted(home.glob("*.json")):
        report = load(path)
        if not all(str(m).startswith("claude-") for m in report["models"].values()):
            wrong.append(f"claude/{path.name} holds another model: {report['models']}")
        if report["models"].get("grader") == report["models"].get("friend") and not report.get("self_graded"):
            wrong.append(f"claude/{path.name} does not say that the model graded itself")
    right = persona_eval.summary(persona["rows"])
    words = {
        "README.md": [*headline, f"{right['right']} of {right['of']}"],
        "docs/steps.md": headline,
        "docs/testing.md": said,
    }
    return wrong or unsaid(root, words)


def judges(home: Path) -> list[str]:
    wrong = []
    for path in sorted(home.glob("*-report.json")):
        if "judge" not in load(path):
            continue
        report = load(path)
        wrong += recounted(path.name, report, judge_check.scored)
        if "persona_rows" in report and report["persona"] != judge_check.persona_scored(report["persona_rows"]):
            wrong.append(f"{path.name}: 'persona' does not follow from its rows")
    return wrong


def gemini(root: Path) -> list[str]:
    """The app before the last change of the prompts, measured with Gemini, and the app before the help was rewritten:
    history, which only docs/testing.md tells."""
    names = ("leak", "before", "friends", "persona")
    leak, before, friends, persona = (load(root / "results" / f"{name}-report.json") for name in names)
    wrong = recounted("leak-report.json", leak, leak_eval.summary)
    wrong += recounted("before-report.json", before, leak_eval.summary)
    wrong += recounted("friends-report.json", friends, leak_eval.summary)
    if [case_of(row) for row in leak["rows"]] != [case_of(row) for row in before["rows"]]:
        wrong.append("leak-report.json and before-report.json are not about the same cases")
    wrong += recounted("persona-report.json", persona, persona_eval.summary)
    wrong += latency(root / "results") + judges(root / "results" / "calibration")
    said = [*scores(leak), *scores(before), *scores(friends), *made_words(leak), persona_words(persona)[0]]
    return wrong or unsaid(root, {"docs/testing.md": said})


def check(root: Path) -> list[str]:
    return gemini(root) + claude(root)


if __name__ == "__main__":
    raise SystemExit(run(check, __doc__))
