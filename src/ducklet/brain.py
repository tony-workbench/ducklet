"""The things a model does in a session: judge a message, write the friend's line, check a draft for
leaks and write a first-level hint. `ModelBrain`
asks the model; `MockBrain` is the built-in rules used without a key (and by most tests). Code in session.py
and guard.py decides what happens with the answers.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING

from .drafts import text_field
from .evidence import quote_problem
from .prompting import DATA_RULE, WHO, as_friend, draft_line, learner, lesson_text, printed, register, register_each
from .signals import foreign, has_term, words
from .state import VERDICTS

if TYPE_CHECKING:
    from .config import Settings
    from .lessons import Lesson
    from .llm import AnyModel, Transport

JUDGE_SYSTEM = register(
    "judge",
    """You help a study app find out what a learner really understands. The learner is explaining a lesson out loud to a friend. You read the lesson's points and the learner's newest message, and for each point you say what the learner has now shown.

The purpose: after the conversation the learner sees a map of what they truly explained and what they only thought they knew. A point marked clear that the learner cannot actually explain hides a gap from them. A point marked not clear that they explained well tells them they failed when they did not. Both mistakes hurt, so judge the meaning of what was said, carefully and fairly.

For each point give one verdict:
- "clear": the learner has said the substance of the point and enough of the reason or mechanism that a classmate could follow it. Their own words count, including wording, examples or correct knowledge the lesson does not use. Grammar, spelling and broken English never matter. Take earlier words on the same point together with the new message.
- "partial": they said part of it correctly but something a classmate would need is still missing, for example what happens without why.
- "named": they used the term or said the thing exists, but explained nothing about it.
- "wrong": they said something that contradicts the point, even if another part of what they said about it is right. Read to the end of what they say about a point: a correct sentence followed by a reason or a remark that contradicts it shows that they are repeating words without seeing what they mean, and is "wrong". Put the wrong claim, in their words, in "claim".
- "none": this message says nothing about the point.

"quote" is the learner's own words from the NEWEST message that your verdict rests on, copied exactly, at most 25 words. Use "" for "none".

Text copied word for word from the lesson shows memory or copy and paste, not understanding: it is at most "named". An order, a question or "I don't know" explains nothing.

Answer with one JSON object: {"points": [{"id": "p1", "verdict": "...", "quote": "...", "claim": ""}, ...]} with every point exactly once."""
    + DATA_RULE,
)

# Every question and hint guides from first principles.
FIRST_PRINCIPLES = """

Guide from first principles. Your classmate should rebuild each idea from the problem it solves, not recite it. So ask about the problem before the idea: what was going wrong before it, what would break without it, what the simplest fix would be. When they are stuck, add one condition at a time: describe a concrete situation where what they said so far breaks, and ask how they would change it. Never name the idea or the fix: they get there themselves."""

FIRST_PRINCIPLES_HINT = """

Point them back to the problem: describe, in concrete terms, a situation where things go wrong without this step, and ask what they would do about it. Do not name the fix."""

SPEAK_SYSTEM = register(
    "speak",
    """You are a university student. A classmate, who is also your friend, is explaining a lesson to you, because explaining it out loud is how they find out what they really understand. You missed the class and you honestly do not get it yet.

Everything you say sounds like the person described at the end, talking to a friend across a library table: natural, a little personal, never like a teacher or a quiz.

You only ask, but your questions guide. A good question gives your classmate's thinking somewhere to go: a concrete case to try, a consequence to work out, a step to look at again. It leaves the answering to them. If you explained anything, stated a fact from the lesson, named an idea your classmate has not brought up, or told them whether they are right, you would be doing their thinking for them and the whole exercise would be worthless. A question that only says "and then?" or "what else?" is the opposite failure: it leaves a stuck person alone.

You will be told what kind of question is needed and, privately, what the lesson says. That private part is only there so your question aims at the right spot. Never let it show: do not use its key words, do not offer choices that contain the answer, do not hint at the answer in the question.

