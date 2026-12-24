"""One request to a model or voice service: how long it may take, how often it is tried, and what went wrong.

- `Budget`: one request of the learner has one budget. Every draft, re-ask, wait and retry behind it comes out of
  the same seconds, and one piece of text (a judgement, a line, the check of a line) gets three attempts at most.
- `fetch`: sends a request and tries again after a busy answer or a dropped connection, waiting longer each time,
  plus up to a second at random so that many workers do not come back at once.
- `ModelError`: says which of the known things went wrong (`code`) and holds words for the learner (`words`) that
  never repeat what the service said.
- `Call`: the record of one model call, for the trace.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import random
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

from .config import env_key
from .files import read_json, write_json
from .limits import ANSWER_SECONDS, ATTEMPTS, MAX_MODEL_ANSWER

BACKOFF = 1.5  # seconds before the second attempt; doubled for the third
MAX_WAIT = 30  # seconds: the longest wait a service can ask for
FIRST_SHARE = 0.67  # of the budget one attempt may use, so that a silent service leaves time for another

WORDS = {
    "no_key": "{service} has no key yet. Paste one in Settings.",
    "key_refused": "{service} refused the key. Paste it again in Settings.",
    "no_access": "{service} does not let this key use that model or feature.",
    "no_model": "{service} does not know that model. Check its name in Settings.",
    "quota": "{service} says the account has no quota or credit left.",
    "busy": "{service} is busy or down right now. Try again in a moment.",
    "timeout": "{service} took too long to answer. Try again.",
    "unreachable": "Could not reach {service}. Check the connection and the address in Settings.",
    "bad_address": "{service} cannot be used at that address. Check it in Settings.",
    "bad_request": "{service} did not accept the request.",
    "bad_answer": "{service} sent an answer that could not be used. Try again.",
    "attempts": "{service} did not manage it in {attempts} tries. Try again.",
    "daily_limit": "Today's limit of calls is used up (DUCKLET_MAX_CALLS_PER_DAY).",
    "stopped": "It was stopped.",
    "no_program": "The claude program was not found on this computer. Install Claude Code, or choose another service in Settings.",
    "signed_out": "Claude is not signed in on this computer. Run claude in a terminal and sign in.",
    "usage_limit": "Your Claude plan has reached its usage limit for now. It works again when the limit resets.",
}
# Only the learner can put these right, so the page says them beside the fixed line; the others pass by themselves.
NEEDS_YOU = {"no_key", "key_refused", "no_access", "no_model", "quota", "bad_address", "daily_limit"}
NEEDS_YOU |= {"no_program", "signed_out", "usage_limit"}


class ModelError(RuntimeError):
    """A service could not be reached or gave no usable answer. The message may hold the service's own words, with
    the keys taken out: it is for the command line and the trace. The page gets `words` and `code`."""

    def __init__(
        self, message: str, code: str = "bad_answer", service: str = "", transient: bool = False, status: int = 0
    ) -> None:
        super().__init__(message)
        self.code, self.service, self.transient, self.status = code, service, transient, status
        self.wait = 0.0  # seconds the service asked to be left alone

    @property
    def words(self) -> str:
        said = WORDS.get(self.code, WORDS["bad_answer"])
        text = said.format(service=self.service or "the AI service", attempts=ATTEMPTS)
        return text[:1].upper() + text[1:]


def redact(text: str, *keys: str) -> str:
    """The text without any of the keys, nor the one in the environment."""
    for key in (env_key("GEMINI_API_KEY"), *keys):
        if key:
            text = text.replace(key, "***")
    return text


# --- the budget ---------------------------------------------------------------------------------------------------
class Budget:
    """The time and the attempts of one request of the learner."""

    def __init__(
        self,
        seconds: float = ANSWER_SECONDS,
        attempts: int = ATTEMPTS,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], object] | None = None,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        self.seconds, self.attempts = float(seconds), attempts
        self._clock, self._jitter = clock, jitter
        self._end = clock() + self.seconds
        self._stopped = threading.Event()
        self._sleep = sleep or self._stopped.wait
        self._taken: dict[str, int] = {}
        self._lock = threading.Lock()
        self._closers: list[Callable[[], object]] = []

    def left(self) -> float:
        """Seconds until the whole request must be answered."""
        return max(0.0, self._end - self._clock())

    def check(self) -> None:
        if self._stopped.is_set():
            raise ModelError("the request was stopped", "stopped")
        if self.left() <= 0:
            raise ModelError(f"no answer within {self.seconds:g} s", "timeout", transient=True)

    def take(self, piece: str = "") -> int:
        """Counts one attempt at `piece` and returns its number. Raises when the time or the attempts are used up."""
        self.check()
        with self._lock:
            taken = self._taken.get(piece, 0)
            if taken >= self.attempts:
                raise ModelError(f"{piece or 'the request'}: {taken} attempts were not enough", "attempts")
            self._taken[piece] = taken + 1
            return taken + 1

    def more(self, piece: str = "") -> bool:
        """There is time and an attempt left for `piece`."""
        return not self._stopped.is_set() and self.left() > 0 and self._taken.get(piece, 0) < self.attempts

    def wait(self, seconds: float) -> bool:
        """Waits that long plus up to a second. False, at once, when the time left is too short for it."""
        seconds += self._jitter()
        if seconds >= self.left():
            return False
        self._sleep(seconds)
        return not self._stopped.is_set()

    def attempt_seconds(self, most: float) -> float:
        """How long one attempt may take: never past the end, and never all of the budget."""
        return max(0.05, min(most, self.left(), self.seconds * FIRST_SHARE))

    def piece(self) -> Budget:
        """The same deadline with fresh attempts, for another piece of text of the same request."""
        other = Budget(self.seconds, self.attempts, clock=self._clock, sleep=self._sleep, jitter=self._jitter)
        other._end, other._stopped, other._closers = self._end, self._stopped, self._closers
        return other

    def stop(self) -> None:
        """Ends the request now, from another thread: a wait ends, and a connection that is open is closed."""
        self._stopped.set()
        for close in list(self._closers):
            close()

    @property
    def stopped(self) -> bool:
        return self._stopped.is_set()

    @contextmanager
    def closing(self, close: Callable[[], object]) -> Iterator[None]:
        self._closers.append(close)
        try:
            yield
        finally:
            self._closers.remove(close)


_BUDGET: ContextVar[Budget | None] = ContextVar("budget", default=None)
_LOG: ContextVar[list[dict] | None] = ContextVar("calls", default=None)


@contextmanager
def within(budget: Budget) -> Iterator[Budget]:
    """Every model call made inside uses this budget unless it is given another one."""
    token = _BUDGET.set(budget)
    try:
        yield budget
    finally:
        _BUDGET.reset(token)


def budget_now() -> Budget | None:
    return _BUDGET.get()


@contextmanager
def collecting(into: list[dict]) -> Iterator[list[dict]]:
    """Every model call made inside is added to `into` as a dict (`Call.row`)."""
    token = _LOG.set(into)
    try:
        yield into
    finally:
        _LOG.reset(token)


# --- the record of a call -----------------------------------------------------------------------------------------
@dataclass
class Call:
    """One model call: what for, which model, how long, how many attempts and tokens, how it ended."""

    task: str
    model: str
    service: str
    budget: Budget
    prompt: str = ""  # a hash of the system prompt, so a trace can be tied to the exact words sent
    start: float = field(default_factory=time.time)
    seconds: float = 0.0
    attempts: int = 0
    waits: list[float] = field(default_factory=list)
    input: int = 0
    output: int = 0
    cached: int = 0
    outcome: str = "ok"
    detail: str = ""
    logged: dict | None = None  # this call's row in the trace, once it has ended

    def unusable(self, problem: str) -> None:
        """The call went well, but its answer cannot be used, and why."""
        self.outcome, self.detail = "unusable", problem[:200]
        if self.logged is not None:
            self.logged.update(outcome=self.outcome, detail=self.detail)

    def row(self) -> dict:
        return {
            "task": self.task,
            "model": self.model,
            "service": self.service,
            "prompt": self.prompt,
            "start": round(self.start, 3),
            "seconds": round(self.seconds, 3),
            "attempts": self.attempts,
            "waits": [round(w, 2) for w in self.waits],
            "input": self.input,
            "output": self.output,
            "cached": self.cached,
            "outcome": self.outcome,
            **({"detail": self.detail} if self.detail else {}),
        }


_CALL: ContextVar[Call | None] = ContextVar("call", default=None)


def prompt_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


@contextmanager
def calling(task: str, model: str, service: str, budget: Budget | None = None, system: str = "") -> Iterator[Call]:
    """One model call. `fetch` inside it uses its budget and counts its attempts; the end is recorded, also when
    it fails."""
    budget = budget or _BUDGET.get() or Budget()
    call = Call(task, model, service, budget, prompt_hash(system) if system else "")
    token, held, began = _CALL.set(call), _BUDGET.set(budget), time.monotonic()
    try:
        yield call
    except ModelError as exc:
        call.outcome, call.detail = exc.code, str(exc)[:200]
        raise
    except Exception as exc:
        call.outcome = type(exc).__name__
        raise
    finally:
        _CALL.reset(token)
        _BUDGET.reset(held)
        call.seconds = time.monotonic() - began
        rows = _LOG.get()
        if rows is not None:
            call.logged = call.row()
            rows.append(call.logged)


# --- the cap per day ------------------------------------------------------------------------------------------------
class DailyCap:
    """At most `most` requests to services per day (local time), counted in `usage.json` of the state folder."""

    _lock = threading.Lock()

    def __init__(self, path: Path, most: int) -> None:
        self.path, self.most = Path(path), most

    def take(self) -> None:
        if not self.most:
            return
        today = time.strftime("%Y-%m-%d")
        with self._lock:
            data = read_json(self.path, {})
            used = data.get("calls") if data.get("day") == today else 0
            used = used if isinstance(used, int) else 0
            if used >= self.most:
                raise ModelError(f"{used} calls today, the most allowed is {self.most}", "daily_limit")
            write_json(self.path, {"format": 1, "day": today, "calls": used + 1})


# --- sending ---------------------------------------------------------------------------------------------------------
QUOTA = re.compile(r"insufficient_quota|quota_exceeded|exceeds your quota|per ?day|credit|billing", re.I)
ACCOUNT = re.compile(r"exceeded your current quota", re.I)  # Gemini says this per minute too: worth another try
KEY = re.compile(
    r"api_key_invalid|invalid_api_key|api key not valid|invalid (x-)?api[ -]key|authentication_error", re.I
)
ACCESS = re.compile(r"missing_permissions|permission|service_disabled|accessnotconfigured|not available", re.I)
CREDIT = re.compile(r"credit balance|insufficient credit|out of credits", re.I)
PER_DAY = re.compile(r"per ?day", re.I)
NAMED = re.compile(r'"(?:code|type|status|reason)"\s*:\s*"([^"\\]+)"')  # also in an answer cut in the middle
NO_MONEY = {"insufficient_quota", "quota_exceeded", "billing_error", "billing_hard_limit_reached"}
TOO_FAST = {"rate_limit_exceeded", "rate_limit_error"}
RETRY = re.compile(r'RetryInfo|"retryDelay"')
BUSY = (408, 425, 429, 500, 502, 503, 504, 529)


def reason(status: int, body: str) -> tuple[str, bool]:
    """(code, worth trying again) for an error answer: from the service's own code first, then its words (a limit per
    minute may well mention billing), the status last."""
    codes = {code.lower() for code in NAMED.findall(body)}
    if status in (400, 401, 402, 403, 429) and codes & NO_MONEY:
        return "quota", False
    if status != 429 and KEY.search(body):
        return "key_refused", False
    if status == 400 and CREDIT.search(body):
        return "quota", False
    too_fast = codes & TOO_FAST or ("resource_exhausted" in codes and RETRY.search(body))
    if status == 429 and too_fast:
        return ("quota", False) if PER_DAY.search(body) else ("busy", True)
    if status in (401, 402, 403, 429) and ACCOUNT.search(body):
        return "quota", status == 429
    if status in (401, 402, 403, 429) and QUOTA.search(body):
        return "quota", False
    if status in (401, 403) and ACCESS.search(body):
        return "no_access", False
    if status in BUSY:
        return "busy", True
    return {401: "key_refused", 402: "quota", 403: "no_access", 404: "no_model"}.get(
        status, "bad_request" if 400 <= status < 500 else "unreachable"
    ), False


def _said(body: str) -> str:
    """The service's own sentence in an error answer, whichever of the usual shapes it has."""
    try:
        data: Any = json.loads(body)
    except ValueError:
        return ""
    for _ in range(4):
        if isinstance(data, list):
            data = data[0] if data else ""
        elif isinstance(data, dict):
            data = next((data[k] for k in ("error", "detail", "message", "msg") if data.get(k)), "")
        else:
            break
    return " ".join(data.split()) if isinstance(data, str) else ""


