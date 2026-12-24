"""The API for code lessons: write, trace, explain, and adding your own problem. Part of `App` (app.py).

Explain turns the learner's own passing program into a lesson of its own in the hidden set `mine-explained`, with
points written for that program, and starts the ordinary session on it: the same friend, First Principles
questions, thought bubbles, hints, cards and recap, about the code the learner wrote.

Two locks per attempt. `_held` is short: reading, deciding and saving; a test run at most. `_working` is held while a
model works for this attempt, so two presses do not ask twice; it never stops the page from reading the attempt or
running the tests. A model is never asked while `_held` is held.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import codetests, log
from .coding import Coding, HelpAsk
from .config import FRIENDS, Settings
from .errors import Answer, fail, not_found, trouble
from .files import write_bytes, write_json
from .lessons import Lesson, find_lesson, list_lessons, load_lesson, rubric_of
from .limits import MAX_ANSWER_TEXT, MAX_CODE, MAX_HELP_MESSAGE, MAX_PLAN, MAX_PROBLEM, MAX_TITLE, MAX_WORKING
from .llm import ModelError, make_model
from .locks import Locks
from .practice import due_practice, skill_map
from .prep import slug
from .problem import is_code_lesson, problem_of, starter_of, tests_of
from .sessionview import only
from .state import Attempt, AttemptId, HelpEntry, LessonId
from .twins import PRACTICE

if TYPE_CHECKING:
    from .store import Store
    from .trace import Tracer

EXPLAINED = "mine-explained"  # the learner's own programs, made into lessons when they explain them
ADDED = "mine-code"  # problems the learner added with "Add your own code"
# The sets Ducklet itself puts lessons in, and whether the home page lists them. Any other folder is the learner's own.
SETS = {"samples": True, ADDED: True, EXPLAINED: False, PRACTICE: False}

SNAPSHOT_SHOWN = ("code", "tests", "predictions", "help")  # of what an explanation was about, for the page

NOT_RUN = f"Send code as text, up to {MAX_CODE:,} characters. Nothing was run."
NO_ANSWER = "Your friend could not answer just now. Try again in a moment."
NOT_ACTED = "Your friend could not act it out just now. Try again in a moment."
NOT_READ = "Your friend could not read your code just now. Try again in a moment."
NOT_PREPARED = "The problem could not be prepared just now. Nothing was added. Try again in a moment."


def lesson_text(title: str, problem: str, code: str) -> str:
    return f"# {title}\n\n## The problem\n\n{problem.strip()}\n\n## Your code\n\n```python\n{code.rstrip()}\n```\n"


def _text(body: dict, key: str) -> str:
    return str(body.get(key) or "")


def _too_long(what: str, most: int) -> Answer:
    return fail(400, f"{what} can have up to {most:,} characters.", "too_long")


def _code_problem(body: dict) -> Answer | None:
    code = body.get("code", "")
    if not isinstance(code, str):
        return fail(400, NOT_RUN)
    return fail(400, NOT_RUN, "too_long") if len(code) > MAX_CODE else None


def _free_path(folder: Path, base: str) -> Path:
    """A lesson file of this name that does not exist yet."""
    path, n = folder / f"{base}.md", 2
    while path.exists():
        path, n = folder / f"{base}-{n}.md", n + 1
    return path


def _remove(path: Path) -> None:
    """Takes a half-made lesson away again."""
    path.unlink(missing_ok=True)
    path.with_suffix(".rubric.json").unlink(missing_ok=True)


class CodeApp:
    """Mixed into App."""

    settings: Settings
    store: Store
    tracer: Tracer
    _coding_obj: Coding | None = None
    _held, _working, _starting, _adding = Locks(), Locks(), Locks(), Locks()

    if TYPE_CHECKING:

        def has_service(self) -> bool: ...
        def missing_key(self) -> Answer | None: ...
        def start(self, body: dict) -> Answer: ...

    def coding(self) -> Coding:
        if self._coding_obj is None:
            model = judge = None
            if self.has_service():
                model = make_model(self.settings, self.settings.fast_model)
                judge = make_model(self.settings, self.settings.check_model)
            self._coding_obj = Coding(Path(self.settings.state_dir) / "code", model, judge)
        return self._coding_obj

    def _attempt(self, cid: AttemptId) -> tuple[Attempt, Lesson] | tuple[None, None]:
        att = self.coding().load(cid)
        lesson = find_lesson(self.settings.lessons_dir, att["lesson"]) if att else None
        return (att, lesson) if att and lesson else (None, None)

    def _friend(self, key: Any) -> tuple[str, dict]:
        key = key if isinstance(key, str) and key in FRIENDS else (self.store.settings()["friend"] or "mia")
        return key, FRIENDS[key]

    def _put_words(self, cid: AttemptId, ask: HelpAsk) -> HelpEntry | None:
        """The friend's words for a help that was decided: asked for with nothing held, then added to the attempt as
        it is by then."""
        said = self.coding().words(ask)
        with self._held.hold(cid):
            att, _ = self._attempt(cid)
            entry = self.coding().put(att, ask, said) if att else None
        self.tracer.note(stage=ask.stage, level=ask.level, why=ask.why, fixed=said["fixed"], held=said["held"])
        return entry

    # --- the home page ---------------------------------------------------------------------------------------
    def _explained(self) -> set[str]:
        """The explain sessions that are finished: a shown answer counts once its code was explained (due_practice)."""
        return {s["id"] for s in self.store.sessions() if s.get("done")}

    def _path(self, lessons: list[Lesson]) -> list[str]:
        """The curated order of each set, easy to hard (path.json). A set without one has none."""
        ids = {f"{l.set}/{l.id}" for l in lessons}
        path: list[str] = []
        for name in sorted({lesson.set for lesson in lessons}):
            file = Path(self.settings.lessons_dir) / name / "path.json"
            if not file.is_file():
                continue
            try:
                path += [f"{name}/{i}" for i in json.loads(file.read_text(encoding="utf-8"))["path"]]
            except (OSError, ValueError, KeyError, TypeError) as exc:
                log.warn("damaged_file", exc, file=f"{name}/path.json")
        return [i for i in path if i in ids]

    def code_extras(self, lessons: list[Lesson], every: list[Lesson] | None = None) -> dict:
        """The curated path, the skill map across every attempt, and the practice problems due
        (practice.due_practice). A problem counts as passed once its tests all pass, unless an answer was shown: then
        only once one of its practice problems is done too. `attempts_damaged` counts the attempts that are missing
        from all of this because their file cannot be used."""
        by_id = {f"{l.set}/{l.id}": l for l in lessons}
        attempts, lost = self.coding().progress()
        done = {a["lesson"] for a in attempts if a.get("results") and all(r["passed"] for r in a["results"] or [])}
        every = every if every is not None else lessons
        practice = due_practice(attempts, every, explained=self._explained())
        all_by_id = {f"{l.set}/{l.id}": l for l in every}
        later = [r["lesson"] for r in practice["came"] if r["done"] and r["order"] > 1]
        return {
            "path": self._path(lessons),
            "skills": skill_map(attempts, by_id, [all_by_id[i] for i in later if i in all_by_id]),
            "passed": sorted(done - set(practice["owed"])),
            "practice": practice,
            "attempts_damaged": lost,
        }

    # --- write and trace -------------------------------------------------------------------------------------
    def code_start(self, body: dict) -> Answer:
        """Goes on with the last attempt at a problem, so its results still count; with `fresh` makes a new one. An
        attempt in which nothing was done yet is as good as new, so pressing twice makes one."""
        missing = self.missing_key()
        if missing:
            return missing
        lesson = find_lesson(self.settings.lessons_dir, LessonId(_text(body, "lesson")))
        if lesson is None or not is_code_lesson(lesson):
            return fail(404, "That problem does not exist.")
        friend, _ = self._friend(body.get("friend"))
        coding, lesson_id = self.coding(), f"{lesson.set}/{lesson.id}"
        with self._starting.hold(lesson_id):
            last = coding.latest(lesson_id)
            if last is None or body.get("fresh") and not coding.untouched(last, lesson):
                return 200, Coding.view(coding.start(lesson, friend), lesson)
            with self._held.hold(last["id"]):
                att = coding.load(last["id"]) or last
                if att["friend"] != friend:
                    coding.change_friend(att, lesson, friend)
                return 200, Coding.view(att, lesson)

    def code_get(self, cid: AttemptId) -> Answer:
        att, lesson = self._attempt(cid)
        return (200, Coding.view(att, lesson)) if att and lesson else not_found()

    def code_understand(self, cid: AttemptId, body: dict) -> Answer:
        said, how = _text(body, "said").strip(), _text(body, "how").strip()
        if not said:
            return fail(400, "Say what it should give first.")
        if len(said) > MAX_ANSWER_TEXT:
            return _too_long("An answer", MAX_ANSWER_TEXT)
        if len(how) > MAX_WORKING:
            return _too_long("Your working", MAX_WORKING)
        with self._held.hold(cid):
            att, lesson = self._attempt(cid)
            if not att or not lesson:
                return not_found()
            out = self.coding().understand(att, lesson, said, how)
        return fail(400, out["error"]) if "error" in out else (200, out)

    def code_plan(self, cid: AttemptId, body: dict) -> Answer:
        words = _text(body, "plan").strip()
        if not words:
            return fail(400, "Say your plan first, in plain words.")
        if len(words) > MAX_PLAN:
            return _too_long("A plan", MAX_PLAN)
        missing = self.missing_key()
        if missing:
            return missing
        with self._working.hold(cid):
            att, lesson = self._attempt(cid)
            if not att or not lesson:
                return not_found()
            _, friend = self._friend(att["friend"])
            try:
                acted = self.coding().act(att, lesson, friend, words)
            except ModelError as exc:
                log.warn(exc.code, exc, task="plan")
                return fail(503, trouble(exc) or NOT_ACTED, exc.code)
            with self._held.hold(cid):
                att, lesson = self._attempt(cid)
                if not att or not lesson:
                    return not_found()
                out, ask = self.coding().keep_plan(att, lesson, friend, words, acted)
            self.tracer.note(works=acted.works, refused=acted.held)
            return 200, self._stepped_in(cid, out, ask)

    def _stepped_in(self, cid: AttemptId, out: dict, ask: HelpAsk | None) -> dict:
        entry = self._put_words(cid, ask) if ask else None
        return out | Coding.stepped_in(entry) if entry else out

    def code_run(self, cid: AttemptId, body: dict) -> Answer:
        problem = _code_problem(body)
        if problem:
            return problem
        with self._held.hold(cid):
            att, lesson = self._attempt(cid)
            if not att or not lesson:
                return not_found()
            # without a key the tests still run, but no friend steps in: the built-in words would hide why
            friend = None if self.missing_key() else self._friend(att["friend"])[1]
            out, ask = self.coding().begin_run(att, lesson, body.get("code", ""), friend)
        if ask is None:
            return 200, out
        with self._working.hold(cid):
            return 200, self._stepped_in(cid, out, ask)

    def code_help(self, cid: AttemptId, body: dict) -> Answer:
        problem = _code_problem(body)
        if problem:
            return problem
        message = _text(body, "message").strip()
        if len(message) > MAX_HELP_MESSAGE:
            return _too_long("A message", MAX_HELP_MESSAGE)
        missing = self.missing_key()
        if missing:
            return missing
        with self._working.hold(cid):
            with self._held.hold(cid):
                att, lesson = self._attempt(cid)
                if not att or not lesson:
                    return not_found()
                _, friend = self._friend(att["friend"])
                code, idle = body.get("code", att["code"]), body.get("idle") is True
                out, ask = self.coding().begin_help(att, lesson, friend, code, message, idle)
            if ask is None:
                return 200, out
            entry = self._put_words(cid, ask)
        return (200, Coding.helped(entry) | out) if entry else not_found()

    def code_probe(self, cid: AttemptId, body: dict) -> Answer:
        said = _text(body, "said").strip()
        if len(said) > MAX_ANSWER_TEXT:
            return _too_long("An answer", MAX_ANSWER_TEXT)
        with self._held.hold(cid):
            att, lesson = self._attempt(cid)
            if not att or not lesson:
                return not_found()
            out = self.coding().probe_answer(att, lesson, said)
        return fail(409, out["error"]) if "error" in out else (200, out)

    def code_match(self, cid: AttemptId, body: dict) -> Answer:
        """The lines each sentence of the plan became. When no model can tell, the page shows none."""
        missing = self.missing_key()
        if missing:
            return missing
        with self._working.hold(cid):
            att, _ = self._attempt(cid)
            if not att:
                return not_found()
            found = self.coding().matched(att)
            if found is not None:
                return 200, found
            plan, code = att.get("plan", ""), att["code"]
            try:
                lines = self.coding().match_lines(plan, code)
            except ModelError as exc:
                log.warn(exc.code, exc, task="plan-match")
                return 200, {"sentences": [], "lines": None}
            with self._held.hold(cid):
                att, _ = self._attempt(cid)
                return (200, self.coding().keep_match(att, plan, code, lines)) if att else not_found()

    def code_puzzle(self, cid: AttemptId, body: dict) -> Answer:
        att, _ = self._attempt(cid)
        if not att:
            return not_found()
        order = body.get("order")
        if not isinstance(order, list) or not all(isinstance(k, str) for k in order):
            return fail(400, "That is not the puzzle.")
        out = self.coding().puzzle_check(att, order)
        return fail(400, out["error"]) if "error" in out else (200, out)

    def code_trace(self, cid: AttemptId, body: dict) -> Answer:
        with self._held.hold(cid):
            att, lesson = self._attempt(cid)
            if not att or not lesson:
                return not_found()
            if not _solved(att):
                return fail(409, "Make every test pass first, then trace it.", "not_passed")
            test = body.get("test", 0)
            out = self.coding().trace(att, lesson, test if isinstance(test, int) and not isinstance(test, bool) else 0)
        return (200, out) if "steps" in out else fail(409, out["error"])  # a trace has an "error" of its own

    def code_predict(self, cid: AttemptId, body: dict) -> Answer:
        stop, said = body.get("stop"), _text(body, "said").strip()
        if len(said) > MAX_WORKING:
            return _too_long("A prediction", MAX_WORKING)
        with self._held.hold(cid):
            att, lesson = self._attempt(cid)
            if not att or not lesson:
                return not_found()
            if not isinstance(stop, int) or isinstance(stop, bool) or not said:
                return fail(400, "Say what you think comes next first.")
            if "run" in body and body["run"] != (att.get("trace") or {}).get("run"):
                return fail(409, "The trace changed. Open the current test and try again.", "changed")
            out = self.coding().predict(att, lesson, stop, said)
        return fail(400, out["error"]) if "error" in out else (200, out)

    # --- explain ---------------------------------------------------------------------------------------------
    def code_explain(self, cid: AttemptId, body: dict) -> Answer:
        missing = self.missing_key()
        if missing:
            return missing
        with self._working.hold(cid):
            att, lesson = self._attempt(cid)
            if not att or not lesson:
                return not_found()
            if not _solved(att):
                return fail(409, "Make every test pass first, then explain it.", "not_passed")
            code = att["code"]
            try:
                mine = self._explained_lesson(att, lesson)
            except (ModelError, SystemExit, ValueError) as exc:
                failed = exc.code if isinstance(exc, ModelError) else "bad_answer"
                log.warn(failed, exc, task="prep")
                words = trouble(exc) if isinstance(exc, ModelError) else ""
                return fail(503, words or NOT_READ, failed)
            with self._held.hold(cid):
                att, _ = self._attempt(cid)
                if not att or att["code"] != code or not _solved(att):  # a run in between does not slip past the gate
                    _remove(mine.path)
                    return fail(409, "Your code changed in the meantime. Run it, then explain it.", "changed")
                return self._start_explaining(att, mine, body)

    def _start_explaining(self, att: Attempt, mine: Lesson, body: dict) -> Answer:
        friend, _ = self._friend(body.get("friend") or att["friend"])
        status, view = self.start({"lesson": f"{mine.set}/{mine.id}", "friend": friend})
        if status != 200:
            return status, view
        state = self.store.session(view["id"])
        if state is None:
            return not_found()
        state["code_attempt"], state["code_snapshot"] = att["id"], self._code_snapshot(att)
        self.store.save_session(state)
        att["session"], att["step"] = view["id"], "explain"
        self.coding().save(att)
        return 200, {"session": view["id"]}

    def _explained_lesson(self, att: Attempt, lesson: Lesson) -> Lesson:
        """The learner's program as a lesson with its own points. With a model the points are written for their
        program (prep.py); without one, the problem's own points are used, without line numbers or inputs. Each
        explain makes its own copy: an earlier session keeps its points."""
        from .prep import prep

        folder = Path(self.settings.lessons_dir) / EXPLAINED
        path = _free_path(folder, f"{slug(lesson.id)[:30].strip('-')}-{att['id'][2:]}")
        rubric = path.with_suffix(".rubric.json")
        try:
            write_bytes(path, lesson_text(lesson.title, problem_of(lesson), att["code"]).encode("utf-8"))
            if self.has_service():
                prep(self.settings, path, tests=False)
                data = json.loads(rubric.read_text(encoding="utf-8"))
            else:
                about = [{k: v for k, v in p.items() if k not in ("lines", "case")} for p in lesson.points]
                points = [p | {"section": "s2"} for p in about]
                data = {"lesson": path.stem, "title": lesson.title, "points": points}
            source = {"tests": tests_of(lesson), "starter": starter_of(lesson), "source": f"{lesson.set}/{lesson.id}"}
            write_json(rubric, data | source)
            return load_lesson(path)
        except BaseException:  # whatever it was, no half-made lesson is left behind
            _remove(path)
            raise

    @staticmethod
    def _code_snapshot(att: Attempt | dict) -> dict:
        """Keep only the public evidence for this explanation, never unrevealed trace answers."""
        return {
            "lesson": att["lesson"],
            "code": att["code"],
            "tests": att.get("results") or [],
            "predictions": att.get("predictions") or [],
            "help": [
                {
                    "step": h["step"],
                    "why": h.get("why", ""),
                    "text": h["text"],
                    "typed": bool(h.get("message")),
                    "puzzle": bool(h.get("puzzle")),
                }
                for h in att.get("help", [])
            ],
        }

    def code_attempt_for(self, state: dict) -> dict | None:
        """An explanation keeps its original evidence. Practice dates still follow current progress."""
        snapshot = state.get("code_snapshot")
        if snapshot is None:  # Sessions saved before snapshots only have the attempt id.
            att = self.coding().load(AttemptId(str(state.get("code_attempt", ""))))
            if not att:
                return None
            snapshot = self._code_snapshot(att)
        practice = due_practice(
            self.coding().attempts(), list_lessons(self.settings.lessons_dir), explained=self._explained()
        )
        mine = next((p for p in practice["due"] if p["source"] == snapshot["lesson"]), None)
        return (only(snapshot, SNAPSHOT_SHOWN) or {}) | {
            "practice": mine,
            "owed": snapshot["lesson"] in practice["owed"],
        }

    # --- add your own code -----------------------------------------------------------------------------------
    def code_add(self, body: dict) -> Answer:
        """A problem of the learner's own: its title, what it should do, and a working program. Tests are made
        from the program; its points are written when it is explained."""
        title, problem = " ".join(_text(body, "title").split()), _text(body, "problem").strip()
        code = _text(body, "code").rstrip()
        if not title or not problem or not code.strip():
            return fail(400, "Give it a name, say what it should do, and paste a program that works.")
        for what, text, most in (
            ("The name", title, MAX_TITLE),
            ("What it should do", problem, MAX_PROBLEM),
            ("The program", code, MAX_CODE),
        ):
            if len(text) > most:
                return _too_long(what, most)
        if not self.has_service():
            return fail(409, "Adding a problem needs an AI service. Set one on the Settings page.", "no_key")
        try:
            made = codetests.make_tests(make_model(self.settings), title, problem, code)
        except ModelError as exc:
            log.warn(exc.code, exc, task="tests")
            return fail(503, NOT_PREPARED, exc.code)
        if not made["tests"]:
            return fail(422, "None of the tests could run on your program. Check that it works on its own.")
        base = slug(title) or "my-program"
        with self._adding.hold(base):  # two of the same name get two files
            path = _free_path(Path(self.settings.lessons_dir) / ADDED, base)
            write_bytes(path, lesson_text(title, problem, code).encode("utf-8"))
        return self._prepared(path, made)

    def _prepared(self, path: Path, made: dict) -> Answer:
        """Writes the points of an added problem. When that fails, for whatever reason, the problem is taken away."""
        from .prep import prep

        rubric = path.with_suffix(".rubric.json")
        try:
            prep(self.settings, path, tests=False)
            write_json(rubric, json.loads(rubric.read_text(encoding="utf-8")) | made)
        except (ModelError, SystemExit, ValueError) as exc:
            _remove(path)
            failed = exc.code if isinstance(exc, ModelError) else "bad_answer"
            log.warn(failed, exc, task="prep")
            return fail(503, NOT_PREPARED, failed)
        except Exception as exc:  # noqa: BLE001 - a mistake in the program: reported as one, and nothing half-made stays
            _remove(path)
            log.error("internal", exc, task="prep")
            return fail(503, NOT_PREPARED, "internal")
        return 200, {"lesson": f"{ADDED}/{path.stem}", "tests": len(made["tests"])}


def _solved(att: Attempt) -> bool:
    results = att.get("results")
    return bool(results) and all(r["passed"] for r in results or [])


def explained_copies(lessons: list[Lesson]) -> dict[str, list[Lesson]]:
    """The learner's explained copies of each problem, by the problem's id ("set/id")."""
    out: dict[str, list[Lesson]] = {}
    for lesson in lessons:
        if lesson.set == EXPLAINED:
            source = str(rubric_of(lesson).get("source") or "")
            if source:
                out.setdefault(source, []).append(lesson)
    return out


def listed(lessons: list[Lesson]) -> list[Lesson]:
    """The lessons the home page shows: problems that can be opened (a program and its tests), never the learner's
    explained copies, never the practice problems (they come up on their own after a problem, twins.py)."""
    return [l for l in lessons if SETS.get(l.set, True) and is_code_lesson(l)]
