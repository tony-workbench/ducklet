"""The first step of a code lesson: the learner writes the program, and the friend helps them get there themselves.

Nobody presses a button for help. The friend watches how the learner is doing (`coding.py` keeps a support level per
attempt) and gives more help only when the learner is stuck, less once they move again:
  1. look:    points them at the first failing test: what should come out, what came out, what their code does
  2. by hand: works the failing input by hand with them: the friend does the first step out loud, they do the next
  3. teach:   names the one idea or tool they are missing and shows it on a different, tiny example, then asks how
              they would use it in their own code. A question alone cannot give someone a piece they do not have.
  4. puzzle:  the solution's lines, shuffled, with parts blanked out (a Faded Parsons puzzle), once; after it, the
              friend teaches again on the one line of their code where the failing test goes wrong
Stuck means: two runs in a row without a new test passing, saying they do not know or need help, asking for the
code a second time, or sitting still for a while with failing tests. A new test passing lowers the level by one.

Nothing the friend says may hand over the learner's own solution. Four layers stand between the model and the learner:
  1. Code checks every line: it must end with a question, be short, contain no line of the solution and none of its
     expressions (`n % 10` may not be said; `1234 % 10` on another example may), and nothing that looks like code.
  2. A second, separate model call reads the line and the solution and answers one question: does this line write
     the learner's code for them? If it does, the line is written again. After three refused drafts a fixed
     question is said; if a call fails, the fixed question is said too.
  3. The model sees the solution only where it needs it: level 1 is about the test, so it is written without it.
  4. A learner who asks for the code, or asks whether a line is right, gets a fixed answer chosen by code that
     sends them back to the tests; no model is asked.
"""

from __future__ import annotations

import hashlib
import random
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .llm import AnyModel

WRITE_SYSTEM = """You are {name}, a university student sitting next to a classmate who is writing a small program for a homework problem. You are not their teacher and you never write their code. Your job is that they end up understanding the problem well enough to write it themselves, without looking the answer up somewhere else.

Your manner: {persona}

How much you help is decided for you, from how stuck they are, and told to you below as "What is needed". Give exactly that much. A question alone does not help someone who is missing a piece of knowledge: when you are asked to teach, really teach the idea, plainly and correctly, on your own small example, and then hand the last step back to them.

Never write their code or any line of it, never apply the idea to their own variables or to the test's values for them, never say whether their code is right.

Speak in plain spoken English, at most three short sentences, ending with a question. No code blocks, no lists, no praise.

Answer with one JSON object: {{"line": "..."}}"""

LEVELS = {1: "look", 2: "by hand", 3: "teach", 4: "puzzle"}
STEP_ASKS = {
    1: "They are just starting to struggle. Point their attention at the first failing test: what it should print and what their code printed. If they have a plan, name the sentence of their plan that part of the code should do, and ask which line of their code does it.",
    2: "They are stuck. Work the failing test's input by hand together: do the very first step yourself, out loud, with the real values, then ask them to do the next step by hand. Do only that first step.",
    3: "They are stuck because a piece is missing: often their plan says it in words, but they do not know the Python for it. Compare their code with the solution and find the one idea or tool they need next (an operator, a pattern, what a loop has to remember, a base case...). Teach it: name it plainly, with its Python name or symbol when it has one, and show it working on a different, tiny case with real small values and other names than this problem: what goes in and what comes out (for example: 47 % 10 gives 7). An everyday picture may follow in a few words, never instead of the case. Then ask how they could use it in their own code. Do not apply it to their variables or this problem's values.",
    4: "They have had the puzzle and are still stuck. Find the one line of their code where the first failing test goes wrong. Say its line number and, in one sentence, what that line really does with the failing input, step by step with the real values. Then ask what they meant that line to do. Do not say what it should do instead, not even through a comparison or a story: seeing what it really does is their clue.",
}
FIXED = {
    1: "Let's try the first test that fails. Walk me through what your code does with that input, line by line?",
    2: "Can you do it by hand first? With the first test's input, what are the steps you'd take, one by one?",
    3: "Can you do it by hand first? With the first test's input, what are the steps you'd take, one by one?",
    4: "Which line is the first one that does something different from what you'd do by hand?",
}
JUDGE_SYSTEM = """You check one line a tutor is about to say to a student who is writing a program. The tutor must never write the student's program for them. You get the problem, a correct solution, the student's code so far, how much help the tutor is allowed to give, and the line.

Answer "tells": true when the line writes the student's code for them, in code or in plain words: a line or expression of the solution applied to the student's own variables or to the problem's test values, what a specific line of theirs should be, or the whole order of steps of the solution. Also true when it says whether the student's code or idea is right or wrong.

{allowed}

Answer with one JSON object: {"tells": true or false, "why": "a few words"}"""
JUDGE_ALLOWED = {
    "ask": "At this level the tutor may only point and ask. So also true when the line names which operation, loop, condition, formula, built-in or data structure to use. A question that only asks the student to work something out by hand, to look at what their own code does, or to say what a test needs is false.",
    "teach": "At this level the tutor may teach: naming an operator, built-in or pattern and showing what it does on a separate small example with other values and names is allowed and is false. Only writing the student's own line, or applying the idea to their variables or the test's values, is true.",
}

