"""`ducklet prep lesson.md`: write the lesson's rubric with the model (docs/design.md section 2)."""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from .coderun import plain, run_python
from .files import write_json
from .lessons import Section, code_of, parse_lesson, rubric_problems, tidy_rubric
from .limits import MAX_LESSON
from .llm import make_model
from .prompting import DATA_RULE, lesson_text, register

if TYPE_CHECKING:
    from .config import Settings

PYTHON = ("python", "py", "python3")
TOLD_PROBLEMS = 5  # of what is wrong with a rubric, said at once

SYSTEM = register(
    "prep",
    """You prepare a lesson for a study app in which a learner explains the lesson to a friend. Read the lesson and list the 5 to 8 points a learner must be able to explain afterwards. Each point is one idea with its reason, answerable from the lesson.

Answer with one JSON object: {"points": [{"id": "p1", "name": "2-4 words", "statement": "one sentence the learner must be able to say", "why": "one or two sentences: the reason or mechanism", "section": "s2", "terms": ["1-4 specific lowercase words or phrases the learner should produce; never very common words"], "keywords": [["alternatives for one idea", "..."], ["alternatives for the next idea"]], "misconceptions": ["a common wrong belief, in first person, one sentence"], "cloze": "the statement with its key terms replaced by ____", "links": ["ids of points this builds on"]}]}

"keywords" has 2 to 4 groups; together they mean the learner said the substance and the reason. Section ids are s1, s2, ... in the order the '## ' headings appear."""
    + DATA_RULE,
)


CODE_SYSTEM = register(
    "prep.code",
    """You prepare a session in which a student explains their own program, out loud, to a rubber duck that only asks questions. You get the problem the program solves and the program with numbered lines. The student has already said what the program does, step by step, as a plan, and seen it run; this session is about why it works. List the 4 to 7 points the student must be able to explain about their program: one part of the code each (a loop, a condition, a starting value, a data structure, a function, an edge case it handles or misses). Each point is a reason, not a description: why that part is there, what would go wrong without it or with a small change to it (a different starting value, < instead of <=, the line moved), or what happens on a telling input such as 0, an empty list or one item. Never a point that only says what a line does. Follow the order of the code.

Answer with one JSON object: {"points": [{"id": "p1", "name": "2-4 words", "statement": "one sentence the student must be able to say about why that part is there or what would break without it", "why": "one or two sentences: the mechanism behind it", "section": "the id you are given for the program's section", "lines": [first line, last line], "terms": ["1-4 specific lowercase words or phrases the student should produce; never very common words"], "keywords": [["alternatives for one idea", "..."], ["alternatives for the next idea"]], "misconceptions": ["a common wrong belief about this part, in first person, one sentence"], "cloze": "the statement with its key terms replaced by ____", "links": ["ids of points this builds on"], "case": {"ask": "the duck's question about one telling input", "call": "Python lines put after the program that run it on that input and print what comes out; empty when the input is typed in", "stdin": "what is typed into the program, line by line; empty when nothing is typed"}}]}

"keywords" has 2 to 4 groups; together they mean the student said the substance and the reason. "lines" are the lines of the program the point is about. Give a "case" to 2 or 3 points whose part is best understood by trying an input, such as an edge case; leave it out elsewhere. A case must finish at once and must not read files or use the network. When the program uses a class or function the course defines elsewhere (such as a Link class for linked lists), "call" first defines a small working version of it, then runs the program. The question in "ask" names the input but never what comes out. Write everything in English."""
    + DATA_RULE,
)


def _fit_lines(lines: object, count: int) -> list[int] | None:
    """A line range kept inside the program, or None when it is not one."""
    if not (isinstance(lines, list) and len(lines) == 2 and all(isinstance(n, int) for n in lines)):
        return None
    first, last = sorted(max(1, min(count, n)) for n in lines)
    return [first, last]


def _fit_case(case: object, lang: str) -> dict | None:
    """A point's input as text fields, or None when it has none that may run."""
    if not isinstance(case, dict) or lang not in PYTHON or not str(case.get("ask", "")).strip():
        return None
    call = str(case.get("call") or "")
    if not plain(call):
        return None
    return {"ask": " ".join(str(case["ask"]).split()), "call": call, "stdin": str(case.get("stdin") or "")}


