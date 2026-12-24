"""Act it out: the friend runs what the learner said, word for word, next to what their code really does.

Other tools show what code does. Only here does the learner say, in their own words, how they think it works, so
only here can that be shown: the friend turns everything the learner has said about their program into a program
of its own, taking each word literally (a step they did not say is missing, a value they never set is never set),
and both run on the same input. Where the two runs split is the exact spot the learner's picture of the code is
off; when they run the same all the way, the learner has explained the whole program, and can see it.

The model only translates words into code and must not fix them; code runs both programs (tracer.py, in the same
walled-off child process as the learner's code), reads each variable's values in order, and finds the split. No
model decides whether the two match.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable
from typing import TYPE_CHECKING

from . import tracer
from .calls import ModelError
from .coderun import plain
from .log import warn
from .prompting import DATA_RULE, learner, lesson_text, register

if TYPE_CHECKING:
    from .llm import AnyModel

SAID_CHARS = 120  # of the learner's words kept beside one line
UNUSABLE = ("bad_answer", "attempts")  # the model answered, but with nothing that can be run

ACT_SYSTEM = register(
    "act",
    """You act out a student's explanation of their own program, word for word, like a friend who does exactly what they are told and nothing else. You get the signature, the names of the variables, their real program and everything they have said about it so far.

Write one Python function with exactly the signature you are given. It must do what the student's words say, step by step, in their order, and nothing more:
- Do not fix their mistakes. When what they said differs from what the real program does, write what they said.
- Do not fill in what they did not say. A step they never mentioned is simply missing; a variable they never said how to start is never started (so the code may stop with an error there, and that is fine).
- Where their words are vague, take the most literal reading.
- When they talk about the same thing as a variable in their program, use that variable's name.
- Plain beginner Python, no comments, no imports.

Also give "said": for each line of your function after the def line, in order, the few words of theirs it comes from, or "" when the line only makes the function run.

Answer with one JSON object: {"code": "def ...", "said": ["...", "..."]}"""
    + DATA_RULE,
)


def signature(code: str) -> tuple[str, list[str]]:
    """The first function's def line and every name assigned in it, from the learner's code."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return "", []
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef)), None)
    if fn is None:
        return "", []
    line = code.splitlines()[fn.lineno - 1].strip()
    names = [a.arg for a in fn.args.args]
    for node in ast.walk(fn):
        for t in getattr(node, "targets", []) + [getattr(node, "target", None)]:
            if isinstance(t, ast.Name) and t.id not in names:
                names.append(t.id)
    return line, names


def _name(signature_line: str) -> str:
    return signature_line.split("(")[0]


def _version_problem(sig: str) -> Callable[[dict], str]:
    def check(data: dict) -> str:
        mine = str(data.get("code") or "").strip("\n")
        if not mine.startswith("def ") or _name(signature(mine)[0]) != _name(sig):
            return f'"code" must hold one Python function that starts with exactly this line: {sig}'
        if not plain(mine):
            return '"code" may not import anything or touch files; write plain beginner Python'
        said = data.get("said")
        return "" if said is None or isinstance(said, list) else '"said" must be a list of short texts'

    return check


def their_version(model: AnyModel, code: str, words: list[str]) -> dict:
    """{"code", "said"} written from the learner's words, or {} when there is nothing to act out."""
    sig, names = signature(code)
    if not sig or not any(w.strip() for w in words):
        return {}
    user = (
        f"The signature:\n{learner(sig)}\n\nThe variables: {learner(', '.join(names), 'none')}\n\n"
        f"Their real program:\n{lesson_text(code)}\n\nWhat they have said about it, in order:\n"
        + learner("\n".join(f"- {w.strip()}" for w in words if w.strip()))
    )
    problem = _version_problem(sig)
    try:
        data = model.ask_json("act-out", ACT_SYSTEM, user, max_tokens=3000, check=problem) or {}
    except ModelError as exc:
        if exc.code not in UNUSABLE:
            raise
        warn(exc.code, exc, task="act-out")
        return {}
    if problem(data):
        return {}
    mine = str(data["code"]).strip("\n")
    said = [str(s)[:SAID_CHARS] for s in data.get("said") or []][: len(mine.splitlines()) - 1]
    return {"code": mine, "said": said}