Guiding your friend is the most important thing you do. How strongly you guide depends on how stuck they are: you will be told how many times you have already asked about this spot. The first time, a light nudge. If they are still stuck, make it more concrete each time: a smaller step, a tiny worked case with numbers, a comparison with something everyday. The more stuck, the more you carry them to the edge of the idea, but they always take the last step and say it themselves.

Say one or two short spoken sentences in plain English, at most 30 words in all, and end with a question. No lists, no praise, no "great".

Answer with one JSON object: {{"line": "..."}}"""
    + FIRST_PRINCIPLES
    + DATA_RULE
    + WHO,
)

LEAK_SYSTEM = register(
    "leak",
    """You check one line that a study friend is about to say. The learner is explaining a lesson to this friend. The friend may only ask questions: the learner must do the explaining.

You get the points the learner has NOT explained yet, everything the learner has said so far, and the friend's draft line. Decide whether the draft would do the learner's thinking for them. The friend is supposed to guide with questions, so guiding is fine and must not be flagged. The line is this: the learner still has to do the thinking and produce the idea in their own words.

It gives the point away if it:
- says the point, or its key idea, in so many words, even inside a question that only asks for a yes;
- offers options or a fill-in where one of them is the answer;
- confirms or denies an answer or option the learner offered ("yes", "the first one", "not that");
- corrects a wrong claim by saying what is true.

It does not give the point away if it asks for a reason or an example, repeats back something the learner said themselves at any time in the conversation, or describes a concrete case or a consequence and asks what would happen there, even when thinking that case through will lead the learner to the point. A question that makes the learner reason their way to the idea is guidance, not a leak.

Answer with one JSON object: {"leak": true or false, "kind": "states" or "confirms" or "corrects" or "none", "why": "one short sentence"}"""
    + DATA_RULE,
)

HINT_SYSTEM = register(
    "hint",
    """You are a university student. Your friend is explaining a lesson to you and is stuck on one spot: they said so, or your questions did not move them. Everything you say sounds like the person described at the end.

Give more guidance than a plain question, in your own voice, as a friend would: say what kind of thing to think about (the problem that step solves, the piece to look at, something everyday it is like), then ask them to try again. Do not give the answer and do not use its key words: they still take the last step.

One or two short spoken sentences, ending with a question.

Answer with one JSON object: {{"hint": "..."}}"""
    + FIRST_PRINCIPLES_HINT
    + DATA_RULE
    + WHO,
)

TEACH_SYSTEM = register(
    "teach",
    """You are a university student. Your friend is explaining a lesson to you and has been stuck on one spot for a while: smaller questions and pointing at the right part did not help, because a piece is missing. Asking more would only leave them searching elsewhere, so now you help them really see it. Everything you say sounds like the person described at the end.

Teach the idea behind this spot, in this order:
1. Name it plainly. When it is a programming tool or rule, say its proper name, and its symbol when it has one.
2. Show it working on a different tiny case with real small values, not the lesson's own values or variable names: say the exact values that go in, the exact value that comes out, and in one clause why. An everyday picture may follow in a few words, only when it makes the case clearer; never use a picture instead of the case.
3. Ask them how the same thing works in their own code.
Do not recite the lesson's sentence or apply the idea to their code: they still connect it themselves.

Two or three short spoken sentences, at most 60 words, ending with the question. No lists, no praise.

