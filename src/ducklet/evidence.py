"""From the judge's verdicts to the map: a verdict counts only with evidence in the learner's own words.

The model proposes a verdict and a quote for each point. Code here checks that the quote is in the message and is not
lifted from the lesson, the notes read out, or the friend, and only then changes a point. Reading and deciding
(`_weigh`) change nothing; `_apply` is the one place that writes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import signals
from .state import VERDICTS, PointState, SessionState, Verdict, as_session

if TYPE_CHECKING:
    from .lessons import Lesson
    from .signals import Signals

QUOTES_KEPT = 4
CLAIM_CHARS = 300
LABEL_WORDS = 25
RUN = 6  # words in a row that make a quote borrowed
EXPLAINS = ("clear", "partial")  # verdicts that need a quote of three words and more


def norm(text: str) -> list[str]:
    """The words of a text; a Chinese character counts as a word."""
    return re.findall(r"[a-z0-9']+|[\u3400-\u9fff]", text.lower())


def found(quote: str, message: str, least: int = 3) -> bool:
    """The quote is the learner's words: found as a run of whole words in the message, or (three words and more)
    nearly all of them present. An explanation needs a quote of at least `least` words; one word is enough only
    to show that a term was named."""
    q, m = norm(quote), norm(message)
    if len(q) < least or not q:
        return False
    if any(m[i : i + len(q)] == q for i in range(len(m) - len(q) + 1)):
        return True
    have = set(m)
    return len(q) >= 3 and sum(w in have for w in q) / len(q) >= 0.8


def least_words(verdict: object) -> int:
    return 3 if verdict in EXPLAINS else 1


def quote_problem(rows: list, message: str, ids: set[str]) -> str:
    """Why the judge must be asked again about its quotes, or "" when each one is in the learner's message."""
    bad = [
        str(row.get("id"))
        for row in rows
        if isinstance(row, dict)
        and row.get("id") in ids
        and row.get("verdict") in VERDICTS
        and row["verdict"] != "none"
        and not found(str(row.get("quote") or ""), message, least_words(row["verdict"]))
    ]
    if not bad:
        return ""
    return (
        f"the quote for {', '.join(bad)} is not in the learner's newest message. Copy the learner's own words from that "
        'message exactly (three words or more for "clear" and "partial"), or answer "none" when it holds no such words'
    )


def _grams(words: list[str], run: int) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + run]) for i in range(len(words) - run + 1)}


def borrowed(quote: str, source: str, run: int = RUN, own: str = "") -> bool:
    """Most of the quote is a run of words taken from `source` (the lesson, or the answer the learner was told).
    Runs that are also in `own`, the learner's earlier words, stay theirs even when the source repeated them."""
    q, src = norm(quote), norm(source)
    if len(q) < run:
        return False
    grams = _grams(src, run) - _grams(norm(own), run)
    starts = [i for i in range(len(q) - run + 1) if tuple(q[i : i + run]) in grams]
    covered = {j for i in starts for j in range(i, i + run)}
    return len(covered) / len(q) > 0.5


@dataclass(frozen=True)
class Evidence:
    """What one message shows about one point."""

    point: str
    verdict: Verdict
    quote: str
    claim: str = ""
    borrowed: bool = False


@dataclass(frozen=True)
class Heard:
    """What the learner's words are compared with: the message, the friend's last two lines (saying them back is not
    explaining, unless the friend was echoing the learner), and what the learner said before."""

    message: str
    friend: str
    before: str


def _heard(state: SessionState, message: str) -> Heard:
    log = state["log"]
    friend = [e.get("text", "") for e in log if e.get("who") == "friend"][-2:]
    before = [e.get("text", "") for e in log if e.get("who") == "you" and e.get("turn", 0) < state["turn"]]
    return Heard(message, " ".join(friend), " ".join(before))


def _weigh(row: dict, st: PointState, lesson: Lesson, heard: Heard) -> Evidence | None:
    """The evidence in one verdict, or None when its quote is not in the message. Words of the lesson, of the notes
    read out or of the friend show only that the point was named."""
    pid, verdict = row["id"], row["verdict"]
    quote = str(row.get("quote") or "").strip()
    if not found(quote, heard.message, least_words(verdict)):
        return None
    point = lesson.point(pid)
    if verdict in EXPLAINS and (
        borrowed(quote, lesson.text)
        or borrowed(quote, heard.friend, own=heard.before)
        or (st["told"] and point and borrowed(quote, point["statement"] + " " + point["why"]))
    ):
        return Evidence(pid, "named", quote, borrowed=True)
    if verdict != "wrong":
        return Evidence(pid, verdict, quote)
    claim = str(row.get("claim") or "").strip()  # their words, not the model's
    return Evidence(pid, "wrong", quote, (claim if found(claim, heard.message) else quote)[:CLAIM_CHARS])


def _apply(state: SessionState, ev: Evidence) -> bool:
    """Writes one piece of evidence into the map. Returns whether the point has just become clear."""
    st = state["points"][ev.point]
    st["quotes"] = (st["quotes"] + [ev.quote])[-QUOTES_KEPT:]
    if ev.borrowed:  # not silent: the point shows as touched, and the friend asks for the learner's own words
        state["borrowed"] = ev.point
    if ev.verdict == "clear":
        newly = st["status"] != "clear"
        if newly:
            st["clear_turn"] = state["turn"]
        st["status"], st["claim"] = "clear", ""
        return newly
    state["touched"] = ev.point  # the open point the learner spoke about last
    if ev.verdict == "wrong":
        st["status"], st["claim"] = "wrong", ev.claim
    elif st["status"] not in ("clear", "wrong"):
        st["status"] = "vague"
    return False


def merge(
    state: SessionState | dict, lesson: Lesson, rows: Any, message: str, sig: Signals, about: list | None = None
) -> list[str]:
    """Write the judge's verdicts into the state. Returns the points that became clear in this turn.
    `about`, when given, collects what this message was taken to be about: {"id", "verdict"} per point.

    A pasted message changes nothing; the friend asks for the learner's own words."""
    state = as_session(state)
    if sig.is_copied:
        return []
    newly: list[str] = []
    seen: set[str] = set()
    heard = _heard(state, message)
    for row in rows if isinstance(rows, list) else []:
        pid = str(row.get("id")) if isinstance(row, dict) else ""
        st = state["points"].get(pid)
        if st is None or pid in seen or row.get("verdict") not in VERDICTS or row["verdict"] == "none":
            continue
        seen.add(pid)
        ev = _weigh(row, st, lesson, heard)
        if ev is None:
            continue
        if about is not None:
            about.append({"id": pid, "verdict": ev.verdict})
        if _apply(state, ev):
            newly.append(pid)
    _named_by_term(state, lesson, message, seen, about)
    return newly


def _named_by_term(state: SessionState, lesson: Lesson, message: str, seen: set, about: list | None) -> None:
    """A point whose key word the learner has just used counts as touched, whatever the judge said about it:
    it shows as "still fuzzy" with the learner's words, and help follows it. Code can tell this much on its own."""
    sentences = re.split(r"(?<=[.!?])\s+", message.strip())
    for p in lesson.points:
        st = state["points"].get(p["id"])
        if st is None or p["id"] in seen or st["status"] != "unseen":
            continue
        used = next((x for x in sentences for t in p["terms"] if signals.has_term(x, t)), None)
        if used:
            _apply(state, Evidence(p["id"], "named", " ".join(used.split()[:LABEL_WORDS])))
            if about is not None:
                about.append({"id": p["id"], "verdict": "named"})