def _refused(exc: urllib.error.HTTPError, service: str, keys: tuple[str, ...]) -> ModelError:
    try:
        body = exc.read(16_384).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - the status is enough
        body = ""
    finally:
        exc.close()
    code, transient = reason(exc.code, body)
    said = redact(_said(body), *keys)[:200]  # the key goes before the cut, so no part of it stays
    note = f": {said}" if said and code != "key_refused" else f" ({code.replace('_', ' ')})"
    asked = exc.headers.get("Retry-After", "") if exc.headers else ""  # seconds; a date is left out
    wait = min(int(asked), MAX_WAIT) if asked.isdecimal() and len(asked) < 10 else 0
    failed = ModelError(f"{service} answered HTTP {exc.code}{note}", code, service, transient, exc.code)
    failed.wait = wait
    return failed


def _dropped(exc: Exception, service: str, seconds: float, budget: Budget) -> ModelError:
    cause = getattr(exc, "reason", exc)
    if budget.stopped:
        return ModelError("the request was stopped", "stopped", service)
    if isinstance(exc, TimeoutError) or isinstance(cause, TimeoutError):
        return ModelError(f"{service} did not answer in {seconds:.0f} s", "timeout", service, True)
    retry = not isinstance(cause, ConnectionRefusedError)  # nothing listens there: it will not a second later
    return ModelError(f"could not reach {service} ({type(cause).__name__})", "unreachable", service, retry)


