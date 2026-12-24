"""A local trace, one JSON line per step. docs/design.md 8a. Off unless DUCKLET_TRACE=1.

`traces/<session id>.jsonl` in the state folder gets a line after every turn, also one in which the friend stepped
in, one for a turn that failed, and one when the session ends. `traces/<attempt id>.jsonl` gets one for every
request of the write and trace steps. `traces/server.jsonl` gets what the server also prints on stderr.

What was said is left out: the learner's words, the friend's lines and the refused drafts are written only with
DUCKLET_TRACE=text.

A line says when the request came and how long it took, what was decided, every draft with the checks it went
through, and each model call on its own: what for, which model, how long, how many attempts, waits and tokens (the
cached ones apart), how it ended, and a hash of its system prompt. `app` and `prompts` name the version of the code
and of all prompts. Keys, recordings and timings of the voice are never written; every text is passed through
`redact` with the keys this app holds. A trace that cannot be written never stops an answer.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import __version__, log
from .calls import collecting, redact
from .files import private_dir
from .session import FIRST, FIRST_ZH, FIXED, FIXED_ZH, GOT_IT_ZH

if TYPE_CHECKING:
    from .config import Settings

# guard.check runs its checks in this order and stops at the first that refuses
RAN = {
    "empty": ["shape"],
    "long": ["shape"],
    "no_question": ["shape"],
    "grade": ["shape"],
    "term": ["shape", "terms"],
    "leak": ["shape", "terms", "leak"],
    "unchecked": ["shape", "terms"],
}
WRITTEN = ("why", "challenge", "next", "stuck", "help")  # moves whose line a model may have written
TRACE_ID = re.compile(r"^(?:[sc]-[0-9a-f]{12}|server)$")
TEXTS = ("learner", "line", "draft", "detail", "quote", "claim")  # fields that hold what someone said or drafted
LOCK = threading.Lock()


@functools.lru_cache(maxsize=1)
def app_version() -> str:
    """The version with a hash of the code itself, so traces from before and after an edit can be told apart."""
    code = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        code.update(path.read_bytes())
    return f"{__version__}+{code.hexdigest()[:8]}"


@functools.lru_cache(maxsize=1)
def prompts_version() -> str:
    """One hash over every prompt in the program."""
    from .prompting import versions

    return "code:" + hashlib.sha256(json.dumps(versions(), sort_keys=True).encode()).hexdigest()[:12]


def _versions() -> dict[str, str]:
    return {"app": app_version(), "prompts": prompts_version()}


def tokens_of(calls: list[dict]) -> dict[str, int]:
    return {"calls": len(calls)} | {k: sum(c.get(k, 0) for c in calls) for k in ("input", "output", "cached")}


@dataclass
class Record:
    """What has been gathered for a step that is not written yet."""

    received: float = field(default_factory=time.time)
    calls: list[dict] = field(default_factory=list)
    stages: list[dict] = field(default_factory=list)
    details: dict = field(default_factory=dict)

    def timing(self) -> dict[str, Any]:
        """When the request came, when the first model was asked, when the answer was ready; and per stage."""
        first = min((c["start"] for c in self.calls), default=None)
        return {
            "received": _stamp(self.received, True),
            "first_call": _stamp(first, True) if first else None,
            "answered": _stamp(None, True),
            "seconds": round(sum(s["seconds"] for s in self.stages), 3),
            "stages": self.stages,
            "calls": self.calls,
        }


_REQUEST: ContextVar[Record | None] = ContextVar("trace_request", default=None)


class Tracer:
    def __init__(self, settings: Settings, keys: Callable[[], Iterable[str]] = lambda: ()) -> None:
        self.on = bool(getattr(settings, "trace", False))
        self.texts = bool(getattr(settings, "trace_text", False))
        self.dir = Path(settings.state_dir) / "traces"
        self.keys = keys
        self._open: dict[str, Record] = {}  # a session's step, from the learner's message to the friend's line
        self._before: dict[str, dict[int, int]] = {}
        if self.on and self.event not in log.also:
            log.also.append(self.event)

    # gathering ------------------------------------------------------------------------------------------------
    @contextmanager
    def stage(self, sid: str, name: str) -> Iterator[None]:
        """A part of a turn (hear, reply): the model calls made inside and the time it takes belong to the step
        that `step` or `failed` writes."""
        if not self.on:
            yield
            return
        with LOCK:
            record = self._open.setdefault(sid, Record())
        start, began = time.time(), time.monotonic()
        with collecting(record.calls):
            try:
                yield
            finally:
                seconds = round(time.monotonic() - began, 3)
                record.stages.append({"name": name, "start": round(start, 3), "seconds": seconds})

    @contextmanager
    def request(self, trace_id: str, step: str) -> Iterator[Record]:
        """One request of the write and trace steps of a problem, written when it ends, whatever its end."""
        record = Record()
        if not self.on or not TRACE_ID.match(trace_id):
            yield record
            return
        token, began = _REQUEST.set(record), time.monotonic()
        try:
            with collecting(record.calls):
                yield record
        finally:
            _REQUEST.reset(token)
            record.stages.append({"name": step, "seconds": round(time.monotonic() - began, 3)})
            line = {"time": _stamp(), "attempt": trace_id, "step": step, **record.details}
            self._append(trace_id, {**line, "tokens": tokens_of(record.calls), **record.timing(), **_versions()})

    def note(self, **details: object) -> None:
        """Adds to the line of the request that is running (`request`); nothing when there is none."""
        record = _REQUEST.get()
        if record is not None:
            record.details.update(details)

    def watch_models(self, cid: str, models: Iterable[object]) -> None:
        """Remembers what the models have used so far, for a `code_step` outside of `request`."""
        if self.on:
            self._before[cid] = {id(m): _calls(m) for m in models if m is not None}

    def code_step(self, cid: str, line: dict, models: Iterable[object] = ()) -> None:
        """What a step of an attempt decided. Inside `request` it joins that request's line; else it is a line of
        its own, with how often `models` were asked since `watch_models`."""
        if not self.on:
            return
        if _REQUEST.get() is not None:
            self.note(**line)
            return
        before = self._before.pop(cid, {})
        calls = sum(_calls(m) - before.get(id(m), 0) for m in models if m is not None)
        self._append(cid, {"time": _stamp(), "attempt": cid, **line, "tokens": {"calls": calls}, **_versions()})

    def received(self, sid: str) -> None:
        """A request about this session has come; it may have to wait for another one first."""
        if self.on:
            with LOCK:
                if not (sid in self._open and self._open[sid].stages):
                    self._open[sid] = Record()

    # writing ------------------------------------------------------------------------------------------------
    def _clean(self, value: Any) -> Any:
        if isinstance(value, str):
            return redact(value, *[k for k in self.keys() if k])
        if isinstance(value, dict):
            return {k: self._clean(v) for k, v in value.items() if self.texts or k not in TEXTS}
        if isinstance(value, (list, tuple)):
            return [self._clean(v) for v in value]
        return value

    def _append(self, trace_id: str, line: dict) -> None:
        """Adds a line. Whatever goes wrong here is reported and forgotten: the learner's answer goes out."""
        try:
            path = private_dir(self.dir) / f"{trace_id}.jsonl"
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(self._clean(line), ensure_ascii=False) + "\n")
        except Exception as exc:  # noqa: BLE001 - see above
            if trace_id != "server":  # a report about the report would go round in circles
                log.warn("trace_not_written", exc, trace=trace_id)

    def event(self, line: dict) -> None:
        """A line the server also printed (log.py)."""
        if self.on:
            self._append("server", line)

    def step(self, state: dict) -> None:
        """Writes the step that has just ended: a turn (the learner's message and the friend's answer) or the
        friend stepping in. Nothing is written twice, and nothing while the friend's line is still to come."""
        if self.on and not state.get("pending"):
            self._safely(self._step, state)

    def _safely(self, write: Callable[[dict], None], state: dict) -> None:
        try:
            with LOCK:
                write(state)
        except Exception as exc:  # noqa: BLE001 - a trace never stops an answer
            log.warn("trace_not_written", exc, trace=str(state.get("id")))

    def _step(self, state: dict) -> None:
        record = self._open.pop(state["id"], None) or Record()
        lines = read(self.dir.parent, state["id"]) or []
        last = next((l for l in reversed(lines) if l.get("step") in ("turn", "end")), {})
        if last.get("step") == "end" or _start(last) >= len(state["log"]):
            return
        line = step_line(state, last, tokens_of(record.calls))
        self._append(state["id"], {**line, **record.timing(), **_versions()})

    def failed(self, state: dict, code: str) -> None:
        """Writes a turn that could not be judged. It does not count for the learner, but it did happen."""
        record = self._open.pop(state["id"], None) or Record()
        if self.on:
            line = {"time": _stamp(), "session": state["id"], "lesson": state["lesson"], "friend": state["friend"]}
            line |= {"step": "failed", "turn": state["turn"] + 1, "code": code, "tokens": tokens_of(record.calls)}
            self._append(state["id"], {**line, **record.timing(), **_versions()})

    def seen(self, sid: str, turn: int, ms: int) -> None:
        """How long the learner waited, measured by the page: from sending a message to reading the friend's line."""
        if self.on:
            self._append(sid, {"time": _stamp(), "session": sid, "step": "seen", "turn": turn, "ms": ms})

    def end(self, state: dict) -> None:
        """Writes the closing line of a finished session, once."""
        if self.on and state.get("done"):
            self._safely(self._end, state)

    def _end(self, state: dict) -> None:
        self._open.pop(state["id"], None)
        lines = read(self.dir.parent, state["id"]) or []
        if any(l.get("step") == "end" for l in lines):
            return
        statuses = [st["status"] for st in state["points"].values()]
        used = {k: sum((l.get("tokens") or {}).get(k, 0) for l in lines) for k in tokens_of([])}
        self._append(
            state["id"],
            {
                "time": _stamp(state.get("ended")),
                "session": state["id"],
                "lesson": state["lesson"],
                "friend": state["friend"],
                "step": "end",
                "turns": state["turn"],
                "points": len(statuses),
                "clear": statuses.count("clear"),
                "on_your_own": sum(st["status"] == "clear" and not st["hint"] for st in state["points"].values()),
                "refused": sum(h.get("kind") != "error" for h in state["held"]),
                "tokens": used,
                **_versions(),
            },
        )


