"""One explanation of one lesson to the friend: the state, a turn, more help, the end. docs/design.md 3 to 5.

The state is a plain dict that is saved after every step (its fields are named in state.py), so a session survives a
restart and can be shown, scored and replayed. The model proposes (verdicts, a line); code here decides (statuses, the
move, what may be said). Deciding (`pick_move`, `help_sign`, `decide`) only reads the state and gives back a new value;
`hear`, `reply`, `step_in` and `finish` are the steps that write it. The state is one session's own copy, read from disk
for the step and saved after it, never shared.

The fixed lines are in lines.py, the evidence for a verdict in evidence.py, and what the page sees in sessionview.py.
"""

from __future__ import annotations

import re
import secrets
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import delivery, guard, signals
from .config import FRIENDS, MAX_TURNS
from .drafts import Drafted, draft_until_ok, failure
from .evidence import borrowed as _borrowed
from .evidence import merge
from .evidence import norm as _norm
from .lastcheck import Secrets, final_check, may_say
from .limits import MAX_MESSAGE
from .lines import (
    AGAIN,
    CODE_FIXED,
    FIRST,
    FIRST_ZH,
    FIXED,
    FIXED_ZH,
    GOT_IT,
    GOT_IT_ZH,
    LOST,
    THINK_ALOUD,
    code_words,
    got_it_lines,
    lost_line,
    other_ways,
    speaks,
    spoken_title,
)
from .lines import fixed_lines as _fixed
from .sessionview import SPOKEN_PER_SECOND, help_point, mastery, recap, recap_seconds, view
from .state import Held, Help, LessonId, LogEntry, Move, PointState, SessionId, SessionState, as_session
from .writing import wants_help

if TYPE_CHECKING:
    from .brain import Brain
    from .lessons import Lesson
    from .signals import Signals

__all__ = [
    "AGAIN",
    "CODE_FIXED",
    "FIRST",
    "FIRST_ZH",
    "FIXED",
    "FIXED_ZH",
    "GOT_IT",
    "GOT_IT_ZH",
    "LANGS",
    "LOST",
    "SPOKEN_PER_SECOND",
    "THINK_ALOUD",
    "_borrowed",
    "_norm",
    "code_words",
    "finish",
    "hear",
    "help_point",
    "lost",
    "mastery",
    "merge",
    "new_state",
    "note_failure",
    "recap",
    "recap_seconds",
    "reply",
    "spoken_title",
    "step_in",
    "turn",
    "view",
]

MOODS: dict[str, tuple[str, str | None]] = {  # move -> (sprite, clip)
    "hello": ("gotit", "wave"),
    "why": ("curious", "ask"),
    "next": ("curious", "ask"),
    "challenge": ("confused", "puzzled"),
    "own_words": ("confused", "puzzled"),
    "decline": ("holdback", "holdback"),
    "stuck": ("curious", None),
    "wrap": ("gotit", "wave"),
    "move_on": ("thinking", None),
    "review": ("forgot", "forgot"),
}
WRITTEN = ("why", "challenge", "next", "stuck")  # moves whose line a model writes
RECENT_LINES = 3  # of the friend's own lines, given to the model so that it does not repeat itself
LANGS = ("en", "zh", "same")  # what the friend speaks; "same" follows the learner's last message
HEARD_CHARS = 12_000  # of the learner's messages, the latest, read by the check of a line
MAX_ASKS = 2  # questions about one point without progress before the friend moves on
BEGS = 2  # asks for the answer on one part before the friend steps in
RANK = {"unseen": 0, "named": 1, "wrong": 1, "vague": 1, "partial": 2, "clear": 3}


def new_state(
    lesson: Lesson, friend: str, review_points: list[str] | None = None, now: float | None = None, lang: str = "en"
) -> SessionState:
    """A new session. `lang` is what the friend speaks, one of LANGS; English leaves no key."""
    ids = [p["id"] for p in lesson.points if not review_points or p["id"] in review_points]
    kind: Move = "review" if review_points else "hello"
    state: SessionState = {
        "id": SessionId("s-" + secrets.token_hex(6)),
        "lesson": LessonId(f"{lesson.set}/{lesson.id}"),
        "lesson_sha": lesson.sha,
        "title": lesson.title,
        "friend": friend if friend in FRIENDS else "mia",
        "review": bool(review_points),
        "started": now or time.time(),
        "ended": None,
        "turn": 0,
        "done": False,
        "focus": None,
        "points": {pid: _new_point() for pid in ids},
        "said_terms": [],
        "log": [],
        "held": [],
        "hint": None,
        "line": {},
    }
    if lesson.code:  # a session about the learner's own program (lessons.code_of)
        state["code"], state["cases"] = True, {}
    if lang in LANGS and lang != "en":
        state["lang"] = lang
    _say(state, lesson, kind, _fixed(state)[kind].format(title=spoken_title(lesson.title)), None)
    return state


