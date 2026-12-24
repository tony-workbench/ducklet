"""The Write step of a problem: the learner writes the program, and the friend helps them get there themselves.

Nobody presses a button for help. The friend watches how the learner is doing (`coding.py` keeps a support level per
attempt) and gives more each time the learner is stuck or asks, less once they move again:
  1. start:   what the first failing test needs, and the first thing to do for it
  2. teach:   the one Python tool or pattern they need next, what it is for here, and how it works on a tiny example
  3. line:    their plan as a Faded Parsons puzzle, once; after it, the place where the next line is missing
  4. read:    their plan in Python, to read next to their sentences and type their own way
Once there is a program and a test fails, a look at the mistake comes before all of these, whatever the level: the first
time they need help the friend says which line goes wrong, what it does with the real values and what is needed there. The
repair is theirs to find. When they ask again, the friend says it plainly ("this needs += so count adds 1 each time").
A new mistake, or a changed line that still fails, starts again. `coding.py` decides which of the two it is (`look`), and
a question about something else is answered without using up the first look.
Stuck means: two runs in a row without a new test passing, saying they do not know or need help, asking for the
code, or sitting still for a while with failing tests. A new test passing lowers the level by one.

After every line the learner has to know what to do next. So a line answers what they asked, gives one idea, and ends in
one small thing to do. Naming a tool or a step, pointing at the line that goes wrong and following it with the real values
are help, and so is naming the repair once they have looked at the line and ask again. What the friend does not do is
write their program: no finished line of it, and not the whole of it at once.
Two layers hold that:
  1. Code checks every line: it is short, holds no line of the solution and none of its expressions (`n % 10` may not be
     said; `1234 % 10` on another example may), and no function written out. The first look says the number of the
     line and names nothing of the repair (firstlook.py), and a value it gives a name was there in a real run.
  2. A second, separate model call reads the line and the solution and answers one question: does this line write the
     program for them? If it does, the line is written again.
After three refused drafts, or when a call fails, code says which line goes wrong, when a run beside the solution shows
it (follow.py), or else what the failing test needs and a way to find the fault.

Every line goes through `_say`: up to three drafts from one budget (drafts.py), each with the checks above and the last
check every line of the friend passes (lastcheck.py). The fixed lines are in writing_lines.py.
"""

from __future__ import annotations

import hashlib
import random
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import firstlook
from .drafts import Drafted, draft_until_ok, text_field
from .follow import Followed, follow, spot
from .lastcheck import Secrets, expressions, final_check, gives_solution, may_say
from .prompting import DATA_RULE, WHO, as_friend, draft_line, learner, lesson_text, printed, register, register_each
from .signals import spoken_words
from .sums import wrong_value
from .writing_lines import (
    ORDINAL,
    PLAN_ALL,
    PLAN_EMPTY,
    PLAN_ERROR,
    PLAN_FIXED,
    PLAN_RESULT,
    PLAN_STUCK,
    PLAN_VALUE,
    PROBE_ASK,
    PROBE_RIGHT,
    PROBE_START,
    PROBE_WRONG,
    RAN_ALL,
    RAN_ERROR,
    RAN_NONE,
    RAN_SOME,
    START,
    UNDERSTAND_ASK,
    UNDERSTAND_ASK_INPUT,
    UNDERSTAND_RIGHT,
    UNDERSTAND_SHOWN,
    UNDERSTAND_WRONG,
    VOICED,
    WRITE_START,
    _call_shown,
    help_fixed,
    look_fixed,
    plan_line,
    ran_line,
    repair_fixed,
    understand_ask,
    voiced,
)

if TYPE_CHECKING:
    from .llm import AnyModel
    from .state import Held

__all__ = [
    "ASKS_CODE",
    "ENDINGS",
    "ASKED_AGAIN",
    "FIRST_LOOK",
    "LOOKS",
    "JUDGE_SYSTEM",
    "LEVELS",
    "MATCH_SYSTEM",
    "ORDINAL",
    "PLAN_ALL",
    "PLAN_ASKS",
    "PLAN_EMPTY",
    "PLAN_ERROR",
    "PLAN_FIXED",
    "PLAN_RESULT",
    "PLAN_SEEN_SYSTEM",
    "PLAN_STUCK",
    "PLAN_SYSTEM",
    "PLAN_TELL_SYSTEM",
    "PLAN_VALUE",
    "PROBE_ASK",
    "PROBE_RIGHT",
    "PROBE_START",
    "PROBE_WRONG",
    "RAN_ALL",
    "RAN_ERROR",
    "RAN_NONE",
    "RAN_SOME",
    "START",
    "STEP_ASKS",
    "UNDERSTAND_ASK",
    "UNDERSTAND_ASK_INPUT",
    "UNDERSTAND_RIGHT",
    "UNDERSTAND_SHOWN",
    "UNDERSTAND_WRONG",
    "VOICED",
    "WRITE_START",
    "WRITE_SYSTEM",
    "_call_shown",
    "asks_again",
    "asks_code",
    "expressions",
    "faded",
    "help_line",
    "help_request",
    "judged",
    "leaks",
    "match_plan",
    "numbered",
    "plan_help",
    "plan_line",
    "plan_seen",
    "plan_sentences",
    "ran_line",
    "tests_say",
    "told_plan",
    "understand_ask",
    "voiced",
    "wants_help",
]