def _calls(model: object) -> int:
    return sum(row.get("calls", 0) for row in (getattr(model, "usage", None) or {}).values())


def _start(last: dict) -> int:
    """Where the next step starts in the log: after the last traced entry, or after the hello lines."""
    return last.get("log_entries", 1)


def _stamp(seconds: float | None = None, ms: bool = False) -> str:
    """The time in UTC, as text that sorts."""
    at = seconds or time.time()
    text = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at))
    return text + (f".{int(at * 1000) % 1000:03d}Z" if ms else "Z")


def _local(stamp: object) -> str:
    """A stored time as this computer's clock shows it, with its offset from UTC."""
    try:
        at = datetime.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return str(stamp)
    return at.astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def _fixed(state: dict, entry: dict) -> bool:
    """The line is one of the friend's fixed lines, which hold nothing from the lesson and are not checked."""
    if entry.get("move") not in WRITTEN:
        return True
    if entry["who"] != "friend":
        return False
    fixed = [
        *FIXED[state["friend"]].values(),
        *FIXED_ZH.values(),
        *GOT_IT_ZH,
        *FIRST[state["friend"]].values(),
        *FIRST_ZH.values(),
    ]
    return any(entry["text"].endswith(text) for text in fixed if isinstance(text, str))


def _checks(state: dict, refused: list[dict], said: list[dict]) -> list[dict]:
    """Every draft of the step, refused ones first, with the checks it went through and how they ended."""
    checks = []
    for h in refused:
        if h.get("kind") == "error":
            checks.append(
                {
                    "by": "friend",
                    "draft": h.get("draft", ""),
                    "ran": [],
                    "verdict": "error",
                    "detail": h.get("detail", ""),
                }
            )
        else:
            checks.append(
                {
                    "by": "friend",
                    "draft": h.get("draft", ""),
                    "ran": RAN.get(str(h.get("kind")), []),
                    "verdict": "refused",
                    "kind": h.get("kind"),
                    "reason": h.get("reason", ""),
                    "detail": h.get("detail", ""),
                }
            )
    for e in said:
        if _fixed(state, e):
            checks.append({"by": "friend", "draft": e["text"], "ran": [], "verdict": "fixed line"})
        else:
            checks.append({"by": "friend", "draft": e["text"], "ran": RAN["leak"], "verdict": "passed"})
    return checks