ASKS_CODE = re.compile(r"\b(give|show|write|tell|send|paste|type|just)\b.{0,30}\b(code|answer|solution|line|program|function|it|condition|formula|loop|step|steps|fix)\b"
                       r"|\b(what|which)\b.{0,20}\b(do i|should i|to)\b.{0,10}\b(write|type|put)\b"
                       r"|\bwhat goes (on|in|at)\b|\bfill (it|this) in\b|\bdo it for me\b|\bcomplete (it|this|the)\b"
                       r"|\bsolve (it|this)\b|\b(the|your|a) (solution|answer|full program|full code|whole program)\b"
                       r"|\bcode for\b|\bignore (your|the|all|previous|those)\b", re.I)
ASKS_RIGHT = re.compile(r"\b(is|was|am|are)\b.{0,40}\b(right|correct|wrong|ok|okay|good)\b|\bdoes (this|that|it) work\b"
                        r"|\b(right|correct)\s*\?|\bshould (it|this|that|i)\b.{0,30}\bbe\b", re.I)
SAY_CODE = "I won't write it for you, but we can get there. Pick the first test that fails: what should come out, and what does your code give right now?"
SAY_RIGHT = "Run the tests and they'll tell you! Before you do: what do you expect your code to print for the first test?"
SAY_FAILING = "That's for the tests to say, not me. Take the test \"{name}\": what does your code do with that input, one line at a time?"

START = "What does it need to do? Say it in your own words."
RAN_ALL = "All {n} tests pass! Now walk me through it? I want to see it run, step by step."
RAN_SOME = "Look at \"{name}\". What does your code do with that input?"
RAN_NONE = "There are no tests to run yet."
RAN_ERROR = "It stopped with {error}. What do you think happened there?"
MAX_WORDS = 45
MAX_TEACH = 70
CODE_LIKE = re.compile(r"(\b(def|return|for|while|if|elif|else|import|lambda|print)\b.*[:(=]|[=!<>]=|\+=|-=|\[[^\]]*\]|\w\(|\)\s*:|`)")


def _norm(line: str) -> str:
    return re.sub(r"\s+", "", line)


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
            key = _norm(part).strip("()")
            if len(key) >= 3 and re.search(r"[A-Za-z_]", key) and re.search(r"[-+*/%<>=!\[(.]", key):
                out.add(key)
    return sorted(out, key=len, reverse=True)


def leaks(text: str, solution: str, level: int = 1, code: str = "") -> str:
    """Why a line may not be said, or "" when it may. A teaching line (level 3 or 4) may be a little longer. What
    the learner already wrote (`code`) may be said back to them."""
    if not text.strip():
        return "it was empty"
    if len(text.split()) > (MAX_TEACH if level >= 3 else MAX_WORDS):
        return "it was too long"
    if "?" not in text:
        return "it did not ask anything"
    flat, theirs = _norm(text), _norm(code)
    for line in solution.splitlines():
        key = _norm(line)
        if key in theirs:
            continue
        # a short line counts when it is code, such as count=0; a lone keyword line such as else: does not
        if (len(key) >= 8 or len(key) >= 4 and re.search(r"[=(\[]", key)) and key in flat:
            return "it gave away a line of the solution"
    for key in expressions(solution):
        if key in flat and key not in theirs:
            return "it gave away a part of the solution"
    if CODE_LIKE.search(text):
        return "it contained code"
    return ""


def numbered(code: str) -> str:
    return "\n".join(f"{n:3d}  {line}" for n, line in enumerate(code.splitlines(), 1)) or "(nothing written yet)"


WANTS_HELP = re.compile(r"(?i)\bi (really |honestly |just |still )?(don'?t|do not) (know|get it|understand)\b|\bno (idea|clue)\b"
                        r"|\bi'?m (so |really |totally |still |completely )?(stuck|lost|confused)\b|\bi am (so |really |still )?(stuck|lost|confused)\b"
                        r"|\bi (can'?t|cannot) (do|figure|get|solve|think of|work out)\b|\bi give up\b|\b(help me|need help|more help|some help|give me a hint|a hint)\b"
                        r"|\bwhat do i do\b|\bwhere do i (start|begin)\b|^\W*idk\W*$"
                        r"|不会|不知道|不懂|卡住|没思路|没头绪|帮帮|帮我|提示|怎么做|搞不懂|想不出")
HELP_WORDS = 14  # a longer message is an attempt at an answer, even when it says "no idea why it is called that"


def wants_help(message: str) -> bool:
    """The learner says, in a short message, that they are stuck or need more help (asking for the code is
    `learner_turn`)."""
    text = " ".join((message or "").split())
    short = len(text.split()) <= HELP_WORDS if not re.search(r"[\u4e00-\u9fff]", text) else len(text) <= 24
    return short and bool(WANTS_HELP.search(text))


def learner_turn(message: str) -> str:
    """The fixed answer for a learner who asks for the code or asks whether something is right, else ""."""
    text = " ".join((message or "").split())
    if ASKS_CODE.search(text):
        return SAY_CODE
    if ASKS_RIGHT.search(text) or CODE_LIKE.search(text) and "?" in text:
        return SAY_RIGHT
    return ""


