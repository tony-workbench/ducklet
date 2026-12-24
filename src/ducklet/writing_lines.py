"""The fixed lines of the understand, plan and write steps: said when code decides what is said, or when no model line
may be. The same facts five ways, one per friend; a friend or a line missing from a table says the plain line.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .follow import Spot

# Help while writing when no model line can be said (every draft was refused, a call failed, or there is no AI service).
# Code knows what the failing test needs and what came out, so it says that and one thing to do.
HELP = {
    "help_run": "Run the tests now. The first one that fails is where we start.",
    "help_start": "With {call} you need {expect}, and nothing comes out yet. Write one line that gives any answer back, then run the tests.",
    "help_see": "With {call} you need {expect}, but you get {got}. Print each value your code changes, run it, and find the first one that looks wrong.",
    "help_paper": "Do {call} on paper until you reach {expect}, one short line for each thing you do. Then type the first of those lines as Python.",
    "help_trace": "Do {call} on paper and read your code next to it, line by line. The first line that gives something else than your paper is the one to change.",
    "look_value": "Look at line {line}. With {call} it makes {name} {real}, but you need {need} there. Change that one line, then run the tests.",
    "look_start": "Look at line {line}. {name} starts as {real} there, and with {call} you end at {got} and not {expect}. Change that one line, then run the tests.",
    "look_error": "Look at line {line}. With {call} your program stops there, with {real}. Read that line again and change it, then run the tests.",
    "look_repair": "At line {line} your program needs {needs}. Work out where it goes, put it in, then run the tests.",
}

START = "What does it need to do? Say it in your own words."
RAN_ALL = "All {n} tests pass! Now walk me through it? I want to see it run, step by step."
RAN_SOME = '"{name}" needs {expect}, but you get {got}. Which line of yours makes that?'
RAN_NONE = "There are no tests to run yet."
RAN_ERROR = "It stopped with {error}{where}. Look at that spot first: which name or value in it is not what you expect?"

UNDERSTAND_ASK = "Before any code: what should {call} give? And how did you work it out?"
UNDERSTAND_ASK_INPUT = "Before any code: if someone types {stdin}, what should it print? And how did you work it out?"
UNDERSTAND_RIGHT = (
    "Yes, that's what it should give. Now tell me your plan in plain words: how would you get there, step by step?"
)
UNDERSTAND_WRONG = "Hmm, not quite what the problem asks. Read it once more: what should {call} give?"
UNDERSTAND_SHOWN = "It should give {expect}. Look at the problem again and see why. Then tell me your plan in plain words: how would you get there?"

WRITE_START = "Now turn each sentence of your plan into Python."
PLAN_ALL = "I did exactly what you said, and it works on all {n} tests! Now let's write your plan in Python."
PLAN_STUCK = (
    "I did exactly what you said, but I got stuck: you never said what {name} starts as. What should it start as?"
)
PLAN_ERROR = "I did exactly what you said, and it stopped: {error}. Which of your sentences should change?"
PLAN_VALUE = "I did exactly what you said. With {call} I got {got}, but it should be {expect}. Watch my {name}: which sentence made it go that way?"
PLAN_RESULT = (
    "I did exactly what you said. With {call} I got {got}, but it should be {expect}. Which sentence should change?"
)
PLAN_EMPTY = "I couldn't turn that into steps yet. Can you tell me the first thing to do, then the next?"

PLAN_FIXED = {
    1: "Do your plan on paper with the first test's input, one sentence at a time. Change the first sentence that gives you something you don't want.",
    2: "Take the first test's input and work it out by hand. Say each thing you do as its own short sentence: that is your plan.",
    3: "Open the example card and tick off each step that your plan has too. Add the first one that is missing, in your own words.",
}

# Predict, then run (coding.Coding._probe): when the plan works but the code does not do what the plan says, the
# learner is usually wrong about what a line of Python does. They say what a variable will be, then see what it is.
PROBE_START = "Before you change anything: run {call} in your head. What does {name} start as?"
PROBE_ASK = "Before you change anything: run {call} in your head. What will {name} be the {nth} time it changes?"
PROBE_RIGHT = "Yes, it's {real}. But your plan needs {plan} there. Which line makes it {real}?"
PROBE_WRONG = "It's actually {real}, and your plan needs {plan} there. Which line makes it {real}?"
PROBE = {
    "leo": {
        "probe_start": "Before you touch it: {call}, in your head. What does {name} start as?",
        "probe_ask": "Before you touch it: {call}, in your head. What is {name} the {nth} time it changes?",
        "probe_right": "Right, {real}. Your plan wants {plan} there. Which line makes it {real}?",
        "probe_wrong": "It's {real}, actually. Your plan wants {plan}. Which line makes it {real}?",
    },
    "rin": {
        "probe_start": "Before changing anything, let's be precise: with {call}, what does {name} start as?",
        "probe_ask": "Before changing anything, let's be precise: with {call}, what is {name} the {nth} time it changes?",
        "probe_right": "Exactly, {real}. Yet your plan requires {plan} at that point. Which line produces {real}?",
        "probe_wrong": "It's {real}, in fact, and your plan requires {plan} at that point. Which line produces {real}?",
    },
    "kai": {
        "probe_start": "Quick call before you change anything! With {call}, what does {name} start as?",
        "probe_ask": "Quick call before you change anything! With {call}, what's {name} the {nth} time it changes?",
        "probe_right": "Nailed it, {real}! But your plan's playbook says {plan} there. Which line puts up {real}?",
        "probe_wrong": "Plot twist: it's {real}! Your plan's playbook says {plan}. Which line puts up {real}?",
    },
    "roxy": {
        "probe_start": "Wait. {call}. What does {name} start as?",
        "probe_ask": "Wait. {call}. What's {name} the {nth} time it changes?",
        "probe_right": "Yep, {real}. Plan says {plan}. Which line makes {real}?",
        "probe_wrong": "Nope, {real}. Plan says {plan}. Which line makes {real}?",
    },
    "mia": {
        "probe_start": "Ooh, let's guess together! With {call}, what does {name} start as?",
        "probe_ask": "Ooh, let's guess together! With {call}, what's {name} the {nth} time it changes?",
        "probe_right": "Yes, it's {real}! But your plan wants {plan} there, like a recipe asking for a different cup. Which line makes it {real}?",
        "probe_wrong": "Oh, it's actually {real}! Your plan wants {plan} there. Which line makes it {real}?",
    },
}
ORDINAL = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]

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
        "understand_right": "Yes, that's it! Now tell me your plan in plain words, like a recipe: what first, then what?",
        "understand_wrong": "Hmm, I don't think that's what the problem asks. Let's read it again together: what should {call} give?",
        "understand_shown": "It should give {expect}! Look at the problem again and see why. Then tell me your plan, like a recipe?",
        "plan_all": "I did exactly what you said, and all {n} tests pass! Now let's write it in Python!",
        "plan_empty": "Hmm, I couldn't turn that into steps yet. What's the very first thing you'd do, and then?",
        "ran_all": "All {n} tests pass! Okay, now walk me through it, step by step?",
        "write_start": "Okay, now let's turn each sentence of your plan into Python, like following a recipe!",
    },
}


# What each friend says when no model line can be said, and when code chooses the line. The same facts as the plain
# lines above, in their own voice.
FALLBACK = {
    "leo": {
        "help_run": "Run the tests. The first one that fails is where we start.",
        "help_start": "{call} needs {expect}. Nothing comes out yet. Write one line that gives any answer back. Then run the tests.",
        "help_see": "{call} needs {expect}. You get {got}. Print each value that changes. Run it. Find the first one that looks wrong.",
        "help_paper": "Paper first. Do {call} until you reach {expect}. One short line for each thing you do. Then type the first one as Python.",
        "help_trace": "Do {call} on paper. Read your code next to it, line by line. The first line that differs is the one to change.",
        "look_value": "Line {line}. With {call} it makes {name} {real}. You need {need} there. Change that one line. Then run the tests.",
        "look_start": "Line {line}. {name} starts as {real} there. With {call} you end at {got}, not {expect}. Change that one line. Then run the tests.",
        "look_error": "Line {line}. With {call} your program stops there, with {real}. Read that line again. Change it. Then run the tests.",
        "look_repair": "At line {line} you need {needs}. Work out where it goes. Put it in. Then run the tests.",
        "plan_fixed_1": "Do your plan on paper with the first test's input. One sentence at a time. Change the first one that goes wrong.",
        "plan_fixed_2": "Work out the first test's input by hand. Say each thing you do as one short sentence. That's your plan.",
        "plan_fixed_3": "Open the example card. Tick off each step your plan has too. Add the first one that is missing.",
        "ran_some": '"{name}" needs {expect}. You get {got}. Which line makes that?',
        "ran_error": "It stopped. {error}{where}. Look there first. Which name or value is not what you expect?",
        "ran_none": "No tests to run yet.",
        "plan_stuck": "I did what you said. Got stuck: you never said what {name} starts as. What should it start as?",
        "plan_error": "I did what you said. It stopped: {error}. Which sentence should change?",
        "plan_value": "I did what you said. {call} gave {got}. Should be {expect}. Watch my {name}. Which sentence did that?",
        "plan_result": "I did what you said. {call} gave {got}. Should be {expect}. Which sentence should change?",
    },
    "rin": {
        "help_run": "Do run the tests now. The first one that fails is where we begin.",
        "help_start": "With {call} you need {expect}, and nothing comes out as yet. Write one line that gives any answer back, then run the tests.",
        "help_see": "With {call} you need {expect}, whereas you get {got}. Print each value your code changes, run it, and find the first one that looks wrong.",
        "help_paper": "Let's do {call} on paper until you reach {expect}, one short line for each thing you do. Then type the first of those lines as Python.",
        "help_trace": "Do {call} on paper and read your code beside it, line by line. The first line that gives something other than your paper is precisely the one to change.",
        "look_value": "Line {line} is the one. With {call} it makes {name} {real}, whereas you need {need} there. Do change that one line, then run the tests.",
        "look_start": "Line {line} is the one. {name} starts as {real} there, so with {call} you end at {got} and not {expect}. Do change that one line, then run the tests.",
        "look_error": "Line {line} is the one. With {call} your program stops there, with {real}. Do read that line again and change it, then run the tests.",
        "look_repair": "What is needed at line {line} is {needs}. Do work out where it goes and put it in, then run the tests.",
        "plan_fixed_1": "Let's do your plan on paper with the first test's input, one sentence at a time. Do change the first sentence that gives you something you don't want.",
        "plan_fixed_2": "Work the first test's input out by hand, and say each thing you do as its own short sentence. Those sentences are your plan.",
        "plan_fixed_3": "Do open the example card and tick off each step that your plan has as well. Then add the first one that is missing, in your own words.",
        "ran_some": '"{name}" needs {expect}, whereas you get {got}. Which line of yours produces that?',
        "ran_error": "It stopped with {error}{where}. Do look at that spot first: which name or value in it is not what you expect?",
        "ran_none": "There are no tests to run yet, I'm afraid.",
        "plan_stuck": "I followed your words exactly, but I was stuck: you never said what {name} starts as. What should it start as?",
        "plan_error": "I followed your words exactly, and it stopped: {error}. Which of your sentences should change?",
        "plan_value": "I followed your words exactly. With {call} I got {got}, whereas it should be {expect}. Do watch my {name}: which sentence made it go that way?",
        "plan_result": "I followed your words exactly. With {call} I got {got}, whereas it should be {expect}. Which sentence should change?",
    },
    "kai": {
        "help_run": "Run the tests! The first one that fails is where we kick off.",
        "help_start": "With {call} you need {expect}, and there's nothing on the board yet! Write one line that gives any answer back, then run the tests.",
        "help_see": "With {call} you need {expect}, but you're getting {got}! Print each value your code changes, run it, and spot the first one that looks off.",
        "help_paper": "Grab some paper, mate! Do {call} until you hit {expect}, one short line for each thing you do. Then type the first of those lines as Python.",
        "help_trace": "Do {call} on paper and read your code next to it, line by line. The first line that gives something different is the one to change!",
        "look_value": "Line {line}, mate! With {call} it makes {name} {real}, but you need {need} there. Change that one line, then run the tests!",
        "look_start": "Line {line}, mate! {name} kicks off as {real} there, so with {call} you end at {got}, not {expect}. Change that one line, then run the tests!",
        "look_error": "Line {line}, mate! With {call} your program stops there, with {real}. Read that line again and change it, then run the tests!",
        "look_repair": "Line {line} needs {needs}, mate! Work out where it goes, put it in, then run the tests!",
        "plan_fixed_1": "Do your plan on paper with the first test's input, one sentence at a time! Change the first one that gives you something you don't want.",
        "plan_fixed_2": "Work the first test's input out by hand! Say each thing you do as its own short sentence, and there's your plan.",
        "plan_fixed_3": "Open the example card and tick off each step your plan has too! Then add the first one that's missing, in your own words.",
        "ran_some": 'Ooh, "{name}" needs {expect}, but you\'re getting {got}! Which line of yours makes that?',
        "ran_error": "Whoa, it stopped with {error}{where}! Look at that spot first: which name or value in it isn't what you expect?",
        "ran_none": "No tests to run yet, mate.",
        "plan_stuck": "I did exactly what you said, but I got stuck at kick-off: you never said what {name} starts as! What should it start at?",
        "plan_error": "I did exactly what you said, and it crashed: {error}! Which of your sentences should change?",
        "plan_value": "I did exactly what you said. {call} gave me {got}, but it should be {expect}! Watch my {name}: which sentence sent it that way?",
        "plan_result": "I did exactly what you said. {call} gave me {got}, but it should be {expect}! Which sentence should change?",
    },
    "roxy": {
        "help_run": "Run the tests. First one that fails. We start there.",
        "help_start": "{call} needs {expect}. You've got nothing yet. One line that gives any answer back. Then run the tests.",
        "help_see": "{call} needs {expect}. You get {got}. Print every value that changes. Find the first bad one.",
        "help_paper": "Paper. Do {call} until you get {expect}. One line per thing you do. Then type the first one as Python.",
        "help_trace": "Do {call} on paper. Read your code next to it. First line that differs? Change that one.",
        "look_value": "Line {line}. {call} makes {name} {real} there. You need {need}. Change that line. Run the tests.",
        "look_start": "Line {line}. {name} starts as {real}. {call} ends at {got}, not {expect}. Change that line. Run the tests.",
        "look_error": "Line {line}. {call} stops there with {real}. Read it again. Change it. Run the tests.",
        "look_repair": "Line {line} needs {needs}. Work out where. Put it in. Run the tests.",
        "plan_fixed_1": "Your plan. On paper. First test's input, one sentence at a time. Change the first one that goes wrong.",
        "plan_fixed_2": "Do the first test's input by hand. Say each thing you do. Short sentences. That's the plan.",
        "plan_fixed_3": "Example card. Tick off the steps your plan has. Add the first one it doesn't.",
        "ran_some": '"{name}" needs {expect}. You get {got}. Which line does that?',
        "ran_error": "It broke. {error}{where}. Look there. Which name or value is wrong?",
        "ran_none": "No tests yet.",
        "plan_stuck": "Did what you said. Got stuck. You never said what {name} starts as. What does it start as?",
        "plan_error": "Did what you said. It stopped: {error}. Which sentence changes?",
        "plan_value": "Did what you said. {call} gave {got}. Should be {expect}. Watch my {name}. Which sentence did that?",
        "plan_result": "Did what you said. {call} gave {got}. Should be {expect}. Which sentence changes?",
    },
    "mia": {
        "help_run": "Okay, run the tests now! The first one that fails is where we start.",
        "help_start": "Okay, with {call} you need {expect}, and nothing comes out yet. Write one line that gives any answer back, then run the tests!",
        "help_see": "Hmm, with {call} you need {expect}, but you get {got}. Print each value your code changes, run it, and find the first one that looks wrong!",
        "help_paper": "Let's do {call} on paper until you reach {expect}, one short line for each thing you do. Then type the first of those lines as Python!",
        "help_trace": "Do {call} on paper and read your code next to it, line by line. The first line that gives something else than your paper is the one to change!",
        "look_value": "Let's look at line {line}! With {call} it makes {name} {real}, but you need {need} there. Change that one line, then run the tests!",
        "look_start": "Let's look at line {line}! {name} starts as {real} there, so with {call} you end at {got} and not {expect}. Change that one line, then run the tests!",
        "look_error": "Let's look at line {line}! With {call} your program stops there, with {real}. Read that line again and change it, then run the tests!",
        "look_repair": "We need {needs} at line {line}! Let's work out where it goes, put it in, then run the tests!",
        "plan_fixed_1": "Let's do your plan on paper with the first test's input, one sentence at a time! Change the first sentence that gives you something you don't want.",
        "plan_fixed_2": "Let's work out the first test's input by hand! Say each thing you do as its own short sentence, and that's your plan.",
        "plan_fixed_3": "Ooh, open the example card and tick off each step that your plan has too! Add the first one that's missing, in your own words.",
        "ran_some": 'Ooh, "{name}" needs {expect}, but you get {got}! Which line of yours makes that?',
        "ran_error": "Oh no, it stopped with {error}{where}! Look at that spot first: which name or value in it is not what you expect?",
        "ran_none": "Hmm, there are no tests to run yet.",
        "plan_stuck": "I did exactly what you said, but I got stuck: you never said what {name} starts as! What should it start as?",
        "plan_error": "I did exactly what you said, like following a recipe, and the pot boiled over: {error}. Which of your sentences should change?",
        "plan_value": "I did exactly what you said! With {call} I got {got}, but it should be {expect}. Watch my {name}: which sentence made it go that way?",
        "plan_result": "I did exactly what you said! With {call} I got {got}, but it should be {expect}. Which sentence should change?",
    },
}
VOICED = {who: {**lines, **FALLBACK[who], **PROBE[who]} for who, lines in VOICED.items()}


def voiced(who: str, key: str, plain: str, **values: object) -> str:
    """One of the fixed lines in the friend's own voice, or the plain line."""
    return (VOICED.get(who) or {}).get(key, plain).format(**values)


