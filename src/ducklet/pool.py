"""Connections to the services, kept open between requests, so that a friend's answer does not start with a new
handshake every time. At most `KEEP` idle ones per address, each for `IDLE` seconds; a connection that was
dropped meanwhile is replaced at once. `DUCKLET_KEEP_ALIVE=0` turns it off.

`open_url` is used like `urllib.request.urlopen`: it raises HTTPError for every answer that is not 2xx, a redirect
included, because following one would carry the key to another host. Behind a proxy urllib does the work.

shortcut: HTTP/1.1. The standard library has no HTTP/2, and one learner never needs more than a few connections.
"""

from __future__ import annotations

import http.client
import os
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .calls import budget_now
from .config import keep_alive

KEEP = 3
IDLE = 50.0
Address = tuple[str, str, int]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class Pool:
    def __init__(self, keep: int = KEEP, idle: float = IDLE) -> None:
        self.keep, self.idle = keep, idle
        self._free: dict[Address, list[tuple[float, http.client.HTTPConnection]]] = {}
        self._lock = threading.Lock()
        self._tls: ssl.SSLContext | None = None
        self.opened = 0  # connections made so far

    def _new(self, address: Address, timeout: float) -> http.client.HTTPConnection:
        scheme, host, port = address
        if scheme == "https":
            self._tls = self._tls or ssl.create_default_context()
            made: http.client.HTTPConnection = http.client.HTTPSConnection(
                host, port, timeout=timeout, context=self._tls
            )
        else:
            made = http.client.HTTPConnection(host, port, timeout=timeout)
        made.connect()
        self.opened += 1
        return made

    def take(self, address: Address, timeout: float) -> tuple[http.client.HTTPConnection, bool]:
        """A connection, and whether it was used before."""
        with self._lock:
            waiting = self._free.get(address, [])
            while waiting:
                since, conn = waiting.pop()
                if time.monotonic() - since < self.idle and conn.sock is not None:
                    conn.sock.settimeout(timeout)
                    return conn, True
                conn.close()
        return self._new(address, timeout), False

    def give(self, address: Address, conn: http.client.HTTPConnection) -> None:
        with self._lock:
            waiting = self._free.setdefault(address, [])
            if len(waiting) < self.keep and keep_alive():
                waiting.append((time.monotonic(), conn))
                return
        conn.close()

    def warm(self, url: str) -> None:
        """Opens connections ahead of time, in the background, until `keep` are free: a turn asks for several things
        at once. A failure is left for the real request to meet."""
        address = address_of(url)
        with self._lock:
            now = time.monotonic()
            ready = sum(now - since < self.idle for since, _ in self._free.get(address, []))
        if not keep_alive() or _proxied(url):
            return

        def run() -> None:
            try:
                self.give(address, self._new(address, 10))
            except (OSError, http.client.HTTPException):
                pass  # the request itself will say what is wrong

        for _ in range(self.keep - ready):
            threading.Thread(target=run, daemon=True).start()

    def close(self) -> None:
        with self._lock:
            for waiting in self._free.values():
                for _, conn in waiting:
                    conn.close()
            self._free.clear()


POOL = Pool()


def address_of(url: str) -> Address:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme, parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)


def _proxied(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme in urllib.request.getproxies() and not urllib.request.proxy_bypass(parts.hostname or "")


def _abort(conn: http.client.HTTPConnection) -> None:
    """Ends a read that another thread is waiting in."""
    sock = conn.sock
    if sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # already closed
        if os.name == "nt":  # there a shutdown does not wake the other thread, only closing the socket itself does
            handle = sock.detach()  # sock.close() would wait for the answer that reads from it
            if handle != -1:
                socket.close(handle)


class Answer:
    """An open answer. Read to its end, its connection goes back to the pool; otherwise it is closed."""

    def __init__(
        self, pool: Pool, address: Address, conn: http.client.HTTPConnection, raw: http.client.HTTPResponse
    ) -> None:
        self.pool, self.address, self.conn, self.raw = pool, address, conn, raw
        self.status, self.headers = raw.status, raw.headers
        budget = budget_now()
        self._closing = budget.closing(lambda: _abort(conn)) if budget else None
        if self._closing:
            self._closing.__enter__()

    @property
    def length(self) -> int | None:
        """Bytes still to come, when the service said how many there are."""
        return self.raw.length

    def read(self, n: int = -1) -> bytes:
        return self.raw.read(None if n < 0 else n)

    def read1(self, n: int = -1) -> bytes:
        return self.raw.read1(n)

    def close(self) -> None:
        if self._closing:
            self._closing.__exit__(None, None, None)
            self._closing = None
        if self.raw.isclosed() and not self.raw.will_close and not self.length:  # a cut answer is a dead connection
            self.pool.give(self.address, self.conn)
        else:
            self.raw.close()
            self.conn.close()

    def __enter__(self) -> Answer:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def _send(conn: http.client.HTTPConnection, request: urllib.request.Request) -> http.client.HTTPResponse:
    """Sends the request and waits for the first line of the answer. `Budget.stop` ends the wait."""
    parts = urllib.parse.urlsplit(request.full_url)
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    data = request.data if isinstance(request.data, bytes) else None
    budget = budget_now()

    def go() -> http.client.HTTPResponse:
        conn.request(request.get_method(), path, body=data, headers=dict(request.header_items()))
        return conn.getresponse()

    if budget is None:
        return go()
    with budget.closing(lambda: _abort(conn)):
        return go()


def open_url(request: urllib.request.Request, timeout: float, pool: Pool | None = None) -> Any:
    pool = pool or POOL
    if _proxied(request.full_url):
        return urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout)
    address = address_of(request.full_url)
    conn, used = pool.take(address, timeout)
    try:
        raw = _send(conn, request)
    except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError):
        conn.close()
        budget = budget_now()
        if not used or (budget and budget.stopped):
            raise
        conn = pool._new(address, timeout)  # it was closed at the other end while idle: once more on a new one
        try:
            raw = _send(conn, request)
        except BaseException:
            conn.close()
            raise
    except BaseException:
        conn.close()
        raise
    answer = Answer(pool, address, conn, raw)
    if not 200 <= raw.status < 300:
        raise urllib.error.HTTPError(request.full_url, raw.status, raw.reason, raw.headers, answer)  # type: ignore[arg-type]
    return answer
