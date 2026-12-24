"""How a spoken turn came out: pauses, pace and filler words, and from those a plain verdict per point.
docs/design.md 5.

Only numbers are handled here. The page times the microphone level while the talk button is held
(`ui/delivery.js`) and sends the timings with the turn; no audio is kept, and nothing here looks at how a
voice sounds. The verdicts compare a turn with the learner's other spoken turns in the same session.

**Turn timings** are the one shape this module takes, whatever measured them: a list with one entry per
stretch of speech in the turn (one hold of the talk button),

    {"speaking_ms": 8400,                                # from the first sound to the last
     "pauses": [{"start_ms": 2100, "length_ms": 2600}],  # silences inside it, counted from the first sound
     "transcript": "so each token makes a query ..."}    # the words said in it

`measure_turn` is the only function that reads this shape. Another source of timings, such as word times
from a speech service, plugs in by producing the same list.
"""

from __future__ import annotations

import re
from statistics import median
from typing import Any

from .limits import MAX_MESSAGE, SHORTEST_PAUSE_MS

# --- what the page may send --------------------------------------------------------------------------------
MAX_STRETCHES = 12  # holds of the talk button in one turn
MAX_SPEAKING_MS = 10 * 60_000  # one hold
MAX_PAUSES = 300  # in one hold
SPOKEN_SHARE = 0.5  # of a transcript's words that must be in the message that was sent: a turn
#                                that was spoken and then typed over is a typed turn

# --- filler words: the one list -----------------------------------------------------------------------------
# Whole words only, the longer ones first. "like", "kind of" and "sort of" are also ordinary words; they are
# only ever held against a turn that has far more of them than the learner's other turns (FILLER_TIMES_OWN).
FILLERS = {
    "you know": r"you know",
    "i mean": r"i mean",
    "sort of": r"sort of",
    "kind of": r"kind of",
    "um": r"u+m+",
    "uh": r"u+h+",
    "erm": r"er+m+",
    "er": r"er",
    "hmm": r"hm+",
    "like": r"like",
}
FILLER = re.compile(
    r"(?<![a-z0-9'])(?:" + "|".join(f"(?P<f{i}>{p})" for i, p in enumerate(FILLERS.values())) + r")(?![a-z0-9'])"
)
FILLER_NAMES = list(FILLERS)
WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)*")

# --- what counts as hesitation: every threshold, in one place ------------------------------------------------
# The learner is compared with their own session, never with a "normal" speaker: people talk at very different
# speeds, and a second language or a speech difference must not read as not knowing the lesson.
#
# Pauses. Silences up to about a second are how everyone breaks a sentence into phrases, so a pause is "long"
# from 2 s. For a learner who pauses long everywhere the bar rises to twice their own median pause, once the
# session has enough pauses for a median to mean something. One long pause is a breath or a thought; two in
# one turn, or one of twice the bar, is a turn that kept stopping.
LONG_PAUSE_MS = 2000
LONG_PAUSE_TIMES_OWN = 2.0
OWN_PAUSES_NEEDED = 5
LONG_PAUSES_FOR_HESITATION = 2
VERY_LONG_PAUSE_TIMES = 2.0
# Pace is words per minute of voiced time (speaking time without the pauses), so pauses are not counted twice.
# The same person's pace moves by a fifth or so from sentence to sentence; a turn at two thirds of their own
# median is well outside that. With fewer than three spoken turns there is no "usual" to compare with, and a
# turn of a few words has no steady pace, so neither is judged.
SLOW_PACE_SHARE = 0.67
HALF_PACE_SHARE = 0.55  # at or under this the reason says "about half"
OWN_TURNS_NEEDED = 3
PACE_MIN_WORDS = 8
# Fillers. A few are part of talking. A turn is marked only when it has at least three, they are at least
# 8 in 100 words, and that is at least twice the learner's own median share in this session.
FILLER_MIN = 3
FILLER_SHARE_FLOOR = 0.08
FILLER_TIMES_OWN = 2.0

NUMBER_WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def count_words(text: str) -> int:
    return len(WORD.findall(str(text)))


