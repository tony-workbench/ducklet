"""The write and trace steps of a code lesson, kept per attempt in the state folder.

  write:  the learner writes the program from the starter line. Tests run on every press of Run and are marked by
          code. The friend steps in by itself when the learner is stuck, with as much help as the support level
          says (writing.py): a new test passing lowers it, being stuck raises it.
  trace:  once every test passes, the learner's own program runs on one test under the tracer, and the friend
          stops at the steps tracer.stops chooses to ask for a prediction, then shows the real value with a mark.
  explain: the learner explains their own code in the session (app.py makes that session from this attempt).

An attempt: {"id", "lesson", "friend", "code", "results", "passed_ever": [test names], "help": [{"step": the level,
"why": what made the friend step in, "text", "message"}], "support": {"level", "stalls": runs in a row without a new
test passing, "best": most tests passed at once, "begged": asks for the code since the level last rose}, "trace": {"test", "run", "stops"}, "predictions": [{"ask", "said", "answer", "mark", "kind", "name",
"stop", "test", "run"}] (a run is the code and the test: tracing the same code again keeps the first answers, changed code is asked
afresh),
"session": the explain session's id, "created"}.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import tempfile
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from . import actout, codetests, predict, skills, tracer, writing

if TYPE_CHECKING:
    from .lessons import Lesson
    from .llm import AnyModel

CID = re.compile(r"c-[0-9a-f]{12}")
MAX_CODE = 20_000


def _rubric(lesson) -> dict:
    path = Path(lesson.path).with_suffix(".rubric.json")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def problem_of(lesson: Lesson) -> str:
    return next((s.text.strip() for s in lesson.sections if s.heading.strip().lower() in ("the problem", "problem")), "")


def solution_of(lesson: Lesson) -> str:
    return (lesson.code or {}).get("text", "")


def tests_of(lesson: Lesson) -> list[dict]:
    return [t for t in _rubric(lesson).get("tests") or [] if isinstance(t, dict) and t.get("expect")]


def _rounded(text: str) -> str:
    """Long decimals in a value cut to five significant digits, the way the stage shows them: 524.4444444444446 -> 524.44."""
    return re.sub(r"-?\d+\.\d{5,}", lambda m: f"{float(m.group()):.5g}", text)


def hand_shown(test: dict) -> str:
    """The input of the hand-worked test as the learner reads it: the call, or what is typed in."""
    call = writing._call_shown(test.get("call", ""))
    return call or (f'typing "{test.get("stdin", "").strip()}"' if test.get("stdin", "").strip() else "")


def hand_test(lesson: Lesson) -> dict:
    """The test to work out by hand first: one whose answer the problem does not already give away (the problem
    often shows its first example with the result), else the first."""
    tests = tests_of(lesson)
    text = " ".join(problem_of(lesson).split())
    fresh = [t for t in tests if t.get("call") and writing._call_shown(t["call"]) not in text]
    # of those, the richest one still short enough to do in your head (an empty or one-item case teaches little)
    trivial = {"", "0", "1", "[]", "{}", "''", "None", "False", "True"}
    short = [t for t in fresh if len(writing._call_shown(t["call"])) <= 36 and "\n" not in t["call"].strip()
             and t["expect"].strip() not in trivial]
    if short:
        return max(short, key=lambda t: len(writing._call_shown(t["call"])))
    return (fresh or tests or [{}])[0]


def starter_of(lesson: Lesson) -> str:
    return str(_rubric(lesson).get("starter") or "")


def example_of(lesson: Lesson) -> dict | None:
    """The problem's worked example (twins.py), or None when it has none."""
    ex = _rubric(lesson).get("example")
    return ex if isinstance(ex, dict) and ex.get("code") else None


def is_code_lesson(lesson: Lesson) -> bool:
    return bool(solution_of(lesson) and tests_of(lesson))