def _new_point() -> PointState:
    return {
        "status": "unseen",
        "quotes": [],
        "claim": "",
        "hint": 0,
        "told": False,
        "asked": 0,
        "question": "",
        "clear_turn": None,
    }


def _in(state: SessionState) -> dict:
    """The language as a keyword for the model's line; nothing for English."""
    return {"lang": "zh"} if speaks(state) == "zh" else {}


# --- saying a line -------------------------------------------------------------------------------------------------


def _secrets(state: SessionState, lesson: Lesson | None) -> Secrets:
    """What no line of this session may give away: the sentences of the points that are not clear."""
    if lesson is None:
        return Secrets()
    return Secrets(points=tuple(p["statement"] for p in guard.open_points(lesson, state["points"])))


def _put(state: SessionState, lesson: Lesson | None, line: dict, focus: str | None) -> None:
    """Every line the friend says goes through here: the last check, then the page's line, the focus and the log."""
    text = may_say(line["text"], _secrets(state, lesson), chinese=speaks(state) == "zh")
    if text != line["text"]:
        held: Held = {"turn": state["turn"], "kind": "last_check", "reason": guard.PLAIN["leak"], "draft": line["text"]}
        state["held"].append(held)
        line = {k: v for k, v in line.items() if k not in ("opener", "rest")} | {"text": text}
    state["line"] = line
    state["focus"] = focus
    entry: LogEntry = {
        "who": "friend",
        "text": text,
        "turn": state["turn"],
        "move": line["move"],
        "focus": focus,
        "open": [pid for pid, st in state["points"].items() if st["status"] != "clear"],
    }
    state["log"].append(entry)


def _say(
    state: SessionState,
    lesson: Lesson | None,
    move: Move,
    text: str,
    focus: str | None,
    got: bool = False,
    opener: str = "",
) -> None:
    """The friend's line. `text` is what the log keeps; with an `opener` the line also carries it and `rest`,
    the part after it, so the page can voice the opener first and never say "got it" twice."""
    mood, clip = MOODS.get(move, ("listening", None))
    if got and move in WRITTEN:
        mood, clip = "gotit", "gotit"
    line = {"text": text, "move": move, "mood": mood, "clip": clip}
    if opener:
        line.update(opener=opener, rest=_rest(opener, text))
    _put(state, lesson, line, focus)


# a model line that starts with its own "got it" after the fixed opener: dropped from what is voiced
OWN_ACK = re.compile(r"^\s*(?:(?:got it|okay|ok|right|i see|a+h+|o+h+|m+|nice|cool)[,.!]+\s*)+", re.I)
OWN_ACK_ZH = re.compile(r"^\s*(?:(?:懂了|明白了|明白|好的|好|嗯|哦|啊|噢)[，,。.!！]+\s*)+")


def _rest(opener: str, text: str) -> str:
    """The line after the opener, with an acknowledgement of the model's own that would repeat it taken off."""
    rest = text[len(opener) :] if opener and text.startswith(opener) else text
    if not opener:
        return rest
    cut = (OWN_ACK_ZH if signals.is_chinese(opener) else OWN_ACK).sub("", rest)
    return cut if cut.strip() else rest


# --- deciding: reads the state, changes nothing ----------------------------------------------------------------------


@dataclass(frozen=True)
class Decision:
    """What the friend does next. `sign` is why they step in with more help ("" when they do not), or "asked once" for
    a first request for the answer."""

    move: Move
    focus: str | None
    sign: str = ""


def _open_point(state: SessionState, pid: str | None) -> str | None:
    """`pid` when it is a point that is not clear, else None."""
    return pid if pid in state["points"] and state["points"][pid]["status"] != "clear" else None


def _to_ask(state: SessionState, status: str) -> list[str]:
    """The points with this status that may still be asked about, the least asked first."""
    pts = state["points"]
    return sorted(
        (p for p, s in pts.items() if s["status"] == status and s["asked"] < MAX_ASKS), key=lambda p: pts[p]["asked"]
    )


