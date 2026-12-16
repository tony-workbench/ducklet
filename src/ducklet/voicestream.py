"""The friend's voice as it is made: a line handed to `start` is sent to ElevenLabs at once, and the page plays
it from `pieces` while the rest is still coming. ElevenLabs' v4 voice takes one to several seconds for a whole
clip but sends its first piece in about half a second, so the friend starts talking that much sooner.

A line asked for is made once and kept in the audio cache as MP3, so the same line later (a fixed opener, a
repeat) is served from disk. The page gets a ticket for a line in a POST, which needs the page's token; the
GET that plays it carries only the ticket, which is random and lives a few minutes."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

KEEP_S = 600      # a ticket lives this long
MAX_JOBS = 200    # the oldest finished ones go first
WAIT_S = 60       # the longest a player waits for the next piece


class Job:
    def __init__(self):
        self.pieces: list[bytes] = []
        self.done = False
        self.failed = False
        self.born = time.monotonic()
        self.cond = threading.Condition()

    def add(self, piece: bytes) -> None:
        with self.cond:
            self.pieces.append(piece)
            self.cond.notify_all()

    def end(self, failed: bool = False) -> None:
        with self.cond:
            self.done, self.failed = True, failed
            self.cond.notify_all()

    def read(self) -> Iterator[bytes]:
        """Every piece, the ones still to come included, as they arrive."""
        i = 0
        while True:
            with self.cond:
                while i >= len(self.pieces) and not self.done:
                    if not self.cond.wait(WAIT_S):
                        return
                if i >= len(self.pieces):
                    return
                piece = self.pieces[i]
            i += 1
            yield piece

    def whole(self) -> bytes:
        return b"".join(self.read())


class Voices:
    def __init__(self, cache_dir: Path):
        self.cache_dir = Path(cache_dir)
        self.jobs: dict[str, Job] = {}
        self.by_name: dict[str, str] = {}
        self.lock = threading.Lock()

    def _cache(self, name: str) -> Path:
        return self.cache_dir / (hashlib.sha256(name.encode()).hexdigest()[:32] + ".mp3")

    def start(self, name: str, make: Callable[[], Iterable[bytes]]) -> str:
        """A ticket for the clip `name`; `make()` yields its pieces and runs at most once while the ticket lives."""
        with self.lock:
            self._tidy()
            known = self.by_name.get(name)
            if known in self.jobs and not self.jobs[known].failed:
                return known
            ticket = secrets.token_urlsafe(18)
            job = self.jobs[ticket] = Job()
            self.by_name[name] = ticket
        cache = self._cache(name)
        if cache.is_file():
            job.add(cache.read_bytes())
            job.end()
            return ticket

        def run():
            try:
                for piece in make():
                    job.add(piece)
            except Exception:  # noqa: BLE001 - the player ends early; the page carries on without the voice
                job.end(failed=True)
                return
            try:
                cache.parent.mkdir(parents=True, exist_ok=True)
                tmp = cache.with_name(f"{cache.name}.{threading.get_ident()}.tmp")
                tmp.write_bytes(b"".join(job.pieces))
                tmp.replace(cache)
            except OSError:
                pass  # played, just not kept
            finally:
                job.end()

        threading.Thread(target=run, daemon=True).start()
        return ticket

    def get(self, ticket: str) -> Job | None:
        with self.lock:
            return self.jobs.get(ticket)

    def _tidy(self) -> None:
        now = time.monotonic()
        for t, job in list(self.jobs.items()):
            if job.done and now - job.born > KEEP_S:
                del self.jobs[t]
        while len(self.jobs) > MAX_JOBS:
            oldest = min((t for t, j in self.jobs.items() if j.done), key=lambda t: self.jobs[t].born, default=None)
            if oldest is None:
                break
            del self.jobs[oldest]
        self.by_name = {n: t for n, t in self.by_name.items() if t in self.jobs}