class Coding:
    def __init__(self, folder: Path, model: AnyModel | None = None, judge: AnyModel | None = None):
        """`model` writes the friend's help, `judge` checks it (layer 2 in writing.py); both may be None, and
        then the fixed questions are said."""
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.model, self.judge = model, judge
        self.lock = threading.Lock()

    # --- storage -----------------------------------------------------------------------------------------

    def _path(self, cid: str) -> Path:
        return self.folder / f"{cid}.json"

    def load(self, cid: str) -> dict | None:
        if not CID.fullmatch(cid or ""):
            return None
        try:
            return json.loads(self._path(cid).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def save(self, att: dict) -> None:
        fd, tmp = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(att, f, ensure_ascii=False)
        os.replace(tmp, self._path(att["id"]))

    def attempts(self) -> list[dict]:
        out = []
        for path in self.folder.glob("c-*.json"):
            try:
                out.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return sorted(out, key=lambda a: a.get("created", 0))

    # --- the page's view ---------------------------------------------------------------------------------

    @staticmethod
    def view(att: dict, lesson: Lesson) -> dict:
        tests = tests_of(lesson)
        results = att.get("results")
        return {"id": att["id"], "lesson": att["lesson"], "title": lesson.title, "problem": problem_of(lesson),
                "friend": att["friend"], "code": att["code"], "step": att.get("step", "write"),
                "tests": [{"name": t["name"], "call": t.get("call", ""), "stdin": t.get("stdin", ""), "expect": t["expect"]} for t in tests],
                "results": results, "all_passed": bool(results) and all(r["passed"] for r in results),
                "help": [{k: v for k, v in h.items() if k != "held"} for h in att.get("help", [])], "support": support(att)["level"],
                "ask": writing.understand_ask(hand_test(lesson), att["friend"]) if tests else "", "hand": hand_shown(hand_test(lesson)) if tests else "", "write_start": writing.voiced(att["friend"], "write_start", writing.WRITE_START), "understood": att.get("understood", False),
                "plan": att.get("plan", ""), "plan_ok": att.get("plan_ok", False), "act": att.get("act"), "told": att.get("told"),
                "plan_results": [{"name": r["name"], "passed": r["passed"]} for r in att.get("plan_results") or []],
                "example": example_of(lesson) if att.get("example_shown") else None, "shown": att.get("shown"),
                "probe": {k: att["probe"][k] for k in ("call", "name", "nth", "at")} if att.get("probe") else None,
                "trace": att.get("trace"), "predictions": att.get("predictions", []), "session": att.get("session"),
                "said": att.get("said", "")}

    # --- write -------------------------------------------------------------------------------------------

    def latest(self, lesson_id: str) -> dict | None:
        """The learner's latest attempt at a problem, to go on with it."""
        return next((a for a in reversed(self.attempts()) if a.get("lesson") == lesson_id), None)

    def start(self, lesson: Lesson, friend: str) -> dict:
        att = {"id": "c-" + secrets.token_hex(6), "lesson": f"{lesson.set}/{lesson.id}", "friend": friend,
               "code": starter_of(lesson), "results": None, "passed_ever": [], "help": [], "predictions": [],
               "step": "understand", "created": time.time(), "said": writing.understand_ask(hand_test(lesson), friend) if tests_of(lesson) else ""}
        self.save(att)
        return att

    @staticmethod
    def _change_code(att: dict, code: str) -> None:
        if att.get("code") != code:
            # Retain prediction history, but a pending question belongs to one version only.
            for field in ("trace", "_answers", "probe"):
                att.pop(field, None)
            att.pop("session", None)
            if att.get("step") in ("trace", "explain"):
                att["step"] = "write"
            att["code"] = code

    def run(self, att: dict, lesson: Lesson, code: str, friend: dict | None = None) -> dict:
        """Run every test on the learner's code. Returns {"results", "rewards": names of tests passed for the
        first time, "said": the friend's words, "help": the help entry when the friend stepped in, else None}.
        A new test passing lowers the support level; a second run in a row without one raises it, and then the
        friend says that level's help instead of the fixed words."""
        code = (code or "")[:MAX_CODE]
        self._change_code(att, code)
        results = codetests.check(code, tests_of(lesson))
        new = [r["name"] for r in results if r["passed"] and r["name"] not in att["passed_ever"]]
        att.update(results=results, passed_ever=att["passed_ever"] + new, said=writing.ran_line(results, att["friend"]))
        all_passed = bool(results) and all(r["passed"] for r in results)
        if att.get("step") in ("understand", "plan"):  # running code means they are writing now
            att["step"] = "write"
        if all_passed and not att.get("passed_at"):  # the day the practice problems count from (twins.DUE_DAYS)
            att["passed_at"] = time.time()
        if all_passed and att.get("step") == "write":
            att["step"] = "trace"
        entry = None
        if self._progress(att, results) == "stalled" and friend is not None:
            entry = self._step_in(att, lesson, friend, code, "stalled")
        self.save(att)
        return {"results": results, "rewards": new, "said": att["said"], "help": entry and self._shown(entry)}

    def _progress(self, att: dict, results: list, stage: str = "write") -> str:
        """Moves a support level with what the tests say: "progress", "stalled" (time to step in), or "same"."""
        sup = support(att, stage)
        passed = sum(r["passed"] for r in results)
        if results and passed == len(results):
            sup.update(level=0, stalls=0, best=passed, begged=0)
            return "progress"
        if passed > sup["best"]:
            sup.update(best=passed, stalls=0, level=max(0, sup["level"] - 1))
            return "progress"
        sup["stalls"] += 1
        return "stalled" if sup["stalls"] >= 2 else "same"

    def help(self, att: dict, lesson: Lesson, friend: dict, code: str, message: str = "", idle: bool = False) -> dict:
        """What the friend says to what the learner typed, or after the learner sat still (`idle`). Saying they
        are stuck, sitting still, or asking for the answer raises the support level of the step they are on (the
        plan, or the code) and the friend steps in; anything else is answered at the level they are at. On the
        code, code that changed since the last run is run again first, so the results always fit the code."""
        stage = "plan" if att.get("step") in ("understand", "plan") else "write"
        sup, message = support(att, stage), message.strip()[:500]
        if stage == "write":
            code = code[:MAX_CODE]
            if code != att["code"] or att.get("results") is None:
                att["results"] = codetests.check(code, tests_of(lesson))
                if att["results"]:
                    self._progress(att, att["results"])
            self._change_code(att, code)
            stuck = bool(att.get("results")) and not all(r["passed"] for r in att["results"])
        else:
            code = att.get("code", "")
            stuck = not att.get("plan_ok")
        asks = writing.learner_turn(message) == writing.SAY_CODE
        why = "idle" if idle else "said stuck" if writing.wants_help(message) else "asked" if asks else ""
        if why and stuck:
            entry = self._step_in(att, lesson, friend, code, why, message)
        elif idle:
            if stage == "write":
                self.save(att)
            return {"text": "", "step": 0, "results": att.get("results")}  # nothing to help with
        else:
            entry = self._answer(att, lesson, friend, code, message, max(1, sup["level"]), "", stage)
        self.save(att)
        return self._shown(entry) | {"results": att.get("results")}

    def _step_in(self, att: dict, lesson, friend: dict, code: str, why: str, message: str = "") -> dict:
        """The friend steps in one level higher than before, on the plan or on the code.

        Plan: 1 points at the sentence where the acted-out plan goes wrong, 2 works the failing input by hand,
        3 teaches the missing idea and shows the worked example, 4 says a correct plan, for the learner to say
        their way. Code: 1 points at the failing test and the sentence of their plan it belongs to, 2 teaches the
        Python they need on another example, 3 the Faded Parsons puzzle of their own plan in Python, 4 their plan
        in Python. Seeing either answer (level 4) means the problem only counts once a practice problem of the
        same kind is done without it (`shown`)."""
        stage = "plan" if att.get("step") in ("understand", "plan") else "write"
        sup = support(att, stage)
        sup.update(level=min(4, sup["level"] + 1), stalls=0, begged=0)
        level = sup["level"]
        base = {"step": level, "stage": stage, "why": why, "message": message, "at": time.time()}
        if stage == "plan" and level == 3:
            att["example_shown"] = True
        if stage == "plan" and level == 4:
            told = writing.told_plan(self.model, lesson.title, problem_of(lesson), solution_of(lesson)) if self.model else []
            att["told"] = told or ["(Ask again in a moment.)"]
            att.setdefault("shown", "plan")
            entry = base | {"text": "Here's one plan that works, said plainly. Read it, then tell it to me your own way?", "told": att["told"]}
        elif stage == "write" and level == 3 and "_puzzle" not in att:
            source = att.get("_plan_code") or solution_of(lesson)
            pieces = writing.faded(source, att["lesson"])
            keys = [secrets.token_hex(4) for _ in pieces]  # the page never sees the right order
            att["_puzzle"] = {k: p["id"] for k, p in zip(keys, pieces)}
            entry = base | {"text": "Here's your plan in Python as a puzzle: the lines are shuffled, with a few parts blanked. "
                                    "Can you put them in order?",
                            "puzzle": [{"key": k, "text": p["text"], "indent": p["indent"]} for k, p in zip(keys, pieces)]}
        elif stage == "write" and level == 4:
            att["shown"] = "code"
            entry = base | {"text": "Here's your own plan written in Python. Read it line by line next to your sentences, then type it "
                                    "your way. Afterwards you'll do one more like it, on your own.",
                            "code": att.get("_plan_code") or solution_of(lesson)}
        elif stage == "write" and level == 1 and why != "said stuck" and (probe := self._probe(att, lesson)):
            att["probe"] = probe
            who, key = att["friend"], "probe_start" if probe["at"] == 0 else "probe_ask"
            plain = writing.PROBE_START if probe["at"] == 0 else writing.PROBE_ASK
            entry = base | {"text": writing.voiced(who, key, plain, call=probe["call"], name=probe["name"], nth=probe["nth"]),
                            "probe": {k: probe[k] for k in ("call", "name", "nth", "at")}}
        else:
            said = message if why == "said stuck" else ""
            return self._answer(att, lesson, friend, code, said, level, why, stage)
        att["help"].append(entry)
        att["said"] = entry["text"]
        return entry

    def _answer(self, att: dict, lesson, friend: dict, code: str, message: str, level: int, why: str = "",
                stage: str = "write") -> dict:
        level = min(level, 3)
        if stage == "plan":
            act = att.get("act") or {}
            yours = act.get("yours") or {}
            happened = (f"with {act.get('call')} it gave {yours.get('ret') or yours.get('out') or 'nothing'}"
                        f"{' and stopped with ' + yours['error'] if yours.get('error') else ''}; it should give {act.get('expect')}"
                        if act else "nothing yet")
            said = writing.plan_help(self.model, friend, lesson.title, problem_of(lesson), solution_of(lesson), att.get("plan", ""),
                                     happened, level, message=message, judge=self.judge) \
                if self.model else {"text": writing.voiced(att["friend"], f"plan_fixed_{level}", writing.PLAN_FIXED[level]), "held": [], "fixed": True}
        else:
            step = {1: 1, 2: 3, 3: 4}[level]  # look; teach the Python on another example; the line that goes wrong
            recent = [h["text"] for h in att["help"][-3:] if h.get("text")]
            said = writing.help_line(self.model, friend, lesson.title, problem_of(lesson), solution_of(lesson), code,
                                     att.get("results") or [], step, recent=recent, message=message, judge=self.judge,
                                     plan=att.get("plan", "")) \
                if self.model else {"text": writing.said_by_code(att["friend"], writing.learner_turn(message)) or writing.voiced(att["friend"], f"fixed_{step}", writing.FIXED[step]), "held": [], "fixed": True}
        entry = {"step": level, "stage": stage, "why": why, "message": message, "at": time.time(),
                 "text": said["text"], "held": said["held"], "fixed": said["fixed"]}
        att["help"].append(entry)
        att["said"] = entry["text"]
        return entry

    def _probe(self, att: dict, lesson) -> dict | None:
        """Predict, then run. When the plan works (it was acted out and passed every test) but the code fails a test
        without an error, the code does not do what the plan says: often a line of Python does something the
        learner does not expect ("divide by ten" written as / gives 47.2). Code runs both on the failing test and
        finds the first value where they part; the learner is asked to predict it before seeing it.
        None when there is nothing to ask (no working plan, an error, or no value that parts)."""
        mine, code = att.get("_plan_code"), att.get("code") or ""
        if not (att.get("plan_ok") and mine and att.get("results")):
            return None
        tests = tests_of(lesson)
        failing = next((t for t, r in zip(tests, att["results"]) if not r["passed"]), None)
        if failing is None or next(r for t, r in zip(tests, att["results"]) if t is failing).get("error"):
            return None
        plan = actout.history(tracer.trace(mine, failing.get("call", ""), failing.get("stdin", "")))
        yours = actout.history(tracer.trace(code, failing.get("call", ""), failing.get("stdin", "")))
        if yours["error"] or plan["error"]:
            return None
        split = actout.compare(plan, yours, actout.signature(code)[1])
        if not split or split.get("kind") != "value":
            return None
        name, at = split["name"], split["at"]
        a, b = plan["vars"].get(name) or [], yours["vars"].get(name) or []
        if at >= len(a) or at >= len(b):
            return None
        nth = writing.ORDINAL[at - 1] if 0 < at <= len(writing.ORDINAL) else f"{at}th"
        return {"call": actout._shown_call(failing.get("call", "")), "name": name, "at": at, "nth": nth,
                "real": _rounded(b[at]), "plan": _rounded(a[at]), "code": code}

    def probe_answer(self, att: dict, said: str) -> dict:
        """The learner's prediction for the probe, marked by code against what their code really does, then shown."""
        probe = att.get("probe")
        if not probe:
            return {"error": "There is nothing to predict right now."}
        mark = predict.predicted(said, {"out": probe["real"], "error": ""})
        key, plain = ("probe_right", writing.PROBE_RIGHT) if mark == "right" else ("probe_wrong", writing.PROBE_WRONG)
        text = writing.voiced(att["friend"], key, plain, real=probe["real"], plan=probe["plan"])
        att.setdefault("probes", []).append({"name": probe["name"], "at": probe["at"], "said": said.strip()[:200],
                                             "real": probe["real"], "plan": probe["plan"], "mark": mark})
        att.pop("probe")
        att["said"] = text
        self.save(att)
        return {"mark": mark, "real": probe["real"], "plan": probe["plan"], "said": text}

    def match(self, att: dict) -> dict:
        """Which lines of the code do each sentence of the plan (writing.match_plan), kept for the code it was made
        for. {"sentences", "lines": one list per sentence, or None when nothing can match them}."""
        sentences = writing.plan_sentences(att.get("plan", ""))
        code = att.get("code") or ""
        if not sentences or self.model is None or len(code.splitlines()) < 2:
            return {"sentences": sentences, "lines": None}
        key = hashlib.sha256(code.encode()).hexdigest()[:16]
        kept = att.get("match") or {}
        if kept.get("code") != key or kept.get("plan") != att.get("plan"):
            lines = writing.match_plan(self.model, sentences, code)
            if lines is None:
                return {"sentences": sentences, "lines": None}
            att["match"] = kept = {"code": key, "plan": att.get("plan"), "lines": lines}
            self.save(att)
        return {"sentences": sentences, "lines": kept["lines"]}

    @staticmethod
    def _shown(entry: dict) -> dict:
        return {k: v for k, v in entry.items() if k != "held"}

    def puzzle_check(self, att: dict, order: list[str]) -> dict:
        """Which puzzle lines, given by key in the learner's order, sit where they belong."""
        ids = att.get("_puzzle") or {}
        if not ids or sorted(order) != sorted(ids):
            return {"error": "That is not the puzzle."}
        right = [k for n, k in enumerate(order) if ids[k] == n]
        return {"right": right, "done": len(right) == len(ids)}

    # --- understand and plan ------------------------------------------------------------------------------

    def understand(self, att: dict, lesson: Lesson, said: str, how: str = "") -> dict:
        """The learner works the first test by hand: what should it give? Marked by code against the test. Two
        wrong answers and the friend says it, so nobody is stuck before the problem starts."""
        tests = tests_of(lesson)
        if not tests:
            return {"error": "This problem has no tests."}
        test = hand_test(lesson)
        mark = predict.predicted(said, {"out": test["expect"], "error": ""})
        att["tries"] = att.get("tries", 0) + (mark != "right")
        att.setdefault("worked", []).append({"said": said.strip()[:200], "how": how.strip()[:500], "mark": mark})
        expect = " ".join(test["expect"].split())
        if mark == "right":
            att["said"] = writing.voiced(att["friend"], "understand_right", writing.UNDERSTAND_RIGHT)
        elif att["tries"] >= 2:
            att["said"] = writing.voiced(att["friend"], "understand_shown", writing.UNDERSTAND_SHOWN, expect=expect)
        else:
            att["said"] = writing.voiced(att["friend"], "understand_wrong", writing.UNDERSTAND_WRONG, call=writing._call_shown(test.get("call", "")) or "it")
        done = mark == "right" or att["tries"] >= 2
        if done:
            att.update(understood=True, step="plan")
        self.save(att)
        return {"mark": mark, "expect": expect if done else "", "said": att["said"], "done": done}

    def plan(self, att: dict, lesson: Lesson, friend: dict, words: str) -> dict:
        """The friend acts the learner's plan out word for word (actout.py) and runs it on every test. The plan is
        right when that program passes them all; then Write opens. Being stuck raises the plan's support level
        the same way as while writing."""
        words = " ".join(words.split())[:3000]
        tests = tests_of(lesson)
        att["plan"] = words
        if self.model is None:  # nothing can act it out: the plan is kept, and Write opens
            att.update(plan_ok=True, step="write", act=None, said=writing.voiced(att["friend"], "plan_empty", writing.PLAN_EMPTY) if not words else
                       "I can't act it out without an AI service, so let's write it in Python.")
            self.save(att)
            return {"act": None, "results": [], "said": att["said"], "done": True}
        frame = starter_of(lesson) or (solution_of(lesson).splitlines() or [""])[0]
        if not actout.signature(frame + "\n    pass")[0]:  # a whole program with no function: nothing to act out
            att.update(plan_ok=True, step="write", act=None,
                       said=writing.voiced(att["friend"], "plan_empty", writing.PLAN_EMPTY) if not words else
                       "This one is a whole program, not a function, so there's nothing for me to act out. Let's write it in Python.")
            self.save(att)
            return {"act": None, "results": [], "said": att["said"], "done": bool(words)}
        mine = actout.their_version(self.model, frame + "\n    pass", [words])
        if not mine:  # the model now and then answers with another function name or no code; ask once more
            mine = actout.their_version(self.model, frame + "\n    pass", [words])
        results = codetests.check(mine["code"], tests) if mine else []
        failing = next((t for t, r in zip(tests, results) if not r["passed"]), tests[0] if tests else {})
        act = None
        if mine:
            sol = solution_of(lesson)
            real = actout.history(tracer.trace(sol, failing.get("call", ""), failing.get("stdin", "")))
            yours = actout.history(tracer.trace(mine["code"], failing.get("call", ""), failing.get("stdin", "")))
            split = actout.compare(real, yours, actout.signature(sol)[1])
            if yours["error"]:
                named = next((n for n in actout.missing(real, yours) if re.search(rf"\b{re.escape(n)}\b", yours["error"])), "")
                named = named or next((m for m in re.findall(r"'(\w+)'", yours["error"]) if m in mine["code"]), "")
                split = {"kind": "error", "name": named, "at": 0}
            ran = next((r for t, r in zip(tests, results) if t is failing), {})
            got = " ".join(str(ran.get("got") or "").split())[:80]
            act = {"call": actout._shown_call(failing.get("call", "")), "expect": " ".join(failing.get("expect", "").split()),
                   "got": got or "nothing", "yours": _short(yours), "split": split, "said": mine["said"], "real": _short(_upto(real, split)),
                   "blame": actout.blame(mine["code"], mine["said"], split, yours["line"])}
            att["_plan_code"] = mine["code"]
        ok = bool(results) and all(r["passed"] for r in results)
        said = writing.plan_line(act or {"yours": None}, failing, results, att["friend"])
        if act and not ok:  # what happened, in the friend's plain words rather than Python's
            happened = (f"with {act['call']} it should give {act['expect']}; following the plan it "
                        + (f"stopped with {act['yours']['error']}" if act["yours"]["error"] else f"gave {_rounded(act['got'])}"))
            said = writing.plan_seen(self.model, friend, lesson.title, problem_of(lesson), solution_of(lesson), words,
                                     mine["code"], happened, self.judge) or said
        att.update(act=act, plan_ok=ok, plan_results=results, said=said)
        entry = None
        if ok:
            att["step"] = "write"
            support(att, "plan").update(level=0, stalls=0)
        elif self._progress(att, results, "plan") == "stalled":
            entry = self._step_in(att, lesson, friend, att.get("code", ""), "stalled")
        self.save(att)
        return {"act": act, "results": results, "said": att["said"], "done": ok, "help": entry and self._shown(entry)}

    # --- trace -------------------------------------------------------------------------------------------

    def trace(self, att: dict, lesson: Lesson, test: int = 0) -> dict:
        tests = tests_of(lesson)
        if not tests:
            return {"error": "This problem has no tests to trace."}
        t = tests[max(0, min(test, len(tests) - 1))]
        data = tracer.trace(att["code"], t.get("call", ""), t.get("stdin", ""))
        found = tracer.stops(data)
        att["trace"] = {"test": t["name"], "run": hashlib.sha256(f"{t['name']}\0{att['code']}".encode()).hexdigest()[:12], "stops": [{k: s[k] for k in ("at", "reveal", "kind", "ask", "name")} for s in found]}
        att["_answers"] = [s["answer"] for s in found]
        self.save(att)
        return data | {"test": t, "run": att["trace"]["run"], "stops": att["trace"]["stops"]}

    def predict(self, att: dict, stop: int, said: str) -> dict:
        """Mark one prediction at a trace stop against what really happened."""
        stops = (att.get("trace") or {}).get("stops") or []
        answers = att.get("_answers") or []
        if not 0 <= stop < len(stops) or stop >= len(answers):
            return {"error": "There is no such stop."}
        test, run = att["trace"]["test"], att["trace"].get("run")
        before = next((p for p in att.get("predictions", []) if p.get("stop") == stop and p.get("run") == run), None)
        if before:  # the first answer counts: after the reveal the learner knows the value
            return before | {"prediction": before["said"], "said": "You already told me that one."}
        answer = answers[stop]
        mark = predict.predicted(said, answer)
        row = {"ask": stops[stop]["ask"], "said": said.strip()[:500], "answer": predict.shown(answer), "mark": mark,
               "kind": stops[stop]["kind"], "name": stops[stop]["name"], "stop": stop}
        att.setdefault("predictions", []).append(row | {"test": test, "run": run})
        att["said"] = {"right": "Yes, exactly that!", "wrong": "Ooh, not quite. Look what really happened.",
                       "guess": "Let's see what really happens."}[mark]
        self.save(att)
        return row | {"prediction": row["said"], "said": att["said"]}


def support(att: dict, stage: str = "write") -> dict:
    """How much help the friend gives when it steps in, for the plan or for the code (writing.LEVELS)."""
    return att.setdefault("support" if stage == "write" else "plan_support", {"level": 0, "stalls": 0, "best": 0, "begged": 0})


def _short(h: dict, most: int = 8) -> dict:
    """A run's histories cut to `most` values each, the cut marked with "…", for the page."""
    return h | {"vars": {k: v[:most] + (["…"] if len(v) > most else []) for k, v in h["vars"].items()}}


def _upto(real: dict, split: dict | None) -> dict:
    """What the real run shows next to the learner's: only up to the value where they part, so it points at the
    spot without playing out the whole answer. All of it when the plan works."""
    if not split:
        return real
    name, at = split.get("name"), split.get("at", 0)
    return {"vars": {name: real["vars"][name][: at + 1]} if name in real["vars"] else {}, "ret": None, "out": "", "error": "", "line": None}


def skill_map(attempts: list[dict], lessons: dict, proven: list | None = None) -> list[dict]:
    """Per skill, how the learner did across every problem that uses it: tests passed, predictions right.
    `lessons` maps "set/id" to the lesson. Problems never started do not count. `proven` are the practice lessons
    solved on the learner's own two or seven days after their problem (due_practice "came", order > 1): each skill
    they use gets a "proven" count, and the skill map lights up only those skills."""
    rows = {key: {"skill": key, "name": name, "problems": 0, "tests": [0, 0], "predictions": [0, 0], "proven": 0}
            for key, name in skills.SKILLS}
    for lesson in proven or []:
        for key in skills.skills_of(solution_of(lesson)):
            rows[key]["proven"] += 1
    latest: dict[str, dict] = {}
    for att in attempts:
        latest[att["lesson"]] = att
    for lesson_id, att in latest.items():
        lesson = lessons.get(lesson_id)
        if not lesson:
            continue
        results = att.get("results") or []
        preds = att.get("predictions") or []
        for key in skills.skills_of(solution_of(lesson)):
            row = rows[key]
            row["problems"] += 1
            row["tests"][0] += sum(r["passed"] for r in results)
            row["tests"][1] += len(results)
            row["predictions"][0] += sum(p["mark"] == "right" for p in preds)
            row["predictions"][1] += sum(p["mark"] != "guess" for p in preds)
    return [r for r in rows.values() if r["problems"] or r["proven"]]


def _passed(att: dict | None) -> bool:
    """Solved at least once: every test passed on some run, even if a later edit broke it again."""
    if att and att.get("passed_at"):
        return True
    return bool(att and att.get("results")) and all(r["passed"] for r in att["results"])


def due_practice(attempts: list[dict], lessons: list, today: date | None = None, explained: set | None = None) -> dict:
    """The practice problems (twins.py) a learner owes, worked out from their attempts.

    A problem passed on day D brings back its practice problems on D + 0, D + 2 and D + 7 (twins.DUE_DAYS). One is
    done when its latest attempt passes every test without being shown an answer. A problem where the learner was
    shown an answer (`shown`) is **owed** until they have explained that code (its explain session is finished: its
    id is in `explained`) and done one of its practice problems; only then it counts as solved.
    Returns {"due": practice problems to do now, oldest first, "next": the next one coming up or None,
    "owed": ids of problems still owed, "owes": {id: what is left, "explain" and/or "practice"}, "came": every
    practice problem whose day has come, with "done"; the Results page counts these}. Without practice
    problems, explaining is all a shown problem owes."""
    from .twins import DUE_DAYS, PRACTICE, practice_of

    today = today or date.today()
    latest: dict[str, dict] = {}
    for att in attempts:
        latest[att["lesson"]] = att
    by_id = {f"{l.set}/{l.id}": l for l in lessons}
    done = lambda key: _passed(latest.get(key)) and not latest[key].get("shown")  # noqa: E731
    explained = explained or set()
    due, coming, owed, owes, came = [], [], [], {}, []
    for source, att in latest.items():
        lesson = by_id.get(source)
        if lesson is None or lesson.set == PRACTICE or not _passed(att):
            continue
        practice = practice_of(lessons, source)[:len(DUE_DAYS)]
        finished = [done(f"{p.set}/{p.id}") for p in practice]
        if att.get("shown"):
            left = ([] if att.get("session") in explained else ["explain"]) + (["practice"] if practice and not any(finished) else [])
            if left:
                owed.append(source)
                owes[source] = left
        day = date.fromtimestamp(att.get("passed_at") or att.get("created") or time.time())
        for n, (p, fin) in enumerate(zip(practice, finished)):
            on = day + timedelta(days=DUE_DAYS[n])
            if on <= today:
                came.append({"lesson": f"{p.set}/{p.id}", "title": p.title, "source_title": lesson.title, "order": n + 1,
                             "on": on.isoformat(), "done": fin})
            if fin:
                continue
            row = {"lesson": f"{p.set}/{p.id}", "title": p.title, "source": source, "source_title": lesson.title,
                   "order": n + 1, "on": on.isoformat(), "required": "practice" in owes.get(source, []) and n == 0}
            (due if on <= today else coming).append(row)
    due.sort(key=lambda r: (not r["required"], r["on"], r["source"], r["order"]))
    coming.sort(key=lambda r: r["on"])
    came.sort(key=lambda r: (r["on"], r["source_title"], r["order"]))
    return {"due": due, "next": coming[0] if coming else None, "owed": sorted(owed), "owes": owes, "came": came}


def learned_later(practice: dict) -> dict:
    """The Results page's main measure, from due_practice: of the practice problems whose day has come, how many
    the learner solved on their own, right after the problem (day 0) and later (days 2 and 7). Solving it again
    days later, with no answer shown, is the sign it was learned, not just done once."""
    came = practice.get("came") or []
    count = lambda rows: [sum(r["done"] for r in rows), len(rows)]  # noqa: E731
    return {"later": count([r for r in came if r["order"] > 1]), "right_after": count([r for r in came if r["order"] == 1]),
            "rows": came}