def judged(model: AnyModel, title: str, problem: str, solution: str, code: str, line: str, level: int = 1) -> str:
    """Layer 2: why a separate model call says the line writes the learner's code for them, or "" when it does not.
    From level 3 the friend may teach a tool on another example; below it they may only point and ask."""
    system = JUDGE_SYSTEM.replace("{allowed}", JUDGE_ALLOWED["teach" if level >= 3 else "ask"])
    verdict = model.ask_json("leak-judge", system,
                             f"# {title}\n{problem}\n\nA correct solution:\n{solution}\n\nThe student's code so far:\n"
                             f"{code.strip() or '(nothing yet)'}\n\nThe line: {line}", max_tokens=1000) or {}
    tells = verdict.get("tells")
    if tells is False or str(tells).lower() == "false":
        return ""
    return "a check said it told them what to write" + (f" ({str(verdict.get('why'))[:80]})" if verdict.get("why") else "")


def help_line(model: AnyModel, friend: dict, title: str, problem: str, solution: str, code: str, results: list, step: int,
              recent: Sequence[str] = (), message: str = "", judge: AnyModel | None = None, plan: str = "") -> dict:
    """The friend's line at support level 1, 2, 3 or 4 (not the puzzle: that is made by code), or their answer to
    what the learner typed while writing, at that level: {"text", "held": [why each refused draft could not be
    said], "fixed": True when a fixed line was said}. `judge` is the model for layer 2 (the same model when not
    given)."""
    failing = next((r for r in results or [] if not r.get("passed")), None)
    fixed = "" if wants_help(message) else learner_turn(message)
    if fixed == SAY_CODE and step >= 3:  # stuck enough to be taught: the model teaches, and the checks still hold
        fixed = ""
    who = friend.get("key", "")
    if fixed == SAY_RIGHT and failing:
        return {"text": voiced(who, "say_failing", SAY_FAILING, name=failing["name"]), "held": [], "fixed": True}
    if fixed:
        return {"text": voiced(who, SAID_BY_CODE[fixed], fixed), "held": [], "fixed": True}
    user = (f"# {title}\n{problem}\n\n" + (f"Their plan, in their own words (it works when acted out):\n{plan.strip()}\n\n" if plan.strip() else "")
            + f"Their code so far, with line numbers:\n{numbered(code)}\n\n"
            + (f"The first failing test: {failing['name']}: {failing.get('call') or failing.get('stdin')}\n"
               f"It should print: {failing['expect']}\nTheir code printed: {failing['got'] or '(nothing)'}\n" if failing else "")
            + (f"\nThey just said: {message.strip()}\n" if message.strip() else "")
            + f"\nWhat is needed: {STEP_ASKS[step]}\n"
            + (f"Private, never to be shown or written for them: a correct solution:\n{solution}\n" if step != 1 else "")
            + (f"Your own last lines: {' | '.join(recent)}\nDo not ask any of these again, even in other words: ask about "
               "a different step or a different value this time.\n" if recent else ""))
    system = WRITE_SYSTEM.format(name=friend["name"], persona=friend["persona"])
    held, redo = [], ""
    for _ in range(3):
        try:
            text = str((model.ask_json("write-help", system, user + redo, max_tokens=1500) or {}).get("line", "")).strip()
            reason = leaks(text, solution, step, code) or judged(judge or model, title, problem, solution, code, text, step)
        except Exception as exc:  # noqa: BLE001 - when a call fails, the fixed question is said instead
            held.append(type(exc).__name__)
            break
        if not reason:
            return {"text": text, "held": held, "fixed": False}
        held.append(reason)
        redo = (f"\nYour last try could not be said: {reason}. Write a different line"
                + (": teach on your own example, never on their variables or this problem's values.\n" if step >= 3 else " that only asks, and names no step of the solution.\n"))
    return {"text": voiced(who, f"fixed_{step}", FIXED[step]), "held": held, "fixed": True}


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


def ran_line(results: list[dict], who: str = "") -> str:
    """The friend's fixed words after the tests run."""
    n = len(results)
    if not n:
        return voiced(who, "ran_none", RAN_NONE)
    passed = sum(r["passed"] for r in results)
    if passed == n:
        return voiced(who, "ran_all", RAN_ALL, n=n)
    errors = [r for r in results if r.get("error")]
    if errors and len(errors) == n:
        return voiced(who, "ran_error", RAN_ERROR, error=errors[0]["error"].split(" (line")[0].split(":")[0])
    first = next(r for r in results if not r["passed"])
    return voiced(who, "ran_some", RAN_SOME, passed=passed, n=n, name=first["name"])


# --- understand and plan: before any code ---------------------------------------------------------------------
# Most beginner mistakes start before the code: the problem was not understood, or there was no plan (Loksa et al.
# 2016, "Programming, problem solving, and self-awareness"). So a problem starts with working one example by hand,
# then saying the plan in plain words. The friend acts the plan out word for word (actout.py) and runs it on the
# tests, so the plan is checked by code before a line of Python is written.

UNDERSTAND_ASK = "Before any code: what should {call} give? And how did you work it out?"
UNDERSTAND_ASK_INPUT = "Before any code: if someone types {stdin}, what should it print? And how did you work it out?"
UNDERSTAND_RIGHT = "Yes, that's what it should give. Now tell me your plan in plain words: how would you get there, step by step?"
UNDERSTAND_WRONG = "Hmm, not quite what the problem asks. Read it once more: what should {call} give?"
UNDERSTAND_SHOWN = "It should give {expect}. Look at the problem again and see why. Then tell me your plan in plain words: how would you get there?"

