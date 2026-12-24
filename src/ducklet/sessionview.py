"""What the page may see of a session, and what is said and shown when it ends: the map, the recap, the learner's own
words. Nothing here changes the state or asks a model. Everything sent is named here: a new field of the state stays
private until it is listed."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from . import delivery, signals
from .config import MAX_TURNS
from .lines import speaks
from .state import PointState, SessionState, as_session

if TYPE_CHECKING:
    from .lessons import Lesson


def help_point(state: SessionState) -> str | None:
    """The point more help is about: the open point the friend's current line is about, else the open point the
    learner last spoke about, else the first open point. The page shows the next step for this same point."""
    open_ = [p for p, s in state["points"].items() if s["status"] != "clear"]
    return next((p for p in (state["focus"], state.get("touched")) if p in open_), open_[0] if open_ else None)


def _label(st: PointState) -> str:
    """A few of the learner's own words for a point that is not clear yet, in place of its name."""
    quote = st["quotes"][-1] if st["quotes"] else ""
    if signals.is_chinese(quote):  # no spaces to cut at
        return quote[:12] + ("…" if len(quote) > 12 else "")
    words = quote.split()
    return " ".join(words[:5]) + ("…" if len(words) > 5 else "")


RECAP = {  # the spoken recap's sentences; {names} is a point's short name, with a count when there are more
    "en": {
        "own": "You explained {names} on your own.",
        "stuck": "You got stuck on {names}.",
        "unseen": "{names} never came up.",
        "none": "Nothing tripped you up.",
        "more": "{name} and {n} more",
        "one": "{name}",
    },
    "zh": {
        "own": "你自己讲清楚了{names}。",
        "stuck": "卡住的地方是{names}。",
        "unseen": "{names}还没讲到。",
        "none": "没有卡住的地方。",
        "more": "「{name}」等 {total} 个要点",
        "one": "「{name}」",
    },
}
RECAP_SECONDS = 8.0
SPOKEN_PER_SECOND = 2.6  # words of a friend's voice in a second, on the slow side


def recap_seconds(text: str) -> float:
    """About how long the recap takes to say."""
    return signals.spoken_words(text) / SPOKEN_PER_SECOND


def recap(state: SessionState | dict, lesson: Lesson) -> str:
    """What the friend says at the end: what the learner explained without help, and where they got stuck. Two
    short sentences at most, under RECAP_SECONDS spoken. Built here from the session's statuses, with no model
    call. It names a point by its rubric name and says nothing else about any point, so it cannot give one away."""
    state = as_session(state)
    words = RECAP[speaks(state)]
    pts = state["points"]
    own = sorted(
        (p for p, st in pts.items() if st["status"] == "clear" and st["hint"] == 0),
        key=lambda p: pts[p]["clear_turn"] or 0,
    )
    order = {"wrong": 0, "vague": 1, "clear": 2, "unseen": 3}
    rest = sorted((p for p in pts if p not in own), key=lambda p: order[pts[p]["status"]])

    def build(counts: bool) -> str:
        def names(ids: list[str]) -> str:
            name = _named(lesson, ids[0])["name"]
            return words["more" if counts and len(ids) > 1 else "one"].format(name=name, n=len(ids) - 1, total=len(ids))

        first = words["own"].format(names=names(own)) if own else ""
        if not rest:
            second = words["none"]
        else:
            second = words["unseen" if pts[rest[0]]["status"] == "unseen" else "stuck"].format(names=names(rest))
        return " ".join(x for x in (first, second) if x)

    text = build(True)
    return text if recap_seconds(text) < RECAP_SECONDS else build(False)


def _named(lesson: Lesson, pid: str) -> dict:
    """The point of the lesson with this id. A session whose lesson lost a point is never opened (App._load)."""
    point = lesson.point(pid)
    if point is None:
        raise KeyError(f"{lesson.id} has no point {pid}")
    return point


def _mastery_row(lesson: Lesson, pid: str, st: PointState) -> dict[str, Any]:
    p = _named(lesson, pid)
    sec = lesson.section(p["section"])
    return {
        "id": pid,
        "name": p["name"],
        "status": st["status"],
        "hint": st["hint"],
        "told": st["told"],
        "quote": st["quotes"][-1] if st["quotes"] else "",
        "claim": st["claim"],
        "section": sec.heading if sec else "",
        "on_your_own": st["status"] == "clear" and st["hint"] == 0,
        **({"lines": p["lines"]} if p.get("lines") else {}),
    }


DELIVERY_SHOWN = ("verdict", "reason", "turn", "speaking_ms", "pauses")


