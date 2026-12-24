"""Whether a learner said what a program really gives: marked by code, never by a model, so the same answer always
gets the same mark. Used for the inputs the friend asks about, for the steps of a trace, and for the tests.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

NO_ERROR = re.compile(
    r"(?i)\b(no|not|without|won'?t|doesn'?t|don'?t|never|isn'?t)\s+(\w+\s+){0,2}"
    r"(errors?|crash\w*|exceptions?|throws?|raises?|fail\w*|traceback)"
)
NO_GUESS = re.compile(r"(?i)\b(i (don'?t|do not) know|no idea|not sure|no clue|dunno|idk)\b")
ERROR_WORDS = re.compile(
    r"(?i)\b(error|crash(es|ed)?|exception|fails?|blows? up|throws?|raises?|traceback|divide by zero|"
    r"infinite|never (ends|stops|finishes)|loops? forever|hangs?)\b"
)
NUMBER_WORDS: dict[str, str] = {
    w: str(n)
    for n, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
}
NUMBER_WORDS.update({"none": "None", "nothing": "", "empty": "[]", "true": "True", "false": "False"})


NUMBER = r"-?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?"
NEGATED = re.compile(r"(?i)\b(?:not|never|isn't|isnt|won't|wont|doesn't|doesnt|don't|dont)\b")


def _numbers(text: str) -> list[str]:
    """Keep the sign in spoken answers such as 'minus one'."""
    out = []
    negative = False
    for word in re.findall(NUMBER + r"|[a-z]+", text.lower()):
        value = NUMBER_WORDS.get(word, str(word))
        if re.fullmatch(NUMBER, value):
            out.append(("-" if negative and not value.startswith("-") else "") + value)
        negative = word in ("minus", "negative")
    return out


def _same_numbers(said: list[str], want: list[str]) -> bool:
    try:
        actual, expected = list(map(Decimal, said)), list(map(Decimal, want))
        return actual == expected or (len(expected) == 1 and bool(actual) and all(n == expected[0] for n in actual))
    except InvalidOperation:
        return False


def shown(ran: dict) -> str:
    """What came out, short enough to say: the error's name, or the last line printed."""
    if ran.get("error"):
        name = ran["error"].split(":", 1)[0].split(" (line")[0].strip()
        line = re.search(r"\(line (\d+)\)", ran["error"])
        return f"{name}" + (f" on line {line.group(1)}" if line else "")
    lines = [line for line in ran.get("out", "").splitlines() if line.strip()]
    return lines[-1].strip()[:60] if lines else "nothing"


def _expected_error(text: str, error: str, expects_error: bool) -> str:
    """The answer when the program stopped with an error."""
    name = re.match(r"[A-Z]\w*(Error|Exception|Exit|Interrupt)\b", error)
    if name and re.search(
        r"(?i)\b(?:not|no|without|never|isn't|won't|doesn't)\s+(?:\w+\s+){0,3}" + name.group(0) + r"\b", text
    ):
        return "wrong"
    if expects_error or (name and re.search(r"\b" + name.group(0) + r"\b", text, re.I)):
        return "right"
    return "guess" if NO_GUESS.search(text) and not _numbers(text) else "wrong"


def _expected_text(text: str, want: str, lead: str) -> str:
    """The answer when the exact text counts. `lead` is text already on the same line, such as an input prompt: it
    may be said too."""
    lines = [t.strip().strip("'\"`").strip() for t in text.splitlines()] + [text.strip().strip("'\"`").strip()]
    if want and any(
        line == want
        or (lead and line == f"{lead} {want}".strip())
        or line.endswith(want)
        and not NEGATED.search(line[: -len(want)])
        and re.search(r"(?i)\bprints?:?\s*$", line[: -len(want)])
        for line in lines
    ):
        return "right"
    return "guess" if NO_GUESS.search(text) else "wrong"


def predicted(message: str, ran: dict) -> str:
    """ "right", "wrong" or "guess" (no prediction was made) for what the learner said would come out."""
    text = message or ""
    if not ran.get("error") and text.strip() and text.strip() == ran.get("out", "").strip():
        return "right"
    if not ran.get("exact"):
        text = text.replace("’", "'")
    expects_error = bool(ERROR_WORDS.search(text)) and not NO_ERROR.search(text)
    if ran.get("error"):
        return _expected_error(text, ran["error"], expects_error)
    if ran.get("exact"):  # printed text: every space and mark counts, since spacing is often the point
        return _expected_text(text, ran.get("out", "").strip(), ran.get("lead", ""))
    # shown() abbreviates long answers for speech. Grade the entire output.
    out = ran.get("out", "").strip()
    if "\n" in out:
        return (
            "right"
            if " ".join(text.split()) == " ".join(out.split())
            else ("guess" if NO_GUESS.search(text) else "wrong")
        )
    if expects_error:
        return "wrong"  # they expected it to fail, and it did not
    if not out:
        return (
            "right"
            if re.search(r"(?i)\b(nothing|no output|prints? nothing|empty)\b", text)
            else ("guess" if NO_GUESS.search(text) else "wrong")
        )
    said = _numbers(text)
    if NO_GUESS.search(text) and not said:
        return "guess"
    if NEGATED.search(NO_ERROR.sub("", NO_GUESS.sub("", text))):
        return "wrong"
    if re.fullmatch(NUMBER, out.lower()) or (re.fullmatch(r"[\[\](),\s\d.eE+-]+", out) and _numbers(out)):
        if _same_numbers(said, _numbers(out)):
            return "right"
    elif out in ("[]", "()", "{}", "''") and re.search(r"(?i)\b(empty|nothing)\b", text):
        return "right"
    elif re.search(r"(?<!\w)" + re.escape(out.strip("'\"") or out) + r"(?!\w)", text, re.I):
        return "right"
    return "wrong"