LONG = 40  # characters: a longer value is not read out


def _value(text: object, other: str) -> str:
    """A test's value in a spoken line, or other words for it when it is long or empty."""
    flat = " ".join(str(text or "").split())
    return flat if 0 < len(flat) <= LONG else other


def _input(test: dict) -> str:
    """What a test does, as it is said: the call, or what is typed in."""
    call = _call_shown(test.get("call", ""))
    if call:
        return _value(call, f'the test "{test.get("name", "")}"')
    return _value(test.get("stdin"), "nothing") + " typed in"


def help_fixed(who: str, level: int, results: Sequence[dict], code: str) -> str:
    """The line made by code while writing: what the first failing test needs, and one thing to do about it. Another
    one at each support level."""
    failing = next((r for r in results if not r.get("passed")), None)
    if not failing:
        return voiced(who, "help_run", HELP["help_run"])
    written = any(
        line.strip() and not line.strip().startswith(("def ", "#", "pass", '"""')) for line in code.splitlines()
    )
    key = ("help_see" if written else "help_start") if level == 1 else ("help_trace" if written else "help_paper")
    return voiced(
        who,
        key,
        HELP[key],
        call=_input(failing),
        expect=_value(failing.get("expect"), "what the test shows"),
        got=_got(failing),
    )


