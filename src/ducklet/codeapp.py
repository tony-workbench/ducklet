"""The API for code lessons: write, trace, explain, and adding your own problem. Part of `App` (app.py).

Explain turns the learner's own passing program into a lesson of its own in the hidden set `mine-explained`, with
points written for that program, and starts the ordinary session on it: the same friend, First Principles
questions, thought bubbles, hints, cards and recap, about the code the learner wrote.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from . import codetests
from .coding import MAX_CODE, Coding, _rubric, due_practice, is_code_lesson, problem_of, skill_map, starter_of, tests_of
from .config import FRIENDS
from .lessons import find_lesson, list_lessons, load_lesson
from .twins import PRACTICE
from .llm import ModelError, make_model
from .prep import slug

EXPLAINED = "mine-explained"   # the learner's own programs, made into lessons when they explain them: not listed
ADDED = "mine-code"            # problems the learner added with "Add your own code"
MAX_ADD = 20_000
NOT_FOUND = (404, {"error": "Not found."})


def lesson_text(title: str, problem: str, code: str) -> str:
    return f"# {title}\n\n## The problem\n\n{problem.strip()}\n\n## Your code\n\n```python\n{code.rstrip()}\n```\n"


class CodeApp:
    """Mixed into App: needs self.settings, self.store, self.has_service(), self.start()."""

    _coding_obj = None
    _locks_lock = threading.Lock()
    _locks: dict = {}

    def _lock(self, cid) -> threading.Lock:
        """One lock per attempt: two presses on one attempt wait for each other, other attempts do not."""
        with self._locks_lock:
            return self._locks.setdefault(str(cid), threading.Lock())

    def coding(self) -> Coding:
        if self._coding_obj is None:
            model = judge = None
            if self.has_service():
                model = make_model(self.settings, self.settings.fast_model)
                judge = make_model(self.settings, self.settings.check_model)
            self._coding_obj = Coding(Path(self.settings.state_dir) / "code", model, judge)
        return self._coding_obj

    def _attempt(self, cid):
        att = self.coding().load(cid)
        lesson = find_lesson(self.settings.lessons_dir, att["lesson"]) if att else None
        return (att, lesson) if lesson else (None, None)

    def _friend(self, key):
        key = key if key in FRIENDS else (self.store.settings()["friend"] or "mia")
        return key, FRIENDS[key]

    # --- the home page ---------------------------------------------------------------------------------------
    def _explained(self) -> set:
        """The explain sessions that are finished: a shown answer counts once its code was explained (due_practice)."""
        return {s["id"] for s in self.store.sessions() if s.get("done")}

    def code_extras(self, lessons: list, every: list | None = None) -> dict:
        """The curated path of each set (path.json: easy to hard), the skill map across every attempt, and the
        practice problems due (coding.due_practice). A problem counts as passed once its tests all pass, unless an
        answer was shown: then only once one of its practice problems is done too."""
        path, sets = [], {lesson.set for lesson in lessons}
        for name in sorted(sets):
            try:
                ids = json.loads((Path(self.settings.lessons_dir) / name / "path.json").read_text(encoding="utf-8"))["path"]
            except (OSError, ValueError, KeyError, TypeError):
                continue
            path += [f"{name}/{i}" for i in ids if any(l.set == name and l.id == i for l in lessons)]
        by_id = {f"{l.set}/{l.id}": l for l in lessons}
        attempts = self.coding().attempts()
        done = {a["lesson"] for a in attempts if a.get("results") and all(r["passed"] for r in a["results"])}
        every = every if every is not None else lessons
        practice = due_practice(attempts, every, explained=self._explained())
        all_by_id = {f"{l.set}/{l.id}": l for l in every}
        proven = [all_by_id[r["lesson"]] for r in practice["came"] if r["done"] and r["order"] > 1 and r["lesson"] in all_by_id]
        return {"path": path, "skills": skill_map(attempts, by_id, proven), "passed": sorted(done - set(practice["owed"])),
                "practice": practice}

    # --- write and trace -------------------------------------------------------------------------------------
    def code_start(self, body: dict) -> tuple[int, dict]:
        lesson = find_lesson(self.settings.lessons_dir, str(body.get("lesson", "")))
        if lesson is None or not is_code_lesson(lesson):
            return 404, {"error": "That problem does not exist."}
        friend, _ = self._friend(body.get("friend"))
        att = None if body.get("fresh") else self.coding().latest(f"{lesson.set}/{lesson.id}")
        if att is None:  # going back to a problem goes on with the last attempt, so its results still count
            att = self.coding().start(lesson, friend)
        elif att["friend"] != friend:
            with self._lock(att["id"]):
                att = self.coding().load(att["id"])
                att["friend"] = friend
                self.coding().save(att)
        return 200, Coding.view(att, lesson)

    def code_get(self, cid: str) -> tuple[int, dict]:
        att, lesson = self._attempt(cid)
        return (200, Coding.view(att, lesson)) if att else NOT_FOUND

    def code_understand(self, cid: str, body: dict) -> tuple[int, dict]:
        with self._lock(cid):
            att, lesson = self._attempt(cid)
            if not att:
                return NOT_FOUND
            said = str(body.get("said", "")).strip()[:200]
            if not said:
                return 400, {"error": "Say what it should give first."}
            out = self.coding().understand(att, lesson, said, str(body.get("how", ""))[:500])
            return (400, out) if "error" in out else (200, out)

    def code_plan(self, cid: str, body: dict) -> tuple[int, dict]:
        with self._lock(cid):
            att, lesson = self._attempt(cid)
            if not att:
                return NOT_FOUND
            words = str(body.get("plan", "")).strip()
            if not words:
                return 400, {"error": "Say your plan first, in plain words."}
            _, friend = self._friend(att["friend"])
            try:
                return 200, self.coding().plan(att, lesson, friend, words)
            except ModelError:
                return 503, {"error": "Your friend could not act it out just now. Try again in a moment."}

    def code_run(self, cid: str, body: dict) -> tuple[int, dict]:
        if not isinstance(body.get("code", ""), str) or len(body.get("code", "")) > MAX_CODE:
            return 400, {"error": f"Send code as text, up to {MAX_CODE:,} characters. Nothing was run."}
        with self._lock(cid):
            att, lesson = self._attempt(cid)
            if not att:
                return NOT_FOUND
            _, friend = self._friend(att["friend"])
            try:
                return 200, self.coding().run(att, lesson, str(body.get("code", "")), friend)
            except ModelError:
                return 503, {"error": "Your friend could not answer just now. Try again in a moment."}

    def code_help(self, cid: str, body: dict) -> tuple[int, dict]:
        if not isinstance(body.get("code", ""), str) or len(body.get("code", "")) > MAX_CODE:
            return 400, {"error": f"Send code as text, up to {MAX_CODE:,} characters. Nothing was run."}
        with self._lock(cid):
            att, lesson = self._attempt(cid)
            if not att:
                return NOT_FOUND
            _, friend = self._friend(att["friend"])
            try:
                return 200, self.coding().help(att, lesson, friend, body.get("code", att["code"]), str(body.get("message", ""))[:500],
                                               idle=body.get("idle") is True)
            except ModelError:
                return 503, {"error": "Your friend could not answer just now. Try again in a moment."}

    def code_probe(self, cid: str, body: dict) -> tuple[int, dict]:
        with self._lock(cid):
            att, _ = self._attempt(cid)
            if not att:
                return NOT_FOUND
            out = self.coding().probe_answer(att, str(body.get("said", ""))[:200])
            return (409, out) if "error" in out else (200, out)

    def code_match(self, cid: str, body: dict) -> tuple[int, dict]:
        with self._lock(cid):
            att, _ = self._attempt(cid)
            if not att:
                return NOT_FOUND
            try:
                return 200, self.coding().match(att)
            except ModelError:
                return 200, {"sentences": [], "lines": None}

    def code_puzzle(self, cid: str, body: dict) -> tuple[int, dict]:
        att, _ = self._attempt(cid)
        if not att:
            return NOT_FOUND
        order = body.get("order")
        if not isinstance(order, list) or not all(isinstance(k, str) for k in order):
            return 400, {"error": "That is not the puzzle."}
        out = self.coding().puzzle_check(att, order)
        return (400, out) if "error" in out else (200, out)

    def code_trace(self, cid: str, body: dict) -> tuple[int, dict]:
        with self._lock(cid):
            att, lesson = self._attempt(cid)
            if not att:
                return NOT_FOUND
            if not (att.get("results") and all(r["passed"] for r in att["results"])):
                return 409, {"error": "Make every test pass first, then trace it."}
            test = body.get("test", 0)
            return 200, self.coding().trace(att, lesson, test if isinstance(test, int) and not isinstance(test, bool) else 0)

    def code_predict(self, cid: str, body: dict) -> tuple[int, dict]:
        with self._lock(cid):
            att, _ = self._attempt(cid)
            if not att:
                return NOT_FOUND
            stop = body.get("stop")
            said = str(body.get("said", "")).strip()
            if not isinstance(stop, int) or isinstance(stop, bool) or not said:
                return 400, {"error": "Say what you think comes next first."}
            if "run" in body and body["run"] != (att.get("trace") or {}).get("run"):
                return 409, {"error": "The trace changed. Open the current test and try again."}
            out = self.coding().predict(att, stop, said)
            return (400, out) if "error" in out else (200, out)

    # --- explain ---------------------------------------------------------------------------------------------
    def code_explain(self, cid: str, body: dict) -> tuple[int, dict]:
        with self._lock(cid):  # held to the end, so a run in between cannot slip past the gate
            att, lesson = self._attempt(cid)
            if not att:
                return NOT_FOUND
            if not (att.get("results") and all(r["passed"] for r in att["results"])):
                return 409, {"error": "Make every test pass first, then explain it."}
            try:
                mine = self._explained_lesson(att, lesson)
            except (ModelError, SystemExit, ValueError, OSError):
                return 503, {"error": "Your friend could not read your code just now. Try again in a moment."}
            friend, _ = self._friend(body.get("friend") or att["friend"])
            status, view = self.start({"lesson": f"{mine.set}/{mine.id}", "friend": friend})
            if status != 200:
                return status, view
            state = self.store.session(view["id"])
            state["code_attempt"] = cid
            state["code_snapshot"] = self._code_snapshot(att)
            self.store.save_session(state)
            att = self.coding().load(cid)
            att["session"] = view["id"]
            att["step"] = "explain"
            self.coding().save(att)
        return 200, {"session": view["id"]}

    def _explained_lesson(self, att, lesson):
        """The learner's program as a lesson with its own points. With a model the points are written for their
        program (prep.py); without one, the problem's own points are used, without line numbers or inputs."""
        folder = Path(self.settings.lessons_dir) / EXPLAINED
        folder.mkdir(parents=True, exist_ok=True)
        base = f"{slug(lesson.id)[:30].strip('-')}-{att['id'][2:]}"
        name, n = base, 2
        while (folder / f"{name}.md").exists():  # each explain its own copy: an earlier session keeps its points
            name, n = f"{base}-{n}", n + 1
        path = folder / f"{name}.md"
        path.write_text(lesson_text(lesson.title, problem_of(lesson), att["code"]), encoding="utf-8")
        rubric = path.with_suffix(".rubric.json")
        if self.has_service():
            from .prep import prep

            prep(self.settings, path, tests=False)
        else:
            points = [{k: v for k, v in p.items() if k not in ("lines", "case")} | {"section": "s2"} for p in lesson.points]
            rubric.write_text(json.dumps({"lesson": name, "title": lesson.title, "points": points}, indent=1), encoding="utf-8")
        data = json.loads(rubric.read_text(encoding="utf-8"))
        data.update(tests=tests_of(lesson), starter=starter_of(lesson), source=f"{lesson.set}/{lesson.id}")
        rubric.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return load_lesson(path)

    @staticmethod
    def _code_snapshot(att: dict) -> dict:
        """Keep only the public evidence for this explanation, never unrevealed trace answers."""
        return {"lesson": att["lesson"], "code": att["code"], "tests": att.get("results") or [],
                "predictions": att.get("predictions") or [],
                "help": [{"step": h["step"], "why": h.get("why", ""), "text": h["text"], "typed": bool(h.get("message")),
                          "puzzle": bool(h.get("puzzle"))} for h in att.get("help", [])]}

    def code_attempt_for(self, state: dict) -> dict | None:
        """An explanation keeps its original evidence. Practice dates still follow current progress."""
        snapshot = state.get("code_snapshot")
        if snapshot is None:  # Sessions saved before snapshots only have the attempt id.
            att = self.coding().load(str(state.get("code_attempt", "")))
            if not att:
                return None
            snapshot = self._code_snapshot(att)
        practice = due_practice(self.coding().attempts(), list_lessons(self.settings.lessons_dir), explained=self._explained())
        mine = next((p for p in practice["due"] if p["source"] == snapshot["lesson"]), None)
        return {k: v for k, v in snapshot.items() if k != "lesson"} | {
            "practice": mine, "owed": snapshot["lesson"] in practice["owed"]}

    # --- add your own code -----------------------------------------------------------------------------------
    def code_add(self, body: dict) -> tuple[int, dict]:
        """A problem of the learner's own: its title, what it should do, and a working program. Tests are made
        from the program; its points are written when it is explained."""
        title = " ".join(str(body.get("title", "")).split())[:80]
        problem = str(body.get("problem", "")).strip()[:4000]
        code = str(body.get("code", "")).rstrip()[:MAX_ADD]
        if not title or not problem or not code.strip():
            return 400, {"error": "Give it a name, say what it should do, and paste a program that works."}
        if not self.has_service():
            return 409, {"error": "Adding a problem needs an AI service. Set one on the Settings page."}
        try:
            made = codetests.make_tests(make_model(self.settings), title, problem, code)
        except ModelError as exc:
            return 503, {"error": f"The problem could not be prepared: {exc}"}
        if not made["tests"]:
            return 422, {"error": "None of the tests could run on your program. Check that it works on its own."}
        folder = Path(self.settings.lessons_dir) / ADDED
        folder.mkdir(parents=True, exist_ok=True)
        base = slug(title) or "my-program"
        name, n = base, 2
        while (folder / f"{name}.md").exists():
            name, n = f"{base}-{n}", n + 1
        path = folder / f"{name}.md"
        path.write_text(lesson_text(title, problem, code), encoding="utf-8")
        try:
            from .prep import prep

            prep(self.settings, path, tests=False)
            rubric = path.with_suffix(".rubric.json")
            data = json.loads(rubric.read_text(encoding="utf-8")) | made
            rubric.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        except (SystemExit, Exception) as exc:  # noqa: BLE001 - leave no half-made problem behind
            path.unlink(missing_ok=True)
            path.with_suffix(".rubric.json").unlink(missing_ok=True)
            why = exc if isinstance(exc, (ModelError, SystemExit)) else "the AI service sent something unexpected"
            return 503, {"error": f"The problem could not be prepared: {why}"}
        return 200, {"lesson": f"{ADDED}/{name}", "tests": len(made["tests"])}


def explained_copies(lessons: list) -> dict:
    """The learner's explained copies of each problem, by the problem's id ("set/id")."""
    out: dict = {}
    for lesson in lessons:
        if lesson.set == EXPLAINED:
            source = str(_rubric(lesson).get("source") or "")
            if source:
                out.setdefault(source, []).append(lesson)
    return out


def listed(lessons: list) -> list:
    """The lessons the home page shows: problems that can be opened (a program and its tests), never the learner's
    explained copies, never the practice problems (they come up on their own after a problem, twins.py)."""
    return [l for l in lessons if l.set not in (EXPLAINED, PRACTICE) and is_code_lesson(l)]
