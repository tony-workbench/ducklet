"""Lessons (Markdown) and their rubrics (JSON). See docs/design.md sections 1 and 2."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

LESSON_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")
STATUSES = ("unseen", "vague", "wrong", "clear")


@dataclass
class Section:
    id: str
    heading: str
    text: str


@dataclass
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
    title, sections, heading, buf = "", [], None, []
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
        groups = [g for g in p.get("keywords") or []
                  if isinstance(g, list) and any(isinstance(a, str) and a.lower() in own for a in g)]
        if terms:
            p["terms"] = terms
        if groups:
            p["keywords"] = groups
        if isinstance(p.get("links"), list):
            p["links"] = [link for link in p["links"] if link in ids and link != p.get("id")]
    return rubric


def rubric_problems(rubric: dict, sections: list[Section]) -> list[str]:
    """Why a rubric cannot be used, in words. Empty when it is fine."""
    out: list[str] = []
    if not isinstance(rubric, dict):
        return ["a rubric is one JSON object"]
    points = rubric.get("points")
    if not isinstance(points, list) or not 3 <= len(points) <= 10:
        return ["a rubric needs 3 to 10 points"]
    ids = [p.get("id") for p in points if isinstance(p, dict) and isinstance(p.get("id"), str)]
    if len(ids) != len(points):
        return ["every point needs a text id"]
    sids = {s.id for s in sections}
    for p in points:
        if not isinstance(p, dict):
            out.append("a point is not an object")
            continue
        pid = p.get("id", "?")
        for key in ("id", "name", "statement", "why", "section", "cloze"):
            if not isinstance(p.get(key), str) or not p[key].strip():
                out.append(f"{pid}: {key} is missing")
        if p.get("section") not in sids:
            out.append(f"{pid}: section {p.get('section')!r} is not in the lesson")
        for key in ("terms", "keywords", "misconceptions"):
            if not isinstance(p.get(key), list) or not p[key]:
                out.append(f"{pid}: {key} is missing")
        if not all(isinstance(t, str) and t.strip() for t in p.get("terms") or []) or \
                not all(isinstance(m, str) and m.strip() for m in p.get("misconceptions") or []):
            out.append(f"{pid}: terms and misconceptions are lists of text")
        if not all(isinstance(g, list) and g and all(isinstance(a, str) and a for a in g) for g in p.get("keywords") or []):
            out.append(f"{pid}: keywords is a list of groups of text")
        if "lines" in p and not (isinstance(p["lines"], list) and len(p["lines"]) == 2 and all(isinstance(n, int) for n in p["lines"])
                                 and 1 <= p["lines"][0] <= p["lines"][1]):
            out.append(f"{pid}: lines is [first, last]")
        if "case" in p and not (isinstance(p["case"], dict) and isinstance(p["case"].get("ask"), str) and p["case"]["ask"].strip()
                                and all(isinstance(p["case"].get(k, ""), str) for k in ("call", "stdin"))):
            out.append(f"{pid}: case is {{ask, call, stdin}}")
        if not isinstance(p.get("links") or [], list):
            out.append(f"{pid}: links is a list")
        if isinstance(p.get("links") or [], list) and any(link not in ids for link in p.get("links") or []):
            out.append(f"{pid}: links to a point that does not exist")
    if len(set(ids)) != len(ids):
        out.append("two points share an id")
    return out


def load_lesson(path: Path) -> Lesson:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    title, sections = parse_lesson(text)
    if not title or not sections:
        raise ValueError(f"{path.name}: a lesson needs a '# Title' line and '## Section' blocks")
    lesson = Lesson(path.stem, path.parent.name, title, sections, text, path)
    rubric_path = path.with_suffix(".rubric.json")
    if rubric_path.is_file():
        rubric = json.loads(rubric_path.read_text(encoding="utf-8"))
        problems = rubric_problems(rubric, sections)
        if problems:
            raise ValueError(f"{rubric_path.name}: " + "; ".join(problems[:5]))
        lesson.points = rubric["points"]
    return lesson


def list_lessons(folder: Path, need_rubric: bool = True) -> list[Lesson]:
    """Every lesson under `folder` (one level of sets), sorted by set then title. A broken file is skipped."""
    out: list[Lesson] = []
    for path in sorted(Path(folder).glob("*/*.md")):
        if not LESSON_ID.match(path.stem):
            continue
        try:
            lesson = load_lesson(path)
        except (OSError, ValueError, AttributeError, TypeError, KeyError):
            continue
        if lesson.points or not need_rubric:
            out.append(lesson)
    return sorted(out, key=lambda l: (l.set, l.title.lower()))


def find_lesson(folder: Path, lesson_id: str) -> Lesson | None:
    """`set/id` or a bare `id` (first match)."""
    if not re.fullmatch(r"[a-z0-9-]+(/[a-z0-9-]+)?", lesson_id or ""):
        return None
    for lesson in list_lessons(folder):
        if lesson_id in (lesson.id, f"{lesson.set}/{lesson.id}"):
            return lesson
    return None


def shown(path: Path, root: Path) -> str:
    """`path` as it is shown to the user: from the project folder when it is inside it, else in full (a lesson
    folder set with STUDYFRIEND_LESSONS may be anywhere)."""
    try:
        return str(Path(path).relative_to(root))
    except ValueError:
        return str(path)