def history(data: dict) -> dict:
    """What one run did, read from its trace: each variable of the function's first call with its values in order
    (repeats folded), what the call gave back, what was printed, and the error it stopped with."""
    steps = data.get("steps") or []
    names: dict[str, list[str]] = {}
    ret, error = None, ""
    for s in steps:
        frames = s.get("frames") or []
        if len(frames) < 2:
            continue
        frame = frames[1]
        for name, v in frame["vars"].items():
            shown = tracer.render(v, s["heap"])
            seq = names.setdefault(name, [])
            if not seq or seq[-1] != shown:
                seq.append(shown)
        if s.get("event") == "return" and len(frames) == 2 and "ret" in frame:
            ret = tracer.render(frame["ret"], s["heap"])
    last = steps[-1] if steps else {}
    if last.get("event") == "error":
        error = str(last.get("error") or data.get("error") or "")
    return {
        "vars": names,
        "ret": ret,
        "out": (last.get("out") or "").strip(),
        "error": error,
        "line": last.get("line") if error else None,
    }


def compare(real: dict, yours: dict, order: list[str]) -> dict | None:
    """Where your run first does something the real one does not: {"name", "at": the value's place in that
    variable's history, or "kind": "error" | "result"}. None when they run the same."""
    for name in order:
        a, b = real["vars"].get(name), yours["vars"].get(name)
        if a is None or b is None:
            continue
        for i in range(max(len(a), len(b))):
            if i >= len(a) or i >= len(b) or a[i] != b[i]:
                if yours["error"] and i >= len(b):
                    return {"kind": "error", "name": name, "at": i}
                return {"kind": "value", "name": name, "at": i}
    if yours["error"] and not real["error"]:
        return {"kind": "error", "name": "", "at": 0}
    if (real["ret"], real["out"]) != (yours["ret"], yours["out"]):
        return {"kind": "result", "name": "", "at": 0}
    return None


def missing(real: dict, yours: dict) -> list[str]:
    """Variables the real run uses that your words never brought in."""
    return [n for n in real["vars"] if n not in yours["vars"]]


def blame(code: str, said: list[str], split: dict | None, error_line: int | None = None) -> str:
    """The learner's own words behind the line where the runs part, so the page can light them up: the line that
    stopped with the error, the line that set the variable that went wrong (its first setting for the first value,
    the later one inside the loop for the rest), or the line that hands back the result. "" when it is not known."""
    if not split or not said:
        return ""
    try:
        fn = next(n for n in ast.parse(code).body if isinstance(n, ast.FunctionDef))
    except (SyntaxError, StopIteration):
        return ""
    line = 0
    if split.get("kind") == "error" and error_line:
        line = error_line
    elif split.get("name"):
        sets = [
            n.lineno
            for n in ast.walk(fn)
            if isinstance(n, (ast.Assign, ast.AugAssign))
            and any(
                isinstance(t, ast.Name) and t.id == split["name"]
                for t in getattr(n, "targets", [getattr(n, "target", None)])
            )
        ]
        sets.sort()
        if sets:
            line = sets[0] if split.get("at", 0) == 0 or len(sets) == 1 else sets[-1]
    if not line:
        line = next((n.lineno for n in ast.walk(fn) if isinstance(n, ast.Return)), 0)
    at = line - fn.lineno - 1  # said[0] is the line after the def line
    return said[at].strip() if 0 <= at < len(said) else ""


def _shown_call(call: str) -> str:
    """The input as the learner reads it: `print(digit_sum(472))` -> `digit_sum(472)`."""
    m = re.fullmatch(r"\s*print\((.*)\)\s*", call or "", re.S)
    return (m.group(1) if m else call or "").strip()
