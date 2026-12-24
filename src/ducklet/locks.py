"""One lock per thing (a session, an attempt): two requests about the same one wait for each other, others do not.
A lock is forgotten when nobody holds or waits for it."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager


class Locks:
    def __init__(self) -> None:
        self._all: dict[str, tuple[threading.Lock, int]] = {}
        self._guard = threading.Lock()

    @contextmanager
    def hold(self, key: str) -> Iterator[None]:
        with self._guard:
            lock, users = self._all.get(key, (threading.Lock(), 0))
            self._all[key] = (lock, users + 1)
        try:
            with lock:
                yield
        finally:
            with self._guard:
                lock, users = self._all[key]
                if users == 1:
                    del self._all[key]
                else:
                    self._all[key] = (lock, users - 1)

    def __len__(self) -> int:
        return len(self._all)
