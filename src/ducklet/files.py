"""How Ducklet's own files are read and written, so that nothing the learner made is lost.

- A file is written whole: to a temporary file beside it, then put in its place. A full disk or a process killed
  halfway leaves the old file as it was.
- A file that is missing is empty. A file that is there but cannot be understood is set aside as
  `<name>.damaged-<time>` and reported, never written over. A file that cannot be opened stops the request.
- The state folder is for its owner only (0700), and so is every file in it (0600). Windows has no such modes: there the
  permissions of the folder decide.
- Windows refuses to open a file that is being replaced, and to replace one that is open. Threads take turns (`PLACING`);
  for another program, such as a virus scanner, the step is tried again for under a second (`BUSY_WAITS`).
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, TypeVar

from .log import error

DAMAGED = ".damaged-"
# Held while a file is read or put in place, and while a damaged one is looked at again and moved, so a good file that
# was just written is never set aside. shortcut: threads of one process only; two Ducklets on one state folder need a file lock.
PLACING = threading.RLock()
BUSY_WAITS = (0.01, 0.02, 0.05, 0.1, 0.2, 0.4) if os.name == "nt" else ()  # elsewhere a refusal is final
T = TypeVar("T")


class StorageError(RuntimeError):
    """A file of the state folder cannot be read or written. `code` is `storage` or `newer_format`."""

    words = "Ducklet could not read or write its own files. Nothing was changed. Check the disk, then try again."

    def __init__(self, message: str, code: str = "storage") -> None:
        super().__init__(message)
        self.code = code
        if code == "newer_format":
            self.words = "This was saved by a newer version of Ducklet. Update Ducklet to open it."


def private_dir(folder: Path) -> Path:
    """Makes the folder and any missing parent, readable by their owner only. A folder already there is kept."""
    folder = Path(folder)
    missing = []
    at = folder
    while not at.exists():
        missing.append(at)
        at = at.parent
    for made in reversed(missing):
        made.mkdir(mode=0o700, exist_ok=True)
    return folder


def _patiently(step: Callable[[], T]) -> T:
    """Does one step on a file, again after a short wait while another program is in the way. It fails as it would have."""
    for wait in BUSY_WAITS:
        try:
            return step()
        except PermissionError:
            time.sleep(wait)
    return step()


def read_text(path: Path) -> str:
    """The text of a file that may be replaced at this moment: the old one or the new one, whole."""
    return _bytes(path).decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


def _bytes(path: Path) -> bytes:
    with PLACING:
        return _patiently(path.read_bytes)


def write_bytes(path: Path, data: bytes) -> None:
    """The whole file or nothing. Raises StorageError when the disk refuses; then the old file is as it was."""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp")
    try:
        private_dir(path.parent)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        with PLACING:
            _patiently(lambda: os.replace(tmp, path))
    except OSError as exc:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass  # nothing more can be done on this disk
        raise StorageError(f"{path.name} could not be written") from exc


def write_json(path: Path, data: object) -> None:
    """The data as JSON. Half a character (a lone surrogate, which a model can send) is written as "?"."""
    write_bytes(path, (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8", "replace"))


def set_aside(path: Path, exc: BaseException | None = None) -> Path:
    """Moves a file that cannot be understood out of the way, under a name that says so, and reports it."""
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    kept, n = path.with_name(f"{path.name}{DAMAGED}{stamp}"), 1
    while kept.exists():
        kept, n = path.with_name(f"{path.name}{DAMAGED}{stamp}-{n}"), n + 1
    try:
        _patiently(lambda: os.replace(path, kept))
    except OSError as failed:
        raise StorageError(f"{path.name} is damaged and could not be set aside") from failed
    error("damaged_file", exc, file=path.name, kept=kept.name)
    return kept


def _parsed(path: Path, kinds: type | tuple[type, ...], newest: int, usable: Callable[[Any], bool] | None) -> Any:
    """The file's data. FileNotFoundError when there is none, ValueError or RecursionError when it is damaged."""
    try:
        raw = _bytes(path)
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise StorageError(f"{path.name} could not be read") from exc
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, kinds):
        raise ValueError("another kind of data")
    form = data.get("format", 1) if isinstance(data, dict) else 1
    if isinstance(form, int) and form > newest:
        raise StorageError(f"{path.name} has format {form}, newer than {newest}", "newer_format")
    if usable and not usable(data):
        raise ValueError("something every such file has is missing")
    return data


def read_json(
    path: Path,
    default: Any,
    kinds: type | tuple[type, ...] = dict,
    newest: int = 1,
    usable: Callable[[Any], bool] | None = None,
) -> Any:
    """The file's data, or `default` when there is no file. A damaged file, or one that is not `usable`, is set aside
    first; data of a newer `format` than `newest`, or a file that cannot be opened, raises StorageError and is left
    alone."""
    path = Path(path)
    try:
        return _parsed(path, kinds, newest, usable)
    except FileNotFoundError:
        return default
    except (ValueError, RecursionError):
        pass
    with PLACING:  # look again: a good file may have been put there since
        try:
            return _parsed(path, kinds, newest, usable)
        except FileNotFoundError:
            return default
        except (ValueError, RecursionError) as exc:
            set_aside(path, exc)
            return default


def damaged(folder: Path, inside: Iterable[str] = ("", "sessions", "code")) -> list[str]:
    """The files that were set aside, so the page and the command line can name them."""
    found = []
    for name in inside:
        found += [str(p.relative_to(folder)) for p in (Path(folder) / name).glob(f"*{DAMAGED}*")]
    return sorted(found)
