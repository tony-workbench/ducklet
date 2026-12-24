"""What is kept on disk under `.ducklet/`: sessions, review cards, settings. JSON files, written whole (files.py).

A file carries its `format`. `cards.json` was a bare list once (format 1) and is still read. A row that cannot be
used is left out of what is shown and kept in the file.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict

from . import delivery
from .config import FRIENDS
from .files import damaged, private_dir, read_json, write_json
from .housekeeping import only_ours
from .log import warn
from .state import SessionId

if TYPE_CHECKING:
    from .lessons import Lesson

SESSION_ID = re.compile(r"^s-[0-9a-f]{12}$")
BOX_DAYS = (1, 3, 7, 14)
DAY = 86400.0
SPEAKS = ("en", "zh", "same")  # what the friend speaks: English, Chinese, or the learner's own language
SESSION_FORMAT = SETTINGS_FORMAT = 1
CARDS_FORMAT = 2
LOCK = threading.Lock()  # for reading a file, changing it and writing it back; never held while a model is asked


class Prefs(TypedDict):
    friend: str | None
    voice: bool
    speak: str


def _own(st: dict) -> bool:
    """Explained with no help: clear, no hint used, and not after hearing the points read out."""
    return st.get("status") == "clear" and not st.get("hint") and not st.get("heard")


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def usable_card(card: object) -> bool:
    return (
        isinstance(card, dict)
        and all(isinstance(card.get(k), str) for k in ("id", "lesson", "point", "front", "back"))
        and _number(card.get("due"))
        and isinstance(card.get("box"), int)
        and 0 <= card["box"] < len(BOX_DAYS)
    )


def usable_session(state: object) -> bool:
    return (
        isinstance(state, dict)
        and isinstance(state.get("id"), str)
        and isinstance(state.get("lesson"), str)
        and isinstance(state.get("points"), dict)
        and all(isinstance(p, dict) for p in state["points"].values())
        and isinstance(state.get("log", []), list)
        and _number(state.get("started", 0))
    )


def _usable(sid: str, state: Any) -> dict | None:
    """The session, or None when there is none; one that lacks what every session has is reported."""
    if state is None or usable_session(state):
        return state
    warn("unusable_session", session=sid)
    return None


class Store:
    def __init__(self, state_dir: Path) -> None:
        self.dir = Path(state_dir)
        try:  # the learner's work is theirs alone on a shared computer; a folder others use too stays as it was
            if only_ours(private_dir(self.dir)):
                self.dir.chmod(0o700)
        except OSError as exc:
            warn("storage", exc, task="private folder")

    def damaged(self) -> list[str]:
        """Files that could not be read and were set aside, so the page can say where they are."""
        return damaged(self.dir)

    # sessions -------------------------------------------------------------------------------------------
    def save_session(self, state: dict) -> None:
        with LOCK:
            write_json(self.dir / "sessions" / f"{state['id']}.json", {"format": SESSION_FORMAT, **state})

    def session(self, sid: SessionId) -> dict | None:
        if not SESSION_ID.match(sid or ""):
            return None
        return _usable(sid, read_json(self.dir / "sessions" / f"{sid}.json", None, newest=SESSION_FORMAT))

    def sessions(self) -> list[dict]:
        out = [self._session_file(p) for p in sorted((self.dir / "sessions").glob("s-*.json"))]
        return sorted((s for s in out if s is not None), key=lambda s: s.get("started", 0))

    def _session_file(self, path: Path) -> dict | None:
        """One session for a list: one that cannot be used does not take the others with it."""
        try:
            state = read_json(path, None, newest=SESSION_FORMAT)
        except Exception as exc:  # noqa: BLE001 - reported; opening that session says what is wrong
            warn(getattr(exc, "code", "storage"), exc, session=path.stem)
            return None
        return _usable(path.stem, state)

    # settings -------------------------------------------------------------------------------------------
    def settings(self) -> Prefs:
        data = read_json(self.dir / "settings.json", {}, newest=SETTINGS_FORMAT)
        friend, speak = data.get("friend"), data.get("speak")
        return {
            "friend": friend if isinstance(friend, str) and friend in FRIENDS else None,
            "voice": bool(data.get("voice", True)),
            "speak": speak if speak in SPEAKS else "en",
        }

    def save_settings(self, friend: object = None, voice: object = None, speak: object = None) -> Prefs:
        with LOCK:
            data = read_json(self.dir / "settings.json", {}, newest=SETTINGS_FORMAT)
            if isinstance(friend, str) and friend in FRIENDS:
                data["friend"] = friend
            if voice is not None:
                data["voice"] = bool(voice)
            if speak in SPEAKS:
                data["speak"] = speak
            write_json(self.dir / "settings.json", {"format": SETTINGS_FORMAT, **data})
        return self.settings()

    # cards ----------------------------------------------------------------------------------------------
    def _rows(self) -> tuple[list[dict], list]:
        """The cards, and the rows of the file that are no usable cards."""
        data = read_json(self.dir / "cards.json", [], kinds=(dict, list), newest=CARDS_FORMAT)
        rows = data.get("cards") if isinstance(data, dict) else data
        rows = rows if isinstance(rows, list) else []
        rest = data.get("unusable") if isinstance(data, dict) else []
        bad = [r for r in rows if not usable_card(r)] + (rest if isinstance(rest, list) else [])
        return [r for r in rows if usable_card(r)], bad

    def _save_cards(self, cards: list[dict], bad: list) -> None:
        kept = {"unusable": bad} if bad else {}
        write_json(self.dir / "cards.json", {"format": CARDS_FORMAT, "cards": cards, **kept})

    def cards(self) -> list[dict]:
        return self._rows()[0]

    def add_cards(self, state: dict, lesson: Lesson, now: float | None = None) -> list[dict]:
        """One card per point the learner did not explain on their own (`_own`). A point's card is replaced, never doubled.
        The back is the learner's own best words, never the model's. A point explained on their own by voice,
        but with hesitation, gets a card too when it has none: marked `hesitant`, and the learner may decline it."""
        now = time.time() if now is None else now
        made = []
        hesitant = {pid for pid, said in delivery.by_point(state).items() if said["verdict"] == "hesitant"}
        with LOCK:
            cards, bad = self._rows()
            for pid, st in state["points"].items():
                cid = f"{state['lesson']}#{pid}"
                old = next((c for c in cards if c["id"] == cid), None)
                if _own(st):
                    if old is not None and state["review"]:
                        _up_one_box(old, st, now)
                    if old is not None or pid not in hesitant:
                        continue
                card = _card(state, lesson, pid, old or {}, now)
                cards = [c for c in cards if c["id"] != cid] + [card]
                made.append(card)
            self._save_cards(cards, bad)
        return made

    def decline_card(self, cid: str) -> bool:
        """Removes a card the learner does not want. Only a `hesitant` card can be declined: the others are for
        points that were not explained."""
        with LOCK:
            cards, bad = self._rows()
            kept = [c for c in cards if not (c["id"] == cid and c.get("hesitant"))]
            if len(kept) == len(cards):
                return False
            self._save_cards(kept, bad)
        return True

    def due_cards(self, now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        return sorted((c for c in self.cards() if c["due"] <= now), key=lambda c: c["due"])

    def grade_card(
        self, cid: str, knew: bool, now: float | None = None, *, expected_due: float | None = None
    ) -> dict | None:
        now = time.time() if now is None else now
        with LOCK:
            cards, bad = self._rows()
            card = next((c for c in cards if c["id"] == cid), None)
            if card is None:
                return None
            # Compare inside the write lock: another tab may have graded the same card.
            if expected_due is not None and card["due"] != expected_due:
                raise ValueError("This card changed in another review. Reload to get the current cards.")
            card["box"] = min(len(BOX_DAYS) - 1, card["box"] + 1) if knew else 0
            card["due"] = now + BOX_DAYS[card["box"]] * DAY
            self._save_cards(cards, bad)
        return card

    # per lesson ---------------------------------------------------------------------------------------
    @staticmethod
    def _latest(key: str, sessions: Iterable[dict]) -> tuple[list[dict], dict[str, dict]]:
        """A lesson's finished sessions, and for each point its state in the latest one that covered it (a
        review covers only the due points, so it must not reset the others)."""
        done = [s for s in sessions if s.get("lesson") == key and s.get("done")]
        latest: dict[str, dict] = {}
        for sess in done:
            if not sess.get("turn"):
                continue  # ended before anything was said
            for pid, st in (sess.get("points") or {}).items():
                latest[pid] = st
        return done, latest

    def lesson_progress(
        self,
        lesson: Lesson,
        now: float | None = None,
        sessions: list[dict] | None = None,
        due: list[dict] | None = None,
    ) -> dict[str, Any]:
        """Where the learner stands on a lesson: for each point its status in the latest finished session that
        covered it, and the cards due."""
        key = f"{lesson.set}/{lesson.id}"
        done, latest = self._latest(key, self.sessions() if sessions is None else sessions)
        ids = {p["id"] for p in lesson.points}
        clear = sum(1 for pid, st in latest.items() if pid in ids and st.get("status") == "clear")
        own = sum(1 for pid, st in latest.items() if pid in ids and _own(st))
        due = [c for c in (self.due_cards(now) if due is None else due) if c["lesson"] == key]
        return {
            "sessions": len(done),
            "clear": clear,
            "on_your_own": own,
            "total": len(lesson.points),
            "due": len(due),
            "due_points": [c["point"] for c in due],
            "last": done[-1].get("ended") if done else None,
        }


def _up_one_box(card: dict, st: dict, now: float) -> None:
    """Explained without help in a review: the card moves up a box and comes back later."""
    card["box"] = min(len(BOX_DAYS) - 1, card["box"] + 1)
    card["due"] = now + BOX_DAYS[card["box"]] * DAY
    card["back"] = st["quotes"][-1] if st["quotes"] else card["back"]
    card["history"] = (card.get("history", []) + [{"at": now, "quote": card["back"], "status": "clear"}])[-6:]


def _card(state: dict, lesson: Lesson, pid: str, old: dict, now: float) -> dict:
    p = lesson.point(pid) or {"name": pid, "section": ""}
    sec = lesson.section(p["section"])
    st = state["points"][pid]
    best = st["quotes"][-1] if st["quotes"] else ""  # what the learner said last, whatever its status
    return {
        "id": f"{state['lesson']}#{pid}",
        "lesson": state["lesson"],
        "title": state["title"],
        "point": pid,
        "name": p["name"],
        "front": st["question"] or f"Explain: {p['name']}",
        "back": best,
        "section": sec.heading if sec else "",
        "status": st["status"],
        "hint": st["hint"],
        "box": 0,
        "due": now + BOX_DAYS[0] * DAY,
        "made": old.get("made", now),
        "history": (old.get("history", []) + [{"at": now, "quote": best, "status": st["status"]}])[-6:],
        **({"hesitant": True} if _own(st) else {}),
    }
