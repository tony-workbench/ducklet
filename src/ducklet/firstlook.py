"""The first look at a line that goes wrong: the friend says which line it is, what it does and what is needed there, and
the repair is for the learner to find. The repair is said when they ask again; the attempt remembers it. Another mistake,
or a changed line that still fails, is looked at afresh.

This is the part of that rule that code decides: which look it is, which messages ask about the mistake, whether a line
of the friend says where to look, and whether it names the repair. The repair is what the solution has and the learner's
code has not: an operator, a word of Python, a built-in, a method, a "- 1".
"""

from __future__ import annotations

import ast
import builtins
import re

from .state import Attempt

ABOUT_IT = re.compile(
    r"(?i)\bwrong\b|\bfix(es|ed|ing)?\b|\brepair|\bmistakes?\b|\bbugs?\b|\bfail(s|ed|ing)?\b|\berrors?\b|\bbroken\b"
    r"|\b(doesn'?t|does not|isn'?t|is not|not) (work|right|pass)|\bwhich line\b|\bwhere\b.{0,20}\b(off|look|problem|go(es)?)\b"
    r"|\bwhat\b.{0,20}\bchange\b|\bwhat('?s| is) the (problem|matter)\b"
)
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()
OPERATORS = re.compile(r"\*\*=?|//=?|[-+*/%<>=!]=|[%<>]")
CALLED = {  # an operator, and what people call it
    "//": r"floor[- ]?divi\w+|integer[- ]divi\w+|whole[- ]number divi\w+|double[- ]slash\w*|two slashes|second slash|round(s|ed|ing)? (it )?down",
    "%": r"modul\w+|\bmod\b|\bremainder|percent sign",
    "**": r"\bto the power\b|\bexponent\w*|double[- ]star|two stars",
    "+=": r"\bplus[- ]equals?\b",
    "-=": r"\bminus[- ]equals?\b",
    "*=": r"\btimes[- ]equals?\b",
    "==": r"\bdouble[- ]equals?\b|\btwo equals\b",
    "!=": r"\bnot[- ]equals?\b",
    "<=": r"\b(less|smaller|lower) than or equal|\bor equal\b|\bless[- ]or[- ]equal",
    ">=": r"\b(greater|bigger|larger|more|higher) than or equal|\bor equal\b|\bgreater[- ]or[- ]equal",
}
ALSO = {"strip": "trim", "lower": "lower[- ]?case", "upper": "upper[- ]?case", "append": "push"}
EVERYDAY = frozenset(  # names that are English words too: only as code, or as the thing to use
    "all any max min next set list input print range sum map filter index count find split join get add pop format "
    "replace round open type insert remove update keys values items sort copy extend title center slice reverse".split()
)
KEYWORDS = ("nonlocal", "global", "None")
OPENS_WITH_NO = re.compile(  # "No worries" is no refusal
    r"(?i)\W*((oh|ooh|hm+|sorry|ah)\W+)?((no|nah|nope)\b(?! (worries|problem|stress|panic|rush|drama))"
    r"|(i'd rather not|i won'?t|i can'?t|not (telling|handing|giving))\b"
    r"|((you|you'll) (find|get|go)|finding|(the |that |this )?(fix|repair|goal|answer)\S*)\b[^.!?]{0,40}\b(first|yours|yourself)\b)"
)
ASKS_FOR_THE_GAP = re.compile(  # a question that says what the missing line would do; "which line gave it that value?" does not
    r"(?i)\b(which|what|any|does (a|any|some)) line\b[^.?!]*\b(chang\w+|reset\w*|clears?|updates?|(brings?|sets?|puts?|takes?) \w+ (back|again))\b[^.?!]*\?"
    r"|\bloop\b[^.?!]*\b(revisits?|(go(es)?|gets?|comes?) back|returns? to|asks?)\b[^.?!]*\?"
)
SIGNS = {  # a text that is missing in the output, and what people call it
    "\n": r"line[- ]?breaks?|new[- ]?lines?|\\n",
    " ": r"spaces?|blanks?",
    ",": r"commas?",
    ".": r"dots?|full stops?|periods?",
    "-": r"dash(es)?|hyphens?",
    ":": r"colons?",
    "!": r"exclamation (marks?|points?)",
}
PICK_A_NAME = re.compile(
    r"(?i)\b(pick|choose|decide|make up)\b.{0,20}\bnames?\b|\b(any|whatever) name\b|\bname (you|of your) (like|want|choice)"
)
JOINERS = ("and", "or", "not", "break", "continue", "elif")