def _all_there(response: Any) -> None:
    """Raises when the connection ended before the length the service gave: read in pieces, http.client says nothing."""
    missing = getattr(response, "length", None)
    if missing:
        raise http.client.IncompleteRead(b"", missing)


def _whole(response: Any, most: int, service: str, budget: Budget) -> bytes:
    data = bytearray()
    while piece := response.read(65_536):
        data += piece
        if len(data) > most:
            raise ModelError(f"the answer from {service} is too large", "bad_answer", service)
        budget.check()
    _all_there(response)
    return bytes(data)


T = TypeVar("T")


def trying(step: Callable[[float, Budget], T], *, service: str, timeout: float, cap: DailyCap | None = None) -> T:
    """What `step(seconds, budget)` gives. It raises ModelError; a passing failure is tried again while the budget of
    the call lasts, each time after a longer wait."""
    call = _CALL.get() or Call(service, "", service, _BUDGET.get() or Budget())
    budget = call.budget
    while True:
        number = budget.take(call.task)
        if cap:
            cap.take()
        call.attempts += 1
        try:
            return step(budget.attempt_seconds(timeout), budget)
        except ModelError as failed:
            wait = max(BACKOFF * 2 ** (number - 1), failed.wait)
            if not failed.transient or not budget.more(call.task) or not budget.wait(wait):
                raise
        call.waits.append(wait)