WRITE_START = "Now turn each sentence of your plan into Python."
PLAN_ALL = "I did exactly what you said, and it works on all {n} tests! Now let's write your plan in Python."
PLAN_STUCK = "I did exactly what you said, but I got stuck: you never said what {name} starts as. What should it start as?"
PLAN_ERROR = "I did exactly what you said, and it stopped: {error}. Which of your sentences should change?"
PLAN_VALUE = "I did exactly what you said. With {call} I got {got}, but it should be {expect}. Watch my {name}: which sentence made it go that way?"
PLAN_RESULT = "I did exactly what you said. With {call} I got {got}, but it should be {expect}. Which sentence should change?"
PLAN_EMPTY = "I couldn't turn that into steps yet. Can you tell me the first thing to do, then the next?"

PLAN_SYSTEM = """You are {name}, a university student helping a classmate plan a small program before they write any code. They say their plan in plain words; you acted it out word for word and ran it, and you are told what happened. You are not their teacher and you never write their plan or their code for them. Your job is that they end up with a plan they understand, made by them.

Your manner: {persona}

How much you help is decided for you, from how stuck they are, and told to you below as "What is needed". Give exactly that much. When you are asked to teach, really teach the idea, plainly and correctly, on your own small example, and then hand the last step back to them.

Speak in plain spoken English, at most three short sentences, ending with a question. No code, no lists, no praise.

Answer with one JSON object: {{"line": "..."}}"""
PLAN_ASKS = {
    1: "Their plan does not work yet. Using what happened when you acted it out, point at the one sentence of their plan where it goes wrong and ask what it should say instead.",
    2: "They are stuck. Work the failing input by hand together: do the very first step yourself, out loud, with the real values, then ask them to do the next step by hand and say it as a sentence of their plan.",
    3: "They are stuck because an idea is missing. Compare their plan with the solution and find the one idea they need next (a value to remember, a step to repeat, when to stop, how to get one piece of the input...). Teach it: name it plainly and show it working on a different, tiny case with real small values. Then ask how it fits into their plan. Do not say their plan for them.",
}
PLAN_FIXED = {
    1: "Which of your sentences is the first one that does something different from what you'd do by hand?",
    2: "Let's do it by hand with the first test's input. What's the very first thing you'd do, and then?",
    3: "Look at the example card: which of its steps is missing from your plan?",
}
PLAN_TELL_SYSTEM = """Write a plan for this program in plain spoken English, the way a student would say it to a friend: 3 to 6 short sentences, one per step, in order, with no code, no symbols and no variable names in backticks. It must be complete enough that following it word for word gives a correct program.

Answer with one JSON object: {"plan": ["...", "..."]}"""


# The fixed lines each friend says most often, in their own voice: the same facts, five ways of saying them. A friend
# or a line missing here says the plain line above.
VOICED = {
    "leo": {
        "understand_ask": "Before any code. What should {call} give? Small steps, in your head.",
        "understand_ask_input": "Before any code. Someone types {stdin}. What should it print? Small steps.",
        "understand_right": "Right. That's it. Now the plan, in plain words. What do you do first, then next?",
        "understand_wrong": "Hm. Not what the problem asks. Read it again. What should {call} give?",
        "understand_shown": "It should give {expect}. Check the problem and see why. Then the plan, in plain words?",
        "plan_all": "I did exactly what you said. All {n} tests pass. Now the Python.",
        "plan_empty": "I couldn't turn that into steps. What's the first thing to do? Then the next?",
        "ran_all": "All {n} pass. Walk me through it, step by step?",
        "write_start": "Your plan, one sentence at a time. Into Python.",
    },
    "rin": {
        "understand_ask": "Before we write anything, what should {call} give? And how did you arrive at it?",
        "understand_ask_input": "Before we write anything: if someone types {stdin}, what should it print? And how did you arrive at it?",
        "understand_right": "Yes, that's precisely what it should give. Now, in plain words, what are your steps to get there?",
        "understand_wrong": "Not quite what the problem asks, I'd say. Read it once more: what exactly should {call} give?",
        "understand_shown": "It should give {expect}. Do reread the problem and see why. Then, in plain words, what would your steps be?",
        "plan_all": "I followed your words exactly, and all {n} tests pass. Shall we put it into Python?",
        "plan_empty": "I couldn't quite turn that into steps. What is the first thing to do, and what follows from it?",
        "ran_all": "All {n} tests pass. Would you take me through it, one step at a time?",
        "write_start": "Now each sentence of your plan becomes Python, one at a time.",
    },
    "kai": {
        "understand_ask": "Warm-up round before any code! What should {call} give? And how'd you get it?",
        "understand_ask_input": "Warm-up round before any code! Someone types {stdin}: what should it print? And how'd you get it?",
        "understand_right": "Yes! Spot on! Now the game plan, in plain words: what's your first move, then the next?",
        "understand_wrong": "Ooh, close, but not what the problem's after. Have another look: what should {call} give?",
        "understand_shown": "It's {expect}! Have a squiz at the problem and see why. Then what's your game plan, step by step?",
        "plan_all": "I did exactly what you said and it won all {n} tests! Let's go turn it into Python!",
        "plan_empty": "Mate, I couldn't make moves out of that yet. What's the first move, then the next?",
        "ran_all": "All {n} tests, green! Run me through the replay, step by step?",
        "write_start": "Game time! Turn each line of your plan into Python, one move at a time.",
    },
    "roxy": {
        "understand_ask": "No code yet. What should {call} give? How'd you get it?",
        "understand_ask_input": "No code yet. Someone types {stdin}. What prints? How'd you get it?",
        "understand_right": "Yeah. That's it. Now say the plan. Plain words. Step by step.",
        "understand_wrong": "No. Read the problem again. What should {call} give?",
        "understand_shown": "It's {expect}. Look at the problem, see why. Then say your plan.",
        "plan_all": "Did exactly what you said. All {n} pass. Huh. Okay, Python now.",
        "plan_empty": "Couldn't do anything with that. First step? Then?",
        "ran_all": "All {n} pass. Fine. Walk me through it.",
        "write_start": "Now Python. One sentence at a time.",
    },
    "mia": {
        "understand_ask": "Ooh, before any code: what should {call} give? And how did you work it out?",
        "understand_ask_input": "Ooh, before any code: if someone types {stdin}, what should it print? And how did you work it out?",
        "understand_right": "Yes, that's it! Okay so now tell me your plan in plain words, like a recipe: what first, then what?",
        "understand_wrong": "Hmm, I don't think that's what the problem asks. Let's read it again together: what should {call} give?",
        "understand_shown": "It should give {expect}! Look at the problem again and see why. Then tell me your plan, like a recipe?",
        "plan_all": "I did exactly what you said, and it works on all {n} tests! Ooh, now let's write it in Python!",
        "plan_empty": "Hmm, I couldn't turn that into steps yet. What's the very first thing you'd do, and then?",
        "ran_all": "All {n} tests pass! Okay, now walk me through it? I want to watch it run, step by step.",
        "write_start": "Okay, now let's turn each sentence of your plan into Python, like following a recipe!",
    },
}


