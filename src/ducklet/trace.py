"""A local trace of a conversation, one JSON line per step. docs/design.md 8a. Off unless DUCKLET_TRACE=1.

`traces/<session id>.jsonl` in the state folder gets a line after every turn and every help press, and one
when the session ends. A line holds text and counts only: the time, the lesson, the friend, the learner's
message, what was decided (what the message was about, the move, the point asked about), every draft with the
checks it went through and how they ended, the line that was said, and the tokens used. Keys, recordings,
and timings of the voice are never written; every text is passed through `redact` with the keys this app holds.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from .llm import redact
from .session import FIRST, FIRST_ZH, FIXED, FIXED_ZH, GOT_IT_ZH
from .store import SESSION_ID

if TYPE_CHECKING:
    from .brain import Brain
    from .config import Settings

# guard.check runs its checks in this order and stops at the first that refuses
RAN = {"empty": ["shape"], "long": ["shape"], "no_question": ["shape"], "grade": ["shape"], "term": ["shape", "terms"],
       "leak": ["shape", "terms", "leak"], "unchecked": ["shape", "terms"]}
WRITTEN = ("why", "challenge", "next", "stuck", "help")  # moves whose line a model may have written
LOCK = threading.Lock()


def _usage(model) -> tuple[int, int, int]:
    rows = (getattr(model, "usage", None) or {}).values()
    return (sum(r.get("calls", 0) for r in rows), sum(r.get("input_tokens", 0) for r in rows),
            sum(r.get("output_tokens", 0) for r in rows))


class Tracer:
    def __init__(self, settings: Settings, keys: Callable[[], Iterable[str]] = lambda: ()):
        self.on = bool(getattr(settings, "trace", False))
        self.dir = Path(settings.state_dir) / "traces"
        self.keys = keys
        self._models: dict[str, dict[int, tuple]] = {}  # session -> the models asked in the step, with their counts before it

    # tokens -------------------------------------------------------------------------------------------------
    def watch(self, sid: str, brain: Brain) -> Brain:
        """Remembers the models behind `brain`, so the step's tokens can be counted. Returns the same brain."""
        if self.on:
            seen = self._models.setdefault(sid, {})
            for name in ("model", "fast", "check"):
                model = getattr(brain, name, None)
                if model is not None and id(model) not in seen:
                    seen[id(model)] = (model, _usage(model))
        return brain

    def _tokens(self, sid: str) -> dict:
        calls = tokens_in = tokens_out = 0
        for model, before in self._models.pop(sid, {}).values():
            now = _usage(model)
            calls, tokens_in, tokens_out = calls + now[0] - before[0], tokens_in + now[1] - before[1], tokens_out + now[2] - before[2]
        return {"calls": calls, "input": tokens_in, "output": tokens_out}

    # writing ------------------------------------------------------------------------------------------------
    def _clean(self, value):
        if isinstance(value, str):
            return redact(value, *[k for k in self.keys() if k])
        if isinstance(value, dict):
            return {k: self._clean(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._clean(v) for v in value]
        return value

    def _append(self, sid: str, line: dict) -> None:
        path = self.dir / f"{sid}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(self._clean(line), ensure_ascii=False) + "\n")

    def step(self, state: dict) -> None:
        """Writes the step that has just ended: a turn (the learner's message and the friend's answer) or a
        help press. Nothing is written twice, and nothing while the friend's line is still to come."""
        if not self.on or state.get("pending"):
            return
        with LOCK:
            last = (read(self.dir.parent, state["id"]) or [{}])[-1]
            if last.get("step") == "end" or _start(state, last) >= len(state["log"]):
                self._models.pop(state["id"], None)
                return
            self._append(state["id"], step_line(state, last, self._tokens(state["id"])))

    def end(self, state: dict) -> None:
        """Writes the closing line of a finished session, once."""
        if not self.on or not state.get("done"):
            return
        with LOCK:
            lines = read(self.dir.parent, state["id"]) or []
            if lines and lines[-1].get("step") == "end":
                return
            statuses = [st["status"] for st in state["points"].values()]
            self._append(state["id"], {
                "time": _stamp(state.get("ended")), "session": state["id"], "lesson": state["lesson"], "friend": state["friend"],
                "step": "end", "turns": state["turn"], "points": len(statuses),
                "clear": statuses.count("clear"),
                "on_your_own": sum(st["status"] == "clear" and not st["hint"] for st in state["points"].values()),
                "refused": sum(h.get("kind") != "error" for h in state["held"]),
                "tokens": {key: sum(l.get("tokens", {}).get(key, 0) for l in lines) for key in ("calls", "input", "output")}})


def _start(state: dict, last: dict) -> int:
    """Where the next step starts in the log: after the last traced entry, or after the hello lines."""
    return last.get("log_entries", 1)


def _stamp(seconds: float | None = None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds or time.time()))


