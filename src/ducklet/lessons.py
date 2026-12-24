"""Lessons (Markdown) and their rubrics (JSON). See docs/design.md sections 1 and 2.

A lesson is read once and kept while its files stay the same, and everyone gets the same object: it is never changed.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .files import read_text
from .log import warn
from .state import LessonId

LESSON_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")
STATUSES = ("unseen", "vague", "wrong", "clear")


@dataclass(frozen=True)
class Section:
    id: str
    heading: str
    text: str


@dataclass(frozen=True)
class Lesson:
    id: str
    set: str
    title: str
    sections: list[Section]
    text: str
    path: Path
    points: list[dict] = field(default_factory=list)

    @property
    def sha(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()[:16]

    def section(self, sid: str) -> Section | None:
        return next((s for s in self.sections if s.id == sid), None)

    def point(self, pid: str) -> dict | None:
        return next((p for p in self.points if p["id"] == pid), None)

    @property
    def code(self) -> dict | None:
        """The learner's program, for a lesson about their own code: {"lang", "text", "section"}, or None."""
        return code_of(self.sections)


CODE_HEADING = re.compile(r"^(your|my|the)\s+(code|program|solution)$", re.I)
FENCE = re.compile(r"^```\s*([\w+#-]*)\s*\n(.*?)\n```\s*$", re.S)


def code_of(sections: list[Section]) -> dict | None:
    """The program of a code lesson: the one fenced block of its "## Your code" section."""
    for sec in sections:
        if CODE_HEADING.match(sec.heading.strip()):
            found = FENCE.match(sec.text.strip())
            if found and found.group(2).strip():
                return {"lang": (found.group(1) or "text").lower(), "text": found.group(2).rstrip(), "section": sec.id}
    return None


def parse_lesson(text: str) -> tuple[str, list[Section]]:
    title, heading = "", None
    sections: list[Section] = []
    buf: list[str] = []
    for line in text.splitlines():
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif line.startswith("## "):
            if heading is not None:
                sections.append(Section(f"s{len(sections) + 1}", heading, "\n".join(buf).strip()))
            heading, buf = line[3:].strip(), []
        elif heading is not None:
            buf.append(line)
    if heading is not None:
        sections.append(Section(f"s{len(sections) + 1}", heading, "\n".join(buf).strip()))
    return title, sections


def tidy_rubric(rubric: dict, lesson_text: str) -> dict:
    """A model-written rubric with the slips a model often makes taken out, so a learner who says a point in the
    lesson's own words is given it: terms the lesson never uses, keyword groups the point's own statement and
    reason would not pass, and links to nothing. A list is never left empty."""
    low = lesson_text.lower()
    points = [p for p in rubric.get("points") or [] if isinstance(p, dict)]
    ids = {p.get("id") for p in points}
    for p in points:
        own = f"{p.get('statement', '')} {p.get('why', '')}".lower()
        terms = [t for t in p.get("terms") or [] if isinstance(t, str) and t.lower() in low]
        groups = [
            g
            for g in p.get("keywords") or []
            if isinstance(g, list) and any(isinstance(a, str) and a.lower() in own for a in g)
        ]
        if terms:
            p["terms"] = terms
        if groups:
            p["keywords"] = groups
        if isinstance(p.get("links"), list):
            p["links"] = [link for link in p["links"] if link in ids and link != p.get("id")]
    return rubric


TEXT_FIELDS = ("id", "name", "statement", "why", "section", "cloze")
LIST_FIELDS = ("terms", "keywords", "misconceptions")


def _texts(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(t, str) and t.strip() for t in value)


def _groups(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(g, list) and g and all(isinstance(a, str) and a for a in g) for g in value
    )


def _line_range(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(isinstance(n, int) for n in value)
        and 1 <= value[0] <= value[1]
    )


def _case(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("ask"), str)
        and bool(value["ask"].strip())
        and all(isinstance(value.get(k, ""), str) for k in ("call", "stdin"))
    )


def _point_problems(p: dict, sids: set[str], ids: list[str]) -> list[str]:
    out = [f"{key} is missing" for key in TEXT_FIELDS if not isinstance(p.get(key), str) or not p[key].strip()]
    if p.get("section") not in sids:
        out.append(f"section {p.get('section')!r} is not in the lesson")
    out += [f"{key} is missing" for key in LIST_FIELDS if not isinstance(p.get(key), list) or not p[key]]
    if not _texts(p.get("terms") or []) or not _texts(p.get("misconceptions") or []):
        out.append("terms and misconceptions are lists of text")
    if not _groups(p.get("keywords") or []):
        out.append("keywords is a list of groups of text")
    if "lines" in p and not _line_range(p["lines"]):
        out.append("lines is [first, last]")
    if "case" in p and not _case(p["case"]):
        out.append("case is {ask, call, stdin}")
    links = p.get("links") or []
    if not isinstance(links, list):
        out.append("links is a list")
    elif any(link not in ids for link in links):
        out.append("links to a point that does not exist")
    return out