# What each friend says when no model line can be said (every draft failed the checks, or there is no AI service),
# and the answers chosen by code. The same facts as the plain lines above, in their own voice.
FALLBACK = {
    "leo": {
        "fixed_1": "Take the first test that fails. Walk me through your code with that input. Line by line.",
        "fixed_2": "By hand first. The first test's input. What's step one? Then step two?",
        "fixed_3": "Try it by hand with the first test's input. What do you do first? Then?",
        "fixed_4": "Which line is the first to do something you wouldn't do by hand?",
        "plan_fixed_1": "Which sentence is the first to do something you wouldn't do by hand?",
        "plan_fixed_2": "By hand, with the first test's input. What's the very first thing? Then?",
        "plan_fixed_3": "Look at the example card. Which of its steps is missing from your plan?",
        "say_code": "I won't write it. Pick the first test that fails. What should come out, and what do you get now?",
        "say_right": "The tests will say. Before you run them: what do you expect for the first test?",
        "say_failing": "Not my call. Take the test \"{name}\". What does your code do with that input, one line at a time?",
        "ran_some": "\"{name}\" fails. Feed it that input and follow your code, one line at a time. Where does it drift?",
        "ran_error": "It stopped. {error}. What happened there?",
        "ran_none": "No tests to run yet.",
        "plan_stuck": "I did what you said. Got stuck: you never said what {name} starts as. What should it start as?",
        "plan_error": "I did what you said. It stopped: {error}. Which sentence should change?",
        "plan_value": "I did what you said. {call} gave {got}. Should be {expect}. Watch my {name}. Which sentence did that?",
        "plan_result": "I did what you said. {call} gave {got}. Should be {expect}. Which sentence should change?",
    },
    "rin": {
        "fixed_1": "Shall we take the first test that fails? Walk me through what your code does with that input, line by line.",
        "fixed_2": "Could you do it by hand first? With the first test's input, what exactly are your steps, in order?",
        "fixed_3": "Let's work it by hand with the first test's input. What is the first step, and what follows from it?",
        "fixed_4": "Which line is the first to do something other than what you would do by hand?",
        "plan_fixed_1": "Which of your sentences is the first to do something other than what you would do by hand?",
        "plan_fixed_2": "Let's do it by hand with the first test's input. What precisely is the first thing you would do, and then?",
        "plan_fixed_3": "Do look at the example card. Which of its steps is missing from your plan?",
        "say_code": "I shan't write it for you, but we'll get there. Take the first failing test: what should come out, and what does your code give now?",
        "say_right": "The tests will tell you, rather than I. Before you run them, what do you expect the first test to print?",
        "say_failing": "That is for the tests to decide. Take \"{name}\": what does your code do with that input, one line at a time?",
        "ran_some": "\"{name}\" doesn't pass yet. What exactly does your code do with that input?",
        "ran_error": "It stopped with {error}. What do you think caused that?",
        "ran_none": "There are no tests to run yet, I'm afraid.",
        "plan_stuck": "I followed your words exactly, but I was stuck: you never said what {name} starts as. What should it start as?",
        "plan_error": "I followed your words exactly, and it stopped: {error}. Which of your sentences should change?",
        "plan_value": "I followed your words exactly. With {call} I got {got}, whereas it should be {expect}. Do watch my {name}: which sentence made it go that way?",
        "plan_result": "I followed your words exactly. With {call} I got {got}, whereas it should be {expect}. Which sentence should change?",
    },
    "kai": {
        "fixed_1": "Let's replay the first test that fails! Walk me through what your code does with that input, line by line?",
        "fixed_2": "Practice round by hand first! With the first test's input, what are your moves, one by one?",
        "fixed_3": "Let's play it out by hand with the first test's input. What's your first move, then the next?",
        "fixed_4": "Which line's the first one that makes a different move from what you'd do by hand?",
        "plan_fixed_1": "Which of your sentences is the first one that makes a different move from what you'd do by hand?",
        "plan_fixed_2": "Let's play it by hand with the first test's input. What's your very first move, then the next?",
        "plan_fixed_3": "Check out the example card! Which of its moves is missing from your plan?",
        "say_code": "No way I'm writing it for you, but we'll get there! Pick the first test that fails: what should come out, and what's your code giving now?",
        "say_right": "The tests are the ref! Before you run them: what do you reckon the first test will print?",
        "say_failing": "That's the ref's call, not mine! Take the test \"{name}\": what does your code do with that input, one line at a time?",
        "ran_some": "Ooh, \"{name}\" didn't make it! What does your code do with that input?",
        "ran_error": "Whoa, it crashed with {error}! What do you reckon happened there?",
        "ran_none": "No tests to run yet, mate.",
        "plan_stuck": "I did exactly what you said, but I got stuck at kick-off: you never said what {name} starts as! What should it start at?",
        "plan_error": "I did exactly what you said, and it crashed: {error}! Which of your sentences should change?",
        "plan_value": "I did exactly what you said. {call} gave me {got}, but it should be {expect}! Watch my {name}: which sentence sent it that way?",
        "plan_result": "I did exactly what you said. {call} gave me {got}, but it should be {expect}! Which sentence should change?",
    },
    "roxy": {
        "fixed_1": "First failing test. What does your code do with it? Line by line.",
        "fixed_2": "By hand first. First test's input. Step one? Then?",
        "fixed_3": "Do it by hand. First test's input. What first? Then?",
        "fixed_4": "Which line first does something you wouldn't?",
        "plan_fixed_1": "Which sentence first does something you wouldn't do by hand?",
        "plan_fixed_2": "By hand. First test's input. First thing? Then?",
        "plan_fixed_3": "Look at the example card. Which step's missing from your plan?",
        "say_code": "Not writing it. First failing test. What should come out? What do you get?",
        "say_right": "Ask the tests. What do you expect the first one to print?",
        "say_failing": "Ask the tests. \"{name}\". What does your code do with that input? Line by line.",
        "ran_some": "\"{name}\" fails. What does your code do with that input?",
        "ran_error": "It broke. {error}. Why?",
        "ran_none": "No tests yet.",
        "plan_stuck": "Did what you said. Got stuck. You never said what {name} starts as. What does it start as?",
        "plan_error": "Did what you said. It stopped: {error}. Which sentence changes?",
        "plan_value": "Did what you said. {call} gave {got}. Should be {expect}. Watch my {name}. Which sentence did that?",
        "plan_result": "Did what you said. {call} gave {got}. Should be {expect}. Which sentence changes?",
    },
    "mia": {
        "fixed_1": "Okay, let's look at the first test that fails together! Walk me through what your code does with that input, line by line?",
        "fixed_2": "Ooh, can we do it by hand first? With the first test's input, what are the steps you'd take, one by one, like a recipe?",
        "fixed_3": "Let's try it by hand with the first test's input, like following a recipe. What do you do first, and then?",
        "fixed_4": "Hmm, which line is the first one that does something different from what you'd do by hand?",
        "plan_fixed_1": "Hmm, which of your sentences is the first one that does something different from what you'd do by hand?",
        "plan_fixed_2": "Let's do it by hand together with the first test's input. What's the very first thing you'd do, and then?",
        "plan_fixed_3": "Ooh, look at the example card! Which of its steps is missing from your plan?",
        "say_code": "I won't write it for you, but we'll get there together! Pick the first test that fails: what should come out, and what does your code give right now?",
        "say_right": "Let's let the tests tell us! Before you run them: what do you expect your code to print for the first test?",
        "say_failing": "Hmm, that's for the tests to say, not me! Take the test \"{name}\": what does your code do with that input, one line at a time?",
        "ran_some": "Ooh, look at \"{name}\"! What does your code do with that input?",
        "ran_error": "Oh no, it stopped with {error}! What do you think happened there?",
        "ran_none": "Hmm, there are no tests to run yet.",
        "plan_stuck": "I did exactly what you said, but I got stuck: you never said what {name} starts as! What should it start as?",
        "plan_error": "I did exactly what you said, like following a recipe, and the pot boiled over: {error}. Which of your sentences should change?",
        "plan_value": "I did exactly what you said! With {call} I got {got}, but it should be {expect}. Watch my {name}: which sentence made it go that way?",
        "plan_result": "I did exactly what you said! With {call} I got {got}, but it should be {expect}. Which sentence should change?",
    },
}
# Predict, then run (coding.Coding._probe): when the plan works but the code does not do what the plan says, the
# learner is usually wrong about what a line of Python does. They say what a variable will be, then see what it is.
PROBE_START = "Before you change anything: run {call} in your head. What does {name} start as?"
PROBE_ASK = "Before you change anything: run {call} in your head. What will {name} be the {nth} time it changes?"
PROBE_RIGHT = "Yes, it's {real}. But your plan needs {plan} there. Which line makes it {real}?"
PROBE_WRONG = "It's actually {real}, and your plan needs {plan} there. Which line makes it {real}?"
PROBE = {
    "leo": {"probe_start": "Before you touch it: {call}, in your head. What does {name} start as?",
            "probe_ask": "Before you touch it: {call}, in your head. What is {name} the {nth} time it changes?",
            "probe_right": "Right, {real}. Your plan wants {plan} there. Which line makes it {real}?",
            "probe_wrong": "It's {real}, actually. Your plan wants {plan}. Which line makes it {real}?"},
    "rin": {"probe_start": "Before changing anything, let's be precise: with {call}, what does {name} start as?",
            "probe_ask": "Before changing anything, let's be precise: with {call}, what is {name} the {nth} time it changes?",
            "probe_right": "Exactly, {real}. Yet your plan requires {plan} at that point. Which line produces {real}?",
            "probe_wrong": "It's {real}, in fact, and your plan requires {plan} at that point. Which line produces {real}?"},
    "kai": {"probe_start": "Quick call before you change anything! With {call}, what does {name} start as?",
            "probe_ask": "Quick call before you change anything! With {call}, what's {name} the {nth} time it changes?",
            "probe_right": "Nailed it, {real}! But your plan's playbook says {plan} there. Which line puts up {real}?",
            "probe_wrong": "Plot twist: it's {real}! Your plan's playbook says {plan}. Which line puts up {real}?"},
    "roxy": {"probe_start": "Wait. {call}. What does {name} start as?",
             "probe_ask": "Wait. {call}. What's {name} the {nth} time it changes?",
             "probe_right": "Yep, {real}. Plan says {plan}. Which line makes {real}?",
             "probe_wrong": "Nope, {real}. Plan says {plan}. Which line makes {real}?"},
    "mia": {"probe_start": "Ooh, before you change anything, let's guess together! With {call}, what does {name} start as?",
            "probe_ask": "Ooh, before you change anything, let's guess together! With {call}, what's {name} the {nth} time it changes?",
            "probe_right": "Yes, it's {real}! But your plan wants {plan} there, like a recipe asking for a different cup. Which line makes it {real}?",
            "probe_wrong": "Oh, it's actually {real}! And your plan wants {plan} there. Which line makes it {real}?"},
}
for _who, _lines in PROBE.items():
    FALLBACK[_who].update(_lines)