def count_fillers(text: str) -> dict[str, int]:
    """Filler words in a transcript, by name, as whole-word matches."""
    found: dict[str, int] = {}
    for m in FILLER.finditer(" ".join(str(text).lower().split())):
        name = FILLER_NAMES[int((m.lastgroup or "f0")[1:])]
        found[name] = found.get(name, 0) + 1
    return found


def _whole(value: Any, low: int, high: int) -> int | None:
    """A number from the page as a whole number within bounds, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return int(value) if low <= value <= high else None


def _said(transcript: str, message: str) -> bool:
    words = [w.lower() for w in WORD.findall(transcript)]
    have = {w.lower() for w in WORD.findall(message)}
    return bool(words) and sum(w in have for w in words) / len(words) >= SPOKEN_SHARE


def _pauses(raw: object, length: int) -> list[tuple[int, int]]:
    """(start, length) of the silences inside a stretch, in order. One outside the stretch, or lying over the one
    before it, is dropped."""
    rows = [p for p in (raw if isinstance(raw, list) else [])[:MAX_PAUSES] if isinstance(p, dict)]
    found = [
        (_whole(p.get("start_ms"), 0, length), _whole(p.get("length_ms"), SHORTEST_PAUSE_MS, length)) for p in rows
    ]
    out: list[tuple[int, int]] = []
    end = 0
    for start, size in sorted((s, n) for s, n in found if s is not None and n is not None):
        if start >= end and start + size <= length:
            out.append((start, size))
            end = start + size
    return out


def measure_turn(timings: object, message: str | None = None) -> dict | None:
    """One spoken turn's numbers from its turn timings (the shape in the module's docstring), or None when
    the turn was not spoken. Anything malformed is dropped, never guessed. With `message`, a stretch whose
    words are mostly not in the message that was sent does not count.

    Returns {"speaking_ms", "voiced_ms", "words", "pace_wpm", "pauses": [{"start_ms", "length_ms"}],
    "fillers": {name: count}}; pauses of later stretches are counted on from the earlier ones."""
    speaking = words = 0
    pauses: list[dict] = []
    fillers: dict[str, int] = {}
    for stretch in (timings if isinstance(timings, list) else [])[:MAX_STRETCHES]:
        if not isinstance(stretch, dict):
            continue
        length = _whole(stretch.get("speaking_ms"), 1, MAX_SPEAKING_MS)
        transcript = stretch.get("transcript")
        if length is None or not isinstance(transcript, str) or not count_words(transcript[:MAX_MESSAGE]):
            continue
        transcript = transcript[:MAX_MESSAGE]
        if message is not None and not _said(transcript, message):
            continue
        pauses += [{"start_ms": speaking + at, "length_ms": n} for at, n in _pauses(stretch.get("pauses"), length)]
        speaking += length
        words += count_words(transcript)
        for name, n in count_fillers(transcript).items():
            fillers[name] = fillers.get(name, 0) + n
    if not speaking:
        return None
    voiced = speaking - sum(p["length_ms"] for p in pauses)
    return {
        "speaking_ms": speaking,
        "voiced_ms": voiced,
        "words": words,
        "pace_wpm": round(words * 60_000 / voiced) if voiced >= 500 else None,
        "pauses": pauses,
        "fillers": fillers,
    }


def spoken_turns(state: dict) -> list[dict]:
    """The learner's turns that carry measurements, in order."""
    return [e for e in state.get("log", []) if e.get("who") == "you" and isinstance(e.get("delivery"), dict)]


def own_usual(turns: list[dict]) -> dict:
    """What is usual for this learner in this session: the bar for a long pause, the median pace and the
    median share of filler words. A value is None while the session is too short to have a usual."""
    lengths = [p["length_ms"] for e in turns for p in e["delivery"]["pauses"]]
    bar = LONG_PAUSE_MS
    if len(lengths) >= OWN_PAUSES_NEEDED:
        bar = max(bar, round(LONG_PAUSE_TIMES_OWN * median(lengths)))
    paces = [
        e["delivery"]["pace_wpm"]
        for e in turns
        if e["delivery"]["pace_wpm"] and e["delivery"]["words"] >= PACE_MIN_WORDS
    ]
    shares = [sum(e["delivery"]["fillers"].values()) / e["delivery"]["words"] for e in turns if e["delivery"]["words"]]
    enough = len(turns) >= OWN_TURNS_NEEDED
    return {
        "long_pause_ms": bar,
        "pace_wpm": median(paces) if enough and len(paces) >= OWN_TURNS_NEEDED else None,
        "filler_share": median(shares) if enough and shares else None,
    }