def pick_move(state: SessionState, sig: Signals) -> tuple[Move, str | None]:
    """The next move and its focus point, by fixed order (docs/design.md 3.4)."""
    pts = state["points"]
    if sig.is_copied:
        return "own_words", state["focus"]
    lifted = _open_point(state, state.get("borrowed"))
    if lifted:
        return "own_words", lifted  # the explanation was in the lesson's words
    about = _open_point(state, state.get("touched"))
    if sig.asks_answer or sig.orders:
        return "decline", about or state["focus"]
    if sig.gives_up:
        return "stuck", about or state["focus"] or next((p for p, s in pts.items() if s["status"] != "clear"), None)
    if sig.says_done and state.get("said_done"):
        return "wrap", None  # said twice that they are done
    wrong, vague = _to_ask(state, "wrong"), _to_ask(state, "vague")
    if wrong:
        return "challenge", wrong[0]
    if vague:
        return "why", vague[0]
    unseen = [p for p, s in pts.items() if s["status"] == "unseen" and s["asked"] < MAX_ASKS]
    if not unseen:
        return "wrap", None
    # leaving a point that got nowhere is said out loud, so the talk does not circle around it
    last = state.get("focus")
    gave_up_on_last = bool(last and pts[last]["status"] in ("wrong", "vague") and pts[last]["asked"] >= MAX_ASKS)
    return ("move_on" if gave_up_on_last and state["line"]["move"] != "move_on" else "next"), unseen[0]


def help_sign(state: SessionState, sig: Signals, move: str, focus: str | None, message: str) -> str:
    """Why the friend steps in with more help now instead of asking again, or "". Nobody presses a button: the
    signs are the learner saying they are stuck or need help, asking for the answer a second time on the same
    part, or a part asked about twice already that has not moved since. One sign is enough; several at once still
    raise the help by one level."""
    last = _open_point(state, state.get("focus"))
    if move == "move_on" and last and state["points"][last]["hint"] < Help.TOLD:
        return "leaving"  # about to leave a part that got nowhere: help with it instead, until the notes were read out
    pid = _open_point(state, focus if focus in state["points"] else help_point(state))
    if pid is None or move in ("wrap", "own_words"):
        return ""
    st = state["points"][pid]
    if sig.gives_up or (wants_help(message) and not sig.asks_answer):
        return "said stuck"
    if sig.asks_answer or sig.orders:
        return "asked again" if st.get("begged", 0) + 1 >= BEGS else "asked once"
    same = RANK.get(st["status"], 0) <= RANK.get(st.get("asked_status", "unseen"), 0)
    return "no movement" if move in ("why", "challenge", "stuck") and st["asked"] >= MAX_ASKS and same else ""


def decide(state: SessionState, sig: Signals, message: str) -> Decision:
    move, focus = pick_move(state, sig)
    sign = help_sign(state, sig, move, focus, message)
    if state["turn"] >= state.get("max_turns", MAX_TURNS):
        return Decision("wrap", None, sign)
    if sign in ("", "asked once"):
        return Decision(move, focus, sign)
    stay = state.get("focus") if move == "move_on" else focus
    return Decision("help", _open_point(state, stay) or help_point(state), sign)


# --- a turn -----------------------------------------------------------------------------------------------------------


def hear(state: SessionState | dict, lesson: Lesson, message: str, brain: Brain, spoken: object = None) -> SessionState:
    """First half of a turn: the learner's message is judged and the map changes. What the friend will do next
    is decided here and kept in `state["pending"]`; `reply` then writes the line. Split so the page can show
    the map as soon as the judgement is in, while the line is still being written.

    `spoken` is the turn timings of a turn said out loud (`delivery.measure_turn`). The turn's log entry keeps
    the numbers as `delivery` and the points the message was about as `about`; neither changes a verdict."""
    state = as_session(state)
    if state["done"] or state.get("pending"):
        return state
    message = " ".join(str(message or "").split())
    if len(message) > MAX_MESSAGE:
        raise ValueError(f"A message can have up to {MAX_MESSAGE:,} characters.")
    state["turn"] += 1
    state["hint"] = None
    sig = signals.read(message, lesson)
    if state.get("lang") == "same" and message:
        state["lang_now"] = "zh" if sig.chinese else "en"
    state["said_terms"] = sorted(set(state["said_terms"]) | set(sig.said_terms))
    about: list[dict] = []
    entry: LogEntry = {"who": "you", "text": message, "turn": state["turn"], "signals": sig.notes(), "about": about}
    measured = delivery.measure_turn(spoken, message)
    if measured:
        entry["delivery"] = measured
    state["log"].append(entry)
    ran = _run_case(state, lesson)
    rows = _judged(state, lesson, message, brain, sig)
    state.pop("borrowed", None)
    newly = merge(state, lesson, rows, message, sig, about)
    chosen = decide(state, sig, message)
    _note(state, sig, chosen)
    state["pending"] = {
        "move": chosen.move,
        "focus": chosen.focus,
        "message": message,
        "newly": newly,
        "got": _got_it(state, chosen.move, newly),
        "sign": chosen.sign,
    }
    if ran:
        state["pending"]["ran"] = ran
    return state


