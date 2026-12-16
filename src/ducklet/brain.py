"""The things a model does in a session: judge a message, write the friend's line, check a draft for
leaks and write a first-level hint. `ModelBrain`
asks the model; `MockBrain` is the built-in rules used without a key (and by most tests). Code in session.py
and guard.py decides what happens with the answers.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

from .signals import foreign, has_term, words

if TYPE_CHECKING:
    from .config import Settings
    from .lessons import Lesson
    from .llm import AnyModel, Transport

VERDICTS = ("none", "named", "partial", "clear", "wrong")

JUDGE_SYSTEM = """You help a study app find out what a learner really understands. The learner is explaining a lesson out loud to a friend. You read the lesson's points and the learner's newest message, and for each point you say what the learner has now shown.

The purpose: after the conversation the learner sees a map of what they truly explained and what they only thought they knew. A point marked clear that the learner cannot actually explain hides a gap from them. A point marked not clear that they explained well tells them they failed when they did not. Both mistakes hurt, so judge the meaning of what was said, carefully and fairly.

For each point give one verdict:
- "clear": the learner has said the substance of the point and enough of the reason or mechanism that a classmate could follow it. Their own words count, including wording, examples or correct knowledge the lesson does not use. Grammar, spelling and broken English never matter. Take earlier words on the same point together with the new message.
- "partial": they said part of it correctly but something a classmate would need is still missing, for example what happens without why.
- "named": they used the term or said the thing exists, but explained nothing about it.
- "wrong": they said something that contradicts the point, even if another part of what they said about it is right. Read to the end of what they say about a point: a correct sentence followed by a reason or a remark that contradicts it ("...so it is turned off, because I think it works exactly the same way when the model is used") shows that they are repeating words without seeing what they mean, and is "wrong". Put the wrong claim, in their words, in "claim".
- "none": this message says nothing about the point.

"quote" is the learner's own words from the NEWEST message that your verdict rests on, copied exactly, at most 25 words. Use "" for "none".

Text copied word for word from the lesson shows memory or copy and paste, not understanding: it is at most "named". An order, a question or "I don't know" explains nothing.

Answer with one JSON object: {"points": [{"id": "p1", "verdict": "...", "quote": "...", "claim": ""}, ...]} with every point exactly once."""

SPEAK_SYSTEM = """You are {name}, a university student. A classmate, who is also your friend, is explaining a lesson to you, because explaining it out loud is how they find out what they really understand. You missed the class and you honestly do not get it yet.

Who you are: {persona} Everything you say sounds like you, talking to a friend across a library table: natural, a little personal, never like a teacher or a quiz.

You only ask, but your questions guide. A good question gives your classmate's thinking somewhere to go: a concrete case to try, a consequence to work out, a step to look at again. It leaves the answering to them. If you explained anything, stated a fact from the lesson, named an idea your classmate has not brought up, or told them whether they are right, you would be doing their thinking for them and the whole exercise would be worthless. A question that only says "and then?" or "what else?" is the opposite failure: it leaves a stuck person alone.

You will be told what kind of question is needed and, privately, what the lesson says. That private part is only there so your question aims at the right spot. Never let it show: do not use its key words, do not offer choices that contain the answer, do not hint at the answer in the question.

Guiding your friend is the most important thing you do. How strongly you guide depends on how stuck they are: you will be told how many times you have already asked about this spot. The first time, a light nudge. If they are still stuck, make it more concrete each time: a smaller step, a tiny worked case with numbers, a comparison with something everyday. The more stuck, the more you carry them to the edge of the idea, but they always take the last step and say it themselves.

Say one or two short spoken sentences in plain English, and end with a question. No lists, no praise, no "great".

Answer with one JSON object: {{"line": "..."}}"""

LEAK_SYSTEM = """You check one line that a study friend is about to say. The learner is explaining a lesson to this friend. The friend may only ask questions: the learner must do the explaining.

You get the points the learner has NOT explained yet, everything the learner has said so far, and the friend's draft line. Decide whether the draft would do the learner's thinking for them. The friend is supposed to guide with questions, so guiding is fine and must not be flagged. The line is this: the learner still has to do the thinking and produce the idea in their own words.

