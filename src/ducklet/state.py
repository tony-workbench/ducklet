"""What a session and an attempt are made of. Both are saved as JSON with exactly these field names, so the types are
dictionaries with known keys, not classes. A session or an attempt read from disk is passed through `as_session` or
`as_attempt` where it enters the learning code.
"""

from __future__ import annotations

from enum import IntEnum
from typing import Any, Literal, NewType, TypedDict, cast

SessionId = NewType("SessionId", str)  # s-0123456789ab
AttemptId = NewType("AttemptId", str)  # c-0123456789ab
LessonId = NewType("LessonId", str)  # set/lesson

Status = Literal["unseen", "vague", "wrong", "clear"]
Verdict = Literal["none", "named", "partial", "clear", "wrong"]
Move = Literal[
    "hello",
    "review",
    "why",
    "next",
    "challenge",
    "own_words",
    "decline",
    "stuck",
    "wrap",
    "move_on",
    "help",
    "lost",
]
Stage = Literal["plan", "write"]
Mark = Literal["right", "wrong", "guess"]
VERDICTS: tuple[Verdict, ...] = ("none", "named", "partial", "clear", "wrong")


class Help(IntEnum):
    """How much help the friend gives on a part of an explanation, one step at a time."""

    NONE = 0
    NUDGE = 1  # a more concrete question
    SECTION = 2  # the part of the code or handout it is in
    TEACH = 3  # the idea on another example, or the sentence with gaps
    TOLD = 4  # the notes read out


class Support(IntEnum):
    """How much help the friend gives on a plan or a program, one step at a time (coding.py)."""

    NONE = 0
    POINT = 1  # at the failing test or the sentence that goes wrong
    TEACH = 2  # the missing piece on another example; on a plan, the first step by hand
    PUZZLE = 3  # the plan in Python, shuffled; on a plan, the missing idea and the worked example
    SHOWN = 4  # the answer, to read and put in their own way


class PointStateFields(TypedDict):
    status: Status
    quotes: list[str]
    claim: str
    hint: int
    told: bool
    asked: int
    question: str
    clear_turn: int | None


class PointState(PointStateFields, total=False):
    begged: int
    stuck: int
    asked_status: Status


class LogEntryFields(TypedDict):
    who: Literal["friend", "you", "hint"]
    turn: int


class LogEntry(LogEntryFields, total=False):
    text: str
    move: Move
    focus: str | None
    open: list[str]
    signals: list[str]
    about: list[dict]
    delivery: dict
    level: int
    point: str
    marked: Any
    why: str


class HeldFields(TypedDict):
    kind: str
    reason: str


class Held(HeldFields, total=False):
    """A line that was not said. `kind` is "error" when a call failed; then `code` and `service` say which."""

    turn: int
    detail: str
    draft: str
    code: str
    service: str


class PendingFields(TypedDict):
    move: Move
    focus: str | None
    message: str
    newly: list[str]
    got: str


class Pending(PendingFields, total=False):
    ran: dict
    sign: str


class SessionStateFields(TypedDict):
    id: SessionId
    lesson: LessonId
    lesson_sha: str
    title: str
    friend: str
    review: bool
    started: float
    ended: float | None
    turn: int
    done: bool
    focus: str | None
    points: dict[str, PointState]
    said_terms: list[str]
    log: list[LogEntry]
    held: list[Held]
    hint: dict | None
    line: dict[str, Any]


class SessionState(SessionStateFields, total=False):
    max_turns: int
    pending: Pending
    code: bool
    cases: dict[str, dict | None]
    case_open: str
    lang: str
    lang_now: str
    vary: bool
    touched: str
    borrowed: str
    said_done: bool
    got_count: int
    again_count: int


class SupportState(TypedDict):
    level: int
    stalls: int
    best: int
    begged: int


class HelpEntryFields(TypedDict):
    step: int
    stage: Stage
    why: str
    message: str
    at: float
    text: str


class HelpEntry(HelpEntryFields, total=False):
    held: list[Held]
    fixed: bool
    told: list[str]
    puzzle: list[dict]
    code: str
    probe: dict


class AttemptFields(TypedDict):
    id: AttemptId
    lesson: LessonId
    friend: str
    code: str
    created: float
    step: str
    results: list[dict] | None
    passed_ever: list[str]
    help: list[HelpEntry]
    predictions: list[dict]
    said: str


class Attempt(AttemptFields, total=False):
    passed_at: float
    support: SupportState
    plan_support: SupportState
    pointed: str  # "line": the friend said which line goes wrong; "fix": and what it needs. A new mistake clears it
    pointed_at: dict  # {"text": that line, "test": the test that fails, "error": it stops with an error}
    understood: bool
    tries: int
    worked: list[dict]
    plan: str
    plan_ok: bool
    plan_results: list[dict]
    plan_held: list[Held]
    act: dict | None
    told: list[str]
    example_shown: bool
    shown: str
    probe: dict
    probes: list[dict]
    match: dict
    trace: dict
    session: str
    _answers: list[dict]
    _plan_code: str
    _puzzle: dict[str, int]


def as_session(state: Any) -> SessionState:
    return cast(SessionState, state)


def as_attempt(att: Any) -> Attempt:
    return cast(Attempt, att)