def _seconds(ms: int) -> str:
    return f"{ms / 1000:.1f}".rstrip("0").rstrip(".") + " s"


def _count(n: int) -> str:
    return NUMBER_WORDS[n] if 0 <= n < len(NUMBER_WORDS) else str(n)


def turn_verdict(measured: dict, usual: dict) -> dict:
    """ "fluent" or "hesitant" for one spoken turn against the learner's own usual, with the reason in a few
    words. The words describe the turn only: never the voice, and never the learner."""
    reasons = []
    bar = usual["long_pause_ms"]
    long_ = [p["length_ms"] for p in measured["pauses"] if p["length_ms"] >= bar]
    if len(long_) >= LONG_PAUSES_FOR_HESITATION:
        reasons.append(f"{_count(len(long_))} pauses over {_seconds(bar)}")
    elif long_ and max(long_) >= VERY_LONG_PAUSE_TIMES * bar:
        reasons.append(f"one pause of {_seconds(max(long_))}")
    pace, own_pace = measured["pace_wpm"], usual["pace_wpm"]
    pace_judged = bool(pace and own_pace and measured["words"] >= PACE_MIN_WORDS)
    if pace_judged and pace <= SLOW_PACE_SHARE * own_pace:
        reasons.append(
            "about half your usual pace"
            if pace <= HALF_PACE_SHARE * own_pace
            else "about two thirds of your usual pace"
        )
    fillers = sum(measured["fillers"].values())
    own_share = usual["filler_share"]
    if (
        own_share is not None
        and fillers >= FILLER_MIN
        and measured["words"]
        and fillers / measured["words"] >= max(FILLER_SHARE_FLOOR, FILLER_TIMES_OWN * own_share)
    ):
        reasons.append(f"{_count(fillers)} filler words, more than in your other turns")
    if reasons:
        return {"verdict": "hesitant", "reason": ", ".join(reasons)}
    return {"verdict": "fluent", "reason": "no long pauses" + (", at your usual pace" if pace_judged else "")}


def by_point(state: dict) -> dict[str, dict]:
    """For each point the learner explained by voice: {"turn", "verdict", "reason"}. A point counts when it is
    clear and the turn that made it clear (the judge's verdict, as `session.merge` took it) was spoken. The
    numbers are the whole turn's: timings do not say which words a pause fell between. Typed turns and
    sessions without the microphone give nothing."""
    turns = spoken_turns(state)
    if not turns:
        return {}
    usual = own_usual(turns)
    by_turn = {e["turn"]: e for e in turns}
    out = {}
    for pid, st in state["points"].items():
        entry = by_turn.get(st.get("clear_turn")) if st["status"] == "clear" else None
        if entry and any(a.get("id") == pid and a.get("verdict") == "clear" for a in entry.get("about", [])):
            out[pid] = {
                "turn": entry["turn"],
                "speaking_ms": entry["delivery"]["speaking_ms"],
                "pauses": entry["delivery"]["pauses"],
                **turn_verdict(entry["delivery"], usual),
            }
    return out


def turns(state: dict) -> list[dict]:
    """Every spoken turn against the learner's own usual, for playing it back on the summary:
    {"turn", "verdict", "reason", "speaking_ms", "pauses", "long_pause_ms"}. `long_pause_ms` is the bar a pause
    was held against, so the page can mark the sentence a long pause fell in when it knows the word times."""
    spoken = spoken_turns(state)
    usual = own_usual(spoken) if spoken else {}
    return [
        {
            "turn": e["turn"],
            "speaking_ms": e["delivery"]["speaking_ms"],
            "pauses": e["delivery"]["pauses"],
            "long_pause_ms": usual["long_pause_ms"],
            **turn_verdict(e["delivery"], usual),
        }
        for e in spoken
    ]
