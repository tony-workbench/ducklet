"""What is kept on disk under `.ducklet/`: sessions, review cards, settings. JSON files, written whole."""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

from . import delivery
from .config import FRIENDS

if TYPE_CHECKING:
    from .lessons import Lesson

SESSION_ID = re.compile(r"^s-[0-9a-f]{12}$")
BOX_DAYS = (1, 3, 7, 14)
DAY = 86400.0
SPEAKS = ("en", "zh", "same")  # what the friend speaks: English, Chinese, or the learner's own language
LOCK = threading.Lock()


def _own(st: dict) -> bool:
    """Explained with no help: clear, no hint used, and not after hearing the points read out."""
    return st.get("status") == "clear" and not st.get("hint") and not st.get("heard")


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


class Store:
    def __init__(self, state_dir: Path):
        self.dir = Path(state_dir)

    # sessions -------------------------------------------------------------------------------------------
    def save_session(self, state: dict) -> None:
        with LOCK:
            _write(self.dir / "sessions" / f"{state['id']}.json", state)

    def session(self, sid: str) -> dict | None:
        if not SESSION_ID.match(sid or ""):
            return None
        return _read(self.dir / "sessions" / f"{sid}.json", None)

    def sessions(self) -> list[dict]:
        out = [_read(p, None) for p in sorted((self.dir / "sessions").glob("s-*.json"))]
        return sorted((s for s in out if isinstance(s, dict)), key=lambda s: s.get("started", 0))

    # settings -------------------------------------------------------------------------------------------
    def settings(self) -> dict:
        data = _read(self.dir / "settings.json", {})
        friend = data.get("friend") if isinstance(data.get("friend"), str) and data.get("friend") in FRIENDS else None
        return {"friend": friend, "voice": bool(data.get("voice", True)),
                "speak": data.get("speak") if data.get("speak") in SPEAKS else "en"}

    def save_settings(self, friend: object = None, voice: object = None, speak: object = None) -> dict:
        with LOCK:
            data = _read(self.dir / "settings.json", {})
            if isinstance(friend, str) and friend in FRIENDS:
                data["friend"] = friend
            if voice is not None:
                data["voice"] = bool(voice)
            if speak in SPEAKS:
                data["speak"] = speak
            _write(self.dir / "settings.json", data)
        return self.settings()

    # cards ----------------------------------------------------------------------------------------------
    def cards(self) -> list[dict]:
        return _read(self.dir / "cards.json", [])

    def add_cards(self, state: dict, lesson: Lesson, now: float | None = None) -> list[dict]:
        """One card per point the learner did not explain on their own (`_own`). A point's card is replaced, never doubled.
        The back is the learner's own best words, never the model's. A point explained on their own by voice,
        but with hesitation, gets a card too when it has none: marked `hesitant`, and the learner may decline it."""
        now = time.time() if now is None else now
        made = []
        hesitant = {pid for pid, said in delivery.by_point(state).items() if said["verdict"] == "hesitant"}
        with LOCK:
            cards = self.cards()
            for pid, st in state["points"].items():
                cid = f"{state['lesson']}#{pid}"
                old = next((c for c in cards if c["id"] == cid), None)
                if _own(st):
                    if old is not None and state["review"]:  # explained without help in a review: up one box
                        old["box"] = min(len(BOX_DAYS) - 1, old["box"] + 1)
                        old["due"] = now + BOX_DAYS[old["box"]] * DAY
                        old["back"] = st["quotes"][-1] if st["quotes"] else old["back"]
                        old["history"] = (old.get("history", []) + [{"at": now, "quote": old["back"], "status": "clear"}])[-6:]
                    if old is not None or pid not in hesitant:
                        continue
                p = lesson.point(pid)
                sec = lesson.section(p["section"])
                best = st["quotes"][-1] if st["quotes"] else ""  # what the learner said last, whatever its status
                front = st["question"] or f"Explain: {p['name']}"
                card = {"id": cid, "lesson": state["lesson"], "title": state["title"], "point": pid, "name": p["name"],
                        "front": front, "back": best,
                        "section": sec.heading if sec else "", "status": st["status"], "hint": st["hint"],
                        "box": 0, "due": now + BOX_DAYS[0] * DAY, "made": (old or {}).get("made", now),
                        "history": ((old or {}).get("history", []) + [{"at": now, "quote": st["quotes"][-1] if st["quotes"] else "",
                                                                       "status": st["status"]}])[-6:]}
                if _own(st):
                    card["hesitant"] = True
                cards = [c for c in cards if c["id"] != cid] + [card]
                made.append(card)
            _write(self.dir / "cards.json", cards)
        return made

    def decline_card(self, cid: str) -> bool:
        """Removes a card the learner does not want. Only a `hesitant` card can be declined: the others are for
        points that were not explained."""
        with LOCK:
            cards = self.cards()
            kept = [c for c in cards if not (c["id"] == cid and c.get("hesitant"))]
            if len(kept) == len(cards):
                return False
            _write(self.dir / "cards.json", kept)
        return True

    def due_cards(self, now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        return sorted((c for c in self.cards() if c["due"] <= now), key=lambda c: c["due"])

    def grade_card(self, cid: str, knew: bool, now: float | None = None, *, expected_due: float | None = None) -> dict | None:
        now = time.time() if now is None else now
        with LOCK:
            cards = self.cards()
            card = next((c for c in cards if c["id"] == cid), None)
            if card is None:
                return None
            # Compare inside the write lock: another tab may have graded the same card.
            if expected_due is not None and card["due"] != expected_due:
                raise ValueError("This card changed in another review. Reload to get the current cards.")
            card["box"] = min(len(BOX_DAYS) - 1, card["box"] + 1) if knew else 0
            card["due"] = now + BOX_DAYS[card["box"]] * DAY
            _write(self.dir / "cards.json", cards)
        return card

    # per lesson ---------------------------------------------------------------------------------------
    @staticmethod
    def _latest(key: str, sessions: list[dict]) -> tuple[list[dict], dict[str, dict]]:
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

    def lesson_progress(self, lesson: Lesson, now: float | None = None, sessions: list[dict] | None = None,
                        due: list[dict] | None = None) -> dict:
        """Where the learner stands on a lesson: for each point its status in the latest finished session that
        covered it, and the cards due."""
        key = f"{lesson.set}/{lesson.id}"
        done, latest = self._latest(key, self.sessions() if sessions is None else sessions)
        ids = {p["id"] for p in lesson.points}
        clear = sum(1 for pid, st in latest.items() if pid in ids and st.get("status") == "clear")
        own = sum(1 for pid, st in latest.items() if pid in ids and _own(st))
        due = [c for c in (self.due_cards(now) if due is None else due) if c["lesson"] == key]
        return {"sessions": len(done), "clear": clear, "on_your_own": own, "total": len(lesson.points),
                "due": len(due), "due_points": [c["point"] for c in due], "last": done[-1]["ended"] if done else None}