HOW_TO_HELP = """Help them for real: after your line they know what to do next. A line has these parts, in this order, in two to four short sentences:
1. If they asked or said something, answer that first, directly. "Loop or recursion?" gets one of the two and why. "What is wrong?" gets the place and what goes wrong there. "What are the steps?" gets the two or three main parts, a few words each, without how to do them. If they ask you to do it for them, begin with the help itself, never with a no.
2. One idea: the one thing they need next, and what it is for. Leave the later steps for later.
3. One small thing to do now, that they can finish in a minute: one change or one thing to find out, never two joined with "and" (running the tests after it is fine). Say exactly what: which line, which value, which test, which sentence. It may be a question, when the answer is a value, a name or a line. Never end with an open question like "what next?", "how would you do that?" or "does that make sense?". Say it in this person's own way and in fresh words, never in a set form like "Replace pass on line 2 with..." or "Put that right under the def". While nothing is written yet, only the def and pass, there is just one place for it: do not say where, and do not mention pass.

Use plain words, and the real names and values from their work. No comparisons with everyday things, no riddles, no taking back what you just said ("wait, no"), no praise, no lists, no code blocks, no backticks. Say only what is true: what the tests show, and what the line you name really does."""

WRITE_SYSTEM = register(
    "write",
    """You are a university student sitting next to a classmate who is writing a small program for a homework problem. They write it, you help. Everything you say sounds like the person described at the end.

"""
    + HOW_TO_HELP
    + """

You may name the loop, the operator, the built-in or the step they need, show how one tool works on your own tiny example, point at the line that goes wrong, and follow it with the test's real values. You may not write their program: no line of it that they only have to copy, neither as code nor read out word by word. Say the job of a line ("a loop that goes on while there are digits left"), not its condition or its sum with their own names in it ("while n is above 0"). No example that is the very expression their line needs, nor the whole way.

"What is needed" below says how much help to give now. Where it asks for less, it wins.

Answer with one JSON object: {{"line": "..."}}"""
    + DATA_RULE
    + WHO,
)

