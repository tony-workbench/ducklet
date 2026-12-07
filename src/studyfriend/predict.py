"""Whether a learner said what a program really gives: marked by code, never by a model, so the same answer always
gets the same mark. Used for the inputs the friend asks about, for the steps of a trace, and for the tests.
"""

from __future__ import annotations

import re

NO_ERROR = re.compile(r"(?i)\b(no|not|without|won'?t|doesn'?t|don'?t|never|isn'?t)\s+(\w+\s+){0,2}"
                      r"(errors?|crash\w*|exceptions?|throws?|raises?|fail\w*|traceback)")
NO_GUESS = re.compile(r"(?i)\b(i (don'?t|do not) know|no idea|not sure|no clue|dunno|idk)\b")
ERROR_WORDS = re.compile(r"(?i)\b(error|crash(es|ed)?|exception|fails?|blows? up|throws?|raises?|traceback|divide by zero|"
                         r"infinite|never (ends|stops|finishes)|loops? forever|hangs?)\b")
NUMBER_WORDS = {w: str(n) for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                                  "fifteen sixteen seventeen eighteen nineteen twenty".split())}
NUMBER_WORDS.update({"none": "None", "nothing": "", "empty": "[]", "true": "True", "false": "False"})


def _flat(text: str) -> str:
    """Lower case, number words as digits, no spaces or quotes: "[1, 3]" and "one and three" both keep 1 and 3."""
    out = []
    for w in re.findall(r"-?\d+(?:\.\d+)?|[a-z_]+|[\[\]{}(),:]", text.lower()):
        out.append(NUMBER_WORDS.get(w, w).lower() if w.isalpha() else w)
    return "".join(out)


def _numbers(text: str) -> list[str]:
    """The numbers in a text, number words included, in order: "one and 3" -> ["1", "3"]."""
    out = []
    for w in re.findall(r"-?\d+(?:\.\d+)?|[a-z]+", text.lower()):
        v = NUMBER_WORDS.get(w, w) if w.isalpha() else w
        if re.fullmatch(r"-?\d+(?:\.\d+)?", v):
            out.append(v)
    return out


def shown(ran: dict) -> str:
    """What came out, short enough to say: the error's name, or the last line printed."""
    if ran.get("error"):
        name = ran["error"].split(":", 1)[0].split(" (line")[0].strip()
        line = re.search(r"\(line (\d+)\)", ran["error"])
        return f"{name}" + (f" on line {line.group(1)}" if line else "")
    lines = [line for line in ran.get("out", "").splitlines() if line.strip()]
    return lines[-1].strip()[:60] if lines else "nothing"


def predicted(message: str, ran: dict) -> str:
    """"right", "wrong" or "guess" (no prediction was made) for what the learner said would come out."""
    text = message or ""
    expects_error = bool(ERROR_WORDS.search(text)) and not NO_ERROR.search(text)
    if ran.get("error"):
        name = re.match(r"[A-Z]\w*(Error|Exception|Exit|Interrupt)\b", ran["error"])
        if expects_error or (name and name.group(0).lower() in text.lower()):
            return "right"
        return "guess" if NO_GUESS.search(text) and not _numbers(text) else "wrong"
    if ran.get("exact"):  # printed text: every space and mark counts, since spacing is often the point
        want = ran.get("out", "").strip()
        lines = [t.strip().strip("'\"`").strip() for t in text.splitlines()] + [text.strip().strip("'\"`").strip()]
        lead = ran.get("lead", "")  # text already on the same line, such as an input prompt: may be said too
        if want and any(line == want or (lead and line == f"{lead} {want}".strip()) or line.endswith(want) and re.search(r"(?i)\bprints?:?\s*$", line[:-len(want)])
                        for line in lines):
            return "right"
        return "guess" if NO_GUESS.search(text) else "wrong"
    out = shown(ran)
    if expects_error:
        return "wrong"  # they expected it to fail, and it did not
    if out == "nothing":
        return "right" if re.search(r"(?i)\b(nothing|no output|prints? nothing|empty)\b", text) else (
            "guess" if NO_GUESS.search(text) else "wrong")
    said = _numbers(text)
    if re.fullmatch(r"[\[\](),\s\d.-]+", out) and _numbers(out):  # a number, or a list of numbers
        want = _numbers(out)
        same = lambda a, b: len(a) == len(b) and all(float(x) == float(y) for x, y in zip(a, b))  # noqa: E731 - 3 is 3.0
        if same(said, want) or (len(want) == 1 and said and all(float(x) == float(want[0]) for x in said)):
            return "right"
        if out.strip() in ("[]", "()") and re.search(r"(?i)\bempty\b", text):
            return "right"
    elif out.strip() in ("[]", "()", "{}", "''") and re.search(r"(?i)\b(empty|nothing)\b", text):
        return "right"
    elif _flat(out) and _flat(out) in _flat(text):
        return "right"
    if NO_GUESS.search(text) and not said:
        return "guess"
    return "wrong"