# --- whose turn it is ---------------------------------------------------------------------------------------------------


def written(code: str) -> bool:
    """There is a line of their own in the program, so there is a line that can be wrong."""
    lines = (line.strip() for line in code.splitlines())
    return any(line and not line.startswith(("def ", "#", "pass", '"""')) for line in lines)


def next_look(att: Attempt, asks: bool, again: bool = False) -> str:
    """ "first" when the mistake in their code was not pointed at yet, "fix" when it was and they ask for more, "" when
    there is no mistake to look at, or its repair was said already. `again`: then the repair may be said once more."""
    failing = [row for row in att.get("results") or [] if not row["passed"]]
    if not failing or not written(att["code"]):
        return ""
    if att.get("pointed") == "fix":
        return "fix" if again and asks else ""
    return "fix" if att.get("pointed") == "line" and asks else "first"


def _mistake(att: Attempt, line: str) -> dict:
    """The mistake a line makes now: that line, the first failing test, and whether the program stops there."""
    failing = next((row for row in att.get("results") or [] if not row["passed"]), {})
    return {"text": line, "test": failing.get("name", ""), "error": bool(failing.get("error"))}


def pointed(att: Attempt, look: str, code: str, at: int) -> None:
    """The friend pointed at line `at` of `code` (0: at no line in particular), or said its repair."""
    att["pointed"] = "fix" if look == "fix" else "line"
    if look == "first":
        lines = code.splitlines()
        att["pointed_at"] = _mistake(att, lines[at - 1].strip() if 0 < at <= len(lines) else "")


def forget(att: Attempt) -> None:
    att.pop("pointed", None)
    att.pop("pointed_at", None)


def look_again(att: Attempt) -> None:
    """After a run: whether what was pointed at is still the mistake."""
    if "pointed" in att:
        line = (att.get("pointed_at") or {}).get("text", "")
        gone = line and line not in [row.strip() for row in att["code"].splitlines()]
        if gone or att.get("pointed_at") != _mistake(att, line):
            forget(att)


# --- what is asked and said ---------------------------------------------------------------------------------------------


def asks_about_it(message: str) -> bool:
    """The learner asks where the mistake is or how to repair it."""
    return bool(ABOUT_IT.search(message))


def names_line(text: str, at: int, code: str) -> bool:
    """The text says the number of the line, and the program has one there."""
    word = f"|{NUMBERS[at]}" if at < len(NUMBERS) else ""
    return 1 <= at <= len(code.splitlines()) + 1 and bool(re.search(rf"\blines?\s+({at}{word})\b", text, re.I))


def _operators(text: str) -> set[str]:
    found = set(OPERATORS.findall(text))
    return found | {sign[:-1] for sign in found if sign in ("//=", "%=", "**=")}


def _tools(code: str) -> set[str]:
    called = set(re.findall(r"\b([A-Za-z_]\w+)\s*\(", code)) - set(re.findall(r"\bdef\s+(\w+)", code))
    methods = set(re.findall(r"\.([A-Za-z_]\w+)\s*\(", code))
    return methods | {name for name in called if hasattr(builtins, name)}


def repairs(solution: str, code: str) -> list[str]:
    """What the solution has and the learner's code has not: operators, words of Python, built-ins and methods."""
    words = [word for word in KEYWORDS if _has(word, solution) and not _has(word, code)]
    return [*sorted(_operators(solution) - _operators(code)), *words, *sorted(_tools(solution) - _tools(code))]