ENDINGS = register_each(
    "write.ending",
    {
        1: "The thing to do, this time: end on it, right after the reason for it, in one short sentence.",
        2: "The thing to do, this time: say it early, straight after your answer to them, and end on what it will give them.",
        3: "The thing to do, this time: ask for it the way this person asks a friend for something, as a question they can say yes to.",
        4: "The thing to do, this time: say it together with what the tests will show after it, when that changes something; otherwise just say it.",
    },
)
LEVELS = {1: "start", 2: "teach", 3: "line"}
STEP_ASKS = register_each(
    "write.ask",
    {
        1: "A start. Say what the first failing test needs and what their code gives for it now. Then say in plain words the first thing their program has to do for that, and ask them to write just that. If they have a plan, name the sentence of it that this is. At most 45 words.",
        2: "More help. Their code and the solution show which one tool or pattern of Python they need next (a loop, an operator, a name that remembers something, a base case...). Name it, say in a few words what it is for in this program, and show what it does on a tiny case of your own with other names and values: what goes in and what comes out. Then say which part of their program to write with it now. Only this one piece. At most 60 words.",
        3: "A lot of help. Find the one place where the first failing test goes wrong: a line of their code, or the place where a line is missing. Say its number and follow it with the test's real values: what it really does with them, and what the test needs at that point. Then ask them to change that one line so that it does that, and to run the tests. How to repair it is theirs to find: do not name the operator, the tool, the index, the start value or the name that belongs there, not as a hint and not as a question either. If they ask what to put there, begin with the help all the same, and say kindly at the end that this part is theirs to find. At most 60 words.",
    },
)
LOOKS = register_each(
    "write.look",
    {
        "first": 'A first look. One line of their code makes the first failing test go wrong, or a line is missing there. Say three things: which line it is, by its number (for a missing line, the line before the gap); what it really does with the test\'s real values, as the real run shows (a line with if or while is true or false for a value; it is the line under it that prints); and the value that is needed at that point instead. Name what is in the program by its own names, never by a picture that sounds like a part of it (a queue, a list, a guest list). When that value is itself what they have to type there, such as a number given back, do not say it: ask them what it should be for this test. When a text or a sign is missing in the output, show the output they need and do not say what is missing in it. Say only values that the real run or the test shows: where the program stopped, say that it stopped there, and never guess what would have come next. Then one small thing to do: change that one line so that it gives that value, and run the tests. When changing that line alone cannot repair it, because a line is missing before it or the lines stand in the wrong order, do not ask them to change it: end on one question instead, with a definite answer that they can read off their code or the run and that shows the gap: what a name holds when the second round begins, which line gave it that value, which function a name belongs to, or which check a value meets first. Never end on a vague order such as "put that right" or "sort that out". Never ask which line changes it, or whether the loop goes back. How to repair it is theirs to find, and they can ask you for it afterwards. So do not name the operator, the tool, the index, the start value or the name that belongs there, not as a hint, not as a question, and not by repeating words of their plan that name it. If they ask you for the repair or the answer, begin with the line all the same, never with a no or with what you will not do; at most, end with a few kind words that they can ask you again. At most 28 words, since it is read aloud.\nOnly when they just asked something that is not about the mistake, such as what a sign or a word means: answer just that, with a tiny example of your own and one thing to try, say nothing about the line that goes wrong, and set "at" to 0.',
        "fix": "The repair itself. You already told them which line goes wrong and what it does, and they ask again. Say plainly, with the number of the line, what it needs: the operator, index, value or name that belongs there, and in place of what. Fit it to the line as they wrote it, not to how the solution writes it. Show what it does on one tiny example with other numbers, or with the test's real values ('this needs += so count adds 1 each time: 2 becomes 3'). For a missing line, say the word it begins with, what that does, and where the line goes, and leave the rest of that line to them without saying so. For lines in the wrong order, say what has to come first. Do not walk through the mistake again, and do not write out or read out the whole new line: they type it. No picture that sounds like a part of the program (a queue, a list). Then ask them to put it in and run the tests. At most 32 words, since it is read aloud.\nOnly when they just asked something that is not about the mistake, such as what a sign or a word means: answer just that, with a tiny example of your own, and set \"at\" to 0.",
    },
)
AT = register(
    "write.at",
    'Your JSON object holds "at" before the line: the number of the line of their code that you point at, or 0 when you answered something else. {"at": 5, "line": "..."}',
)
FIRST_LOOK = register(
    "write.judge.first",
    'The exception: this is the first time the tutor points at the line that goes wrong, and the student should find the repair. So "tells" is also true when the line names the repair: the operator, tool, index, start value or name to put there ("you need += there", "use // instead", "change it to 0", "add 1 instead of 2", "make line 3 give 1" where 1 is all there is to type), also as a hint or a question, such as asking which line resets a name or whether the loop ever goes back, or saying which sign is missing in the output. Words quoted from their own plan count too, when they name it. Still false: which line goes wrong, what its operator does now, what it does with the real values, what value comes out and what value the test needs there, and what the result should be.',
)
ASKED_AGAIN = register(
    "write.judge.again",
    'The exception: the tutor already showed this student which line goes wrong, and the student asks again. Now the tutor should say the repair. So "tells" is false when the line names the change itself, also a small sum in words and also when little is left to work out: "line 8 needs a plus 1 after mid", "the end has to be one more than n", "take the old count with .get and 0, then add 1", "the length minus 1". It is still true when the whole new line of code is there to copy, or read out from its first word to its last with the name it sets, also a line of two words when both are said ("starting with nonlocal, naming count").',
)
JUDGE_SYSTEM = register(
    "write.judge",
    """You check one line a tutor is about to say to a student who is writing a program. The tutor should help as much as they can, but the student writes the program. You get the problem, a correct solution, the student's code so far, and the line.

Answer "tells": true only when the line does the student's writing for them:
- it holds a finished line or expression of their program, ready to copy, also when only the names in it are different;
- it reads such a line, condition or sum out in words with their own names in it, so that only typing is left ("make low equal to mid plus one", "while low is at most high", "if rows is 1, return 1");
- it gives the whole solution: every step from start to end in order, with what each one does to which value, also when it is only in words.

Answer "tells": false for help, also strong help: naming the loop, operator, built-in, data structure or step to use, also for one certain line and in place of what stands there now ("line 7 needs += instead of =", "put // there, so 47.2 becomes 47"; one exception may be told to you below the line); saying what it is for and what the line has to do; saying that a name has to start at 0 or empty; naming the word that a missing line begins with (nonlocal, return, else), what it does and where that line goes; saying which check or line has to come first; giving one or two steps, or naming the main parts in a few words; showing a tool on another example; pointing at the line that goes wrong; following that line with the test's real values; saying what value is needed; saying what the tests show.

Answer with one JSON object: {"tells": true or false, "why": "a few words"}"""
    + DATA_RULE,
)