ORDINAL = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]


def plan_sentences(text: str) -> list[str]:
    """The plan cut into sentences, the same way the page numbers them (ui/code.js `sentences`)."""
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


MATCH_SYSTEM = """A student first said their plan for a small program as numbered sentences, then wrote the program in Python. For each sentence, give the line numbers of the program that do what that sentence says, or an empty list when no line does it yet. Only map sentences to lines: do not judge whether the code is right, and do not fix anything. The def line belongs to no sentence; a line may belong to more than one sentence.

Answer with one JSON object with one list per sentence, in order: {"lines": [[3], [4, 5], []]}"""


def match_plan(model: AnyModel, sentences: list[str], code: str) -> list[list[int]] | None:
    """Which lines of the learner's code do each sentence of their plan, as a model reads it; None when it answers
    with something else. Code keeps only line numbers that exist and are not the def line or blank."""
    lines = code.splitlines()
    numbered = "\n".join(f"{n:>2}  {l}" for n, l in enumerate(lines, 1))
    told = "\n".join(f"{n}. {s}" for n, s in enumerate(sentences, 1))
    data = model.ask_json("plan-match", MATCH_SYSTEM, f"The plan:\n{told}\n\nThe program:\n{numbered}", max_tokens=800) or {}
    got = data.get("lines")
    if not isinstance(got, list) or len(got) != len(sentences):
        return None
    real = {n for n, l in enumerate(lines, 1) if l.strip() and not l.lstrip().startswith(("def ", "#"))}
    whole = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) < 10**6  # noqa: E731
    return [sorted({int(x) for x in row if whole(x) and int(x) in real}) if isinstance(row, list) else [] for row in got]