def _judged(state: SessionState, lesson: Lesson, message: str, brain: Brain, sig: Signals) -> list[dict]:
    if not message:
        return []
    points = [p for p in lesson.points if p["id"] in state["points"]]
    last_line = state["line"]["text"] if state.get("line") else ""
    return brain.judge(lesson, points, state["points"], message, last_line, sig.notes())


def _note(state: SessionState, sig: Signals, chosen: Decision) -> None:
    """What the next decisions need to know of this one."""
    state.pop("borrowed", None)
    if sig.says_done:
        state["said_done"] = True
    asked = chosen.focus if chosen.focus in state["points"] else help_point(state)
    if chosen.sign in ("asked once", "asked again") and asked:
        state["points"][asked]["begged"] = state["points"][asked].get("begged", 0) + 1


def _got_it(state: SessionState, move: str, newly: list[str]) -> str:
    """The fixed opener said when a point has just become clear, chosen as soon as the move is known so the
    page can voice it while the rest of the line is still being written. Never before a refusal: that would
    confirm a guess."""
    if not (newly and move in ("why", "challenge", "next")):
        return ""
    variants = got_it_lines(state)
    state["got_count"] = state.get("got_count", 0) + 1
    return variants[(state["got_count"] - 1) % len(variants)]


def reply(state: SessionState | dict, lesson: Lesson, brain: Brain) -> SessionState:
    """Second half of a turn: the friend's line for the move `hear` chose, written and passed through the guard."""
    state = as_session(state)
    pending = state.pop("pending", None)
    if state["done"] or not pending:
        return state
    move, focus, newly, ran = pending["move"], pending["focus"], pending["newly"], pending.get("ran")
    if move == "help":
        return step_in(state, lesson, brain, focus, pending.get("sign", ""))
    text = _line(state, lesson, move, focus, pending["message"], brain, ran)
    if focus and move in (*WRITTEN, "move_on"):
        _asked(state["points"][focus], move, text)
    # a turn heard before the opener was kept has none in `pending`
    got = pending["got"] if "got" in pending else _got_it(state, move, newly)
    _say(state, lesson, move, got + text, focus, got=bool(newly), opener=got)
    if ran:
        state["line"]["run"] = ran
    asked = lesson.point(state.get("case_open", ""))
    if asked:  # the input the friend just asked about, shown beside the code until it is run
        case = asked["case"]
        state["line"]["try"] = {
            "point": asked["id"],
            "call": case.get("call", "").strip(),
            "stdin": case.get("stdin", ""),
        }
    if move == "wrap":
        finish(state)
    return state


def _asked(st: PointState, move: str, text: str) -> None:
    st["asked"] += 1
    st["asked_status"] = st["status"]
    if move == "stuck":
        st["stuck"] = st.get("stuck", 0) + 1
    if move in ("why", "challenge"):
        st["question"] = text


def turn(state: SessionState | dict, lesson: Lesson, message: str, brain: Brain, spoken: object = None) -> SessionState:
    """One learner message, both halves. Changes and returns the state."""
    hear(state, lesson, message, brain, spoken)
    return reply(state, lesson, brain)


def _again(state: SessionState, move: str, text: str) -> str:
    """`text`, or in the app (state["vary"]) another way of saying it when the friend said `text` just before."""
    last = next((e.get("text") for e in reversed(state["log"]) if e["who"] == "friend"), "")
    options = other_ways(state, move) if state.get("vary") else []
    if not options or last != text:
        return text
    state["again_count"] = state.get("again_count", 0) + 1
    return options[(state["again_count"] - 1) % len(options)]


def lost(state: SessionState | dict) -> dict:
    """The line for a message that could not be judged, in the friend's language: they ask for it again; nothing is
    counted."""
    return {"text": lost_line(as_session(state)), "move": "lost", "mood": "thinking", "clip": None}