def step_line(state: dict, last: dict, tokens: dict) -> dict:
    """One trace line for the log entries and refused drafts added since `last`, the line before it."""
    new = state["log"][_start(last) :]
    refused = state["held"][last.get("held_total", 0) :]
    you = next((e for e in new if e["who"] == "you"), None)
    help_ = next((e for e in new if e["who"] == "hint"), None)
    said = [e for e in new if e["who"] == "friend"]
    first = next(iter(said), None)
    return {
        "time": _stamp(),
        "session": state["id"],
        "lesson": state["lesson"],
        "friend": state["friend"],
        "step": "turn",
        "turn": state["turn"],
        "learner": you["text"] if you else None,
        "decided": {
            "about": (you or {}).get("about", []),
            "signals": (you or {}).get("signals", []),
            "move": first.get("move") if first else None,
            "focus": first.get("focus") if first else None,
            **({"help_level": help_["level"]} if help_ else {}),
            "statuses": {pid: st["status"] for pid, st in state["points"].items()},
        },
        "checks": _checks(state, refused, said),
        "line": first["text"] if first else "",
        "tokens": tokens,
        "log_entries": len(state["log"]),
        "held_total": len(state["held"]),
    }


def read(state_dir: Path, trace_id: str) -> list[dict] | None:
    """The lines of a session, an attempt or `server`, or None when there is no such trace."""
    if not TRACE_ID.match(trace_id or ""):
        return None
    try:
        text = (Path(state_dir) / "traces" / f"{trace_id}.jsonl").read_text(encoding="utf-8")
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
    """The sessions and attempts that have a trace, oldest first."""
    files = [p for p in (Path(state_dir) / "traces").glob("*.jsonl") if TRACE_ID.match(p.stem) and p.stem != "server"]
    return [p.stem for p in sorted(files, key=lambda p: p.stat().st_mtime)]