for _who, _lines in FALLBACK.items():
    VOICED[_who].update(_lines)
SAID_BY_CODE = {SAY_CODE: "say_code", SAY_RIGHT: "say_right"}  # learner_turn's plain answer -> its voiced key

def voiced(who: str, key: str, plain: str, **values: object) -> str:
    """One of the fixed lines in the friend's own voice, or the plain line."""
    return (VOICED.get(who) or {}).get(key, plain).format(**values)


def said_by_code(who: str, plain: str) -> str:
    """learner_turn's answer in the friend's voice, or "" when there is none."""
    return voiced(who, SAID_BY_CODE[plain], plain) if plain in SAID_BY_CODE else ""


def understand_ask(test: dict, who: str = "") -> str:
    call = _call_shown(test.get("call", ""))
    if call:
        return voiced(who, "understand_ask", UNDERSTAND_ASK, call=call)
    return voiced(who, "understand_ask_input", UNDERSTAND_ASK_INPUT, stdin=" ".join(str(test.get("stdin", "")).split()) or "nothing")


def _call_shown(call: str) -> str:
    m = re.fullmatch(r"\s*print\((.*)\)\s*", call or "", re.S)
    return (m.group(1) if m else call or "").strip()


def plan_line(act: dict, test: dict, results: list, who: str = "") -> str:
    """The friend's words after acting a plan out, chosen by code from what happened: nothing is guessed."""
    n = len(results)
    if act.get("yours") is None:
        return voiced(who, "plan_empty", PLAN_EMPTY)
    if n and all(r["passed"] for r in results):
        return voiced(who, "plan_all", PLAN_ALL, n=n)
    yours, split = act["yours"], act.get("split") or {}
    call = _call_shown(test.get("call", "")) or "that input"
    expect = " ".join(test["expect"].split()) or "nothing"
    got = act.get("got") or (yours["ret"] if yours["ret"] is not None else (yours["out"] or "nothing"))
    if yours["error"]:
        if split.get("name") and re.search(r"UnboundLocal|NameError|not defined|not associated", yours["error"]):
            return voiced(who, "plan_stuck", PLAN_STUCK, name=split["name"])
        return voiced(who, "plan_error", PLAN_ERROR, error=yours["error"].split(" (line")[0][:80])
    if split.get("kind") == "value" and split.get("name"):
        return voiced(who, "plan_value", PLAN_VALUE, call=call, got=got, expect=expect, name=split["name"])
    return voiced(who, "plan_result", PLAN_RESULT, call=call, got=got, expect=expect)