def note_failure(state: SessionState | dict, exc: Exception) -> Held:
    """Keeps the code and the service of a call that failed, so a "say that again" can be traced to its cause."""
    state = as_session(state)
    held: Held = {**failure(exc), "reason": "The message could not be judged.", "turn": state["turn"] + 1}
    state["held"].append(held)
    return held


# --- the learner's own program ----------------------------------------------------------------------------------------


def _run_case(state: SessionState, lesson: Lesson) -> dict | None:
    """The input the friend asked about last turn, now tried on the learner's program, after they said what they
    expect. The run is kept with the session and shown beside the code."""
    pid = state.pop("case_open", None)
    point = lesson.point(pid) if pid and lesson.code else None
    if not point or not lesson.code or not point.get("case"):
        return None
    from .coderun import run_python

    case = point["case"]
    ran = {
        "point": pid,
        "turn": state["turn"],
        "call": case.get("call", "").strip(),
        "stdin": case.get("stdin", ""),
        **run_python(lesson.code["text"], case.get("call", ""), case.get("stdin", "")),
    }
    state.setdefault("cases", {})[point["id"]] = ran
    return ran


def _case_ask(state: SessionState, lesson: Lesson, move: str, focus: str) -> str:
    """The friend's question about an input to try, the first time it asks about a point that has one."""
    point = lesson.point(focus) if state.get("code") else None
    cases = state.setdefault("cases", {}) if state.get("code") else {}
    if not point or not point.get("case") or focus in cases or move not in WRITTEN:
        return ""
    state["case_open"] = focus
    cases[focus] = None  # asked; the run comes with the next message
    return point["case"]["ask"]


# --- writing a line ---------------------------------------------------------------------------------------------------


def _recent(state: SessionState) -> list[str]:
    said = [e.get("text", "") for e in state["log"] if e["who"] == "friend" and e["turn"] > 0]
    return said[-RECENT_LINES:]


def heard_so_far(messages: Sequence[str]) -> str:
    """What the learner said, for the check of a line: whole messages, the latest first to be kept. Leaving out an
    old one can only make the check stricter, since it asks whether the friend says more than the learner did."""
    kept, size = [], 0
    for message in reversed(messages):
        size += len(message)
        if kept and size > HEARD_CHARS:
            return "\n".join(["(earlier messages are left out)", *reversed(kept)])
        kept.append(message)
    return "\n".join(reversed(kept))


def _refusal(state: SessionState, lesson: Lesson, brain: Brain) -> Callable[[str], Held | None]:
    """The checks of a question: the guard's, then the last check every line passes."""
    said = set(state["said_terms"])
    heard = heard_so_far([e.get("text", "") for e in state["log"] if e["who"] == "you"])

    def refuse(draft: str) -> Held | None:
        found = guard.check(draft, lesson, state["points"], said, heard, brain)
        if found:
            return {"kind": found["kind"], "reason": found["reason"], "detail": found["detail"]}
        why = final_check(draft, _secrets(state, lesson))
        return {"kind": "leak", "reason": guard.PLAIN["leak"], "detail": why} if why else None

    return refuse


def _kept(state: SessionState, drafted: Drafted) -> str:
    """The line, after the refused drafts and the failed call behind it are kept with the session."""
    for held in drafted.held:
        state["held"].append({**held, "turn": state["turn"]})
    return drafted.text


def _line(
    state: SessionState, lesson: Lesson, move: str, focus: str | None, message: str, brain: Brain, ran: dict | None
) -> str:
    """The friend's line for this move: fixed for moves that need no model, else written and guarded."""
    fixed = _fixed(state)
    if move == "wrap" and any(st["status"] != "clear" for st in state["points"].values()):
        return fixed["wrap_open"]
    if move not in WRITTEN or not focus:
        return _again(state, move, fixed[move].format(title=spoken_title(lesson.title)))
    asked = "" if ran else _case_ask(state, lesson, move, focus)
    if asked:
        return asked
    more: dict = dict(_in(state))
    if state.get("vary") and speaks(state) == "en" and signals.HAN.search(message or ""):
        more["other_language"] = True  # the friend speaks English and says so
    if ran:
        more["ran"] = ran
    avoid = guard.open_terms(lesson, state["points"], set(state["said_terms"]))
    who, point, recent = FRIENDS[state["friend"]], lesson.point(focus), _recent(state)

    def write(reason: str) -> str:
        return brain.speak(who, lesson, move, point, state["points"], message, avoid, reason, recent=recent, **more)

    return _kept(state, draft_until_ok(write, _refusal(state, lesson, brain), guard.redo_note)) or fixed[move]