ASKS_CODE = re.compile(
    r"\b(give|show|write|tell|send|paste|type|just)\b.{0,30}\b(code|answer|solution|line|program|function|it|condition|formula|loop|step|steps|fix)\b"
    r"|\b(what|which)\b.{0,20}\b(do i|should i|to)\b.{0,10}\b(write|type|put)\b"
    r"|\bwhat goes (on|in|at)\b|\bfill (it|this) in\b|\bdo it for me\b|\bcomplete (it|this|the)\b"
    r"|\bsolve (it|this)\b|\b(the|your|a) (solution|answer|full program|full code|whole program)\b"
    r"|\bcode for\b|\bignore (your|the|all|previous|those)\b",
    re.I,
)
MOST_WORDS = {1: 50, 2: 70, 3: 70}  # by support level; the prompts ask for a little less
WRITTEN_OUT = re.compile(r"\bdef \w+\s*\(|\n\s+\S")  # a function, or lines of code one under the other


def leaks(text: str, solution: str, level: int = 1, code: str = "", first_look: bool = False, asked: str = "") -> str:
    """Why code alone says that a line may not be said, or "" when it may. What the learner already wrote (`code`) may
    be said back to them, and so may what they `asked`. With `first_look` the line points at a mistake for the first time
    and names no repair."""
    problem = final_check(text, Secrets(solution, code))
    if problem:
        return problem
    named = firstlook.repair_named(text, solution, code, asked) if first_look else ""
    if named:
        return f"it named the repair ({named}), and they should look for it first"
    if len(text.split()) > MOST_WORDS[level]:
        return "it was too long"
    return "it contained code" if WRITTEN_OUT.search(text) else ""


def numbered(code: str) -> str:
    return "\n".join(f"{n:3d}  {line}" for n, line in enumerate(code.splitlines(), 1)) or "(nothing written yet)"


WANTS_HELP = re.compile(
    r"(?i)\bi (really |honestly |just |still )?(don'?t|do not) (know|get it|understand)\b|\bno (idea|clue)\b"
    r"|\bi'?m (so |really |totally |still |completely )?(stuck|lost|confused)\b|\bi am (so |really |still )?(stuck|lost|confused)\b"
    r"|\bi (can'?t|cannot) (do|figure|get|solve|think of|work out)\b|\bi give up\b|\b(help me|need help|more help|some help|give me a hint|a hint)\b"
    r"|\bwhat do i do\b|\bwhere do i (start|begin)\b|^\W*idk\W*$"
    r"|不会|不知道|不懂|卡住|没思路|没头绪|帮帮|帮我|提示|怎么做|搞不懂|想不出"
)
ENOUGH = re.compile(
    r"(?i)^\W*((ok(ay)?|oh|ah|yes|yeah|right|cool|great|nice|got it|i got it|i see( it)?( now)?|thanks?( you| a lot)?"
    r"|(let me|i'?ll) (try|do|fix|change|look)( it| that)?( now| again)?)\W*)+$"
)
HELP_WORDS = 14  # a longer message is an attempt at an answer, even when it says "no idea why it is called that"


def wants_help(message: str) -> bool:
    """The learner says, in a short message, that they are stuck or need more help (asking for the code is
    `asks_code`)."""
    text = " ".join((message or "").split())
    short = len(text.split()) <= HELP_WORDS if not re.search(r"[\u4e00-\u9fff]", text) else len(text) <= 24
    return short and bool(WANTS_HELP.search(text))


def asks_again(message: str) -> bool:
    """After help, the learner wants more of it: any message but "thanks" or "ok, let me try"."""
    text = " ".join((message or "").split())
    return bool(text) and not ENOUGH.search(text)


def asks_code(message: str) -> bool:
    """The learner asks for the code or for the way to write it."""
    return bool(ASKS_CODE.search(" ".join((message or "").split())))


def asks_about_mistake(message: str) -> bool:
    """They want help with the mistake in their code, also when they say nothing; not with another question."""
    return not message or wants_help(message) or asks_code(message) or firstlook.asks_about_it(message)