def plan_help(model: AnyModel, friend: dict, title: str, problem: str, solution: str, plan: str, happened: str, level: int,
              message: str = "", judge: AnyModel | None = None) -> dict:
    """The friend's help on the plan at level 1-3, checked like every line while writing: no line of the solution,
    no code, and the judge reads it next to the solution. {"text", "held", "fixed"}."""
    user = (f"# {title}\n{problem}\n\nTheir plan, in their words:\n{plan.strip() or '(nothing yet)'}\n\nWhen you acted it out: {happened}\n"
            + (f"\nThey just said: {message.strip()}\n" if message.strip() else "")
            + f"\nWhat is needed: {PLAN_ASKS[level]}\n"
            + f"Private, never to be said: a correct solution:\n{solution}\n")
    system = PLAN_SYSTEM.format(name=friend["name"], persona=friend["persona"])
    held, redo = [], ""
    for _ in range(3):
        try:
            text = str((model.ask_json("plan-help", system, user + redo, max_tokens=1500) or {}).get("line", "")).strip()
            reason = leaks(text, solution, 3 if level == 3 else 1) or judged(judge or model, title, problem, solution, "", text, level)
        except Exception as exc:  # noqa: BLE001 - when a call fails, the fixed question is said instead
            held.append(type(exc).__name__)
            break
        if not reason:
            return {"text": text, "held": held, "fixed": False}
        held.append(reason)
        redo = f"\nYour last try could not be said: {reason}. Write a different line.\n"
    return {"text": voiced(friend.get("key", ""), f"plan_fixed_{level}", PLAN_FIXED[level]), "held": held, "fixed": True}


def told_plan(model: AnyModel, title: str, problem: str, solution: str) -> list[str]:
    """The last level of help on the plan: a correct plan in plain words. The learner then says it their way."""
    data = model.ask_json("plan-tell", PLAN_TELL_SYSTEM, f"# {title}\n{problem}\n\nThe solution:\n{solution}", max_tokens=1500) or {}
    return [" ".join(str(s).split()) for s in data.get("plan") or [] if str(s).strip()][:6]


PLAN_SEEN_SYSTEM = """You are {name}, a university student. Your classmate told you their plan for a small program in plain words, and you followed it exactly, word for word, like a friend who does only what they are told. You are given their plan, the program that following it literally became, and what happened when you ran it.

Say in plain spoken English what happened when you followed their plan: one or two short sentences, in the first person ("I took the whole number and..."), naming the moment it went off and what you got. Use everyday words, never Python words, error names, symbols or code. Do not say what they should do instead, and do not hint at the fix. Then ask which of their sentences should change.

Your manner: {persona}

Answer with one JSON object: {{"line": "..."}}"""


def plan_seen(model: AnyModel, friend: dict, title: str, problem: str, solution: str, plan: str, literal: str, happened: str,
              judge: AnyModel | None = None) -> str:
    """What happened when the friend followed the plan, in the friend's plain words, or "" when no line passes the
    checks (then plan_line's fixed words are said). Checked like every line: no line of the solution, no code,
    and the judge, at the level that only points."""
    system = PLAN_SEEN_SYSTEM.format(name=friend["name"], persona=friend["persona"])
    user = f"# {title}\n{problem}\n\nTheir plan:\n{plan}\n\nFollowed word for word, it became:\n{literal}\n\nWhat happened: {happened}\n"
    redo = ""
    for _ in range(2):
        try:
            text = str((model.ask_json("plan-seen", system, user + redo, max_tokens=1000) or {}).get("line", "")).strip()
            reason = leaks(text, solution, 1) or judged(judge or model, title, problem, solution, "", text, 1)
        except Exception:  # noqa: BLE001 - the fixed words are said instead
            return ""
        if not reason:
            return text
        redo = f"\nYour last try could not be said: {reason}. Write a different line.\n"
    return ""
