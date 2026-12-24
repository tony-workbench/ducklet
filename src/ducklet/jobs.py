"""Slow requests done in the background: the page gets a job at once and asks for the answer until it is there.

A few worker threads take jobs from a queue that holds a limited number; a full queue is an answer of its own
(`Busy`), so a page that keeps pressing cannot pile up work. A finished job keeps its answer for `KEEP_S` seconds,
and gives it as often as it is asked for, so an answer lost on the way can be fetched again.
"""

from __future__ import annotations

import queue
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

WORKERS = 8
WAITING = 32
KEEP_S = 600.0

Outcome = tuple[int, Any]


class Busy(RuntimeError):
    """The queue is full."""


@dataclass
class Job:
    work: Callable[[], Outcome]
    id: str = field(default_factory=lambda: secrets.token_urlsafe(18))
    outcome: Outcome | None = None
    ended: float = 0.0


class Jobs:
    def __init__(self, workers: int = WORKERS, waiting: int = WAITING, keep: float = KEEP_S) -> None:
        self.workers, self.keep = workers, keep
        self._queue: queue.Queue[Job] = queue.Queue(waiting)
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._running = 0

    def start(self, work: Callable[[], Outcome]) -> str:
        """The job's id. `work` must not raise: it returns (status, body) also for a failure."""
        job = Job(work)
        with self._lock:
            now = time.monotonic()
            self._jobs = {k: j for k, j in self._jobs.items() if j.outcome is None or now - j.ended < self.keep}
            try:
                self._queue.put_nowait(job)
            except queue.Full as exc:
                raise Busy("too many requests are waiting") from exc
            self._jobs[job.id] = job
            if self._running < self.workers:  # threads are made when they are first needed
                self._running += 1
                threading.Thread(target=self._work, daemon=True, name=f"job-{self._running}").start()
        return job.id

    def _work(self) -> None:
        while True:
            job = self._queue.get()
            outcome = job.work()
            job.ended = time.monotonic()  # first: a job with an outcome and no end looks long forgotten
            job.outcome = outcome

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)
