"""Clearing up what Ducklet keeps on this computer.

`DUCKLET_KEEP_DAYS` removes spoken lines, traces and review audio older than that many days, each time the app
starts and with `ducklet clean`. Sessions, cards, attempts and settings are never removed by age: they are the
learner's progress. `ducklet delete-all` removes everything.

Only files with the names Ducklet gives its own are ever removed. Another file, and the folder it is in, stays and is
named: the state folder may be one that was there before.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from .config import FRIENDS, Settings
from .log import warn

ID = r"[0-9a-f]{12}"
OWN = {  # folder in the state folder ("" is the state folder itself) -> the names of Ducklet's files in it
    "": r"(cards|settings|ai|voice_settings|partners|elevenlabs_voices|narrator_voice|usage)\.json"
    r"|feedback\.jsonl|secret\.key|secret\.\d+\.[0-9a-f]{8}\.tmp|review-.+\.mp3",
    "sessions": rf"s-{ID}\.json",
    "code": rf"c-{ID}\.json",
    "audio": r"[0-9a-f]{32}\.(wav|mp3)",
    "traces": rf"([sc]-{ID}|server)\.jsonl",
    "voice-previews": rf"({'|'.join(FRIENDS)})\.mp3",
}
LEFTOVER = r"(\.damaged-\d{8}-\d{6}(-\d+)?|\.\d+\.[0-9a-f]{8}\.tmp)?"  # what files.py adds to a name
LESSON = r".+\.md|.+\.rubric\.json|path\.json"  # in the learner's own lesson sets
BY_AGE = ("audio", "traces")


@dataclass(frozen=True)
class Place:
    """A file, or a folder with the files in it that are Ducklet's (`own`) and those that are not (`foreign`)."""

    path: Path
    own: list[Path]
    foreign: list[Path]


def _is_own(path: Path, names: str) -> bool:
    return (path.is_file() or path.is_symlink()) and bool(re.fullmatch(f"({names}){LEFTOVER}", path.name))


def _folder(path: Path, names: str) -> Place:
    if path.is_symlink():  # the link is removed, not followed
        return Place(path, [path], [])
    inside = sorted(path.iterdir())
    own = [p for p in inside if _is_own(p, names)]
    return Place(path, own, [p for p in inside if p not in own])


def _state_places(state: Path) -> Iterator[Place]:
    for path in sorted(state.iterdir()) if state.is_dir() else []:
        if path.name in OWN and path.is_dir():
            yield _folder(path, OWN[path.name])
        elif _is_own(path, OWN[""]):
            yield Place(path, [path], [])
        else:
            yield Place(path, [], [path])


def _every_place(settings: Settings) -> list[Place]:
    lessons = Path(settings.lessons_dir)
    mine = sorted(p for pattern in ("mine", "mine-*") for p in lessons.glob(pattern))
    sets = [_folder(p, LESSON) if p.is_dir() or p.is_symlink() else Place(p, [], [p]) for p in mine]
    return [*_state_places(Path(settings.state_dir)), *sets]


def places(settings: Settings) -> list[Place]:
    """Everything the learner made or Ducklet kept: its files in the state folder and the learner's own lessons."""
    return [p for p in _every_place(settings) if p.own or not p.foreign]


def not_ours(settings: Settings, folders: Iterable[str] | None = None) -> list[Path]:
    """The files and folders that are not Ducklet's, which stay; only those in `folders` of the state when given."""
    if folders is None:
        return [path for place in _every_place(settings) for path in place.foreign]
    state = Path(settings.state_dir)
    return [p for name in folders if (state / name).is_dir() for p in _folder(state / name, OWN[name]).foreign]


def only_ours(state: Path) -> bool:
    """Nothing in the state folder is anyone else's. The file the Finder leaves in every folder does not count."""
    return not any(p.name != ".DS_Store" for place in _state_places(Path(state)) for p in place.foreign)


def old_files(settings: Settings, days: int, now: float | None = None) -> list[Path]:
    """The recorded voices, traces and review audio last written more than `days` days ago."""
    limit = (time.time() if now is None else now) - days * 86400
    state = Path(settings.state_dir)
    found = [p for name in BY_AGE if (state / name).is_dir() for p in _folder(state / name, OWN[name]).own]
    found += state.glob("review-*.mp3")
    return sorted(p for p in found if p.is_file() and not p.is_symlink() and p.stat().st_mtime < limit)


def size(files: Iterable[Path]) -> int:
    return sum(p.stat().st_size for p in files if p.is_file() and not p.is_symlink())


def remove(files: Iterable[Path]) -> list[Path]:
    """Removes files. Returns the ones that could not be removed. A link is removed, not followed."""
    left = []
    for path in files:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            warn("storage", exc, task="clean")
            left.append(path)
    return left


def clean_at_start(settings: Settings) -> int:
    """What `DUCKLET_KEEP_DAYS` asks for. Returns how many files were removed."""
    if not settings.keep_days:
        return 0
    old = old_files(settings, settings.keep_days)
    return len(old) - len(remove(old))


def delete_all(settings: Settings) -> list[Path]:
    """Removes Ducklet's files in every place, then each folder that is empty by then, the state folder too. Returns
    what could not be removed."""
    found = places(settings)
    left = remove(path for place in found for path in place.own)
    for folder in [*(place.path for place in found), Path(settings.state_dir)]:
        if folder.is_dir() and not folder.is_symlink() and not any(folder.iterdir()):
            try:
                folder.rmdir()
            except OSError as exc:
                warn("storage", exc, task="clean")
                left.append(folder)
    return left