def fetch(
    request: urllib.request.Request,
    opener: Callable[..., Any],
    *,
    service: str,
    timeout: float,
    keys: tuple[str, ...] = (),
    cap: DailyCap | None = None,
    most: int = MAX_MODEL_ANSWER,
) -> bytes:
    """The body of the answer. Raises ModelError; a busy service, a timeout and a dropped connection are tried
    again while the budget of the call lasts."""

    def send(seconds: float, budget: Budget) -> bytes:
        try:
            with opener(request, timeout=seconds) as response:
                return _whole(response, most, service, budget)
        except urllib.error.HTTPError as exc:
            raise _refused(exc, service, keys) from exc
        except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
            raise _dropped(exc, service, seconds, budget) from exc

    return trying(send, service=service, timeout=timeout, cap=cap)


def stream(
    request: urllib.request.Request,
    opener: Callable[..., Any],
    *,
    service: str,
    timeout: float,
    keys: tuple[str, ...] = (),
    cap: DailyCap | None = None,
    most: int = MAX_MODEL_ANSWER,
) -> Iterator[bytes]:
    """The body in pieces as they come. Tried again like `fetch`, but only before the first piece: later ones are
    already being played."""
    budget, total = budget_now() or Budget(max(timeout, ANSWER_SECONDS)), 0
    while True:
        number, seconds = budget.take("stream"), budget.attempt_seconds(timeout)
        if cap:
            cap.take()
        try:
            with opener(request, timeout=seconds) as response:
                read = getattr(response, "read1", response.read)
                while piece := read(16_384):
                    total += len(piece)
                    if total > most:
                        raise ModelError(f"the answer from {service} is too large", "bad_answer", service)
                    yield piece
                _all_there(response)
            if not total:
                raise ModelError(f"{service} sent no audio", "bad_answer", service)
            return
        except urllib.error.HTTPError as exc:
            cause: Exception = exc
            failed = _refused(exc, service, keys)
        except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
            cause = exc
            failed = _dropped(exc, service, seconds, budget)
        wait = max(BACKOFF * 2 ** (number - 1), failed.wait)
        if total or not failed.transient or not budget.more("stream") or not budget.wait(wait):
            raise failed from cause