def _put(p: dict, key: str, value: object) -> None:
    if value is None:
        p.pop(key, None)
    else:
        p[key] = value


def fit_to_program(points: list[dict], code: dict) -> None:
    """Every point is about the program: its section, its lines kept inside, its case only when it may run."""
    count = len(code["text"].splitlines())
    for p in points:
        p["section"] = code["section"]
        _put(p, "lines", _fit_lines(p.get("lines"), count))
        _put(p, "case", _fit_case(p.get("case"), code["lang"]))


def _runs(case: dict, program: str) -> bool:
    error = run_python(program, case["call"], case["stdin"])["error"]
    return "Still running" not in error and not error.startswith(("NameError", "SyntaxError", "IndentationError"))


def code_points(rubric: dict, code: dict) -> dict:
    """A code rubric fitted to its program, each case tried once: a case that does not run at all (it hangs, or
    calls something the program does not have) is dropped."""
    fit_to_program(rubric["points"], code)
    for p in rubric["points"]:
        if "case" in p and not _runs(p["case"], code["text"]):
            p.pop("case")
    return rubric


def _points_problem(sections: list[Section], code: dict | None) -> Callable[[dict], str]:
    """The check of the model's points, on a copy: what is wrong with them, so that it can be asked for again."""

    def check(data: dict) -> str:
        points = copy.deepcopy(data.get("points"))
        if code and isinstance(points, list) and all(isinstance(p, dict) for p in points):
            fit_to_program(points, code)
        return "; ".join(rubric_problems({"points": points}, sections)[:TOLD_PROBLEMS])

    return check


def _request(title: str, sections: list[Section], text: str, code: dict | None) -> tuple[str, str]:
    """The prompt and the message that ask for the points."""
    if not code:
        listing = "\n".join(f"{s.id}: {s.heading}" for s in sections)
        return SYSTEM, f"Sections:\n{lesson_text(listing)}\n\nLesson:\n{lesson_text(text)}"
    numbered = "\n".join(f"{n:3d}  {line}" for n, line in enumerate(code["text"].splitlines(), 1))
    problem = f"# {title}\n\n" + _problem(sections, code)
    return CODE_SYSTEM, (
        f"The problem:\n{lesson_text(problem)}\n\nThe program ({code['lang']}), section {code['section']}:\n"
        + lesson_text(numbered)
    )


def _problem(sections: list[Section], code: dict) -> str:
    return "\n\n".join(f"## {s.heading}\n{s.text}" for s in sections if s.id != code["section"])


def prep(settings: Settings, path: Path, tests: bool = True) -> str:
    """Writes the lesson's rubric. For a Python program, unless `tests` is False, also its tests and starter line
    (codetests.make_tests), so the problem can be opened on the Problems page. A lesson that cannot be used ends
    with SystemExit and the reason, which is for the command line."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if len(text) > MAX_LESSON:
        raise SystemExit(f"{path.name} is longer than {MAX_LESSON:,} characters. Split it into two lessons.")
    title, sections = parse_lesson(text)
    if not title or not sections:
        raise SystemExit(f"{path.name}: a lesson needs a '# Title' line and '## Section' blocks")
    model = make_model(settings, thinking="medium")
    code = code_of(sections)
    system, user = _request(title, sections, text, code)
    data = model.ask_json("prep", system, user, max_tokens=8000, check=_points_problem(sections, code))
    rubric = {"lesson": path.stem, "title": title, "points": data.get("points", [])}
    if code and isinstance(rubric["points"], list) and all(isinstance(p, dict) for p in rubric["points"]):
        code_points(rubric, code)
    problems = rubric_problems(rubric, sections)
    if problems:
        raise SystemExit("The model's rubric cannot be used: " + "; ".join(problems[:TOLD_PROBLEMS]))
    tidy_rubric(rubric, text)
    if code and tests and code["lang"] in PYTHON:
        from .codetests import make_tests

        made = make_tests(model, title, _problem(sections, code), code["text"])
        if not made["tests"]:
            raise SystemExit("none of the tests could run on the program")
        rubric |= made
    out = path.with_suffix(".rubric.json")
    write_json(out, rubric)
    return f"wrote {out.name}: {len(rubric['points'])} points"


def slug(name: str) -> str:
    """A file or folder name as an id: lowercase letters, digits and dashes."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50].strip("-")