NOT_WRITTEN = "(not written, see DUCKLET_TRACE=text)"


# showing --------------------------------------------------------------------------------------------------------
def timeline(state_dir: Path, since: float | None = None) -> str:
    """Every trace and the server's own lines merged by time, one row each, from `since` on."""
    first = _stamp(since) if since else ""
    rows = []
    for name in [*traced(state_dir), "server"]:
        rows += [(str(l.get("time", "")), name, l) for l in read(state_dir, name) or []]
    out = [_row(_local(at), name, l) for at, name, l in sorted(rows, key=lambda r: r[0]) if at >= first]
    return "\n".join(out) or "Nothing was traced in that time."


def _row(at: str, name: str, l: dict) -> str:
    if name == "server":
        where = l.get("route") or l.get("task") or ""
        return f"{at}  {name:<14}  {l.get('level')}: {l.get('code')} {where} {l.get('type', '')} {l.get('at', '')}".rstrip()
    took = f"  {l['seconds']:.2f} s" if isinstance(l.get("seconds"), (int, float)) else ""
    waited = f"  {l['ms']} ms until the line was on screen" if l.get("step") == "seen" else ""
    turn = f" {l['turn']}" if l.get("turn") else ""
    ended = f"  {l['code']}" if l.get("code") else ""
    return f"{at}  {name:<14}  {l.get('step')}{turn}{took}{waited}{ended}"