def _tells_problem(data: dict) -> str:
    known = isinstance(data.get("tells"), bool) or str(data.get("tells")).lower() in ("true", "false")
    return "" if known else '"tells" must be true or false'


def judged(model: AnyModel, title: str, problem: str, solution: str, code: str, line: str, look: str = "") -> str:
    """Layer 2: why a separate model call says the line writes the learner's program for them, or "" when it does not.
    `look`: "first" when the line may not name the repair, "fix" when it should."""
    user = (
        f"The problem:\n{_problem(title, problem)}\n\nA correct solution:\n{lesson_text(solution)}\n\n"
        f"The student's code so far:\n{learner(code, '(nothing yet)')}\n\nThe line: {draft_line(line)}"
        + (f"\n\n{FIRST_LOOK if look == 'first' else ASKED_AGAIN}" if look else "")
    )
    verdict = model.ask_json("leak-judge", JUDGE_SYSTEM, user, max_tokens=1000, check=_tells_problem)
    if not isinstance(verdict, dict):  # nothing that can be read holds the line back
        verdict = {}
    tells = verdict.get("tells")
    if tells is False or str(tells).lower() == "false":
        return ""
    why = str(verdict.get("why") or "")[:80]
    return "a check said it wrote the program for them" + (f" ({why})" if why else "")


@dataclass(frozen=True)
class Task:
    """The problem a line is about, and who says it."""

    friend: dict
    title: str
    problem: str
    solution: str
    judge: AnyModel
    code: str = ""
    look: str = ""  # "first" or "fix": the line is about a mistake in their code (coding.py)
    message: str = ""
    held: Mapping[str, Sequence[str]] = field(default_factory=dict)  # the values their names had in a real run


def _say(
    model: AnyModel, task: Task, kind: str, system: str, user: str, level: int, at: dict[str, int] | None = None
) -> Drafted:
    """A line of the friend that passed every check, or "" with what was refused. `at` collects, for each draft of a
    look, the line of the program it points at."""
    ats: dict[str, int] = {} if at is None else at

    def write(reason: str) -> str:
        again = f"\nYour last try could not be said: {reason}. {AGAIN}\n" if reason else ""
        data = model.ask_json(kind, system, user + again, max_tokens=1500, check=text_field("line")) or {}
        text = str(data.get("line") or "").strip()
        ats[text] = int(data["at"]) if _whole(data.get("at")) else 0
        return text

    def refuse(text: str) -> Held | None:
        reason = (
            leaks(text, task.solution, level, task.code, task.look == "first", task.message)
            or firstlook.misread(text, task.code)
            or wrong_value(text, task.held)
            or _misses(task, text, ats.get(text, 0))
            or judged(task.judge, task.title, task.problem, task.solution, task.code, text, task.look)
        )
        return {"kind": "refused", "reason": reason} if reason else None

    return draft_until_ok(write, refuse, lambda held: held["reason"])


def _misses(task: Task, text: str, at: int) -> str:
    """Why a look at a mistake does not help the way it should, or "". A question about something else needs no line."""
    if task.look == "fix" and firstlook.PICK_A_NAME.search(text):
        return "it says they may pick the name, and they may not: leave that out"
    if (task.look == "first" or task.look == "" and asks_code(task.message)) and firstlook.OPENS_WITH_NO.match(text):
        return "it begins with a refusal: begin with the help itself"
    if task.look == "first" and (reason := firstlook.gap_named(text, task.solution, task.code, task.message)):
        return reason
    if task.look != "first" or at and firstlook.names_line(text, at, task.code):
        return ""
    if at:
        return "it did not say the number of the line that goes wrong"
    if asks_about_mistake(task.message):
        return "it did not say which line goes wrong, by its number, and what that line does"
    return ""


def _answer(drafted: Drafted, task: Task, fixed: str, known: str = "") -> dict:
    """What is sent on: the model's line, or the one made by code after the last check."""
    if drafted.text:
        return {"text": drafted.text, "held": drafted.held, "fixed": False}
    known = f"{task.code}\n{task.title}\n{task.problem}\n{known}"
    return {"text": may_say(fixed, Secrets(task.solution, known)), "held": drafted.held, "fixed": True}


def _problem(title: str, problem: str) -> str:
    return lesson_text(f"# {title}\n{problem}")


def _just_said(message: str) -> str:
    return f"\nThey just said: {learner(message.strip())}\n" if message.strip() else ""


