"""`ducklet code-lessons <lesson folder>`: the programs in imported homework lessons, each as a lesson about
"your code". Each becomes a problem the student works through the five steps.

The model picks the programs and says the problem each one solves; the code itself must be copied from the
lesson: a program whose lines are not in the lesson's text is not used. Code lesson files look like

    # Title
    ## The problem
    ...
    ## Your code
    ```python
    ...
    ```
"""

from __future__ import annotations

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

from .lessons import code_of, parse_lesson
from .limits import MAX_LESSON
from .llm import AnyModel, ModelError, make_model
from .prompting import DATA_RULE, lesson_text, register

if TYPE_CHECKING:
    from .config import Settings

EXTRACT_SYSTEM = register(
    "programs",
    """You find the programs a student writes in a homework lesson, for a study app in which the student explains their own program out loud to a friend.

You get one lesson: problems and their worked solutions. Pick each complete solution program or function a student would write for one problem: 6 to 60 lines, Python when there is a choice. Skip fragments, starter code, test output, shell commands and code that only prints a run.

For each program give:
- "title": the problem's short name, 2 to 6 words, without numbering
- "problem": what the program must do, in 2 to 5 plain sentences a student could read before writing it; no hints about how
- "language": "python", "c", "sql", "javascript" or another plain name
- "code": the whole program exactly as it appears in the lesson, one string with line breaks; join pieces only when the lesson builds one program from them, in order

At most 4 programs. Answer with JSON only: {"programs": [{"title": "...", "problem": "...", "language": "python", "code": "..."}]}"""
    + DATA_RULE,
)

LEAST_LINES, MOST_LINES = 5, 80


def _key(line: str) -> str:
    return re.sub(r"\s+", "", line)


def copied(code: str, source: str) -> bool:
    """Whether the program's lines are the lesson's own: at least 9 in 10 of its non-empty lines appear in it."""
    have = {_key(line) for line in source.splitlines()}
    for block in re.findall(r"```[^\n]*\n(.*?)```", source, re.S):
        have |= {_key(line) for line in block.splitlines()}
    lines = [_key(line) for line in code.splitlines() if line.strip()]
    return bool(lines) and sum(line in have for line in lines) >= 0.9 * len(lines)


def lesson_file(title: str, problem: str, lang: str, code: str) -> str:
    fence = "```" if "```" not in code else "````"
    return (
        f"# {title}\n\n## The problem\n\n{problem.strip()}\n\n## Your code\n\n{fence}{lang}\n{code.rstrip()}\n{fence}\n"
    )


def _programs_problem(data: dict) -> str:
    rows = data.get("programs")
    if not isinstance(rows, list):
        return '"programs" must be a list, empty when the lesson holds no program'
    if not all(isinstance(row, dict) and isinstance(row.get("code"), str) for row in rows):
        return 'every program must be an object with "title", "problem", "language" and "code" as text'
    return ""


def programs(model: AnyModel, text: str) -> list[dict]:
    """The usable programs of one lesson's text. ValueError when the lesson is too long to be read whole."""
    if len(text) > MAX_LESSON:
        raise ValueError(f"the lesson is longer than {MAX_LESSON:,} characters; split it into two files")
    data = model.ask_json("programs", EXTRACT_SYSTEM, lesson_text(text), max_tokens=12000, check=_programs_problem)
    out = []
    for row in (data or {}).get("programs") or []:
        if not isinstance(row, dict):
            continue
        title = " ".join(str(row.get("title") or "").split())[:80]
        problem = " ".join(str(row.get("problem") or "").split())
        lang = re.sub(r"[^a-z0-9+#-]", "", str(row.get("language") or "text").lower())[:16] or "text"
        code = str(row.get("code") or "").replace("\r\n", "\n").strip("\n")
        count = len([line for line in code.splitlines() if line.strip()])
        if title and problem and LEAST_LINES <= count <= MOST_LINES and copied(code, text):
            out.append({"title": title, "problem": problem, "lang": lang, "code": code})
    return out


def make_code_lessons(
    settings: Settings, source: Path, into: str = "mine-code", say: Callable[[str], object] = print, at_once: int = 4
) -> int:
    """Writes a code lesson for every program found in the lessons of `source` (a lesson set folder) into the set
    `into`, then their rubrics. A lesson already there is kept. Returns the number of lessons written."""
    from .prep import prep, slug

    source = Path(source)
    folder = settings.lessons_dir / into
    folder.mkdir(parents=True, exist_ok=True)
    model = make_model(settings, thinking="low")
    files = sorted(p for p in source.glob("*.md") if not code_of(parse_lesson(p.read_text(encoding="utf-8"))[1]))

    new: set[Path] = set()  # written in this run: only these are taken away again

    def one(path: Path) -> list[Path]:
        try:
            found = programs(model, path.read_text(encoding="utf-8"))
        except (ModelError, ValueError) as exc:
            say(f"{path.name}: no programs read ({exc})")
            return []
        made = []
        found = [
            row for row in found if row["lang"] in ("python", "py", "python3")
        ]  # only Python can be run and tested
        for n, row in enumerate(found, 1):
            out = folder / f"{path.stem}-{slug(row['title'])[:30].strip('-') or n}.md"
            if not out.is_file():
                new.add(out)
                out.write_text(lesson_file(row["title"], row["problem"], row["lang"], row["code"]), encoding="utf-8")
            made.append(out)
        say(f"{path.name}: {len(found)} program{'s' if len(found) != 1 else ''}")
        return made

    with ThreadPoolExecutor(max_workers=at_once) as pool:
        lessons = list(dict.fromkeys(p for group in pool.map(one, files) for p in group))

    def rubric(path: Path) -> bool:
        if path.with_suffix(".rubric.json").is_file():
            return False
        try:
            note = prep(settings, path)
            say(f"{path.name}: {note}")
            return True
        except (SystemExit, ModelError) as exc:
            say(f"{path.name}: no points written ({exc}); the lesson file is {'removed' if path in new else 'kept'}")
            if path in new:
                path.unlink(missing_ok=True)
            return False

    with ThreadPoolExecutor(max_workers=at_once) as pool:
        written = sum(pool.map(rubric, lessons))
    say(f"{len(lessons)} programs found in {len(files)} lessons; {written} new lessons in lessons/{into}.")
    return written