def _used(l: dict) -> str:
    tokens = l.get("tokens") or {}
    cached = f" ({tokens['cached']} cached)" if tokens.get("cached") else ""
    return f"{tokens.get('calls', 0)} calls, {tokens.get('input', 0)} tokens in{cached}, {tokens.get('output', 0)} out"


def _show_calls(l: dict) -> list[str]:
    """Where the time of a step went: its stages, then every model call."""
    out = []
    if l.get("stages"):
        out.append("  time:    " + ", ".join(f"{s['name']} {s['seconds']:.2f} s" for s in l["stages"]))
    for c in l.get("calls") or []:
        tries = f", {c['attempts']} attempts" if c.get("attempts", 0) > 1 else ""
        waits = f", waited {sum(c['waits']):.1f} s" if c.get("waits") else ""
        used = f"{c.get('input')} in, {c.get('cached')} cached, {c.get('output')} out"
        out.append(f"  call:    {c['task']} {c['model']} {c['seconds']:.2f} s, {used}{tries}{waits}: {c['outcome']}")
    return out


def _show_checks(l: dict) -> list[str]:
    out = []
    for c in l.get("checks") or []:
        ran = "+".join(c.get("ran") or []) or "no check"
        why = {"refused": f" ({c.get('kind')}: {c.get('detail', '')})", "error": f" ({c.get('detail', '')})"}
        end = c.get("verdict", "") + why.get(c.get("verdict", ""), "")
        out.append(f"  {c.get('by', 'friend')} draft [{ran}] {end}: {c.get('draft', '')}")
    return out


def _show_turn(l: dict) -> list[str]:
    decided = l.get("decided") or {}
    level = f"  help {decided.get('help_level')} of 4" if decided.get("help_level") else ""
    out = ["", f"{_local(l.get('time'))}  turn {l.get('turn')}{level}"]
    if l.get("learner") is not None or decided.get("about"):
        about = ", ".join(f"{a.get('id')} {a.get('verdict')}" for a in decided.get("about") or []) or "nothing"
        signals = f"  [{', '.join(decided['signals'])}]" if decided.get("signals") else ""
        out += [f"  learner: {l.get('learner', NOT_WRITTEN)}", f"  judged:  {about}{signals}"]
    out.append(f"  move:    {decided.get('move')}" + (f" on {decided['focus']}" if decided.get("focus") else ""))
    return (
        out + _show_checks(l) + [f"  said:    {l.get('line', NOT_WRITTEN)}", f"  tokens:  {_used(l)}"] + _show_calls(l)
    )


SHOWN = ("time", "attempt", "session", "lesson", "friend", "tokens", "calls", "stages", "app", "prompts")
SHOWN += ("received", "first_call", "answered", "seconds", "step", "turn")


def _show_other(l: dict) -> list[str]:
    """An end, a failed turn, a measured wait, or a request of the write and trace steps."""
    if l.get("step") == "end":
        counts = (
            f"{l.get('turns')} turns, {l.get('clear')} of {l.get('points')} clear ({l.get('on_your_own')} on your own)"
        )
        return ["", f"{_local(l.get('time'))}  end: {counts}, {l.get('refused')} drafts refused, {_used(l)}"]
    if l.get("step") == "seen":
        return [f"  on screen after {l.get('ms')} ms"]
    rest = "  ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in l.items() if k not in SHOWN)
    return ["", f"{_local(l.get('time'))}  {l.get('step')}  {rest}".rstrip(), f"  tokens:  {_used(l)}", *_show_calls(l)]


def show(lines: list[dict]) -> str:
    """A trace as text for the command line."""
    if not lines:
        return "This trace is empty."
    head = lines[0]
    if head.get("session"):
        out = [f"session {head['session']}  lesson {head.get('lesson')}  friend {head.get('friend')}"]
    else:
        out = [f"attempt {head.get('attempt')}"]
    if head.get("app"):
        out.append(f"ducklet {head['app']}  prompts {head.get('prompts')}")
    for l in lines:
        out += _show_turn(l) if l.get("step") == "turn" else _show_other(l)
    return "\n".join(out)