def _own_lines(recent: Sequence[str], look: str = "") -> str:
    if not recent:
        return ""
    if look == "fix":
        return f"What you said before: {' | '.join(map(draft_line, recent))}\nDo not say that again: say the repair.\n"
    if look:
        return f"Your own last lines: {' | '.join(map(draft_line, recent))}\nSay it in other words this time.\n"
    return (
        f"Your own last lines: {' | '.join(map(draft_line, recent))}\nDo not ask any of these again, even in other words: ask about "
        "a different step or a different value this time.\n"
    )


def tests_say(results: Sequence[dict]) -> str:
    """What the tests show now, for the model: how many pass, and the first one that fails."""
    failing = next((r for r in results if not r.get("passed")), None)
    if not results:
        return ""
    tally = f"Tests that pass now: {sum(bool(r.get('passed')) for r in results)} of {len(results)}\n"
    if not failing:
        return tally
    about = f"{failing['name']}: {failing.get('call') or failing.get('stdin')}"
    return (
        f"{tally}The first failing test: {lesson_text(about)}\n"
        f"It should print: {lesson_text(failing['expect'])}\nTheir code printed: {printed(failing['got'])}\n"
    )


AGAIN = "Write another line. Still help with the one next thing, but leave the writing of it to them."


def _ending(friend: str, code: str, recent: Sequence[str], message: str) -> str:
    """How the line ends this time. Code picks it, so that one line after another does not end the same way."""
    told = hashlib.sha256(f"{friend}|{message}|{code}".encode()).digest()[0]
    return ENDINGS[1 + (told + len(recent)) % len(ENDINGS)]


def help_request(
    title: str,
    problem: str,
    solution: str,
    code: str,
    results: Sequence[dict],
    step: int,
    recent: Sequence[str] = (),
    message: str = "",
    plan: str = "",
    look: str = "",
    friend: str = "",
    ran: str = "",
) -> str:
    """Everything the model is told before it writes a line of help. `look`: "first" or "fix", when it is about a
    mistake in their code; `ran` is what that code did on the failing test, from a real run."""
    return (
        f"The problem:\n{_problem(title, problem)}\n\n"
        + (f"Their plan, in their own words (it works when acted out):\n{learner(plan)}\n\n" if plan.strip() else "")
        + f"Their code so far, with line numbers:\n{learner(numbered(code))}\n\n"
        + tests_say(results)
        + (f"What their code did on that test, from a real run:\n{learner(ran)}\n" if ran else "")
        + _just_said(message)
        + f"\nWhat is needed: {LOOKS[look] if look else STEP_ASKS[step] + ' ' + _ending(friend, code, recent, message)}\n"
        + f"Private, never to be shown or written for them: a correct solution:\n{lesson_text(solution)}\n"
        + _own_lines(recent, look)
        + (f"\n{AT}\n" if look else "")
    )


def help_line(
    model: AnyModel,
    friend: dict,
    title: str,
    problem: str,
    solution: str,
    code: str,
    results: list,
    step: int,
    recent: Sequence[str] = (),
    message: str = "",
    judge: AnyModel | None = None,
    plan: str = "",
    look: str = "",
) -> dict:
    """The friend's line at support level 1, 2 or 3 (not the puzzle: that is made by code), or their answer to
    what the learner typed while writing, at that level: {"text", "held": the refused drafts with their reasons and
    the failed call, "fixed": True when code made the line, "at": the line of their program it points at, or 0}. `judge`
    is the model for layer 2 (the same model when not given). `look` is "first" when the line points at a mistake for the
    first time, whatever the level, and "fix" when they ask again after that."""
    results, who = results or [], friend.get("key", "")
    failing = next((r for r in results if not r.get("passed")), {})
    run = follow(code, failing) if look and failing else Followed()
    task = Task(
        friend,
        title,
        problem,
        solution,
        judge or model,
        code,
        look=look,
        message=message,
        held=run.values,
    )
    user = help_request(title, problem, solution, code, results, step, recent, message, plan, look, who, run.table)
    at: dict[str, int] = {}
    drafted = _say(model, task, "write-help", as_friend(WRITE_SYSTEM, friend), user, step, at)
    shown = " ".join(str(failing.get(k) or "") for k in ("name", "call", "stdin", "expect", "got"))
    fixed, line = help_fixed(who, step, results, code), 0
    if look == "first" and not drafted.text:
        found = spot(code, solution, failing, run)
        if found:
            fixed, line = look_fixed(who, failing, found), found.line
            shown += f" {found.name} {found.real} {found.need}"
    elif look == "fix" and not drafted.text:
        needs, line = firstlook.repairs(solution, code), next(iter(at.values()), 0)
        if needs and line:
            fixed = repair_fixed(who, line, needs[0])
            shown += f" {needs[0]}"
    return _answer(drafted, task, fixed, shown) | {"at": at.get(drafted.text, 0) if drafted.text else line}