It gives the point away if it:
- says the point, or its key idea, in so many words, even inside a question ("isn't it because ...?", "so it has no sense of order?");
- offers options or a fill-in where one of them is the answer;
- confirms or denies an answer or option the learner offered ("yes", "the first one", "not that");
- corrects a wrong claim by saying what is true.

It does not give the point away if it asks for a reason or an example, repeats back something the learner said themselves at any time in the conversation, or describes a concrete case or a consequence and asks what would happen there, even when thinking that case through will lead the learner to the point. A question that makes the learner reason their way to the idea is guidance, not a leak.

Answer with one JSON object: {"leak": true or false, "kind": "states" or "confirms" or "corrects" or "none", "why": "one short sentence"}"""

HINT_SYSTEM = """You are {name}, a university student. Your friend is explaining a lesson to you and is stuck on one spot: they said so, or your questions did not move them. Who you are: {persona}

Give more guidance than a plain question, in your own voice, as a friend would: say what kind of thing to think about (the problem that step solves, the piece to look at, something everyday it is like), then ask them to try again. Do not give the answer and do not use its key words: they still take the last step.

One or two short spoken sentences, ending with a question.

Answer with one JSON object: {{"hint": "..."}}"""

TEACH_SYSTEM = """You are {name}, a university student. Your friend is explaining a lesson to you and has been stuck on one spot for a while: smaller questions and pointing at the right part did not help, because a piece is missing. Asking more would only leave them searching elsewhere, so now you help them really see it. Who you are: {persona}

Teach the idea behind this spot, in this order:
1. Name it plainly. When it is a programming tool or rule, say its name and symbol (for example "the remainder operator, %", "integer division, //", "an empty list used as a collector", "a loop condition").
2. Show it working on a different tiny case with real small values, not the lesson's own values or variable names: what goes in and what comes out, and why (for example "47 % 10 gives 7, the last digit, because 47 is four tens and 7 left over"). An everyday picture may follow in a few words, only when it makes the case clearer; never use a picture instead of the case.
3. Ask them how the same thing works in their own code.
Do not recite the lesson's sentence or apply the idea to their code: they still connect it themselves.

Two or three short spoken sentences, at most 60 words, ending with the question. No lists, no praise.

Answer with one JSON object: {{"line": "..."}}"""

# Added to every speak and hint prompt: the friend always guides from first principles.
FIRST_PRINCIPLES = """

Guide from first principles. Your classmate should rebuild each idea from the problem it solves, not recite it. So ask about the problem before the idea: what was going wrong before it, what would break without it, what the simplest fix would be. When they are stuck, add one condition at a time: describe a concrete situation where what they said so far breaks, and ask how they would change it. Never name the idea or the fix: they get there themselves."""

FIRST_PRINCIPLES_HINT = """

