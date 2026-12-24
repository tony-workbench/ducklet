"""The last check before the friend says anything, the same for every line: a model's question, a teaching line, help
with a program or a plan, and the fixed lines too.

Each kind of line has its own, stricter checks first (guard.py, writing.py). This one holds what is true for all of
them: something is said, it is short enough to be spoken, a calculation in it is right, it holds no line or expression of a solution the learner has
not written, and it does not recite a point the learner has not explained. `may_say` puts a safe question in the place
of a line that fails, so the friend always answers.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from .signals import spoken_words
from .sums import wrong_text

LONGEST = 90  # words: nothing the friend says is longer
SAME = 0.8  # share of a point's words in a line that makes it the point's own sentence
SAFE = "Let's slow down for a second. What do you think happens first, and why?"
SAFE_ZH = (
    "\u6211\u4eec\u6162\u4e00\u70b9\u3002\u4f60\u89c9\u5f97\u5148\u53d1\u751f\u4ec0\u4e48\uff0c\u4e3a\u4ec0\u4e48\uff1f"
)


@dataclass(frozen=True)
class Secrets:
    """What a line may not give away here. `known` is what the learner can already see or wrote themselves: their own
    code, the problem, the tests."""

    solution: str = ""
    known: str = ""
    points: tuple[str, ...] = field(default_factory=tuple)  # the sentences of the points not explained yet


def flat(text: str) -> str:
    return re.sub(r"\s+", "", text)


def expressions(solution: str) -> list[str]:
    """The solution's expressions with an operator in them, without spaces (`n%10`, `n//=10`, `total+=n%10`): none
    of them may be said, at any level. A twin example on other values (`1234 % 10`) is not one of them."""
    out = set()
    for line in solution.splitlines():
        code = line.split("#")[0].strip().rstrip(":")
        if code.startswith(("def ", "class ")):
            continue
        code = re.sub(r"^(return|while|if|elif|for .+? in|print)\s*\(?", "", code)
        for part in [code] + re.split(r"(?:\+=|-=|\*=|/=|//=|%=|(?<![=!<>])=(?!=))", code):
            key = flat(part).strip("()")
            if len(key) >= 3 and re.search(r"[A-Za-z_]", key) and re.search(r"[-+*/%<>=!\[(.]", key):
                out.add(key)
    return sorted(out, key=len, reverse=True)


def gives_solution(text: str, solution: str, known: str = "") -> str:
    """Why a line hands over a piece of the solution, or "". What the learner already has (`known`) may be said."""
    said, theirs = flat(text), flat(known)
    for line in solution.splitlines():
        key = flat(line)
        if key in theirs:
            continue
        # a short line counts when it is code, such as count=0; a lone keyword line such as else: does not
        if (len(key) >= 8 or len(key) >= 4 and re.search(r"[=(\[]", key)) and key in said:
            return "it gave away a line of the solution"
    if any(key in said and key not in theirs for key in expressions(solution)):
        return "it gave away a part of the solution"
    return ""


def recites(text: str, statement: str) -> bool:
    """The line is the point's own sentence, or nearly."""
    said, point = set(re.findall(r"[a-z0-9']+", text.lower())), re.findall(r"[a-z0-9']+", statement.lower())
    return len(point) >= 6 and sum(w in said for w in point) / len(point) >= SAME


def recited(text: str, statements: Iterable[str]) -> bool:
    return any(recites(text, statement) for statement in statements)


def final_check(text: str, secrets: Secrets) -> str:
    """Why this line may not be said, or "" when it may."""
    if not text.strip():
        return "it was empty"
    if spoken_words(text) > LONGEST:
        return "it was too long"
    if "```" in text:
        return "it contained code"
    miscounted = wrong_text(text)
    if miscounted:
        return miscounted
    if secrets.solution:
        problem = gives_solution(text, secrets.solution, secrets.known)
        if problem:
            return problem
    if recited(text, secrets.points):
        return "it recited the lesson's sentence"
    return ""


def may_say(text: str, secrets: Secrets, chinese: bool = False) -> str:
    """The line itself when it passes the last check, else a question that gives nothing away."""
    return text if not final_check(text, secrets) else (SAFE_ZH if chinese else SAFE)