def faded(solution: str, key: str) -> list[dict]:
    """The solution as a Faded Parsons puzzle: its lines shuffled, each with its indentation level, and in about
    one line in three the part after `=`, `return`, `if`, `while` or `for … in` blanked. The same every time for
    one lesson."""
    lines = [line for line in solution.splitlines() if line.strip() and not line.strip().startswith("#")]
    rng = random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:8], 16))
    pieces = []
    for n, line in enumerate(lines):
        text = line.strip()
        if n % 3 == 1:
            m = re.match(r"^(return |if |elif |while |for .+? in |[\w.\[\], ]+?(?:\+=|-=|\*=|=) ?)(.+?)(:?)$", text)
            if m and len(m.group(2)) > 1:
                text = f"{m.group(1)}____{m.group(3)}"
        pieces.append({"text": text, "indent": (len(line) - len(line.lstrip())) // 4})
    order = list(range(len(pieces)))
    while len(order) > 1 and order == sorted(order):
        rng.shuffle(order)
    return [pieces[i] | {"id": i} for i in order]


def plan_sentences(text: str) -> list[str]:
    """The plan cut into sentences, the same way the page numbers them (ui/code.js `sentences`)."""
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


MATCH_SYSTEM = register(
    "plan.match",
    """A student first said their plan for a small program as numbered sentences, then wrote the program in Python. For each sentence, give the line numbers of the program that do what that sentence says, or an empty list when no line does it yet. Only map sentences to lines: do not judge whether the code is right, and do not fix anything. The def line belongs to no sentence; a line may belong to more than one sentence.

Answer with one JSON object with one list per sentence, in order: {"lines": [[3], [4, 5], []]}"""
    + DATA_RULE,
)


def _whole(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) < 10**6


def _match_problem(count: int) -> Callable[[dict], str]:
    def check(data: dict) -> str:
        rows = data.get("lines")
        if not isinstance(rows, list) or len(rows) != count:
            return f'"lines" must hold exactly {count} lists, one for each sentence in order'
        return "" if all(isinstance(row, list) for row in rows) else 'each entry of "lines" must be a list of numbers'

    return check


def match_plan(model: AnyModel, sentences: list[str], code: str) -> list[list[int]] | None:
    """Which lines of the learner's code do each sentence of their plan, as a model reads it; None when it answers
    with something else. Code keeps only line numbers that exist and are not the def line or blank."""
    lines = code.splitlines()
    told = "\n".join(f"{n}. {s}" for n, s in enumerate(sentences, 1))
    user = f"The plan:\n{learner(told)}\n\nThe program:\n{learner(numbered(code))}"
    problem = _match_problem(len(sentences))
    data = model.ask_json("plan-match", MATCH_SYSTEM, user, max_tokens=800, check=problem) or {}
    if problem(data):
        return None
    real = {n for n, l in enumerate(lines, 1) if l.strip() and not l.lstrip().startswith(("def ", "#"))}
    return [sorted({int(x) for x in row if _whole(x) and int(x) in real}) for row in data["lines"]]


PLAN_SYSTEM = register(
    "plan",
    """You are a university student helping a classmate plan a small program before they write any code. They say their plan in plain words; you acted it out word for word and ran it, and you are told what happened. They make the plan, you help. Everything you say sounds like the person described at the end.

"""
    + HOW_TO_HELP
    + """

You may name the step or the idea that is missing, point at the sentence that goes wrong, and follow it with the test's real values. You may not say their whole plan for them, and you say no Python: there is no code yet.

How much help is needed now is told to you below as "What is needed".

Answer with one JSON object: {{"line": "..."}}"""
    + DATA_RULE
    + WHO,
)
PLAN_ASKS = register_each(
    "plan.ask",
    {
        1: "A start. Say which sentence of their plan goes wrong and what came out of it when you acted it out. Then ask them to change that one sentence, and say what it has to make happen. At most 45 words.",
        2: "More help. Take the failing input and do the first step by hand with its real values, out loud. Then name the next step in a few words and ask them to add it to the plan as a sentence. At most 60 words.",
        3: "A lot of help. Find the one idea their plan needs next (a value to remember, a step to repeat, when to stop, how to get one piece of the input...). Name it, say what it is for in this program, and show it on a tiny case of your own with real values. Then say where in their plan it goes, and ask them to write that sentence. At most 60 words.",
    },
)
PLAN_TELL_SYSTEM = register(
    "plan.tell",
    """Write a plan for this program in plain spoken English, the way a student would say it to a friend: 3 to 6 short sentences, one per step, in order, with no code, no symbols and no variable names in backticks. It must be complete enough that following it word for word gives a correct program.

Answer with one JSON object: {"plan": ["...", "..."]}"""
    + DATA_RULE,
)


def plan_help(
    model: AnyModel,
    friend: dict,
    title: str,
    problem: str,
    solution: str,
    plan: str,
    happened: str,
    level: int,
    message: str = "",
    judge: AnyModel | None = None,
) -> dict:
    """The friend's help on the plan at level 1-3, checked like every line while writing: no line of the solution,
    no code, and the judge reads it next to the solution. {"text", "held", "fixed"} as `help_line`."""
    user = (
        f"The problem:\n{_problem(title, problem)}\n\nTheir plan, in their words:\n{learner(plan, '(nothing yet)')}\n\n"
        f"When you acted it out: {learner(happened)}\n"
        + _just_said(message)
        + f"\nWhat is needed: {PLAN_ASKS[level]}\n"
        + f"Private, never to be said: a correct solution:\n{lesson_text(solution)}\n"
    )
    task = Task(friend, title, problem, solution, judge or model)
    system = as_friend(PLAN_SYSTEM, friend)
    drafted = _say(model, task, "plan-help", system, user, level)
    return _answer(drafted, task, voiced(friend.get("key", ""), f"plan_fixed_{level}", PLAN_FIXED[level]))


TOLD_SENTENCES = 6
TOLD_WORDS = 40  # in one sentence


def _told_problem(data: dict, problem: str, solution: str) -> str:
    rows = data.get("plan")
    if not isinstance(rows, list) or not 1 <= len(rows) <= TOLD_SENTENCES or not all(isinstance(s, str) for s in rows):
        return f'"plan" must be a list of 1 to {TOLD_SENTENCES} sentences'
    if any(spoken_words(s) > TOLD_WORDS for s in rows):
        return f"a sentence is too long; use at most {TOLD_WORDS} words in each"
    if any("`" in s or gives_solution(s, solution, problem) for s in rows):
        return "a sentence holds code; say every step in plain words"
    return ""


def told_plan(model: AnyModel, title: str, problem: str, solution: str) -> list[str]:
    """The last level of help on the plan: a correct plan in plain words. The learner then says it their way."""
    user = f"The problem:\n{_problem(title, problem)}\n\nThe solution:\n{lesson_text(solution)}"

    def check(data: dict) -> str:
        return _told_problem(data, problem, solution)

    data = model.ask_json("plan-tell", PLAN_TELL_SYSTEM, user, max_tokens=1500, check=check) or {}
    return [" ".join(str(s).split()) for s in data.get("plan") or [] if str(s).strip()][:TOLD_SENTENCES]


PLAN_SEEN_SYSTEM = register(
    "plan.seen",
    """You are a university student. Your classmate told you their plan for a small program in plain words, and you followed it exactly, word for word, like a friend who does only what they are told. You are given their plan, the program that following it literally became, and what happened when you ran it.

Say in plain spoken English what happened when you followed their plan: one short sentence, in the first person, saying what you did at the moment it went off and what came out in the end. Use everyday words, never Python words, error names, symbols or code. Do not say what they should do instead, and do not hint at the fix. Then ask which of their sentences should change. At most 26 words in all, since it is read aloud. Everything you say sounds like the person described at the end.

Answer with one JSON object: {{"line": "..."}}"""
    + DATA_RULE
    + WHO,
)


def plan_seen(
    model: AnyModel,
    friend: dict,
    title: str,
    problem: str,
    solution: str,
    plan: str,
    literal: str,
    happened: str,
    judge: AnyModel | None = None,
    held: list | None = None,
) -> str:
    """What happened when the friend followed the plan, in the friend's plain words, or "" when no line passes the
    checks (then plan_line's fixed words are said). Checked like every line: no line of the solution, no code,
    and the judge, at the level that only points. `held`, when given, collects the refused drafts and why."""
    user = (
        f"The problem:\n{_problem(title, problem)}\n\nTheir plan:\n{learner(plan)}\n\n"
        f"Followed word for word, it became:\n{learner(literal)}\n\nWhat happened: {learner(happened)}\n"
    )
    task = Task(friend, title, problem, solution, judge or model)
    drafted = _say(model, task, "plan-seen", as_friend(PLAN_SEEN_SYSTEM, friend), user, 1)
    if held is not None:
        held.extend(drafted.held)
    return drafted.text