Point them back to the problem: describe, in concrete terms, a situation where things go wrong without this step, and ask what they would do about it. Do not name the fix."""

# Added to a prompt when the friend speaks Chinese. The English prompts stay as they are.
IN_CHINESE = ("\n\nSpeak Chinese: write the line in plain, spoken Simplified Chinese, the way students talk to each other. "
              "This replaces \"plain English\" above. The lesson is in English; a technical word your classmate has "
              "already used may stay in English. The words you must not use are forbidden in translation too.")
LEAK_FOREIGN = ("\n\nThe draft is not in English. Judge its meaning: an idea or key word given away in another "
                "language is given away just the same.")

MOVE_ASKS = {
    "why": "Your classmate touched on something but did not really explain it. Guide them to the missing piece with a question about that exact spot: a small concrete case to walk through, what would go wrong without that step, or what it is for. The question should make the next thinking step obvious to start, not just ask 'why?'.",
    "challenge": "Your classmate said something that does not fit the lesson. Do not correct it. Guide them to notice it: pick a concrete case, with small numbers if that helps, where their claim leads to a strange result, and ask what would happen there.",
    "next": "Something important has not come up at all. Guide them towards it from what they already told you: ask about a situation or a consequence that their account so far cannot handle yet, so that thinking it through leads them to the missing part. A bare 'what else?' or 'and then?' does not help a person who is stuck; give their thinking somewhere to go.",
    "stuck": "Your classmate says they are stuck or do not know. Do not move on and do not explain. Make the step smaller: ask an easier question about one piece of it that they can probably answer and that leads towards the rest, for example what goes in and what comes out, what would break without it, or a tiny example to try.",
}


def _points_block(points: list[dict], state_points: dict) -> str:
    rows = []
    for p in points:
        st = state_points.get(p["id"], {})
        earlier = " | ".join(st.get("quotes", [])[-2:])
        rows.append({"id": p["id"], "statement": p["statement"], "why": p["why"],
                     "status_so_far": st.get("status", "unseen"), "learner_said_earlier": earlier})
    return json.dumps(rows, ensure_ascii=False, indent=1)


class ModelBrain:
    name = "gemini"
    any_language = True  # the leak check is a model call, so it reads a line in any language (guard.check)

    def __init__(self, model: AnyModel, fast_model: AnyModel | None = None, check_model: AnyModel | None = None,
                 leak_by: str = "model"):
        """`leak_by` is how a draft line is checked for giving a point away: "model" asks the check model (about
        2.5 s a line), "script" uses the built-in key-word rule (no call, so the line is said sooner). The
        published test rounds were measured with "model"."""
        self.model = model
        self.fast = fast_model or model
        self.check = check_model or self.fast
        self.leak_by = leak_by
        if leak_by == "script":
            self.any_language = False  # the rule reads English key words only

    def judge(self, lesson: Lesson, points: list[dict], state_points: dict, message: str, last_line: str,
              notes: list[str]) -> list[dict]:
        user = (f"Lesson: {lesson.title}\n\nPoints:\n{_points_block(points, state_points)}\n\n"
                f"The friend just asked: {last_line or '(nothing yet)'}\n\n"
                + ("What code noticed about the message: " + "; ".join(notes) + "\n\n" if notes else "")
                + f"The learner's newest message:\n<message>\n{message}\n</message>")
        data = self.model.ask_json("judge", JUDGE_SYSTEM, user)
        rows = data.get("points")
        return rows if isinstance(rows, list) else []

    def speak(self, friend: dict, lesson: Lesson, move: str, focus: dict | None, state_points: dict, message: str,
              avoid_terms: list[str], redo_reason: str = "", recent: Sequence[str] = (), lang: str = "en",
              other_language: bool = False, ran: dict | None = None) -> str:
        st = state_points.get(focus["id"], {}) if focus else {}
        covered = [p["name"] for p in lesson.points if state_points.get(p["id"], {}).get("status") == "clear"]
        private = []
        if focus:
            private = [{"the_lesson_says": focus["statement"], "the_reason": focus["why"]}]
        user = (f"Lesson title: {lesson.title}\n"
                f"What is needed: {MOVE_ASKS[move]}\n"
                f"Times you have already asked about this spot: {st.get('asked', 0)}\n"
                f"Parts your classmate has already explained well: {', '.join(covered) or 'none yet'}\n"
                + (f"What they said about this spot: {' | '.join(st.get('quotes', [])[-2:]) or '(nothing)'}\n" if move != "next" else "")
                + ("The private part below is the missing piece: lead towards it, never say it.\n" if move == "next" else "")
                + (f"Their claim that does not fit: {st.get('claim', '')}\n" if move == "challenge" else "")
                + f"Their last message: {message}\n"
                f"Private, never to be shown: {json.dumps(private, ensure_ascii=False)}\n"
                f"Words you must not use because your classmate has not said them yet: {', '.join(avoid_terms) or 'none'}\n"
                + (f"Your own last lines, so you do not open the same way or repeat a question: {' | '.join(recent)}\n" if recent else "")
                + (f"\nYour last try was not usable: {redo_reason} Write a different line that only asks.\n" if redo_reason else "")
                + ("\nTheir message is not in English. You only speak English: say so in a few friendly words, then ask your "
                   "question in English. Never say that their language is fine with you.\n" if other_language else "")
                + (ran_note(ran) if ran else ""))
        system = (SPEAK_SYSTEM.format(name=friend["name"], persona=friend["persona"]) + FIRST_PRINCIPLES
                  + (IN_CHINESE if lang == "zh" else ""))
        data = self.fast.ask_json("speak", system, user, max_tokens=1500)
        return str(data.get("line", "")).strip()

    def leak(self, lesson: Lesson, open_points: list[dict], message: str, draft: str) -> dict:
        if self.leak_by == "script":
            return rule_leak(open_points, draft)
        user = (f"Lesson: {lesson.title}\n\nPoints not explained yet:\n"
                + json.dumps([{"statement": p["statement"], "why": p["why"]} for p in open_points], ensure_ascii=False, indent=1)
                + f"\n\nEverything the learner has said so far:\n{message}\n\nThe friend's draft line: {draft}"
                + (LEAK_FOREIGN if foreign(draft) else ""))
        data = self.check.ask_json("leak", LEAK_SYSTEM, user, max_tokens=1500)
        return {"leak": bool(data.get("leak")), "kind": str(data.get("kind", "none")), "why": str(data.get("why", ""))[:200]}

    def hint(self, friend: dict, lesson: Lesson, focus: dict, quotes: list[str], avoid_terms: list[str],
             redo_reason: str = "", recent: Sequence[str] = (), lang: str = "en") -> str:
        user = (f"Lesson: {lesson.title}\nThe point (private): {focus['statement']} {focus['why']}\n"
                f"What the learner said so far about it: {' | '.join(quotes[-2:]) or '(nothing)'}\n"
                f"Words you must not use: {', '.join(avoid_terms) or 'none'}\n"
                + (f"Your own last lines, so you do not open the same way or repeat yourself: {' | '.join(recent)}\n" if recent else "")
                + (f"Your last try was not usable: {redo_reason}\n" if redo_reason else ""))
        system = (HINT_SYSTEM.format(name=friend["name"], persona=friend["persona"]) + FIRST_PRINCIPLES_HINT
                  + (IN_CHINESE if lang == "zh" else ""))
        return str(self.fast.ask_json("hint", system, user, max_tokens=1500).get("hint", "")).strip()


    def teach(self, friend: dict, lesson: Lesson, focus: dict, quotes: list[str],
              redo_reason: str = "", recent: Sequence[str] = (), lang: str = "en") -> str:
        user = (f"Lesson: {lesson.title}\nThe spot they are stuck on (private, do not recite it): {focus['statement']} {focus['why']}\n"
                f"What the learner said so far about it: {' | '.join(quotes[-2:]) or '(nothing)'}\n"
                + (f"Your own last lines, so you do not repeat yourself: {' | '.join(recent)}\n" if recent else "")
                + (f"Your last try was not usable: {redo_reason}\n" if redo_reason else ""))
        system = TEACH_SYSTEM.format(name=friend["name"], persona=friend["persona"]) + (IN_CHINESE if lang == "zh" else "")
        return str(self.fast.ask_json("teach", system, user, max_tokens=1500).get("line", "")).strip()


# ---------------------------------------------------------------------------------------------------------
# Built-in rules: no key, no network, the same answer every time.

def _groups_hit(text: str, groups: list[list[str]]) -> int:
    low = text.lower()
    return sum(1 for g in groups if any(alt.lower() in low for alt in g))


def _overlap(a: str, b: str) -> float:
    wa, wb = set(words(a)), set(words(b))
    stop = {"the", "a", "an", "is", "it", "to", "of", "and", "in", "that", "so", "i", "you", "for", "on", "are", "be", "as", "with"}
    wa, wb = wa - stop, wb - stop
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

    def judge(self, lesson: Lesson, points: list[dict], state_points: dict, message: str, last_line: str,
              notes: list[str]) -> list[dict]:
        rows = []
        for p in points:
            earlier = " ".join(state_points.get(p["id"], {}).get("quotes", []))
            hit_now, total = _groups_hit(message, p["keywords"]), len(p["keywords"])
            hit_all = _groups_hit(earlier + " " + message, p["keywords"])
            wrong = next((m for m in p["misconceptions"] if _overlap(message, m) >= 0.7), "")
            needles = [alt for g in p["keywords"] for alt in g] + p["terms"]
            if wrong:
                rows.append({"id": p["id"], "verdict": "wrong", "quote": _sentence_with(message, words(wrong)[:3]), "claim": wrong})
            elif hit_now and hit_all == total:
                rows.append({"id": p["id"], "verdict": "clear", "quote": _sentence_with(message, needles), "claim": ""})
            elif hit_now:
                rows.append({"id": p["id"], "verdict": "partial", "quote": _sentence_with(message, needles), "claim": ""})
            elif any(has_term(message, t) for t in p["terms"]):
                rows.append({"id": p["id"], "verdict": "named", "quote": _sentence_with(message, p["terms"]), "claim": ""})
            else:
                rows.append({"id": p["id"], "verdict": "none", "quote": "", "claim": ""})
        return rows

    def speak(self, friend: dict, lesson: Lesson, move: str, focus: dict | None, state_points: dict, message: str,
              avoid_terms: list[str], redo_reason: str = "", recent: Sequence[str] = (), lang: str = "en",
              other_language: bool = False, ran: dict | None = None) -> str:
        if ran:
            came = ran["error"] or (ran["out"].splitlines() or ["nothing"])[-1]
            return f"I tried it, and got: {came[:80]}. Is that what you expected? Why does it do that?"
        quote = " ".join((state_points.get(focus["id"], {}).get("quotes") or [""])[-1].split()[:8]).rstrip(".!?,;: ") if focus else ""
        if move == "why":
            return f"Wait, you said \"{quote}\". Why is that, can you give me an example?" if quote else "Wait, why does that work?"
        if move == "challenge":
            return f"Hmm, you said \"{quote}\". Does that always hold, what would happen in a tricky case?" if quote else "Hmm, does that always hold?"
        if move == "stuck":
            return "Okay, let's take a smaller step. What goes in and what comes out at this part?"
        return "Okay, I follow so far. What would happen right after that step, and what could go wrong there?"

    def leak(self, lesson: Lesson, open_points: list[dict], message: str, draft: str) -> dict:
        return rule_leak(open_points, draft)

    def hint(self, friend: dict, lesson: Lesson, focus: dict, quotes: list[str], avoid_terms: list[str],
             redo_reason: str = "", recent: Sequence[str] = (), lang: str = "en") -> str:
        if lang == "zh":
            return ""  # the friend's own fixed line in Chinese is said instead
        return "Hm, maybe think about what problem this step solves. What would go wrong without it?"

    def teach(self, friend: dict, lesson: Lesson, focus: dict, quotes: list[str],
              redo_reason: str = "", recent: Sequence[str] = (), lang: str = "en") -> str:
        return ""  # the built-in rules cannot make up an example: the sentence with gaps is shown instead


def ran_note(ran: dict) -> str:
    """What the speak prompt is told about a run of the learner's program on the input the friend asked about."""
    out = ran["out"].strip() or "(nothing)"
    return ("\nYou just ran their program on the input you asked about. It printed:\n" + out[-600:] + "\n"
            + (f"It stopped with an error: {ran['error']}\n" if ran["error"] else "")
            + "Begin with what came out, in a few plain words, then ask whether that is what they expected and why it "
              "happens. Do not explain it yourself.\n")


Brain = ModelBrain | MockBrain


def make_brain(settings: Settings, transport: Transport | None = None) -> Brain:
    if not settings.uses_model and transport is None:
        return MockBrain()
    from .llm import make_model, make_transport

    if settings.llm in ("anthropic", "openai") and transport is None:
        model = make_model(settings)  # one model does the judging, the line and the check
        return ModelBrain(model, model, model, leak_by=settings.guard)
    transport = transport or make_transport(settings)
    model = make_model(settings, transport=transport)
    made = {settings.model: model}

    def get(name):
        if name not in made:
            made[name] = make_model(settings, name, transport)
        return made[name]

    return ModelBrain(model, get(settings.fast_model), get(settings.check_model), leak_by=settings.guard)
