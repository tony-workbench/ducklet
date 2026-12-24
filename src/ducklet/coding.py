"""The understand, plan, write and trace steps of a problem, kept per attempt in the state folder.

  write:  the learner writes the program from the starter line. Tests run on every press of Run and are marked by
          code. The friend steps in by itself when the learner is stuck, with as much help as the support level
          says (writing.py): a new test passing lowers it, being stuck raises it.
  trace:  once every test passes, the learner's own program runs on one test under the tracer, and the friend
          stops at the steps tracer.stops chooses to ask for a prediction, then shows the real value with a mark.
  explain: the learner explains their own code in the session (app.py makes that session from this attempt).

An attempt is a dict with the fields of state.Attempt, saved as one file. A step that needs a model has three parts, so
that nobody holds the attempt while a model answers (codeapp.py keeps the lock):
  1. decide: `begin_run`, `begin_help`, `keep_plan` change and save the attempt and say what help is needed (HelpAsk)
  2. words:  `words` (or acting.act_plan, `match_lines`) asks the model; the attempt is not touched
  3. put:    `put` adds the line to the attempt as it is by then, and saves it
`run`, `help`, `plan` and `match` do the three in one go.

The problem itself is read in problem.py, the plan is acted out in acting.py, and what the attempts add up to is worked
out in practice.py.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import codetests, firstlook, predict, tracer, writing
from .acting import Acted, act_plan, probe_of
from .calls import ModelError
from .drafts import failure
from .errors import trouble
from .files import StorageError, damaged, read_json, write_json
from .lastcheck import Secrets, may_say
from .limits import MAX_ANSWER_TEXT, MAX_CODE, MAX_HELP_MESSAGE, MAX_PLAN, MAX_WORKING
from .log import warn
from .practice import due_practice, learned_later, skill_map
from .problem import (
    _rounded,
    example_of,
    hand_shown,
    hand_test,
    is_code_lesson,
    problem_of,
    solution_of,
    starter_of,
    tests_of,
)
from .sessionview import only
from .state import Attempt, AttemptId, Held, HelpEntry, LessonId, Stage, Support, SupportState, as_attempt

if TYPE_CHECKING:
    from .lessons import Lesson
    from .llm import AnyModel

__all__ = [
    "MAX_CODE",
    "Coding",
    "HelpAsk",
    "_rounded",
    "due_practice",
    "hand_shown",
    "hand_test",
    "is_code_lesson",
    "learned_later",
    "problem_of",
    "skill_map",
    "solution_of",
    "starter_of",
    "support",
    "tests_of",
]

CID = re.compile(r"c-[0-9a-f]{12}")
NEEDED = ("id", "lesson", "friend", "code")  # an attempt without these is damaged
STALLS = 2  # runs in a row without a new test passing before the friend steps in
TRIES = 2  # wrong answers by hand before the friend says it
RECENT_HELP = 3  # of the friend's own lines, given to the model so that it does not ask the same again

# What of an attempt the page may see. A field added to an attempt stays private until it is named here.
HELP_SHOWN = ("step", "stage", "why", "message", "at", "text", "fixed", "told", "puzzle", "code", "probe")
RESULT_SHOWN = ("name", "call", "stdin", "expect", "got", "error", "passed")
PROBE_SHOWN = ("call", "name", "nth", "at")
STOP_SHOWN = ("at", "reveal", "kind", "ask", "name")
TRACE_SHOWN = ("test", "run", "stops")
PREDICTION_SHOWN = ("ask", "said", "answer", "mark", "kind", "name", "stop", "test", "run")
ACT_SHOWN = ("call", "expect", "got", "yours", "split", "said", "real", "blame")
EXAMPLE_SHOWN = ("problem", "code", "steps", "call", "output")

TOLD = "Here's one plan that works, said plainly. Read it, then tell it to me your own way?"
NOT_TOLD = "I can't put a whole plan into words just now. What would your very first step be?"
TOLD_LATER = ["(Ask again in a moment.)"]
PUZZLE = (
    "Here's your plan in Python as a puzzle: the lines are shuffled, with a few parts blanked. "
    "Can you put them in order?"
)
SHOWN = (
    "Here's your own plan written in Python. Read it line by line next to your sentences, then type it "
    "your way. Afterwards you'll do one more like it, on your own."
)
MARKED = {
    "right": "Yes, exactly that!",
    "wrong": "Ooh, not quite. Look what really happened.",
    "guess": "Let's see what really happens.",
}


@dataclass(frozen=True)
class HelpAsk:
    """The help one learner needs now, with all the model may read for it. Made while the attempt is held; the words
    are written after it was let go."""

    lesson: Lesson
    friend: dict
    stage: Stage
    level: int
    why: str
    message: str
    code: str
    plan: str
    look: str = ""  # "first": point at the line that goes wrong; "fix": it was pointed at and they ask again
    happened: str = ""
    results: list[dict] = field(default_factory=list)
    recent: list[str] = field(default_factory=list)


def _fits(text: str, most: int, what: str) -> str:
    if len(text) > most:
        raise ValueError(f"{what} can have up to {most:,} characters.")
    return text


def _stage(att: Attempt) -> Stage:
    return "plan" if att.get("step") in ("understand", "plan") else "write"


def _solved(results: list[dict] | None) -> bool:
    return bool(results) and all(r["passed"] for r in results or [])


def _no_support() -> SupportState:
    return {"level": 0, "stalls": 0, "best": 0, "begged": 0}


def support(att: Attempt | dict, stage: Stage = "write") -> SupportState:
    """How much help the friend gives when it steps in, for the plan or for the code (state.Support)."""
    att = as_attempt(att)
    if stage == "write":
        return att.setdefault("support", _no_support())
    return att.setdefault("plan_support", _no_support())


def moved(sup: SupportState, results: list[dict]) -> tuple[SupportState, str]:
    """The support level after a run, and what the tests say: "progress", "stalled" (time to step in), or "same"."""
    passed = sum(r["passed"] for r in results)
    if _solved(results):
        return {"level": 0, "stalls": 0, "best": passed, "begged": 0}, "progress"
    if passed > sup["best"]:
        return {**sup, "best": passed, "stalls": 0, "level": max(0, sup["level"] - 1)}, "progress"
    stalls = sup["stalls"] + 1
    return {**sup, "stalls": stalls}, "stalled" if stalls >= STALLS else "same"


def _untouched(att: Attempt, lesson: Lesson) -> bool:
    """Nothing was done in this attempt yet, so starting afresh can go on with it."""
    done = ("worked", "tries", "help", "plan", "results", "predictions", "session")
    return not any(att.get(key) for key in done) and att["code"] == starter_of(lesson)


def _happened(act: dict | None) -> str:
    """What came of the plan, in words for the model."""
    if not act:
        return "nothing yet"
    yours = act.get("yours") or {}
    gave = yours.get("ret") or yours.get("out") or "nothing"
    stopped = f" and stopped with {yours['error']}" if yours.get("error") else ""
    return f"with {act.get('call')} it gave {gave}{stopped}; it should give {act.get('expect')}"


class Coding:
    def __init__(self, folder: Path, model: AnyModel | None = None, judge: AnyModel | None = None) -> None:
        """`model` writes the friend's help, `judge` checks it (layer 2 in writing.py); both may be None, and
        then the fixed questions are said."""
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.model, self.judge = model, judge

    # --- storage -----------------------------------------------------------------------------------------

    def _path(self, cid: AttemptId) -> Path:
        return self.folder / f"{cid}.json"

    def _read(self, path: Path) -> Attempt | None:
        """The attempt in this file, or None when there is none or it lost the fields every attempt has."""
        return as_attempt(read_json(path, None, usable=lambda data: all(isinstance(data.get(k), str) for k in NEEDED)))

    def load(self, cid: AttemptId) -> Attempt | None:
        return self._read(self._path(cid)) if CID.fullmatch(cid or "") else None

    def save(self, att: Attempt | dict) -> None:
        write_json(self._path(att["id"]), {"format": 1, **att})

    def attempts(self) -> list[Attempt]:
        """Every attempt that can be read, oldest first."""
        return self.progress()[0]

    def progress(self) -> tuple[list[Attempt], int]:
        """Every attempt that can be read, oldest first, and how many are missing because their file cannot be used
        (damaged, or saved by a newer version). Each of those is also a line on stderr."""
        out: list[Attempt] = []
        newer = 0
        for path in self.folder.glob("c-*.json"):
            try:
                att = self._read(path)
            except StorageError as exc:
                warn(exc.code, exc, file=path.name)
                newer += 1
                continue
            if att is not None:
                out.append(att)
        return sorted(out, key=lambda a: a.get("created", 0)), newer + len(damaged(self.folder, ("",)))

    # --- the page's view ---------------------------------------------------------------------------------

    @staticmethod
    def view(att: Attempt | dict, lesson: Lesson) -> dict:
        att, tests = as_attempt(att), tests_of(lesson)
        results, trace = att.get("results"), only(att.get("trace"), TRACE_SHOWN)
        if trace:
            trace["stops"] = [only(s, STOP_SHOWN) for s in trace["stops"]]
        return {
            "id": att["id"],
            "lesson": att["lesson"],
            "title": lesson.title,
            "problem": problem_of(lesson),
            "friend": att["friend"],
            "code": att["code"],
            "step": att.get("step", "write"),
            "tests": [
                {"name": t["name"], "call": t.get("call", ""), "stdin": t.get("stdin", ""), "expect": t["expect"]}
                for t in tests
            ],
            "results": None if results is None else [only(r, RESULT_SHOWN) for r in results],
            "all_passed": _solved(results),
            "help": [_shown(h) for h in att.get("help", [])],
            "support": att.get("support", _no_support())["level"],
            "ask": writing.understand_ask(hand_test(lesson), att["friend"]) if tests else "",
            "hand": hand_shown(hand_test(lesson)) if tests else "",
            "write_start": writing.voiced(att["friend"], "write_start", writing.WRITE_START),
            "understood": att.get("understood", False),
            "plan": att.get("plan", ""),
            "plan_ok": att.get("plan_ok", False),
            "act": only(att.get("act"), ACT_SHOWN),
            "told": att.get("told"),
            "plan_results": [{"name": r["name"], "passed": r["passed"]} for r in att.get("plan_results") or []],
            "example": only(example_of(lesson), EXAMPLE_SHOWN) if att.get("example_shown") else None,
            "shown": att.get("shown"),
            "probe": only(att.get("probe"), PROBE_SHOWN),
            "trace": trace,
            "predictions": [only(p, PREDICTION_SHOWN) for p in att.get("predictions", [])],
            "session": att.get("session"),
            "said": att.get("said", ""),
        }

    # --- starting ----------------------------------------------------------------------------------------

    def latest(self, lesson_id: str) -> Attempt | None:
        """The learner's latest attempt at a problem, to go on with it."""
        return next((a for a in reversed(self.attempts()) if a.get("lesson") == lesson_id), None)

    def start(self, lesson: Lesson, friend: str) -> Attempt:
        att: Attempt = {
            "id": AttemptId("c-" + secrets.token_hex(6)),
            "lesson": LessonId(f"{lesson.set}/{lesson.id}"),
            "friend": friend,
            "code": starter_of(lesson),
            "results": None,
            "passed_ever": [],
            "help": [],
            "predictions": [],
            "step": "understand",
            "created": time.time(),
            "said": _first_words(lesson, friend),
        }
        self.save(att)
        return att

    untouched = staticmethod(_untouched)

    def change_friend(self, att: Attempt, lesson: Lesson, friend: str) -> None:
        """Another friend takes over. Before anything was done they ask the first question in their own voice."""
        att["friend"] = friend
        if self.untouched(att, lesson):
            att["said"] = _first_words(lesson, friend)
        self.save(att)

    # --- the friend's words ------------------------------------------------------------------------------

    @staticmethod
    def _tell(att: Attempt, lesson: Lesson, text: str) -> str:
        """Every line said while planning and writing goes through here: the last check, then the attempt."""
        tests = "\n".join(f"{t['name']} {t.get('call', '')} {t['expect']}" for t in tests_of(lesson))
        known = "\n".join((att["code"], att.get("plan", ""), lesson.title, problem_of(lesson), tests))
        att["said"] = may_say(text, Secrets(solution_of(lesson), known))
        return att["said"]

    # --- write -------------------------------------------------------------------------------------------

    @staticmethod
    def _change_code(att: Attempt, code: str) -> None:
        if att.get("code") == code:
            return
        # The predictions made stay, but a pending question belongs to one version only.
        for key in ("trace", "_answers", "probe", "session"):
            att.pop(key, None)
        if att.get("step") in ("trace", "explain"):
            att["step"] = "write"
        att["code"] = code

    @staticmethod
    def _progress(att: Attempt, results: list[dict], stage: Stage = "write") -> str:
        sup = support(att, stage)
        after, what = moved(sup, results)
        sup.update(after)
        if what == "progress" and stage == "write":  # what goes wrong next is another line
            firstlook.forget(att)
        firstlook.look_again(att)
        return what

    def begin_run(
        self, att: Attempt | dict, lesson: Lesson, code: str, friend: dict | None = None
    ) -> tuple[dict, HelpAsk | None]:
        """Runs every test on the learner's code. Returns {"results", "rewards": names of tests passed for the first
        time, "said": the friend's words, "help": the help entry when the friend stepped in, else None}, and the
        help that still needs its words. A new test passing lowers the support level; a second run in a row without
        one raises it, and then the friend says that level's help instead of the fixed words."""
        att, code = as_attempt(att), _fits(code or "", MAX_CODE, "A program")
        self._change_code(att, code)
        results = codetests.check(code, tests_of(lesson))
        new = [r["name"] for r in results if r["passed"] and r["name"] not in att["passed_ever"]]
        att["results"], att["passed_ever"] = results, att["passed_ever"] + new
        self._tell(att, lesson, writing.ran_line(results, att["friend"]))
        if _stage(att) == "plan":  # running code means they are writing now
            att["step"] = "write"
        if _solved(results):
            att.setdefault("passed_at", time.time())  # the day the practice problems count from (twins.DUE_DAYS)
            if att["step"] == "write":
                att["step"] = "trace"
        helped = None
        if self._progress(att, results) == "stalled" and friend is not None:
            helped = self._step_in(att, lesson, friend, "stalled")
        self.save(att)
        out = {"results": results, "rewards": new, "said": att["said"], "help": None}
        return (out, helped) if isinstance(helped, HelpAsk) else (out | {"help": helped and _shown(helped)}, None)

    def begin_help(
        self, att: Attempt | dict, lesson: Lesson, friend: dict, code: str, message: str = "", idle: bool = False
    ) -> tuple[dict, HelpAsk | None]:
        """What the friend says to what the learner typed, or after the learner sat still (`idle`). Saying they
        are stuck, sitting still, or asking for the answer raises the support level of the step they are on (the
        plan, or the code) and the friend steps in; anything else is answered at the level they are at. On the
        code, code that changed since the last run is run again first, so the results always fit the code."""
        att, stage = as_attempt(att), _stage(as_attempt(att))
        message = _fits(message.strip(), MAX_HELP_MESSAGE, "A message")
        if stage == "write":
            self._run_changed(att, lesson, _fits(code, MAX_CODE, "A program"))
            stuck = bool(att.get("results")) and not _solved(att["results"])
        else:
            stuck = not att.get("plan_ok")
        asks = writing.asks_code(message)
        why = "idle" if idle else "said stuck" if writing.wants_help(message) else "asked" if asks else ""
        if idle and not stuck:  # nothing to help with
            self.save(att)
            return {"text": "", "step": 0, "results": att.get("results")}, None
        if why and stuck:
            helped = self._step_in(att, lesson, friend, why, message)
        else:
            helped = self._answer(att, lesson, friend, message, stage)
        self.save(att)
        results = {"results": att.get("results")}
        return (results, helped) if isinstance(helped, HelpAsk) else (_shown(helped) | results, None)

    def _run_changed(self, att: Attempt, lesson: Lesson, code: str) -> None:
        if code != att["code"] or att.get("results") is None:
            att["results"] = codetests.check(code, tests_of(lesson))
            if att["results"]:
                self._progress(att, att["results"])
            if _solved(att["results"]):
                att.setdefault("passed_at", time.time())
        self._change_code(att, code)

    # --- help --------------------------------------------------------------------------------------------

    def _step_in(self, att: Attempt, lesson: Lesson, friend: dict, why: str, message: str = "") -> HelpEntry | HelpAsk:
        """The friend steps in, on the plan or on the code. Returns the finished entry when code can make it, else what to
        ask the model for.

        A mistake in their code is looked at first, at any level: the line that goes wrong, and when they ask again its
        repair (firstlook.py). In all other cases the friend gives one level more than before. Plan: 1 points at the sentence
        where the acted-out plan goes wrong, 2 works the failing input by hand, 3 teaches the missing idea and shows the
        worked example, 4 says a correct plan, for the learner to say their way. Code: 1 says what the failing test needs
        and the first thing to do, 2 teaches the Python they need next, 3 the Faded Parsons puzzle of their own plan in
        Python, 4 their plan in Python. Seeing either answer (level 4) means the problem only counts once a practice
        problem of the same kind is done without it (`shown`)."""
        stage = _stage(att)
        sup = support(att, stage)
        base: HelpEntry = {
            "step": 0,
            "stage": stage,
            "why": why,
            "message": message,
            "at": time.time(),
            "text": "",
        }
        look = firstlook.next_look(att, writing.asks_again(message)) if stage == "write" else ""
        if look:
            untold = sup["level"] == 0 and not message  # a question they asked is answered first
            sup.update(level=max(sup["level"], 2 if look == "fix" else 1), stalls=0, begged=0)
            asked = self._probe(att, lesson, {**base, "step": 1}) if untold else None
            if asked:
                return self._add(att, lesson, asked)
            return self._ask(att, lesson, friend, message, sup["level"], why, stage, look)
        level = Support(min(Support.SHOWN, sup["level"] + 1))
        sup.update(level=int(level), stalls=0, begged=0)
        base["step"] = int(level)
        if stage == "plan":
            if level == Support.PUZZLE:
                att["example_shown"] = True
        elif level == Support.PUZZLE and "_puzzle" not in att:
            return self._add(att, lesson, self._puzzle(att, lesson, base))
        elif level == Support.SHOWN:
            att["shown"] = "code"
            return self._add(att, lesson, {**base, "text": SHOWN, "code": _plan_in_python(att, lesson)})
        return self._ask(att, lesson, friend, message, level, why, stage)

    def _answer(self, att: Attempt, lesson: Lesson, friend: dict, message: str, stage: Stage) -> HelpAsk:
        """An answer to what they typed, at the level they are at; about a mistake that was pointed at, its repair."""
        look = firstlook.next_look(att, writing.asks_again(message), again=True) if stage == "write" else ""
        return self._ask(att, lesson, friend, message, max(1, support(att, stage)["level"]), "", stage, look)

    @staticmethod
    def _ask(
        att: Attempt, lesson: Lesson, friend: dict, message: str, level: int, why: str, stage: Stage, look: str = ""
    ) -> HelpAsk:
        told = stage == "plan" and why and level == Support.SHOWN
        return HelpAsk(
            lesson=lesson,
            friend={**friend, "key": att["friend"]},
            stage=stage,
            level=int(level) if told else min(int(level), int(Support.PUZZLE)),
            why=why,
            message=message,
            code=att["code"],
            plan=att.get("plan", ""),
            look=look,
            happened=_happened(att.get("act")),
            results=att.get("results") or [],
            recent=[h["text"] for h in att["help"][-RECENT_HELP:] if h.get("text")],
        )

    def _puzzle(self, att: Attempt, lesson: Lesson, base: HelpEntry) -> HelpEntry:
        pieces = writing.faded(_plan_in_python(att, lesson), att["lesson"])
        keys = [secrets.token_hex(4) for _ in pieces]  # the page never sees the right order
        att["_puzzle"] = {k: p["id"] for k, p in zip(keys, pieces)}
        lines = [{"key": k, "text": p["text"], "indent": p["indent"]} for k, p in zip(keys, pieces)]
        return {**base, "text": PUZZLE, "puzzle": lines}

    @staticmethod
    def _probe(att: Attempt, lesson: Lesson, base: HelpEntry) -> HelpEntry | None:
        """A value to predict, when the plan works but the code does something else (acting.probe_of)."""
        plan_code, results = att.get("_plan_code"), att.get("results")
        if not (att.get("plan_ok") and plan_code and results):
            return None
        probe = probe_of(plan_code, att.get("code") or "", tests_of(lesson), results)
        if not probe:
            return None
        att["probe"] = probe
        first = probe["at"] == 0
        key, plain = ("probe_start", writing.PROBE_START) if first else ("probe_ask", writing.PROBE_ASK)
        text = writing.voiced(att["friend"], key, plain, call=probe["call"], name=probe["name"], nth=probe["nth"])
        return {**base, "text": text, "probe": {k: probe[k] for k in PROBE_SHOWN}}

    def words(self, ask: HelpAsk) -> dict:
        """The friend's words for this help: {"text", "held", "fixed"}, with "told" for a whole plan. Asks the model;
        no attempt is read or changed. A call that failed is in `held` with its code."""
        if ask.stage == "plan" and ask.level == Support.SHOWN:
            return self._told_plan(ask)
        if self.model is None:
            return {"text": _fixed_words(ask), "held": [], "fixed": True}
        lesson = ask.lesson
        about = (self.model, ask.friend, lesson.title, problem_of(lesson), solution_of(lesson))
        if ask.stage == "plan":
            return writing.plan_help(*about, ask.plan, ask.happened, ask.level, message=ask.message, judge=self.judge)
        return writing.help_line(
            *about,
            ask.code,
            ask.results,
            ask.level,
            recent=ask.recent,
            message=ask.message,
            judge=self.judge,
            plan=ask.plan,
            look=ask.look,
        )

    def _told_plan(self, ask: HelpAsk) -> dict:
        told: list[str] = []
        held: list[Held] = []
        if self.model is not None:
            try:
                told = writing.told_plan(self.model, ask.lesson.title, problem_of(ask.lesson), solution_of(ask.lesson))
            except ModelError as exc:
                held.append(failure(exc))
        return {"text": TOLD if told else NOT_TOLD, "held": held, "fixed": True, "told": told}

    def put(self, att: Attempt | dict, ask: HelpAsk, said: Mapping[str, Any]) -> HelpEntry:
        """Adds the words to the attempt as it is now, and saves it."""
        att = as_attempt(att)
        entry: HelpEntry = {
            "step": ask.level,
            "stage": ask.stage,
            "why": ask.why,
            "message": ask.message,
            "at": time.time(),
            "text": said["text"],
            "held": said["held"],
            "fixed": said["fixed"],
        }
        if ask.look and (
            said.get("at") or said["fixed"] and writing.asks_about_mistake(ask.message)
        ):  # fixed words help on too, with no line to name
            firstlook.pointed(att, ask.look, ask.code, said.get("at", 0))
        if "told" in said:
            if said["told"]:
                att.setdefault("shown", "plan")
            att["told"] = entry["told"] = said["told"] or TOLD_LATER
        self._add(att, ask.lesson, entry)
        self.save(att)
        return entry

    def _add(self, att: Attempt, lesson: Lesson, entry: HelpEntry) -> HelpEntry:
        entry["text"] = self._tell(att, lesson, entry["text"])
        att["help"].append(entry)
        return entry

    # --- in one go ---------------------------------------------------------------------------------------

    def run(self, att: Attempt | dict, lesson: Lesson, code: str, friend: dict | None = None) -> dict:
        out, ask = self.begin_run(att, lesson, code, friend)
        return out if ask is None else out | self.stepped_in(self.put(att, ask, self.words(ask)))

    def help(
        self,
        att: Attempt | dict,
        lesson: Lesson,
        friend: dict,
        code: str,
        message: str = "",
        idle: bool = False,
    ) -> dict:
        out, ask = self.begin_help(att, lesson, friend, code, message, idle)
        return out if ask is None else _shown(self.put(att, ask, self.words(ask))) | out

    def plan(self, att: Attempt | dict, lesson: Lesson, friend: dict, words: str) -> dict:
        acted = self.act(att, lesson, friend, words)
        out, ask = self.keep_plan(att, lesson, friend, words, acted)
        return out if ask is None else out | self.stepped_in(self.put(att, ask, self.words(ask)))

    def match(self, att: Attempt | dict) -> dict:
        found = self.matched(att)
        if found is not None:
            return found
        att = as_attempt(att)
        plan, code = att.get("plan", ""), att["code"]
        return self.keep_match(att, plan, code, self.match_lines(plan, code))

    @staticmethod
    def stepped_in(entry: HelpEntry) -> dict:
        """The part of the answer to a run or a plan that the friend's help changes."""
        return {"said": entry["text"], "help": _shown(entry)}

    @staticmethod
    def helped(entry: HelpEntry) -> dict:
        return _shown(entry)

    # --- probe, match, puzzle ----------------------------------------------------------------------------

    def probe_answer(self, att: Attempt | dict, lesson: Lesson, said: str) -> dict:
        """The learner's prediction for the probe, marked by code against what their code really does, then shown."""
        att, said = as_attempt(att), _fits(said.strip(), MAX_ANSWER_TEXT, "An answer")
        probe = att.get("probe")
        if not probe:
            return {"error": "There is nothing to predict right now."}
        mark = predict.predicted(said, {"out": probe["real"], "error": ""})
        key, plain = ("probe_right", writing.PROBE_RIGHT) if mark == "right" else ("probe_wrong", writing.PROBE_WRONG)
        text = writing.voiced(att["friend"], key, plain, real=probe["real"], plan=probe["plan"])
        row = {k: probe[k] for k in ("name", "at", "real", "plan")} | {"said": said, "mark": mark}
        att.setdefault("probes", []).append(row)
        att.pop("probe")
        self._tell(att, lesson, text)
        self.save(att)
        return {"mark": mark, "real": probe["real"], "plan": probe["plan"], "said": att["said"]}

    def matched(self, att: Attempt | dict) -> dict | None:
        """The sentences of the plan with their lines, when no model is needed to tell; None when one is.
        {"sentences", "lines": one list per sentence, or None when nothing can match them}."""
        att = as_attempt(att)
        sentences, code = writing.plan_sentences(att.get("plan", "")), att.get("code") or ""
        if not sentences or self.model is None or len(code.splitlines()) < 2:
            return {"sentences": sentences, "lines": None}
        kept = att.get("match") or {}
        if kept.get("code") == _digest(code) and kept.get("plan") == att.get("plan"):
            return {"sentences": sentences, "lines": kept["lines"]}
        return None

    def match_lines(self, plan: str, code: str) -> list[list[int]] | None:
        """Which lines of the code do each sentence of the plan. Asks the model; None when it cannot tell."""
        return writing.match_plan(self.model, writing.plan_sentences(plan), code) if self.model else None

    def keep_match(self, att: Attempt | dict, plan: str, code: str, lines: list[list[int]] | None) -> dict:
        """Keeps the lines with the attempt, for the plan and the code they were read from."""
        att = as_attempt(att)
        if lines is not None and att.get("plan", "") == plan and att["code"] == code:
            att["match"] = {"code": _digest(code), "plan": plan, "lines": lines}
            self.save(att)
        return {"sentences": writing.plan_sentences(plan), "lines": lines}

    @staticmethod
    def puzzle_check(att: Attempt | dict, order: list[str]) -> dict:
        """Which puzzle lines, given by key in the learner's order, sit where they belong."""
        ids = as_attempt(att).get("_puzzle") or {}
        if not ids or sorted(order) != sorted(ids):
            return {"error": "That is not the puzzle."}
        right = [k for n, k in enumerate(order) if ids[k] == n]
        return {"right": right, "done": len(right) == len(ids)}

    # --- understand and plan ------------------------------------------------------------------------------

    def understand(self, att: Attempt | dict, lesson: Lesson, said: str, how: str = "") -> dict:
        """The learner works the first test by hand: what should it give? Marked by code against the test. Two
        wrong answers and the friend says it, so nobody is stuck before the problem starts."""
        att = as_attempt(att)
        said, how = _fits(said.strip(), MAX_ANSWER_TEXT, "An answer"), _fits(how.strip(), MAX_WORKING, "Your working")
        if not tests_of(lesson):
            return {"error": "This problem has no tests."}
        test, who = hand_test(lesson), att["friend"]
        mark = predict.predicted(said, {"out": test["expect"], "error": ""})
        tries = att["tries"] = att.get("tries", 0) + (mark != "right")
        att.setdefault("worked", []).append({"said": said, "how": how, "mark": mark})
        expect = " ".join(test["expect"].split())
        done = mark == "right" or tries >= TRIES
        if mark == "right":
            line = writing.voiced(who, "understand_right", writing.UNDERSTAND_RIGHT)
        elif done:
            line = writing.voiced(who, "understand_shown", writing.UNDERSTAND_SHOWN, expect=expect)
        else:
            call = writing._call_shown(test.get("call", "")) or "it"
            line = writing.voiced(who, "understand_wrong", writing.UNDERSTAND_WRONG, call=call)
        self._tell(att, lesson, line)
        if done:
            att["understood"], att["step"] = True, "plan"
        self.save(att)
        return {"mark": mark, "expect": expect if done else "", "said": att["said"], "done": done}

    def act(self, att: Attempt | dict, lesson: Lesson, friend: dict, words: str) -> Acted:
        """The plan acted out word for word (acting.py). Asks the model; the attempt is only read for its friend."""
        words = _fits(" ".join(words.split()), MAX_PLAN, "A plan")
        return act_plan(self.model, self.judge, lesson, {**friend, "key": att["friend"]}, words)

    def keep_plan(
        self, att: Attempt | dict, lesson: Lesson, friend: dict, words: str, acted: Acted
    ) -> tuple[dict, HelpAsk | None]:
        """Keeps the plan and what came of acting it out. The plan is right when the program made from it passes
        every test; then Write opens. Being stuck raises the plan's support level the same way as while writing."""
        att, words = as_attempt(att), " ".join(words.split())
        att["plan"], att["act"] = words, acted.act
        self._tell(att, lesson, acted.said)
        if acted.skipped:  # nothing can act it out: the plan is kept, and Write opens
            att["plan_ok"], att["step"] = True, "write"
            self.save(att)
            return {"act": None, "results": [], "said": att["said"], "done": bool(words)}, None
        if acted.code:
            att["_plan_code"] = acted.code
        att["plan_ok"], att["plan_results"], att["plan_held"] = acted.works, acted.results, acted.held
        helped = None
        if acted.works:
            att["step"] = "write"
            support(att, "plan").update(level=0, stalls=0)
        elif self._progress(att, acted.results, "plan") == "stalled":
            helped = self._step_in(att, lesson, friend, "stalled")
        self.save(att)
        out = {
            "act": acted.act,
            "results": acted.results,
            "said": att["said"],
            "done": acted.works,
            "help": None,
        }
        return (out, helped) if isinstance(helped, HelpAsk) else (out | {"help": helped and _shown(helped)}, None)

    # --- trace -------------------------------------------------------------------------------------------

    def trace(self, att: Attempt | dict, lesson: Lesson, test: int = 0) -> dict:
        att, tests = as_attempt(att), tests_of(lesson)
        if not tests:
            return {"error": "This problem has no tests to trace."}
        t = tests[max(0, min(test, len(tests) - 1))]
        data = tracer.trace(att["code"], t.get("call", ""), t.get("stdin", ""))
        found = tracer.stops(data)
        run = hashlib.sha256(f"{t['name']}\0{att['code']}".encode()).hexdigest()[:12]
        stops = [{k: s[k] for k in STOP_SHOWN} for s in found]
        att["trace"] = {"test": t["name"], "run": run, "stops": stops}
        att["_answers"] = [s["answer"] for s in found]
        self.save(att)
        return data | {"test": t, "run": run, "stops": stops}

    def predict(self, att: Attempt | dict, lesson: Lesson, stop: int, said: str) -> dict:
        """Mark one prediction at a trace stop against what really happened."""
        att, said = as_attempt(att), _fits(said.strip(), MAX_WORKING, "A prediction")
        trace, answers = att.get("trace") or {}, att.get("_answers") or []
        stops = trace.get("stops") or []
        if not 0 <= stop < len(stops) or stop >= len(answers):
            return {"error": "There is no such stop."}
        test, run = trace["test"], trace.get("run")
        before = next((p for p in att.get("predictions", []) if p.get("stop") == stop and p.get("run") == run), None)
        if before:  # the first answer counts: after the reveal the learner knows the value
            return before | {"prediction": before["said"], "said": "You already told me that one."}
        mark = predict.predicted(said, answers[stop])
        row = {
            "ask": stops[stop]["ask"],
            "said": said,
            "answer": predict.shown(answers[stop]),
            "mark": mark,
            "kind": stops[stop]["kind"],
            "name": stops[stop]["name"],
            "stop": stop,
        }
        att.setdefault("predictions", []).append(row | {"test": test, "run": run})
        self._tell(att, lesson, MARKED[mark])
        self.save(att)
        return row | {"prediction": said, "said": att["said"]}


def _digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()[:16]


def _shown(entry: Mapping[str, Any]) -> dict:
    """An entry as the page gets it. `trouble`: why the friend had only a fixed line, when the learner can change that."""
    shown = only(dict(entry), HELP_SHOWN) or {}
    last = (entry.get("held") or [{}])[-1]
    why = (
        trouble(ModelError("", last.get("code") or "bad_answer", last.get("service", ""))) if entry.get("fixed") else ""
    )
    return {**shown, "trouble": why} if why else shown


def _plan_in_python(att: Attempt, lesson: Lesson) -> str:
    return att.get("_plan_code") or solution_of(lesson)


def _first_words(lesson: Lesson, friend: str) -> str:
    return writing.understand_ask(hand_test(lesson), friend) if tests_of(lesson) else ""


def _fixed_words(ask: HelpAsk) -> str:
    """The friend's words when there is no AI service."""
    who = ask.friend["key"]
    if ask.stage == "plan":
        return writing.voiced(who, f"plan_fixed_{ask.level}", writing.PLAN_FIXED[ask.level])
    return writing.help_fixed(who, ask.level, ask.results, ask.code)