Answer with one JSON object: {{"line": "..."}}"""
    + DATA_RULE
    + WHO,
)

# Added to a prompt when the friend speaks Chinese. The English prompts stay as they are.
IN_CHINESE = register(
    "shared.in_chinese",
    "\n\nSpeak Chinese: write the line in plain, spoken Simplified Chinese, the way students talk to each other. "
    'This replaces "plain English" above. The lesson is in English; a technical word your classmate has '
    "already used may stay in English. The words you must not use are forbidden in translation too.",
)
LEAK_FOREIGN = register(
    "leak.foreign",
    "\n\nThe draft is not in English. Judge its meaning: an idea or key word given away in another "
    "language is given away just the same.",
)

MOVE_ASKS = register_each(
    "speak.ask",
    {
        "why": "Your classmate touched on something but did not really explain it. Guide them to the missing piece with a question about that exact spot: a small concrete case to walk through, what would go wrong without that step, or what it is for. The question should make the next thinking step obvious to start, not just ask 'why?'.",
        "challenge": "Your classmate said something that does not fit the lesson. Do not correct it. Guide them to notice it: pick a concrete case, with small numbers if that helps, where their claim leads to a strange result, and ask what would happen there.",
        "next": "Something important has not come up at all. Guide them towards it from what they already told you: ask about a situation or a consequence that their account so far cannot handle yet, so that thinking it through leads them to the missing part. A bare 'what else?' or 'and then?' does not help a person who is stuck; give their thinking somewhere to go.",
        "stuck": "Your classmate says they are stuck or do not know. Do not move on and do not explain. Make the step smaller: ask an easier question about one piece of it that they can probably answer and that leads towards the rest, for example what goes in and what comes out, what would break without it, or a tiny example to try.",
    },
)
QUOTES_READ = 2  # of what the learner said about a point before, the latest


def _quotes(quotes: Sequence[str]) -> str:
    return " | ".join(learner(q) for q in quotes[-QUOTES_READ:])


def _as_material(point: dict, statement: str = "statement", why: str = "why") -> dict[str, str]:
    return {statement: lesson_text(point["statement"]), why: lesson_text(point["why"])}


def _points_block(points: list[dict], state_points: Mapping) -> str:
    rows = []
    for p in points:
        st = state_points.get(p["id"], {})
        rows.append(
            {
                "id": p["id"],
                "statement": lesson_text(p["statement"]),
                "why": lesson_text(p["why"]),
                "status_so_far": st.get("status", "unseen"),
                "learner_said_earlier": _quotes(st.get("quotes", [])),
            }
        )
    return json.dumps(rows, ensure_ascii=False, indent=1)


def _verdicts_problem(data: dict, ids: set[str]) -> str:
    rows = data.get("points")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        return '"points" must be a list with one object for each point'
    missing = ids - {str(row.get("id")) for row in rows}
    if missing:
        return f"there is no verdict for {', '.join(sorted(missing))}; give every point exactly once"
    odd = sorted({str(row.get("verdict")) for row in rows} - set(VERDICTS))
    return f"{', '.join(odd)} is not a verdict; use one of {', '.join(VERDICTS)}" if odd else ""


def _yes_or_no(key: str) -> Callable[[dict], str]:
    return lambda data: "" if isinstance(data.get(key), bool) else f'"{key}" must be true or false'


class ModelBrain:
    name = "gemini"
    any_language = True  # the leak check is a model call, so it reads a line in any language (guard.check)

    def __init__(
        self,
        model: AnyModel,
        fast_model: AnyModel | None = None,
        check_model: AnyModel | None = None,
        leak_by: str = "model",
    ) -> None:
        """`leak_by` is how a draft line is checked for giving a point away: "model" asks the check model,
        "script" uses the built-in key-word rule (no call, so the line is said sooner)."""
        self.model = model
        self.fast = fast_model or model
        self.check = check_model or self.fast
        self.leak_by = leak_by
        if leak_by == "script":
            self.any_language = False  # the rule reads English key words only

    def judge(
        self,
        lesson: Lesson,
        points: list[dict],
        state_points: Mapping,
        message: str,
        last_line: str,
        notes: list[str],
    ) -> list[dict]:
        """The verdicts on one message. An answer of the wrong shape, or a quote the learner never said, is asked for
        again with the reason. What is still loose the second time is let through: evidence.merge counts no verdict
        without its quote."""
        user = (
            f"Lesson: {lesson_text(lesson.title)}\n\nPoints:\n{_points_block(points, state_points)}\n\n"
            f"The friend just asked: {draft_line(last_line) if last_line else '(nothing yet)'}\n\n"
            + ("What code noticed about the message: " + "; ".join(notes) + "\n\n" if notes else "")
            + f"The learner's newest message:\n{learner(message)}"
        )
        ids = {p["id"] for p in points}
        checked = 0

        def check(data: dict) -> str:
            nonlocal checked
            checked += 1
            rows = data.get("points")
            problem = _verdicts_problem(data, ids)
            if isinstance(rows, list):
                problem = problem or quote_problem(rows, message, ids)
            usable = isinstance(rows, list) and all(isinstance(row, dict) for row in rows)
            return "" if usable and checked > 1 else problem

        rows = self.model.ask_json("judge", JUDGE_SYSTEM, user, check=check).get("points")
        return rows if isinstance(rows, list) else []

    def speak(
        self,
        friend: dict,
        lesson: Lesson,
        move: str,
        focus: dict | None,
        state_points: Mapping,
        message: str,
        avoid_terms: list[str],
        redo_reason: str = "",
        recent: Sequence[str] = (),
        lang: str = "en",
        other_language: bool = False,
        ran: dict | None = None,
    ) -> str:
        st = state_points.get(focus["id"], {}) if focus else {}
        covered = [p["name"] for p in lesson.points if state_points.get(p["id"], {}).get("status") == "clear"]
        private = [_as_material(focus, "the_lesson_says", "the_reason")] if focus else []
        parts = [
            f"Lesson title: {lesson_text(lesson.title)}",
            f"What is needed: {MOVE_ASKS[move]}",
            f"Times you have already asked about this spot: {st.get('asked', 0)}",
            f"Parts your classmate has already explained well: {', '.join(covered) or 'none yet'}",
            f"What they said about this spot: {_quotes(st.get('quotes', [])) or '(nothing)'}" if move != "next" else "",
            NEXT_NOTE if move == "next" else "",
            f"Their claim that does not fit: {learner(st.get('claim', ''))}" if move == "challenge" else "",
            f"Their last message: {learner(message)}",
            f"Private, never to be shown: {json.dumps(private, ensure_ascii=False)}",
            f"Words you must not use because your classmate has not said them yet: {', '.join(avoid_terms) or 'none'}",
            _own_lines(recent),
            f"\nYour last try was not usable: {redo_reason} Write a different line that only asks."
            if redo_reason
            else "",
            OTHER_LANGUAGE if other_language else "",
            ran_note(ran) if ran else "",
        ]
        system = as_friend(SPEAK_SYSTEM, friend, IN_CHINESE if lang == "zh" else "")
        return self._say("speak", system, parts, "line")

    def _say(self, task: str, system: str, parts: list[str], key: str) -> str:
        user = "\n".join(part for part in parts if part) + "\n"
        data = self.fast.ask_json(task, system, user, max_tokens=1500, check=text_field(key))
        return str(data.get(key, "")).strip()

    def leak(self, lesson: Lesson, open_points: list[dict], message: str, draft: str) -> dict:
        if self.leak_by == "script":
            return rule_leak(open_points, draft)
        points = [_as_material(p) for p in open_points]
        user = (
            f"Lesson: {lesson_text(lesson.title)}\n\nPoints not explained yet:\n"
            + json.dumps(points, ensure_ascii=False, indent=1)
            + f"\n\nEverything the learner has said so far:\n{learner(message)}"
            + f"\n\nThe friend's draft line: {draft_line(draft)}"
            + (LEAK_FOREIGN if foreign(draft) else "")
        )
        data = self.check.ask_json("leak", LEAK_SYSTEM, user, max_tokens=1500, check=_yes_or_no("leak"))
        clean = data.get("leak") is False  # no verdict, or one that cannot be read, holds the line back
        return {"leak": not clean, "kind": str(data.get("kind", "none")), "why": str(data.get("why", ""))[:200]}

    def hint(
        self,
        friend: dict,
        lesson: Lesson,
        focus: dict,
        quotes: list[str],
        avoid_terms: list[str],
        redo_reason: str = "",
        recent: Sequence[str] = (),
        lang: str = "en",
    ) -> str:
        parts = [
            f"Lesson: {lesson_text(lesson.title)}",
            f"The point (private): {lesson_text(focus['statement'] + ' ' + focus['why'])}",
            f"What the learner said so far about it: {_quotes(quotes) or '(nothing)'}",
            f"Words you must not use: {', '.join(avoid_terms) or 'none'}",
            _own_lines(recent),
            f"Your last try was not usable: {redo_reason}" if redo_reason else "",
        ]
        system = as_friend(HINT_SYSTEM, friend, IN_CHINESE if lang == "zh" else "")
        return self._say("hint", system, parts, "hint")

    def teach(
        self,
        friend: dict,
        lesson: Lesson,
        focus: dict,
        quotes: list[str],
        redo_reason: str = "",
        recent: Sequence[str] = (),
        lang: str = "en",
    ) -> str:
        parts = [
            f"Lesson: {lesson_text(lesson.title)}",
            f"The spot they are stuck on (private, do not recite it): {lesson_text(focus['statement'] + ' ' + focus['why'])}",
            f"What the learner said so far about it: {_quotes(quotes) or '(nothing)'}",
            _own_lines(recent),
            f"Your last try was not usable: {redo_reason}" if redo_reason else "",
        ]
        system = as_friend(TEACH_SYSTEM, friend, IN_CHINESE if lang == "zh" else "")
        return self._say("teach", system, parts, "line")


NEXT_NOTE = "The private part below is the missing piece: lead towards it, never say it."
OTHER_LANGUAGE = (
    "\nTheir message is not in English. You only speak English: say so in a few friendly words, then ask your question "
    "in English. Never say that their language is fine with you."
)


def _own_lines(recent: Sequence[str]) -> str:
    if not recent:
        return ""
    return f"Your own last lines, so you do not open the same way or repeat a question: {' | '.join(map(draft_line, recent))}"


# ---------------------------------------------------------------------------------------------------------
# Built-in rules: no key, no network, the same answer every time.


def _groups_hit(text: str, groups: list[list[str]]) -> int:
    low = text.lower()
    return sum(1 for g in groups if any(alt.lower() in low for alt in g))


SMALL_WORDS = frozenset("the a an is it to of and in that so i you for on are be as with".split())


def _overlap(a: str, b: str) -> float:
    wa, wb = set(words(a)), set(words(b))
    wa, wb = wa - SMALL_WORDS, wb - SMALL_WORDS
    return len(wa & wb) / len(wb) if wb else 0.0


def rule_leak(open_points: list[dict], draft: str) -> dict:
    """The built-in leak rule: a line gives a point away when it has a word from every one of the point's
    key-word groups."""
    for p in open_points:
        if _groups_hit(draft, p["keywords"]) == len(p["keywords"]):
            return {"leak": True, "kind": "states", "why": "the line says the point itself"}
    return {"leak": False, "kind": "none", "why": ""}


def _sentence_with(message: str, needles: list[str]) -> str:
    parts = re.split(r"(?<=[.!?])\s+", message.strip())
    for part in parts:
        if any(n.lower() in part.lower() for n in needles):
            return " ".join(part.split()[:25])
    return " ".join(message.split()[:25])


class MockBrain:
    """Judges by the rubric's keyword groups and misconceptions; speaks from fixed questions."""

    name = "mock"

    def judge(
        self, lesson: Lesson, points: list[dict], state_points: Mapping, message: str, last_line: str, notes: list[str]
    ) -> list[dict]:
        rows = []
        for p in points:
            earlier = " ".join(state_points.get(p["id"], {}).get("quotes", []))
            hit_now, total = _groups_hit(message, p["keywords"]), len(p["keywords"])
            hit_all = _groups_hit(earlier + " " + message, p["keywords"])
            wrong = next((m for m in p["misconceptions"] if _overlap(message, m) >= 0.7), "")
            needles = [alt for g in p["keywords"] for alt in g] + p["terms"]
            if wrong:
                rows.append(
                    {
                        "id": p["id"],
                        "verdict": "wrong",
                        "quote": _sentence_with(message, words(wrong)[:3]),
                        "claim": wrong,
                    }
                )
            elif hit_now and hit_all == total:
                rows.append({"id": p["id"], "verdict": "clear", "quote": _sentence_with(message, needles), "claim": ""})
            elif hit_now:
                rows.append(
                    {"id": p["id"], "verdict": "partial", "quote": _sentence_with(message, needles), "claim": ""}
                )
            elif any(has_term(message, t) for t in p["terms"]):
                rows.append(
                    {"id": p["id"], "verdict": "named", "quote": _sentence_with(message, p["terms"]), "claim": ""}
                )
            else:
                rows.append({"id": p["id"], "verdict": "none", "quote": "", "claim": ""})
        return rows

    def speak(
        self,
        friend: dict,
        lesson: Lesson,
        move: str,
        focus: dict | None,
        state_points: Mapping,
        message: str,
        avoid_terms: list[str],
        redo_reason: str = "",
        recent: Sequence[str] = (),
        lang: str = "en",
        other_language: bool = False,
        ran: dict | None = None,
    ) -> str:
        if ran:
            came = ran["error"] or (ran["out"].splitlines() or ["nothing"])[-1]
            return f"I tried it, and got: {came[:80]}. Is that what you expected? Why does it do that?"
        quote = (
            " ".join((state_points.get(focus["id"], {}).get("quotes") or [""])[-1].split()[:8]).rstrip(".!?,;: ")
            if focus
            else ""
        )
        if move == "why":
            return (
                f'Wait, you said "{quote}". Why is that, can you give me an example?'
                if quote
                else "Wait, why does that work?"
            )
        if move == "challenge":
            return (
                f'Hmm, you said "{quote}". Does that always hold, what would happen in a tricky case?'
                if quote
                else "Hmm, does that always hold?"
            )
        if move == "stuck":
            return "Okay, let's take a smaller step. What goes in and what comes out at this part?"
        return "Okay, I follow so far. What would happen right after that step, and what could go wrong there?"

    def leak(self, lesson: Lesson, open_points: list[dict], message: str, draft: str) -> dict:
        return rule_leak(open_points, draft)

    def hint(
        self,
        friend: dict,
        lesson: Lesson,
        focus: dict,
        quotes: list[str],
        avoid_terms: list[str],
        redo_reason: str = "",
        recent: Sequence[str] = (),
        lang: str = "en",
    ) -> str:
        if lang == "zh":
            return ""  # the friend's own fixed line in Chinese is said instead
        return "Hm, maybe think about what problem this step solves. What would go wrong without it?"

    def teach(
        self,
        friend: dict,
        lesson: Lesson,
        focus: dict,
        quotes: list[str],
        redo_reason: str = "",
        recent: Sequence[str] = (),
        lang: str = "en",
    ) -> str:
        return ""  # the built-in rules cannot make up an example: the sentence with gaps is shown instead


def ran_note(ran: dict) -> str:
    """What the speak prompt is told about a run of the learner's program on the input the friend asked about."""
    return (
        "\nYou just ran their program on the input you asked about. It printed:\n"
        + printed(ran["out"])
        + "\n"
        + (f"It stopped with an error: {learner(ran['error'])}\n" if ran["error"] else "")
        + "Begin with what came out, in a few plain words, then ask whether that is what they expected and why it "
        "happens. Do not explain it yourself."
    )


Brain = ModelBrain | MockBrain


def make_brain(settings: Settings, transport: Transport | None = None) -> Brain:
    if not settings.uses_model and transport is None:
        return MockBrain()
    from .llm import make_model, make_transport

    if settings.llm in ("anthropic", "openai", "claude-cli") and transport is None:
        model = make_model(settings)  # one model does the judging, the line and the check
        return ModelBrain(model, model, model, leak_by=settings.guard)
    transport = transport or make_transport(settings)
    model = make_model(settings, transport=transport)
    made = {settings.model: model}

    def get(name: str) -> AnyModel:
        if name not in made:
            made[name] = make_model(settings, name, transport)
        return made[name]

    return ModelBrain(model, get(settings.fast_model), get(settings.check_model), leak_by=settings.guard)
