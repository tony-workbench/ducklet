"""A line written by a model until it may be said, the same way everywhere: write, check, write again with the reason.

All drafts of one line are one piece of text: together with re-asks and dropped connections they take the attempts of
one `Budget`, and every check of a draft shares its deadline. A call that failed ends the drafting and is recorded with
its code, so a fixed line said because the service was down can be told from one said because every draft was refused.
A calculation in a draft that is wrong (sums.py) is refused with the right result, before any other check.
Only a failed call and an answer that cannot be used are handled here: a mistake in the program is raised.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from . import sums
from .calls import Budget, ModelError, budget_now, within
from .limits import ATTEMPTS
from .state import Held

FAILED = "The friend could not think of a line."
UNCHECKED = "The line could not be checked, so it was not said."


@dataclass(frozen=True)
class Drafted:
    text: str  # "" when no draft may be said
    held: list[Held] = field(default_factory=list)


def text_field(key: str) -> Callable[[dict], str]:
    """A check for `ask_json`: the answer has words under `key`."""

    def check(data: dict) -> str:
        value = data.get(key)
        return "" if isinstance(value, str) and value.strip() else f'"{key}" must hold the line as text'

    return check


def failure(exc: Exception, draft: str = "") -> Held:
    """What is kept of a call that failed: its code and the service, never the words of an upstream error."""
    return {
        "kind": "error",
        "reason": UNCHECKED if draft else FAILED,
        "detail": type(exc).__name__,
        "code": exc.code if isinstance(exc, ModelError) else "bad_answer",
        "service": exc.service if isinstance(exc, ModelError) else "",
        "draft": draft,
    }


def draft_until_ok(
    write: Callable[[str], str], refuse: Callable[[str], Held | None], redo: Callable[[Held], str]
) -> Drafted:
    """`write` gets the reason the last draft was refused ("" the first time); `refuse` says why a draft may not be
    said, or None; `redo` puts a refusal into words for the model."""
    budget = budget_now() or Budget()
    piece = budget.piece()
    held: list[Held] = []
    reason = ""
    for _ in range(ATTEMPTS):
        text = ""
        try:
            with within(piece):
                text = write(reason)
            with within(budget.piece()):
                miscounted = sums.wrong_text(text)
                refusal: Held | None = {"kind": "sum", "reason": miscounted} if miscounted else refuse(text)
        except (ModelError, ValueError) as exc:
            if isinstance(exc, ModelError) and exc.code == "attempts" and held:
                break  # the drafts were refused; no call failed
            return Drafted("", [*held, failure(exc, text)])
        if refusal is None:
            return Drafted(text, held)
        held.append({**refusal, "draft": text})
        if refusal.get("kind") == "unchecked":
            break  # no check here reads this language: writing it again would not help
        reason = miscounted or redo(refusal)
    return Drafted("", held)