def rubric_problems(rubric: Any, sections: list[Section]) -> list[str]:
    """Why a rubric cannot be used, in words. Empty when it is fine."""
    if not isinstance(rubric, dict):
        return ["a rubric is one JSON object"]
    points = rubric.get("points")
    if not isinstance(points, list) or not 3 <= len(points) <= 10:
        return ["a rubric needs 3 to 10 points"]
    ids = [p["id"] for p in points if isinstance(p, dict) and isinstance(p.get("id"), str)]
    if len(ids) != len(points):
        return ["every point needs a text id"]
    sids = {s.id for s in sections}
    out = [f"{p['id']}: {problem}" for p in points for problem in _point_problems(p, sids, ids)]
    if len(set(ids)) != len(ids):
        out.append("two points share an id")
    return out


# --- reading ------------------------------------------------------------------------------------------------------


class _Kept:
    """What was read from files, kept until one of them changes. A file that cannot be used is kept as such, so it is
    reported once and not on every request."""

    def __init__(self) -> None:
        self._all: dict[Path, tuple[tuple, Any]] = {}
        self._lock = threading.Lock()

    def get(self, path: Path, stamp: tuple, read: Callable[[Path], Any]) -> Any:
        with self._lock:
            kept = self._all.get(path)
        if kept is None or kept[0] != stamp:
            kept = (stamp, read(path))
            with self._lock:
                self._all[path] = kept
        return kept[1]


_lessons, _rubrics = _Kept(), _Kept()
UNUSABLE = (OSError, ValueError, AttributeError, TypeError, KeyError, RecursionError)  # of a file someone edited


def _stamp(path: Path) -> tuple[int, int] | None:
    """When a file changed last and its size; None when there is none."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def _read_rubric(path: Path) -> dict:
    try:
        data = json.loads(read_text(path))
        if not isinstance(data, dict):
            raise ValueError("a rubric is one JSON object")
    except UNUSABLE as exc:
        warn("damaged_file", exc, file=path.name)
        return {}
    return data


def rubric_of(lesson: Lesson) -> dict:
    """The lesson's rubric file: its points, and for a program its tests, starter and example. {} when there is none
    or it cannot be read (reported once)."""
    path = Path(lesson.path).with_suffix(".rubric.json")
    stamp = _stamp(path)
    return _rubrics.get(path, stamp, _read_rubric) if stamp else {}


def load_lesson(path: Path) -> Lesson:
    """The lesson in this file with its points. ValueError when the file or its rubric cannot be used."""
    path = Path(path)
    text = read_text(path)
    title, sections = parse_lesson(text)
    if not title or not sections:
        raise ValueError(f"{path.name}: a lesson needs a '# Title' line and '## Section' blocks")
    rubric_path, points = path.with_suffix(".rubric.json"), []
    if rubric_path.is_file():
        rubric = json.loads(read_text(rubric_path))
        problems = rubric_problems(rubric, sections)
        if problems:
            raise ValueError(f"{rubric_path.name}: " + "; ".join(problems[:5]))
        points = rubric["points"]
    return Lesson(path.stem, path.parent.name, title, sections, text, path, points)


def _load_or_report(path: Path) -> Lesson | None:
    try:
        return load_lesson(path)
    except UNUSABLE as exc:
        warn("damaged_file", exc, file=f"{path.parent.name}/{path.name}")
        return None


def list_lessons(folder: Path, need_rubric: bool = True) -> list[Lesson]:
    """Every lesson under `folder` (one level of sets), sorted by set then title. A broken file is left out and
    reported on stderr."""
    out: list[Lesson] = []
    for path in sorted(Path(folder).glob("*/*.md")):
        if not LESSON_ID.match(path.stem):
            continue
        stamp = (_stamp(path), _stamp(path.with_suffix(".rubric.json")))
        lesson = _lessons.get(path, stamp, _load_or_report)
        if lesson is not None and (lesson.points or not need_rubric):
            out.append(lesson)
    return sorted(out, key=lambda l: (l.set, l.title.lower()))


def find_lesson(folder: Path, lesson_id: LessonId) -> Lesson | None:
    """`set/id` or a bare `id` (first match)."""
    if not re.fullmatch(r"[a-z0-9-]+(/[a-z0-9-]+)?", lesson_id or ""):
        return None
    for lesson in list_lessons(folder):
        if lesson_id in (lesson.id, f"{lesson.set}/{lesson.id}"):
            return lesson
    return None


def shown(path: Path, root: Path) -> str:
    """`path` as it is shown to the user: from the project folder when it is inside it, else in full (a lesson
    folder set with DUCKLET_LESSONS may be anywhere)."""
    try:
        return str(Path(path).relative_to(root))
    except ValueError:
        return str(path)