def look_fixed(who: str, test: dict, spot: Spot) -> str:
    """The line made by code for the first look at a mistake: which line, what it really does, and what is needed."""
    key = f"look_{spot.kind}"
    return voiced(
        who,
        key,
        HELP[key],
        line=spot.line,
        name=spot.name,
        real=_value(spot.real, "something else"),
        need=_value(spot.need, "something else"),
        call=_input(test),
        expect=_value(test.get("expect"), "what the test shows"),
        got=_got(test),
    )


def repair_fixed(who: str, line: int, needs: str) -> str:
    """The line made by code when they ask again: what the program has to have, and where."""
    return voiced(who, "look_repair", HELP["look_repair"], line=line, needs=needs)


def _got(result: dict) -> str:
    if result.get("error"):
        return "an error"
    return _value(result.get("got"), "something else" if str(result.get("got") or "").strip() else "nothing")


def understand_ask(test: dict, who: str = "") -> str:
    call = _call_shown(test.get("call", ""))
    if call:
        return voiced(who, "understand_ask", UNDERSTAND_ASK, call=call)
    return voiced(
        who,
        "understand_ask_input",
        UNDERSTAND_ASK_INPUT,
        stdin=" ".join(str(test.get("stdin", "")).split()) or "nothing",
    )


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
        error, _, line = errors[0]["error"].partition(" (line")
        where = f" on line {line.strip(' )')}" if line.strip(" )").isdigit() else ""
        return voiced(who, "ran_error", RAN_ERROR, error=error.split(":")[0], where=where)
    first = next(r for r in results if not r["passed"])
    expect = _value(first.get("expect"), "something else")
    return voiced(who, "ran_some", RAN_SOME, passed=passed, n=n, name=first["name"], expect=expect, got=_got(first))