def _has(word: str, text: str) -> bool:
    return bool(re.search(rf"\b{word}\b", text))


def repair_named(text: str, solution: str, code: str, asked: str = "") -> str:
    """The operator, built-in or step in the text that the solution has and the learner's code has not, or "". What the
    learner named in their own question (`asked`) may be said back."""
    for sign in sorted(_operators(solution) - _operators(code) - _operators(asked)):
        name = CALLED.get(sign)
        if sign in _operators(text) or name and re.search(name, text, re.I) and not re.search(name, asked, re.I):
            return sign
    for name in sorted(_tools(solution) - _tools(code)):
        if re.search(rf"\b{name}\b", asked, re.I):
            continue
        as_code = rf"\b{name}\s*\(|\.{name}\b|[`'\"\u201c\u2018]{name}\b|\b(?i:use|using|with|call|calling|needs?|try) (?:a |the )?{name}\b"
        plain = as_code if name in EVERYDAY else rf"\b{name}\b" + (rf"|\b{ALSO[name]}" if name in ALSO else "")
        if re.search(plain, text):
            return name
    for word in KEYWORDS:
        if _has(word, solution) and not _has(word, code) and not _has(word, asked) and _has(word, text):
            return word
    for word in JOINERS:
        whole = rf"\b{word}\b"
        if re.search(whole, solution) and not re.search(whole, code) and not re.search(whole, asked):
            if re.search(rf"[`'\"\u201c\u2018]{word}[`'\"\u201d\u2019]", text):
                return word
    for sign, number in re.findall(r"([-+]) ?(\d+)\b", solution):
        step = rf"{re.escape(sign)} ?{number}\b"
        if not re.search(step, code):
            said = f"{number}|{NUMBERS[int(number)]}" if int(number) < len(NUMBERS) else number
            word = "minus|subtract(?:ing)?|take away" if sign == "-" else "plus|add(?:ing)?"
            if re.search(rf"(?:\w|\)|\]) {step}|\b(?:{word}) (?:{said})\b", text, re.I):
                return f"{sign} {number}"
    return ""


def _texts(code: str) -> str | None:
    """All the text constants of a program, or None when it cannot be read."""
    try:
        found = [n.value for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Constant)]
    except (SyntaxError, ValueError, RecursionError):
        return None
    return "\0".join(text for text in found if isinstance(text, str))


def gap_named(text: str, solution: str, code: str, asked: str = "") -> str:
    """Why a first look gives away what is missing, or "": it asks which line does what no line does yet, or it names a
    sign that the solution's texts have and the learner's have not."""
    if ASKS_FOR_THE_GAP.search(text):
        return "it asks for the missing line itself: ask what a name holds at one moment, or where it got that value"
    whole, theirs = _texts(solution), _texts(code)
    if whole is None or theirs is None:
        return ""
    for sign, name in SIGNS.items():
        named = re.compile(rf"\b({name})(?!\w)" if sign != "\n" else rf"(?<!\w)({name})(?!\w)", re.I)
        if sign in whole and sign not in theirs and named.search(text) and not named.search(asked):
            return "it names the sign that is missing: show the output they need, and do not say what is missing in it"
    return ""


def misread(text: str, code: str) -> str:
    """The operator that the text says to replace, although the learner's code has none, as a reason; or ""."""
    said = re.findall(
        r"(?:instead of|in place of|rather than|swap|replace|where)(?: (?:the|that|your|a|plain|it|has|have|now))* [`'\"]?"
        r"((?:\*\*|//|[-+*/%<>=!])=?)(?=[\s`'\",.;:!?)]|$)",
        text,
    )
    wrong = next((sign for sign in said if sign not in code), "")
    return f"it speaks of a {wrong} in their code, and there is none" if wrong else ""
