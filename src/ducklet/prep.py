"""`ducklet prep lesson.md`: write the lesson's rubric with the model (docs/design.md section 2)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from .lessons import code_of, parse_lesson, rubric_problems, tidy_rubric
from .llm import make_model

if TYPE_CHECKING:
    from .config import Settings

SYSTEM = """You prepare a lesson for a study app in which a learner explains the lesson to a friend. Read the lesson and list the 5 to 8 points a learner must be able to explain afterwards. Each point is one idea with its reason, answerable from the lesson.

Answer with one JSON object: {"points": [{"id": "p1", "name": "2-4 words", "statement": "one sentence the learner must be able to say", "why": "one or two sentences: the reason or mechanism", "section": "s2", "terms": ["1-4 specific lowercase words or phrases the learner should produce; never very common words"], "keywords": [["alternatives for one idea", "..."], ["alternatives for the next idea"]], "misconceptions": ["a common wrong belief, in first person, one sentence"], "cloze": "the statement with its key terms replaced by ____", "links": ["ids of points this builds on"]}]}

"keywords" has 2 to 4 groups; together they mean the learner said the substance and the reason. Section ids are s1, s2, ... in the order the '## ' headings appear."""


CODE_SYSTEM = """You prepare a session in which a student explains their own program, out loud, to a rubber duck that only asks questions. You get the problem the program solves and the program with numbered lines. The student has already said what the program does, step by step, as a plan, and seen it run; this session is about why it works. List the 4 to 7 points the student must be able to explain about their program: one part of the code each (a loop, a condition, a starting value, a data structure, a function, an edge case it handles or misses). Each point is a reason, not a description: why that part is there, what would go wrong without it or with a small change to it (a different starting value, < instead of <=, the line moved), or what happens on a telling input such as 0, an empty list or one item. Never a point that only says what a line does. Follow the order of the code.

Answer with one JSON object: {"points": [{"id": "p1", "name": "2-4 words", "statement": "one sentence the student must be able to say about why that part is there or what would break without it", "why": "one or two sentences: the mechanism behind it", "section": "SECTION", "lines": [first line, last line], "terms": ["1-4 specific lowercase words or phrases the student should produce; never very common words"], "keywords": [["alternatives for one idea", "..."], ["alternatives for the next idea"]], "misconceptions": ["a common wrong belief about this part, in first person, one sentence"], "cloze": "the statement with its key terms replaced by ____", "links": ["ids of points this builds on"], "case": {"ask": "the duck's question about one telling input, for example: What does your program print if the list is empty?", "call": "Python lines put after the program that run it on that input and print what comes out; empty when the input is typed in", "stdin": "what is typed into the program, line by line; empty when nothing is typed"}}]}

"keywords" has 2 to 4 groups; together they mean the student said the substance and the reason. "lines" are the lines of the program the point is about. Give a "case" to 2 or 3 points whose part is best understood by trying an input, such as an edge case; leave it out elsewhere. A case must finish at once and must not read files or use the network. When the program uses a class or function the course defines elsewhere (such as a Link class for linked lists), "call" first defines a small working version of it, then runs the program. The question in "ask" names the input but never what comes out. Write everything in English."""


def code_points(rubric: dict, code: dict) -> dict:
    """A code rubric's line ranges kept inside the program and its cases tried once: a case that does not run
    at all (it hangs, or calls something the program does not have) is dropped, as is any case on a program
    that is not Python."""
    from .coderun import run_python

    count = len(code["text"].splitlines())
    for p in rubric["points"]:
        p["section"] = code["section"]  # every point is about the program
        lines = p.get("lines")
        if isinstance(lines, list) and len(lines) == 2 and all(isinstance(n, int) for n in lines):
            first, last = sorted(max(1, min(count, n)) for n in lines)
            p["lines"] = [first, last]
        else:
            p.pop("lines", None)
        case = p.get("case")
        if not isinstance(case, dict) or code["lang"] not in ("python", "py") or not str(case.get("ask", "")).strip():
            p.pop("case", None)
            continue
        case = {"ask": " ".join(str(case["ask"]).split()), "call": str(case.get("call") or ""), "stdin": str(case.get("stdin") or "")}
        tried = run_python(code["text"], case["call"], case["stdin"])
        if "Still running" in tried["error"] or tried["error"].startswith(("NameError", "SyntaxError", "IndentationError")):
            p.pop("case", None)
        else:
            p["case"] = case
    return rubric


def prep(settings: Settings, path: Path, tests: bool = True) -> str:
    """Writes the lesson's rubric. For a Python program, unless `tests` is False, also its tests and starter line
    (codetests.make_tests), so the problem can be opened on the Problems page."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    title, sections = parse_lesson(text)
    if not title or not sections:
        raise SystemExit(f"{path.name}: a lesson needs a '# Title' line and '## Section' blocks")
    model = make_model(settings, thinking="medium")
    code = code_of(sections)
    if code:
        numbered = "\n".join(f"{n:3d}  {line}" for n, line in enumerate(code["text"].splitlines(), 1))
        problem = "\n\n".join(f"## {s.heading}\n{s.text}" for s in sections if s.id != code["section"])
        data = model.ask_json("prep", CODE_SYSTEM.replace("SECTION", code["section"]),
                              f"# {title}\n\n{problem}\n\nThe program ({code['lang']}):\n{numbered}", max_tokens=8000)
    else:
        listing = "\n".join(f"{s.id}: {s.heading}" for s in sections)
        data = model.ask_json("prep", SYSTEM, f"Sections:\n{listing}\n\nLesson:\n{text}", max_tokens=8000)
    rubric = {"lesson": path.stem, "title": title, "points": data.get("points", [])}
    if code and isinstance(rubric["points"], list) and all(isinstance(p, dict) for p in rubric["points"]):
        code_points(rubric, code)
    problems = rubric_problems(rubric, sections)
    if not problems:
        tidy_rubric(rubric, text)
    if problems:
        raise SystemExit("The model's rubric cannot be used: " + "; ".join(problems[:5]))
    if code and tests and code["lang"] in ("python", "py", "python3"):
        from .codetests import make_tests

        made = make_tests(model, title, problem, code["text"])
        if not made["tests"]:
            raise SystemExit("none of the tests could run on the program")
        rubric |= made
    out = path.with_suffix(".rubric.json")
    out.write_text(json.dumps(rubric, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return f"wrote {out.name}: {len(rubric['points'])} points"


def slug(name: str) -> str:
    """A file or folder name as an id: lowercase letters, digits and dashes."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50].strip("-")