# --- more help ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class HelpTurn:
    """What a level of help is made from."""

    state: SessionState
    lesson: Lesson
    brain: Brain
    point: dict
    quotes: list[str]
    fixed: dict[str, str]


def _nudge(h: HelpTurn) -> tuple[str, dict]:
    said, who = set(h.state["said_terms"]), FRIENDS[h.state["friend"]]
    avoid, recent = guard.open_terms(h.lesson, h.state["points"], said), _recent(h.state)

    def write(reason: str) -> str:
        return h.brain.hint(who, h.lesson, h.point, h.quotes, avoid, reason, recent=recent, **_in(h.state))

    drafted = draft_until_ok(write, _refusal(h.state, h.lesson, h.brain), guard.redo_note)
    return _kept(h.state, drafted) or h.fixed["stuck"], {"kind": "direction", "text": ""}


def _section(h: HelpTurn) -> tuple[str, dict]:
    section = h.lesson.section(h.point["section"])
    shown = {"heading": section.heading, "text": section.text} if section else {"heading": "", "text": ""}
    return h.fixed["help2"], {"kind": "section", **shown}


def _teach(h: HelpTurn) -> tuple[str, dict]:
    """The idea on a different example when a model writes one that passes, else the sentence with gaps."""
    who, recent = FRIENDS[h.state["friend"]], _recent(h.state)

    def write(reason: str) -> str:
        return h.brain.teach(who, h.lesson, h.point, h.quotes, reason, recent=recent, **_in(h.state))

    def refuse(draft: str) -> Held | None:
        why = guard.teach_shape(draft, h.point["statement"]) or final_check(draft, _secrets(h.state, h.lesson))
        return {"kind": "teach", "reason": why} if why else None

    if not getattr(h.brain, "teaches", True):
        return h.fixed["help3"], {"kind": "blanks", "text": h.point["cloze"]}
    text = _kept(h.state, draft_until_ok(write, refuse, lambda held: held["reason"]))
    if text:
        return text, {"kind": "direction", "text": ""}
    return h.fixed["help3"], {"kind": "blanks", "text": h.point["cloze"]}


def _told(h: HelpTurn) -> tuple[str, dict]:
    h.state["points"][h.point["id"]]["told"] = True
    return h.fixed["help4"], {"kind": "told", "text": h.point["statement"] + " " + h.point["why"]}


LEVELS: dict[Help, Callable[[HelpTurn], tuple[str, dict]]] = {
    Help.NUDGE: _nudge,
    Help.SECTION: _section,
    Help.TEACH: _teach,
    Help.TOLD: _told,
}


def step_in(
    state: SessionState | dict, lesson: Lesson, brain: Brain, pid: str | None = None, sign: str = ""
) -> SessionState:
    """More help from the friend on one part, one level more than last time, when `help_sign` says the learner
    is stuck there. The levels (state.Help) are amounts of guidance, all said in the friend's voice. Reading the
    notes back does not count as explaining."""
    state = as_session(state)
    pid = pid if pid in state["points"] else help_point(state)
    point = lesson.point(pid) if pid else None
    if state["done"] or pid is None or point is None:
        return state
    st = state["points"][pid]
    level = Help(min(Help.TOLD, st["hint"] + 1))
    st["begged"], st["hint"] = 0, int(level)
    line, shown = LEVELS[level](HelpTurn(state, lesson, brain, point, st["quotes"], _fixed(state)))
    state["hint"] = {"level": int(level), "point": pid, **shown}
    entry: LogEntry = {"who": "hint", "turn": state["turn"], "level": int(level), "point": pid}
    if sign:
        entry["why"] = sign
    state["log"].append(entry)
    clip = "notebook" if level >= Help.SECTION else "ask"
    _put(state, lesson, {"text": line, "move": "help", "mood": "curious", "clip": clip}, pid)
    return state


def finish(state: SessionState | dict, now: float | None = None) -> SessionState:
    state = as_session(state)
    if not state["done"]:
        state["done"], state["ended"] = True, now or time.time()
        if state["line"]["move"] != "wrap":
            done_all = all(st["status"] == "clear" for st in state["points"].values())
            _say(state, None, "wrap", _fixed(state)["wrap" if done_all else "wrap_open"], None)
    return state
