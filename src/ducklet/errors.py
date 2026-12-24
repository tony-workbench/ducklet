"""An error as the page gets it: `{"error": "<words for the learner>", "code": "<machine name>"}` with a status. The
words never hold a service's own text, a file name or the name of an exception; the code is what a program reads."""

from __future__ import annotations

from typing import Any

from .calls import NEEDS_YOU, ModelError

Answer = tuple[int, Any]

BY_STATUS = {
    400: "bad_request",
    401: "locked",
    403: "wrong_host",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "too_long",
    422: "unusable",
    502: "bad_answer",
    503: "unavailable",
}


def fail(status: int, words: str, code: str = "") -> Answer:
    return status, {"error": words, "code": code or BY_STATUS.get(status, "internal")}


def with_code(status: int, body: Any) -> Any:
    """An error body with a code in it: a handler may leave the usual one for its status out."""
    if status >= 400 and isinstance(body, dict) and "code" not in body:
        return {"error": "Something went wrong. Try again.", **body, "code": BY_STATUS.get(status, "internal")}
    return body


def from_model(exc: ModelError, words: str = "") -> Answer:
    """A service that did not answer: its code, and `words` when the learner needs others than the usual ones."""
    status = {
        "no_key": 409,
        "no_program": 409,
        "signed_out": 409,
        "usage_limit": 429,
        "daily_limit": 429,
        "timeout": 504,
        "busy": 503,
    }.get(exc.code, 502)
    return fail(status, words or exc.words, exc.code)


def trouble(exc: ModelError) -> str:
    """The words for a failure that only the learner can put right, or "" for one that passes by itself."""
    return exc.words if exc.code in NEEDS_YOU else ""


def not_found() -> Answer:
    return fail(404, "Not found.")
