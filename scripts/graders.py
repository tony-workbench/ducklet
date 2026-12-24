"""The graders' questions, and two ways to have them answered: one by one, or as one batch.

A batch (Gemini's own service only) costs less and may take hours; its name is kept with the run, so a script that is
stopped while it waits asks for the same batch again and never sends it twice. A batch that failed or expired is
forgotten, so the same command sends a new one.
"""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import evalkit
from evalkit import Bench, Progress, Service, SetupError, StopRun

from ducklet.llm import Model, answer_text, parse_json
from ducklet.pool import open_url
from ducklet.providers import GEMINI


class BatchEnded(StopRun):
    """The batch is over and has no answers. Asking for it again is of no use."""


YES_NO = {"true": True, "false": False}


@dataclass(frozen=True)
class Ask:
    id: str
    system: str
    user: str
    max_tokens: int = 1000


@dataclass(frozen=True)
class Reply:
    data: dict[str, Any] | None
    error: str = ""  # why there is no data


def flag(value: object) -> bool | None:
    """A yes or no as models write them; anything else is no answer."""
    return YES_NO.get(str(value).strip().lower())


def reason(reply: Reply, size: int = 200) -> str:
    return " ".join(str((reply.data or {}).get("why") or "").split())[:size]


def one_by_one(bench: Bench, asks: Sequence[Ask], task: str = "grade") -> dict[str, Reply]:
    out = {}
    for ask in asks:
        call = lambda m, a=ask: m.ask_json(task, a.system, a.user, max_tokens=a.max_tokens)  # noqa: E731
        tried = bench.attempt(call, ["grader"], good=lambda v: isinstance(v, dict))
        out[ask.id] = Reply(tried.value if not tried.error else None, tried.error)
    return out


class GeminiBatch:
    """Gemini's batchGenerateContent, with the requests in the call itself."""

    WAITING = ("PENDING", "RUNNING", "QUEUED")

    def __init__(self, key: str, model: Model, opener: Callable[..., Any] | None = None) -> None:
        self.key, self.model = key, model
        self.open = opener or open_url

    def _call(self, path: str, body: Mapping[str, Any] | None = None) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{GEMINI}/v1beta/{path}",
            data=json.dumps(body).encode() if body is not None else None,
            headers={"x-goog-api-key": self.key, "content-type": "application/json"},
        )
        try:
            with self.open(request, timeout=120) as answer:
                return json.loads(answer.read())
        except urllib.error.HTTPError as exc:
            exc.close()
            if body is None and exc.code == 404:
                raise BatchEnded("the service no longer knows the batch") from exc
            raise StopRun(f"the batch service answered HTTP {exc.code}") from exc
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise StopRun("the batch service could not be reached") from exc

    def submit(self, name: str, asks: Sequence[Ask]) -> str:
        requests = [
            {"request": self.model.body(a.system, a.user, True, a.max_tokens), "metadata": {"key": a.id}} for a in asks
        ]
        body = {"batch": {"display_name": name, "input_config": {"requests": {"requests": requests}}}}
        return str(self._call(f"models/{self.model.name}:batchGenerateContent", body)["name"])

    def result(self, batch: str) -> dict[str, Reply] | None:
        """The answers by id, or None while the batch is still being worked on."""
        job = self._call(batch)
        state = str((job.get("metadata") or {}).get("state", ""))
        if not job.get("done") and (not state or state.endswith(self.WAITING)):
            return None
        rows = (job.get("response") or {}).get("inlinedResponses") or {}
        rows = rows.get("inlinedResponses", []) if isinstance(rows, dict) else rows
        if not rows:
            raise BatchEnded(f"the batch ended without answers ({state or 'no state'})")
        return {str((row.get("metadata") or {}).get("key", "")): self._reply(row) for row in rows}

    @staticmethod
    def _reply(row: Mapping[str, Any]) -> Reply:
        if "response" not in row:
            return Reply(None, "busy")
        try:
            return Reply(parse_json(answer_text(row["response"])))
        except Exception:  # noqa: BLE001 - whatever is wrong with it, there is no answer to read
            return Reply(None, "bad_answer")


def as_batch(
    service: Service,
    bench: Bench,
    asks: Sequence[Ask],
    progress: Progress,
    *,
    batch: GeminiBatch | None = None,
    every: float = 30,
) -> dict[str, Reply]:
    model = bench.models["grader"]
    if service.settings.llm != "gemini" or not isinstance(model, Model):
        raise SetupError("--batch works with Gemini's own service only.")
    batch = batch or GeminiBatch(service.settings.gemini_key(), model)
    label = f"batch {evalkit.digest([ask.id for ask in asks])}"
    name = progress.notes.get(label)
    if not name:
        bench.meter.take_all(model.name, len(asks))  # every request in it counts, before it is sent
        name = batch.submit(progress.run, asks)
        progress.note(label, name)
    try:
        while (replies := batch.result(name)) is None:
            evalkit.say(f"waiting for {name} ({len(asks)} questions)")
            time.sleep(every)
    except BatchEnded:
        progress.note(label, "")
        raise
    if any(reply.error in evalkit.PASSING for reply in replies.values()):
        progress.note(label, "")  # what got no answer is asked for again by the next start, in a batch of its own
    return {ask.id: replies.get(ask.id, Reply(None, "bad_answer")) for ask in asks}