def mastery(state: SessionState | dict, lesson: Lesson) -> dict:
    """The map after a session: one row per point, with the learner's words and the help used. Never the
    lesson's own sentence for a point: the page shows where to re-read instead."""
    state = as_session(state)
    rows = [_mastery_row(lesson, pid, st) for pid, st in state["points"].items()]
    counts = {s: sum(r["status"] == s for r in rows) for s in ("clear", "vague", "wrong", "unseen")}
    out = {"points": rows, "counts": counts, "on_your_own": sum(r["on_your_own"] for r in rows), "total": len(rows)}
    said = delivery.by_point(dict(state))
    if said:  # only for points explained by voice; a session without the microphone has no such key
        out["delivery"] = [
            {"id": r["id"], "name": r["name"], **{k: said[r["id"]][k] for k in DELIVERY_SHOWN}}
            for r in rows
            if r["id"] in said
        ]
    spoken = delivery.turns(dict(state))
    if spoken:  # every turn said out loud, for playing it back; absent without the microphone
        out["turns"] = spoken
    return out


LINE_SHOWN = ("text", "move", "mood", "clip", "opener", "rest", "run", "try")
RUN_SHOWN = ("point", "turn", "call", "stdin", "ok", "out", "error")
HINT_SHOWN = ("level", "point", "kind", "heading", "text")
CARD_SHOWN = ("id", "title", "name", "front", "back", "section", "status", "hesitant", "due", "history")
REPORT_SHOWN = (
    "format",
    "made",
    "cases",
    "guides",
    "guide_graded",
    "guide_rates",
    "leaks",
    "graded",
    "not_graded",
    "rates",
    "limits",
)


def only(row: dict | None, keys: tuple[str, ...]) -> dict | None:
    """`row` with the listed keys alone, so a private field added later is not sent by accident."""
    return None if row is None else {k: row[k] for k in keys if k in row}


def report_shown(report: dict) -> dict:
    """The test of the friend's help as the Results page gets it, here and on the recorded site (scripts/export_demo_site.py): its
    figures, and for each line whether it guided and whether it wrote code. The lines and the refused drafts stay in the report."""
    rows = [r for r in report.get("rows", []) if isinstance(r, dict)]
    shown = [
        {k: r[k] for k in ("lesson", "step") if k in r}
        | {arm: only(r[arm], ("guides", "leak")) for arm in ("plain", "ducklet") if isinstance(r.get(arm), dict)}
        for r in rows
    ]
    return (only(report, REPORT_SHOWN) or {}) | {"rows": shown}


def _line_shown(line: dict) -> dict:
    out = only(line, LINE_SHOWN) or {}
    if out.get("run"):
        out["run"] = only(out["run"], RUN_SHOWN)
    return out


def _map_row(state: SessionState, lesson: Lesson, pid: str, st: PointState) -> dict[str, Any]:
    """A point's name appears only once the learner has explained it (or the session is over): until then a vague or
    wrong point is shown by a few of the learner's own words, since many names contain the very words the learner is
    supposed to produce."""
    point = _named(lesson, pid)
    return {
        "id": pid,
        "status": st["status"],
        "hint": st["hint"],
        "name": point["name"] if st["status"] == "clear" or state["done"] else None,
        "label": _label(st) if st["status"] in ("vague", "wrong") else "",
        "quote": st["quotes"][-1] if st["quotes"] else "",
        **({"lines": point["lines"]} if state.get("code") and point.get("lines") else {}),
    }


def _log_row(e: Any) -> dict[str, Any]:
    row = {"who": e["who"], "text": e.get("text", ""), "turn": e["turn"], "level": e.get("level")}
    return row | ({"marked": e["marked"]} if e.get("marked") else {})


def view(state: SessionState | dict, lesson: Lesson) -> dict:
    """The session as the page may see it. No drafts, and no field that is not named here."""
    state = as_session(state)
    about = help_point(state)
    refused = [h for h in state["held"] if h.get("kind") not in ("error", "sum")]
    opener = state.get("pending", {}).get("got")
    out = {
        "id": state["id"],
        "lesson": {"id": state["lesson"], "title": state["title"]},
        "friend": state["friend"],
        "review": state["review"],
        "turn": state["turn"],
        "max_turns": state.get("max_turns", MAX_TURNS),
        "done": state["done"],
        "pending": bool(state.get("pending")),
        # the fixed opener of the line still being written, so the page can say it at once
        **({"opener": opener} if opener else {}),
        "line": _line_shown(state["line"]),
        "focus": state["focus"],
        "hint": only(state["hint"], HINT_SHOWN),
        **(
            {"code": {"lang": lesson.code["lang"], "lines": lesson.code["text"].splitlines()}}
            if state.get("code") and lesson.code
            else {}
        ),
        "help": {"point": about, "level": state["points"][about]["hint"] if about else 0},
        "held": [{"turn": state["turn"], "reason": h["reason"]} for h in refused if h.get("turn") == state["turn"]],
        "held_total": len(refused),
        "map": [_map_row(state, lesson, pid, st) for pid, st in state["points"].items()],
        "log": [_log_row(e) for e in state["log"]],
    }
    if state["done"]:
        out["mastery"] = mastery(state, lesson)
        out["recap"] = recap(state, lesson)
    return out