def _fixed(state: dict, entry: dict) -> bool:
    """The line is one of the friend's fixed lines, which hold nothing from the lesson and are not checked."""
    if entry.get("move") not in WRITTEN:
        return True
    if entry["who"] != "friend":
        return False
    fixed = [*FIXED[state["friend"]].values(), *FIXED_ZH.values(), *GOT_IT_ZH, *FIRST[state["friend"]].values(), *FIRST_ZH.values()]
    return any(entry["text"].endswith(text) for text in fixed if isinstance(text, str))


def step_line(state: dict, last: dict, tokens: dict) -> dict:
    """One trace line for the log entries and refused drafts added since `last`, the line before it."""
    new = state["log"][_start(state, last):]
    refused = state["held"][last.get("held_total", 0):]
    you = next((e for e in new if e["who"] == "you"), None)
    help_ = next((e for e in new if e["who"] == "hint"), None)
    said = [e for e in new if e["who"] == "friend"]
    first = next(iter(said), None)
    checks = []
    for h in refused:
        if h.get("kind") == "error":
            checks.append({"by": "friend", "draft": h.get("draft", ""), "ran": [], "verdict": "error", "detail": h.get("detail", "")})
        else:
            checks.append({"by": "friend", "draft": h.get("draft", ""), "ran": RAN.get(h.get("kind"), []), "verdict": "refused",
                           "kind": h.get("kind"), "reason": h.get("reason", ""), "detail": h.get("detail", "")})
    for e in said:
        if _fixed(state, e):
            checks.append({"by": "friend", "draft": e["text"], "ran": [], "verdict": "fixed line"})
        else:
            checks.append({"by": "friend", "draft": e["text"], "ran": RAN["leak"], "verdict": "passed"})
    line = {
        "time": _stamp(), "session": state["id"], "lesson": state["lesson"], "friend": state["friend"],
        "step": "turn", "turn": state["turn"],
        "learner": you["text"] if you else None,
        "decided": {"about": (you or {}).get("about", []), "signals": (you or {}).get("signals", []),
                    "move": first.get("move") if first else None, "focus": first.get("focus") if first else None,
                    **({"help_level": help_["level"]} if help_ else {}),
                    "statuses": {pid: st["status"] for pid, st in state["points"].items()}},
        "checks": checks,
        "line": first["text"] if first else "",
        "tokens": tokens, "log_entries": len(state["log"]), "held_total": len(state["held"]),
    }
    return line


def read(state_dir: Path, sid: str) -> list[dict] | None:
    """A session's trace lines, or None when it has no trace."""
    if not SESSION_ID.match(sid or ""):
        return None
    try:
        text = (Path(state_dir) / "traces" / f"{sid}.jsonl").read_text(encoding="utf-8")
    except OSError:
        return None
    out = []
    for raw in text.splitlines():
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def traced(state_dir: Path) -> list[str]:
    """The sessions that have a trace, oldest first."""
    files = sorted((Path(state_dir) / "traces").glob("s-*.jsonl"), key=lambda p: p.stat().st_mtime)
    return [p.stem for p in files]


def show(lines: list[dict]) -> str:
    """A trace as text for the command line."""
    if not lines:
        return "This trace is empty."
    head = lines[0]
    out = [f"session {head.get('session')}  lesson {head.get('lesson')}  friend {head.get('friend')}"]
    for l in lines:
        tokens = l.get("tokens") or {}
        used = f"{tokens.get('calls', 0)} calls, {tokens.get('input', 0)} tokens in, {tokens.get('output', 0)} out"
        if l.get("step") == "end":
            out += ["", f"{l.get('time')}  end: {l.get('turns')} turns, {l.get('clear')} of {l.get('points')} clear "
                        f"({l.get('on_your_own')} on your own), {l.get('refused')} drafts refused, {used}"]
            continue
        decided = l.get("decided") or {}
        out += ["", f"{l.get('time')}  turn {l.get('turn')}" + (f"  help {decided.get('help_level')} of 4" if decided.get("help_level") else "")]
        if l.get("learner") is not None:
            out.append(f"  learner: {l['learner']}")
            about = ", ".join(f"{a.get('id')} {a.get('verdict')}" for a in decided.get("about") or []) or "nothing"
            out.append(f"  judged:  {about}" + (f"  [{', '.join(decided['signals'])}]" if decided.get("signals") else ""))
        out.append(f"  move:    {decided.get('move')}" + (f" on {decided['focus']}" if decided.get("focus") else ""))
        for c in l.get("checks") or []:
            ran = "+".join(c.get("ran") or []) or "no check"
            end = c.get("verdict", "") + (f" ({c.get('kind')}: {c.get('detail')})" if c.get("verdict") == "refused" else
                                          f" ({c.get('detail')})" if c.get("verdict") == "error" else "")
            out.append(f"  {c.get('by', 'friend')} draft [{ran}] {end}: {c.get('draft', '')}")
        out.append(f"  said:    {l.get('line', '')}")
        out.append(f"  tokens:  {used}")
    return "\n".join(out)

