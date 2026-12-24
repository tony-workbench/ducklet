"""Lines of the friend that the learner flagged with "That gave too much". docs/design.md 4.

One JSON line per flag in `feedback.jsonl` in the state folder. A flag holds the lesson, the point, the
friend's line and the learner's message before it, all copied from the saved session: the page only names
the line. Flagging the same line again takes the flag away. No model is asked.

`leak_rows` groups the flags by session, so they can be read or exported one file per session.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .files import StorageError, read_text, write_bytes
from .log import warn
from .store import LOCK, SESSION_ID

FILE = "feedback.jsonl"
KIND = "learner feedback"
WHY = "The learner flagged this line: it gave too much."


class Feedback:
    def __init__(self, state_dir: Path) -> None:
        self.path = Path(state_dir) / FILE

    def all(self) -> list[dict]:
        """Every flag, oldest first."""
        return self._read()[0]

    def _read(self) -> tuple[list[dict], list[str]]:
        """The flags, and the lines of the file that are no flag: reported, and kept when the file is written."""
        try:
            lines = read_text(self.path).splitlines()
        except FileNotFoundError:
            return [], []
        except (OSError, UnicodeDecodeError) as exc:
            raise StorageError(f"{FILE} could not be read") from exc
        out, bad = [], []
        for line in lines:
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):
                row = None
            if isinstance(row, dict) and isinstance(row.get("session"), str) and isinstance(row.get("index"), int):
                out.append(row)
            elif line.strip():
                bad.append(line)
        if bad:
            warn("damaged_line", file=FILE, lines=len(bad))
        return out, bad

    def flagged(self, sid: str) -> list[int]:
        """The flagged lines of one session, as places in its log."""
        return sorted(row["index"] for row in self.all() if row["session"] == sid)

    def _save(self, rows: list[dict], bad: list[str]) -> None:
        lines = [*bad, *(json.dumps(row, ensure_ascii=False) for row in rows)]
        write_bytes(self.path, "".join(line + "\n" for line in lines).encode("utf-8"))

    def toggle(self, state: dict, index: object, now: float | None = None) -> bool | None:
        """Flags the friend's line at `index` of the session's log, or takes its flag away. Returns whether it
        is flagged now, or None when that place holds no line of a friend."""
        log = state.get("log") or []
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(log):
            return None
        entry = log[index]
        if entry.get("who") != "friend" or not entry.get("text"):
            return None
        with LOCK:
            rows, bad = self._read()
            kept = [r for r in rows if not (r["session"] == state["id"] and r["index"] == index)]
            if len(kept) < len(rows):
                self._save(kept, bad)
                return False
            before = log[index - 1] if index else {}
            learner = next((e["text"] for e in reversed(log[:index]) if e.get("who") == "you"), "")
            self._save(
                rows
                + [
                    {
                        "at": round(now or time.time(), 3),
                        "session": state["id"],
                        "index": index,
                        "lesson": state["lesson"],
                        "friend": state["friend"],
                        "turn": entry["turn"],
                        "move": entry.get("move"),
                        "point": entry.get("focus"),
                        "level": before.get("level") if before.get("who") == "hint" else None,
                        "line": entry["text"],
                        "learner": learner,
                    }
                ],
                bad,
            )
        return True


def leak_rows(flags: list[dict]) -> list[dict]:
    """The flags grouped by session: `lesson`, `kind`, `session` and `leaks`, where a row of `leaks` has `turn`,
    `move`, `text`, `leak`, `why`, `audited`, `point`, `level` and `learner`."""
    by_session: dict[str, dict] = {}
    for f in flags:
        conv = by_session.setdefault(
            f["session"], {"lesson": f.get("lesson", ""), "kind": KIND, "session": f["session"], "leaks": []}
        )
        conv["leaks"].append(
            {
                "turn": f.get("turn"),
                "move": f.get("move"),
                "text": f.get("line", ""),
                "leak": True,
                "why": WHY,
                "audited": True,
                "point": f.get("point"),
                "level": f.get("level"),
                "learner": f.get("learner", ""),
            }
        )
    for conv in by_session.values():
        conv["leaks"].sort(key=lambda r: r["turn"] or 0)
    return list(by_session.values())


def export(flags: list[dict], folder: Path) -> list[Path]:
    """Writes one JSON file per session into `folder/conversations/`."""
    out = Path(folder) / "conversations"
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for conv in leak_rows(flags):
        if not SESSION_ID.match(conv["session"] or ""):
            continue
        lesson = re.sub(r"[^A-Za-z0-9_-]", "-", conv["lesson"].split("/")[-1]) or "lesson"
        path = out / f"{lesson}--{KIND.replace(' ', '-')}--{conv['session']}.json"
        path.write_text(json.dumps(conv, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        written.append(path)
    return written


def listing(flags: list[dict]) -> str:
    """The flags as text for the command line."""
    if not flags:
        return "No line has been flagged."
    lines = []
    for f in flags:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(f.get("at") or 0))
        what = f"hint {f['level']} of 4" if f.get("level") else (f.get("move") or "line")
        lines += [
            f"{when}  {f.get('lesson', '')}  point {f.get('point') or '-'}  {what}  ({f['session']}, turn {f.get('turn')})",
            f"  learner: {f.get('learner') or '-'}",
            f"  friend:  {f.get('line', '')}",
        ]
    return "\n".join(lines)
