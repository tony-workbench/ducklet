"""The calculations in a line of the friend, worked out by code before the learner reads it.

A model writes "29 // 4 gives 6" now and then, and in an app that teaches programming that is worse than no example.
`wrong_text` reads what stands in the line as a calculation with its result, in signs or in plain words, and works it out.
`wrong_value` holds "n is 47" against the values a real run of the learner's program gave (follow.py).

What cannot be read for certain is let through: a question, a mistake that is only quoted, a sum inside a longer one. No
text is run as a program: a calculation is numbers with signs between them, and each step has a limit on its size.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from collections.abc import Callable, Mapping, Sequence

LONGEST = 2_000  # characters of a line that are read
LARGEST = 10**12

# --- working out --------------------------------------------------------------------------------------------------

Number = int | float


class Unclear(Exception):
    """This cannot be worked out here, so nothing is said about it."""


def _power(a: Number, b: Number) -> Number:
    if abs(a) > 1000 or abs(b) > 20:
        raise Unclear
    return a**b


BINARY: dict[type, Callable[[Number, Number], Number]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: _power,
}


def _work(node: ast.expr) -> Number:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        out: Number = node.value  # type: ignore[assignment]
    elif isinstance(node, ast.BinOp) and type(node.op) in BINARY:
        out = BINARY[type(node.op)](_work(node.left), _work(node.right))
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        out = -_work(node.operand)
    else:
        raise Unclear
    if not isinstance(out, (int, float)) or not math.isfinite(out) or abs(out) > LARGEST:
        raise Unclear
    return out


def value(text: str) -> Number:
    """What numbers with signs between them come to. Raises Unclear for everything else."""
    if len(text) > 120:
        raise Unclear
    try:
        return _work(ast.parse(re.sub(r"(?<![\d.])0+(?=\d)", "", text.strip()), mode="eval").body)
    except (SyntaxError, ValueError, TypeError, ArithmeticError, RecursionError, MemoryError) as exc:
        raise Unclear from exc


# --- comparing ----------------------------------------------------------------------------------------------------

SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen".split()
WORDS = {word: str(n) for n, word in enumerate(SMALL)} | {"twenty": "20"}
NUMBER = r"(?:\d{1,12}(?:\.\d{1,20})?(?!\d)|\b(?:" + "|".join(WORDS) + r")\b)"


def _digits(text: str) -> str:
    return re.sub(r"[A-Za-z]+", lambda m: WORDS.get(m.group().lower(), m.group()), text)


def shown(found: Number) -> str:
    return f"{found:.6g}" if isinstance(found, float) and not found.is_integer() else str(int(found))


def same_number(found: Number, said: str, about: bool = False) -> bool:
    """The number itself, or the number rounded or cut to the places that were said (10 / 3 is 3.33)."""
    number = float(said)
    if math.isclose(number, found, rel_tol=1e-9, abs_tol=1e-9) or about and math.isclose(number, found, rel_tol=0.1):
        return True
    places = len(said.partition(".")[2])
    if not places:
        return False
    cut = math.trunc(found * 10**places) / 10**places
    return any(math.isclose(number, near, abs_tol=1e-9) for near in (round(found, places), cut))


# --- what stands in the line ----------------------------------------------------------------------------------------

SIGN = r"(?://|\*\*|[-+*/%])"
SPOKEN = {
    "floor divided by": "//",
    "divided by": "/",
    "modulo": "%",
    "mod": "%",
    "plus": "+",
    "minus": "-",
    "times": "*",
}
SUM = (
    rf"(?:(?P<sum>-?{NUMBER}(?:\s*{SIGN}\s*-?{NUMBER})+)"
    rf"|(?P<a>-?{NUMBER}) (?P<sign>{'|'.join(SPOKEN)}) (?P<b>-?{NUMBER}))(?P<down>,? rounded down)?"
)
VERB = (
    "gives?|giving|is|are|was|be|equals?|makes?|making|becomes?|becoming|comes? out (?:as|to|at)|comes? to|leaves?|"
    "leaving|gets?|getting|returns?|returning|evaluates? to|results? in|works? out (?:as|to|at)|turns? into|yields?|"
    "produces?|prints?|goes to"
)
GIVES = (
    rf",?\s*(?:(?:(?:which|that|it|you|we|i|and) )?(?:(?:will|would|should|does|just|only|then) |[\u2019']ll )*(?P<verb>{VERB})\b"
    r"|(?:=|\u2192|->|:))(?: you| us| me)?"
    r"(?P<how>(?: just| only| exactly| precisely| still| a| the| remainder(?: of)?| about| around| roughly| nearly| almost)*)\s*"
)
AFTER = r"(?!\d|\.\d)(?!\s*(?://|\*\*|[-+*/%])\s*\w)(?!\s*(?:%|percent|more|less|fewer|times|of)\b)(?!\s*%)"
STATED = re.compile(rf"(?<![\w.]){SUM}{GIVES}(?P<result>-?{NUMBER}){AFTER}", re.I)
LENGTH = re.compile(rf"\blen\((['\"])(?P<word>[^'\"]{{0,60}})\1\){GIVES}(?P<result>{NUMBER}){AFTER}", re.I)

PART_OF_MORE = re.compile(
    rf"(?:[\w)\]]\s*{SIGN}|[-+*/%(\[]|\bof"
    r"|\b(?:lines?|tests?|digits?|steps?|rounds?|items?|numbers?|letters?|from|positions?|places?))\s*$",
    re.I,
)
QUOTED = re.compile(  # somebody else's idea, not the friend's claim
    r"\b(?:as if|as though|if|tempting|pretend|suppose|imagine|looks like|instead of"
    r"|(?:think|thinks|thought|believes?|claims?|treats?|say|says|said|told|wrote|guessed|expect|expected) ?(?:that)?)\b",
    re.I,
)
ASKS = re.compile(
    r"(?:^|[,;:]\s*|\bso |\band |\bbut )(?:does|do|is|are|was|will|would|can|could|should|did|has)\s*$", re.I
)
OR_WHAT = re.compile(r"\s*(?:or [^,.;!?]{1,30})?\?")
TAKEN_BACK = re.compile(r",? (?:but|though|and yet)\b", re.I)
SHARED = re.compile(r"\s*(?:\w+ )?(?:in each|for each|to each|each|per|apiece|full|whole|complete)\b", re.I)
WITH_REST = re.compile(r",?\s*(?:(?:with|and) )?(?:an? )?(?:remainder|rest|\w+ (?:left|over|to spare))\b", re.I)
SET = re.compile(rf"(?<![\w.])([a-z_]\w*) = (-?{NUMBER})(?!\s*{SIGN})", re.I)
CLEAN = (("`", ""), ("\u00d7", "*"), ("\u00f7", "/"), ("\u2212", "-"), ("floor-divided", "floor divided"))


def _sentences(text: str) -> list[str]:
    text = text[:LONGEST]
    for old, new in CLEAN:
        text = text.replace(old, new)
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = re.sub(r"(?<=\d) x (?=\d)", " * ", text)
    return re.split(r"(?<=[.!?;])\s+", text)


def _filled(sentence: str) -> str:
    """A name the sentence sets to a number, put in where the sentence goes on with it: "cups = 29, cups // 4 is"."""
    found = SET.findall(sentence)
    if len(found) != 1:
        return sentence
    name, number = found[0]
    head, _, rest = sentence.partition(f"{name} = {number}")
    return head + f"{name} = {number}" + re.sub(rf"(?<![\w.]){re.escape(name)}(?=\s*{SIGN})", number, rest, count=1)


def _is_claim(sentence: str, match: re.Match[str]) -> bool:
    before, after = sentence[: match.start()], sentence[match.end() :]
    clause = re.split(r"[,;:](?=\s)", before)[-1]
    return not (
        PART_OF_MORE.search(before)
        or QUOTED.search(clause)
        or ASKS.search(before)
        or OR_WHAT.match(after)
        or TAKEN_BACK.match(after)
        and re.search(r"\b(?:it|that|really|actually)\b", after[:40])
    )


def _right(match: re.Match[str], after: str) -> list[Number]:
    """The results that would be right. Said aloud, a division may mean its whole part or its remainder."""
    if match["sum"]:
        text = _digits(match["sum"])
    else:
        sign = SPOKEN[" ".join(match["sign"].lower().split())]
        text = f"{_digits(match['a'])} {sign} {_digits(match['b'])}"
    whole = value(text)
    parts = re.fullmatch(r"\s*(-?[\d.]+)\s*//?\s*(-?[\d.]+)\s*", text)
    if not parts:
        return [whole]
    floor, rest = (value(f"{parts[1]} {sign} {parts[2]}") for sign in ("//", "%"))
    if "remainder" in (match["how"] or "").lower():
        return [rest]
    left = (match["verb"] or "").lower().startswith("leav")
    if left and not match["sum"]:
        return [floor] if SHARED.match(after) else [rest]
    if match["down"] or SHARED.match(after) or WITH_REST.match(after) or not match["sum"]:
        return [whole, floor]
    return [whole, rest] if left else [whole]


def stated(text: str) -> list[tuple[str, list[Number], str, bool]]:
    """The calculations a line claims: how it says it, the results that would be right, the one it gives, and whether
    it says "about"."""
    out: list[tuple[str, list[Number], str, bool]] = []
    for sentence in map(_filled, _sentences(text)):
        for match in STATED.finditer(sentence):
            if not _is_claim(sentence, match):
                continue
            try:
                right = _right(match, sentence[match.end() :])
            except Unclear:
                continue
            about = bool(re.search(r"about|around|roughly|nearly|almost", match["how"] or "", re.I))
            words = match["sum"] or f"{match['a']} {match['sign']} {match['b']}"
            out.append((words, right, _digits(match["result"]), about))
        for match in LENGTH.finditer(sentence):
            if _is_claim(sentence, match):
                out.append((f"len('{match['word']}')", [len(match["word"])], _digits(match["result"]), False))
    return out


# --- the checks -----------------------------------------------------------------------------------------------------


def wrong_text(text: str) -> str:
    """Why a calculation in the line is wrong, or ""."""
    for words, right, said, about in stated(text):
        if not any(same_number(found, said, about) for found in right):
            return f"it says {words} gives {said}, but it is {shown(right[0])}"
    return ""


HOLDS = r"(?:is|was|becomes|became|holds|held|stays|ends (?:up )?(?:at|as)|turns into|drops to|goes to|=)"
NOT_NOW = re.compile(  # what it should hold, or another example
    r"\b(?:should|must|need\w*|want\w*|plan|if|instead|would|could|test|expect\w*|supposed|suppose|say|imagine|like|take"
    r"|example|until|when|once|make|not|never|get|let)\b|n't\b|\?"
    r"|\b(?:change|alter|amend|tweak|fix|adjust|rework|edit|repair)\b.{0,60}\bso\b",  # what a change is asked for
    re.I,
)


def wrong_value(text: str, held: Mapping[str, Sequence[str]]) -> str:
    """Why "n is 47" is not what happened in a real run of the learner's program, or "". `held` are all the values each
    name had in it; a name that ever held something else than a number decides nothing."""
    for sentence in _sentences(text):
        if NOT_NOW.search(sentence):
            continue
        for match in re.finditer(
            rf"(?<![\w.])([A-Za-z_]\w*) {HOLDS}(?: now| still| just)? (-?\d{{1,12}}(?:\.\d+)?){AFTER}", sentence
        ):
            name, said = match[1], match[2]
            if name in ("a", "I") or name not in held:
                continue
            try:
                real = [float(v) for v in held[name]]
            except ValueError:
                continue
            if real and not any(same_number(n, said) for n in real if math.isfinite(n)):
                some = ", ".join(held[name][:4])
                return f"it says {name} is {said}, but in a real run of their program it was {some}"
    return ""
