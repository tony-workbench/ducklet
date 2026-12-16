"""One explanation of one lesson to the friend: the state, a turn, a hint, the end. docs/design.md 3 to 5.

The state is a plain dict that is saved after every step, so a session survives a restart and can be shown,
scored and replayed. The model proposes (verdicts, a line); code here decides (statuses, the move, what may
be said).
"""

from __future__ import annotations

import re
import secrets
import time
from typing import TYPE_CHECKING

from . import delivery, guard, signals
from .brain import VERDICTS, Brain
from .config import FRIENDS
from .writing import wants_help

if TYPE_CHECKING:
    from .lessons import Lesson
    from .signals import Signals

MOODS = {  # move -> (sprite, clip)
    "hello": ("gotit", "wave"), "why": ("curious", "ask"), "next": ("curious", "ask"),
    "challenge": ("confused", "puzzled"), "own_words": ("confused", "puzzled"),
    "decline": ("holdback", "holdback"), "stuck": ("curious", None), "wrap": ("gotit", "wave"),
    "move_on": ("thinking", None),
    "review": ("forgot", "forgot"),
}
FIXED = {  # lines that need no model, in each friend's voice
    "mia": {
        "hello": "Hi! I missed the class on {title}. Can you explain it to me?",
        "review": "Hi again! Okay, confession: I've forgotten parts of {title}. Can you explain it to me once more?",
        "own_words": "Hmm, that sounds like the handout talking. How would you say it to me in your own words?",
        "decline": "Ha, I can't tell you, I'm the one who missed the class! What's your best guess, and why?",
        "stuck": "That's okay, no rush. Which part of it do you remember, even roughly?",
        "wrap": "Okay okay, I think I actually get it now. Thank you! Want to see how it went?",
        "wrap_open": "Okay, let's stop here for now. Thanks for sticking with me! Want to see how it went?",
        "move_on": "Okay, let's leave that one for now and come back to it. What came after that in the lesson?",
        "why": "Sorry, I lost you there. Why does it work that way?",
        "challenge": "Hmm, I'm not sure I follow. Can you walk me through that part once more, step by step?",
        "next": "Okay, I'm with you so far. What happens after that part?",
        "help2": "Oh, I think that's in this part of the handout. Read it with me, then tell me in your own words?",
        "help3": "I half remember the sentence from the handout. Can you fill in the gaps for me?",
        "help4": "Okay, here's what the handout says. Read it, then tell it back to me your way, so we both really have it?",
    },
    "leo": {
        "hello": "Hey. I missed the class on {title}. Can you explain it to me?",
        "review": "Hey again. I've lost parts of {title}, to be honest. Can you take me through it once more?",
        "own_words": "Hm, that sounds like the handout. How would you put it in your own words?",
        "decline": "I can't tell you, I'm the one who missed the class. What's your best guess, and why?",
        "stuck": "That's fine, take your time. Which part of it do you remember, even roughly?",
        "wrap": "Hm, yes. I think I get it now. Thanks for explaining. Want to see how it went?",
        "wrap_open": "Okay, let's stop here for now. Thanks for explaining. Want to see how it went?",
        "move_on": "Okay, let's park that one and come back to it. What came after that in the lesson?",
        "why": "Hm, I didn't follow that part. Why does it work that way?",
        "challenge": "Hm, I'm not sure I follow. Can you take me through that part once more, step by step?",
        "next": "Okay, I follow so far. What happens after that part?",
        "help2": "Hm, I think that's in this part of the handout. Read it with me, then tell me in your own words?",
        "help3": "I half remember the sentence from the handout. Can you fill in the gaps for me?",
        "help4": "Okay, here's what the handout says. Read it, then say it back your way, so we both really have it?",
    },
    "rin": {
        "hello": "Hello. I missed the class on {title}. Could you explain it to me?",
        "review": "Hello again. Parts of {title} have slipped away from me. Could you take me through it once more?",
        "own_words": "That sounds like the handout's wording. How would you put it yourself?",
        "decline": "I can't tell you, I'm the one who missed the class. What's your best guess, and what is it based on?",
        "stuck": "That's all right, take your time. Which part of it do you remember, even roughly?",
        "wrap": "Yes, I think it holds together for me now. Thank you for explaining. Shall we see how it went?",
        "wrap_open": "Let's stop here for now. Thank you for explaining. Shall we see how it went?",
        "move_on": "Let's set that one aside and come back to it. What came after that in the lesson?",
        "why": "I lost the thread there. Why does it work that way?",
        "challenge": "I'm not sure that follows. Could you take me through that part once more, one step at a time?",
        "next": "I follow so far. What happens after that part?",
        "help2": "I believe that's in this part of the handout. Read it with me, then tell me in your own words?",
        "help3": "I remember half of the sentence from the handout. Could you fill in the gaps for me?",
        "help4": "Here is what the handout says. Read it, then say it back in your own way, so we both really have it?",
    },
    "kai": {
        "hello": "Hey hey! I missed the class on {title}. Can you explain it to me?",
        "review": "Hey, me again! Half of {title} has fallen right out of my head. Can you run me through it one more time?",
        "own_words": "Whoa, that sounds like the handout talking. How would you say it to me in your own words?",
        "decline": "Ha, no way I can tell you, I'm the one who missed the class! What's your best guess, and why?",
        "stuck": "No stress, happens to me all the time. Which part of it do you remember, even roughly?",
        "wrap": "Okay, wow, I think I actually get it now. Thanks a lot! Want to see how it went?",
        "wrap_open": "Okay, let's call it here for now. Thanks for hanging in with me! Want to see how it went?",
        "move_on": "Okay, let's skip that one for now and circle back later. What came after that in the lesson?",
        "why": "Wait, you lost me there. Why does it work that way?",
        "challenge": "Hang on, I'm not sure I follow. Can you run me through that part once more, step by step?",
        "next": "Okay, I'm with you so far. What happens after that part?",
        "help2": "Oh, I think that's in this bit of the handout. Read it with me, then tell me in your own words?",
        "help3": "I kind of half remember the sentence from the handout. Can you fill in the gaps for me?",
        "help4": "Okay, here's what the handout says. Read it, then tell it back to me your way, so we both really have it?",
    },
    "roxy": {
        "hello": "Hey. So I skipped the class on {title}. Can you explain it to me?",
        "review": "Hey, it's me again. Most of {title} is gone from my head already. Can you take me through it one more time?",
        "own_words": "Mm, that sounds like the handout, not like you. How would you say it in your own words?",
        "decline": "Can't tell you, I'm the one who skipped the class. What's your best guess, and why?",
        "stuck": "It's fine, no rush. Which part of it do you remember, even roughly?",
        "wrap": "Huh. I think I actually get it now. Thanks. Want to see how it went?",
        "wrap_open": "Okay, let's leave it here for now. Thanks for putting up with me. Want to see how it went?",
        "move_on": "Okay, let's drop that one for now and come back to it later. What came after that in the lesson?",
        "why": "Hold on, I didn't follow that. Why does it work that way?",
        "challenge": "Wait, I'm not sure I buy that yet. Can you take me through that part again, step by step?",
        "next": "Okay, I'm with you so far. What happens after that part?",
        "help2": "I think that's in this bit of the handout. Read it with me, then tell me in your own words?",
        "help3": "I sort of remember the sentence from the handout. Can you fill in the gaps for me?",
        "help4": "Okay, this is what the handout says. Read it, then say it back to me your way, so we both really have it?",
    },
}
GOT_IT = {  # said when a point has just become clear; rotated so it is never the same twice in a row
    "mia": ["Ohh, okay, now I get that part. ", "Oh nice, that clicked. ", "Okay, yes, that makes sense now. ", "Ahh, got it. "],
    "leo": ["Ah. Okay, that part makes sense now. ", "Right, I see it. ", "Okay, that one landed. ", "Mm, got it. "],
    "rin": ["I see, that part is clear now. ", "Good, that part follows for me. ", "That part makes sense to me now. ", "That part I understand, thank you. "],
    "kai": ["Ohh, nice, now I get that part. ", "Whoa, okay, that part clicked. ", "Okay, that part makes sense now. ", "Boom, got that part. "],
    "roxy": ["Huh, okay, that part I get. ", "Okay, that part makes sense now. ", "Right, that part is clear. ", "Mm, fine, got that part. "],
}
# The friend speaks Chinese (docs/design.md 3b): one set of lines for every friend. The lesson stays English.
FIXED_ZH = {
    "hello": "嗨！{title} 那节课我没去。你能给我讲讲吗？",
    "review": "又是我！{title} 我忘了一部分。你能再给我讲一遍吗？",
    "own_words": "嗯，这听起来像讲义上的原话。用你自己的话怎么说？",
    "decline": "我可没法告诉你，缺课的人是我呀！你觉得呢，为什么？",
    "stuck": "没关系，慢慢来。你还记得其中哪一部分，哪怕只是大概？",
    "wrap": "好，我觉得我现在真的懂了。谢谢你！要看看刚才讲得怎么样吗？",
    "wrap_open": "好，我们先到这里吧。谢谢你陪我！要看看刚才讲得怎么样吗？",
    "move_on": "好，这个先放一放，回头再说。课上接下来讲了什么？",
    "why": "抱歉，我没跟上。为什么会是这样呢？",
    "challenge": "嗯，我不太确定我听懂了。你能一步一步再带我走一遍吗？",
    "next": "好，到这里我都跟得上。接下来是什么？",
    "help2": "哦，我想讲义的这一段讲的就是它。我们一起读，然后你用自己的话告诉我？",
    "help3": "讲义上那句话我只记得一半。你能帮我把空填上吗？",
    "help4": "好，讲义上是这么写的。你读一读，再用自己的方式讲给我听，这样我们俩都真的懂了？",
}
# The friend always asks from first principles (docs/design.md 3b): the fixed questions start from the problem an
# idea solves.
# Each friend keeps their own manner; a key not here is the friend's usual line.
FIRST = {
    "mia": {
        "hello": "Hi! I missed the class on {title}. Before the details: what problem was it trying to fix?",
        "decline": "Ha, I can't tell you, I'm the one who missed the class! If you had to invent it yourself, what would you try?",
        "stuck": "That's okay, no rush. Forget the terms for a second: what goes wrong if we don't do this at all?",
        "move_on": "Okay, let's leave that one for now and come back to it. What was the next problem the lesson had to solve?",
        "why": "Sorry, I lost you there. What would break if it didn't work that way?",
        "challenge": "Hmm, I'm not sure I follow. Can you build it up for me from the problem, one step at a time?",
        "next": "Okay, I'm with you so far. So what problem does that still leave open?",
    },
    "leo": {
        "hello": "Hey. I missed the class on {title}. What problem is it meant to solve?",
        "decline": "I can't tell you, I'm the one who missed the class. If you had to come up with it yourself, what would you try?",
        "stuck": "That's fine, take your time. Picture it without this step: what goes wrong first?",
        "move_on": "Okay, let's park that one and come back to it. What was the next problem the lesson took on?",
        "why": "Hm, I didn't follow that part. What would break if it worked any other way?",
        "challenge": "Hm, I'm not sure I follow. Can you take me from the problem to that, one step at a time?",
        "next": "Okay, I follow so far. What problem is still left after that?",
    },
    "rin": {
        "hello": "Hello. I missed the class on {title}. Could we start with the problem it was meant to solve?",
        "decline": "I can't tell you, I'm the one who missed the class. If you had to work it out from scratch, where would you start?",
        "stuck": "That's all right, take your time. What would go wrong if we left this step out entirely?",
        "move_on": "Let's set that one aside and come back to it. What was the next problem the lesson addressed?",
        "why": "I lost the thread there. What would break if it worked any other way?",
        "challenge": "I'm not sure that follows. Could you derive it for me from the problem, one step at a time?",
        "next": "I follow so far. Which problem does that still leave unsolved?",
    },
    "kai": {
        "hello": "Hey hey! I missed the class on {title}. Okay, first: what problem is this thing even fixing?",
        "decline": "Ha, no way I can tell you, I'm the one who missed the class! If you had to invent it yourself, what would you try?",
        "stuck": "No stress, happens to me all the time. What blows up if we just skip this step?",
        "move_on": "Okay, let's skip that one for now and circle back later. What was the next problem the lesson went after?",
        "why": "Wait, you lost me there. What would break if it didn't work that way?",
        "challenge": "Hang on, I'm not sure I follow. Can you build it up from the problem, step by step?",
        "next": "Okay, I'm with you so far. So what's still broken after that?",
    },
    "roxy": {
        "hello": "Hey. So I skipped the class on {title}. What problem was it supposed to fix?",
        "decline": "Can't tell you, I'm the one who skipped the class. If you had to come up with it yourself, what would you do?",
        "stuck": "It's fine, no rush. What goes wrong if we just don't do this?",
        "move_on": "Okay, let's drop that one for now and come back to it later. What was the next problem in the lesson?",
        "why": "Hold on, I didn't follow that. What breaks if it works some other way?",
        "challenge": "Wait, I'm not sure I buy that yet. Can you get me there from the problem, step by step?",
        "next": "Okay, I'm with you so far. So what's still not solved?",
    },
}
FIRST_ZH = {
    "hello": "嗨！{title} 那节课我没去。先别讲细节：它到底是要解决什么问题？",
    "decline": "我可没法告诉你，缺课的人是我呀！要是让你自己发明，你会怎么做？",
    "stuck": "没关系，慢慢来。先别管术语：要是完全不这么做，会出什么问题？",
    "move_on": "好，这个先放一放，回头再说。课上接下来要解决的是什么问题？",
    "why": "抱歉，我没跟上。要是不这样做，哪里会出问题？",
    "challenge": "嗯，我不太确定我听懂了。你能从问题出发，一步一步推给我听吗？",
    "next": "好，到这里我都跟得上。那接下来还剩下什么问题没解决？",
}
# In the app (state["vary"]) a fixed line is never said twice in a row: the second time it is one of these.
# Sessions of the test runs keep the one line, so the published runs replay as they were recorded.
AGAIN = {
    "mia": {"decline": ["Nope, I really wasn't there, so you're the expert here! What do you think it could be?",
                        "Still can't, promise! Just take a guess, what feels right to you?"],
            "own_words": ["Still sounds a lot like the handout to me. How would you tell it to a friend over lunch?",
                          "Try it without the handout's words, like you're explaining it to me on the bus?"]},
    "leo": {"decline": ["I really don't know it either. What would you guess, and why?", "I'd only be guessing too. What's your hunch?"],
            "own_words": ["Still sounds close to the handout. Can you put it in plain words?",
                          "Try it without the handout's wording. How would you put it simply?"]},
    "rin": {"decline": ["I'm afraid I don't know it either. What would you guess, and why?", "I truly wasn't there. What do you think it might be?"],
            "own_words": ["That still sounds close to the handout. Could you put it more simply, in your own way?",
                          "Could you try it once more without the handout's words?"]},
    "kai": {"decline": ["Nope, total blank over here! What's your guess?", "Still no clue on my end, I swear! What do you think it is?"],
            "own_words": ["Ha, still sounds like the handout! How would you say it to me like a normal person?",
                          "Okay, now try it with zero handout words. How would you put it?"]},
    "roxy": {"decline": ["Still don't know. I skipped, remember? What's your guess?", "Not happening, I wasn't there. What do you think?"],
             "own_words": ["Still sounds like the handout. Say it like you'd actually say it?", "Try again without the handout's words?"]},
}
# shown when the judgement could not be made: the message is not counted and stays in the box (App.say)
CODE_FIXED = {  # a session about the learner's own program: the friend has not seen the code before, not missed a class
    "hello": "I've seen what your code does. Now tell me why it works: why is each part there, and what would break without it?",
    "review": "Hi again! Tell me once more why your code works, part by part?",
    "decline": "I can't tell you, it's your code! What do you think it does there, and why?",
}
CODE_FIXED_ZH = {
    "hello": "你的代码做了什么我已经看到了。现在说说它为什么能行：每一部分为什么在那儿，去掉会坏在哪？",
    "review": "嗨，又见面了！再跟我说说你的代码为什么能行？",
    "decline": "我可没法告诉你，这是你的代码呀！你觉得它在那里做了什么，为什么？",
}
# In a session about the learner's own program there is no class and no handout: the help shows the learner's own
# code and the friend's notes on it, so the fixed lines say so.
CODE_WORDS = [("this part of the handout", "this part of your code"), ("the sentence from the handout", "the sentence from my notes"),
              ("the handout's wording", "the wording of my notes"), ("the handout's words", "the words of my notes"),
              ("what the handout says", "what my notes say"), ("the handout", "my notes"), ("zero handout words", "none of my notes' words"),
              ("in the lesson", "in your code"), ("the lesson", "your code"),
              ("讲义的这一段", "你代码的这一段"), ("讲义上那句话", "我笔记上那句话"), ("讲义上是这么写的", "我笔记上是这么写的"),
              ("讲义上的原话", "我笔记上的原话"), ("课上接下来讲了什么", "你的代码接下来做了什么"),
              ("课上接下来要解决的是什么问题", "你的代码接下来要解决的是什么问题")]


def code_words(text: str) -> str:
    for old, new in CODE_WORDS:
        text = text.replace(old, new)
    return text


LOST = "Sorry, I lost my train of thought for a second. Could you say that again?"

# said by the page when the friend's line is slow to come (ui/session.js THINK_ALOUD, the same words)
THINK_ALOUD = ["Hmm, let me think.", "Hold on, let me think about that.", "Mm, give me a second."]
GOT_IT_ZH = ["哦，这部分我懂了。", "啊，明白了。", "好，这下说得通了。", "嗯，懂了。"]
LANGS = ("en", "zh", "same")  # what the friend speaks; "same" follows the learner's last message
MAX_ASKS = 2  # questions about one point without progress before the friend moves on


def spoken_title(title: str) -> str:
    """A lesson's title as the friend says it: the topic only. A lesson that is one part of a longer one is titled
    "Topic, part 2: Section" (or "Topic, part 2"), and a title may end in its own question mark or full stop."""
    topic = re.sub(r",\s*part\s+\d+\s*(:.*)?$", "", title.strip(), flags=re.I)
    return topic.rstrip(" .?!:;") or title.strip()

def new_state(lesson: Lesson, friend: str, review_points: list[str] | None = None, now: float | None = None,
              lang: str = "en") -> dict:
    """A new session. `lang` is what the friend speaks, one of LANGS; English leaves no key."""
    ids = [p["id"] for p in lesson.points if not review_points or p["id"] in review_points]
    kind = "review" if review_points else "hello"
    state = {
        "id": "s-" + secrets.token_hex(6), "lesson": f"{lesson.set}/{lesson.id}", "lesson_sha": lesson.sha,
        "title": lesson.title, "friend": friend if friend in FRIENDS else "mia", "review": bool(review_points),
        "started": now or time.time(), "ended": None, "turn": 0, "done": False, "focus": None,
        "points": {pid: {"status": "unseen", "quotes": [], "claim": "", "hint": 0, "told": False, "asked": 0,
                         "question": "", "clear_turn": None} for pid in ids},
        "said_terms": [], "log": [], "held": [], "hint": None,
    }
    if lesson.code:  # a session about the learner's own program (lessons.code_of)
        state["code"], state["cases"] = True, {}
    if lang in LANGS and lang != "en":
        state["lang"] = lang
    _say(state, kind, _fixed(state)[kind].format(title=spoken_title(lesson.title)), None)
    return state


def _lang(state: dict) -> str:
    """The language of the friend's next line: "en" or "zh"."""
    lang = state.get("lang", "en")
    return state.get("lang_now", "en") if lang == "same" else lang


def _fixed(state: dict) -> dict:
    zh = _lang(state) == "zh"
    lines = {**(FIXED_ZH if zh else FIXED[state["friend"]]), **(FIRST_ZH if zh else FIRST[state["friend"]])}
    if state.get("code"):
        lines = {k: code_words(v) for k, v in {**lines, **(CODE_FIXED_ZH if zh else CODE_FIXED)}.items()}
    return lines


def _in(state: dict) -> dict:
    """The language as a keyword for the model's line; nothing for English."""
    return {"lang": "zh"} if _lang(state) == "zh" else {}


def _say(state: dict, move: str, text: str, focus: str | None, got: bool = False, opener: str = "") -> None:
    """The friend's line. `text` is what the log keeps; with an `opener` the line also carries it and `rest`,
    the part after it, so the page can voice the opener first and never say "got it" twice."""
    mood, clip = MOODS.get(move, ("listening", None))
    if got and move in ("why", "next", "challenge", "stuck"):
        mood, clip = "gotit", "gotit"
    state["line"] = {"text": text, "move": move, "mood": mood, "clip": clip}
    if opener:
        state["line"].update(opener=opener, rest=_rest(opener, text))
    state["focus"] = focus
    open_now = [pid for pid, st in state["points"].items() if st["status"] != "clear"]
    state["log"].append({"who": "friend", "text": text, "turn": state["turn"], "move": move, "focus": focus, "open": open_now})


def _norm(text: str) -> list[str]:
    """The words of a text; a Chinese character counts as a word."""
    return re.findall(r"[a-z0-9']+|[\u3400-\u9fff]", text.lower())


def _found(quote: str, message: str, least: int = 3) -> bool:
    """The quote is the learner's words: found as a run of whole words in the message, or (three words and more)
    nearly all of them present. An explanation needs a quote of at least `least` words; one word is enough only
    to show that a term was named."""
    q, m = _norm(quote), _norm(message)
    if len(q) < least or not q:
        return False
    if any(m[i:i + len(q)] == q for i in range(len(m) - len(q) + 1)):
        return True
    have = set(m)
    return len(q) >= 3 and sum(w in have for w in q) / len(q) >= 0.8


def _grams(words: list[str], run: int) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + run]) for i in range(len(words) - run + 1)}


def _borrowed(quote: str, source: str, run: int = 6, own: str = "") -> bool:
    """Most of the quote is a run of words taken from `source` (the lesson, or the answer the learner was told).
    Runs that are also in `own`, the learner's earlier words, stay theirs even when the source repeated them."""
    q, src = _norm(quote), _norm(source)
    if len(q) < run:
        return False
    grams = _grams(src, run) - _grams(_norm(own), run)
    covered = [False] * len(q)
    for i in range(len(q) - run + 1):
        if tuple(q[i:i + run]) in grams:
            for j in range(i, i + run):
                covered[j] = True
    return sum(covered) / len(q) > 0.5


def merge(state: dict, lesson: Lesson, rows: list[dict], message: str, sig: Signals, about: list | None = None) -> list[str]:
    """Write the judge's verdicts into the state. Returns the points that became clear in this turn.
    `about`, when given, collects what this message was taken to be about: {"id", "verdict"} per point.

    A verdict counts only with evidence in the learner's own words: the quote must be in the message, and it
    must not be lifted from the lesson, from an answer the learner was shown (help level 4), or from the friend's
    last two lines, however much other text is around it. Copied text changes nothing."""
    newly = []
    seen = set()
    # the friend's last two lines: saying them back is not explaining, unless the friend was echoing the learner
    friend_said = " ".join(e.get("text", "") for e in [e for e in state["log"] if e.get("who") == "friend"][-2:])
    said_before = " ".join(e.get("text", "") for e in state["log"] if e.get("who") == "you" and e.get("turn", 0) < state["turn"])
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        pid, verdict = row.get("id"), row.get("verdict")
        st = state["points"].get(pid) if isinstance(pid, str) else None
        if st is None or pid in seen or verdict not in VERDICTS or verdict == "none":
            continue
        seen.add(pid)
        quote = str(row.get("quote") or "").strip()
        if not _found(quote, message, least=3 if verdict in ("clear", "partial") else 1):
            continue  # no evidence in the learner's own words: nothing changes
        point = lesson.point(pid)
        if sig.is_copied:
            continue  # a pasted message changes nothing; the friend asks for the learner's own words
        if verdict in ("clear", "partial") and (_borrowed(quote, lesson.text) or _borrowed(quote, friend_said, own=said_before) or
                                                (st["told"]
                                                 and _borrowed(quote, point["statement"] + " " + point["why"]))):
            # The words that carry the explanation are the lesson's, or the answer read back. Not silent: the point
            # shows as touched, and the friend asks for it in the learner's own words.
            verdict = "named"
            state["borrowed"] = pid
        st["quotes"] = (st["quotes"] + [quote])[-4:]
        if about is not None:
            about.append({"id": pid, "verdict": verdict})
        if verdict != "clear":
            state["touched"] = pid  # the open point the learner spoke about last
        if verdict == "clear":
            if st["status"] != "clear":
                newly.append(pid)
                st["clear_turn"] = state["turn"]
            st["status"], st["claim"] = "clear", ""
        elif verdict == "wrong":
            claim = str(row.get("claim") or "").strip()
            st["status"], st["claim"] = "wrong", (claim if _found(claim, message) else quote)[:300]  # their words, not the model's
        elif st["status"] not in ("clear", "wrong"):
            st["status"] = "vague"
    if not sig.is_copied:
        _named_by_term(state, lesson, message, seen, about)
    return newly


def _named_by_term(state: dict, lesson, message: str, seen: set, about: list | None = None) -> None:
    """A point whose key word the learner has just used counts as touched, whatever the judge said about it:
    it shows as "still fuzzy" with the learner's words, and help follows it. Code can tell this much on its own."""
    sentences = re.split(r"(?<=[.!?])\s+", message.strip())
    for p in lesson.points:
        st = state["points"].get(p["id"])
        if st is None or p["id"] in seen or st["status"] != "unseen":
            continue
        used = next((x for x in sentences for t in p["terms"] if signals.has_term(x, t)), None)
        if used:
            st["status"] = "vague"
            st["quotes"] = (st["quotes"] + [" ".join(used.split()[:25])])[-4:]
            state["touched"] = p["id"]
            if about is not None:
                about.append({"id": p["id"], "verdict": "named"})


def pick_move(state: dict, sig: Signals) -> tuple[str, str | None]:
    """The next move and its focus point, by fixed order (docs/design.md 3.4)."""
    pts = state["points"]
    if sig.is_copied:
        return "own_words", state["focus"]
    borrowed = state.pop("borrowed", None)
    if borrowed in pts and pts[borrowed]["status"] != "clear":
        return "own_words", borrowed  # the explanation was in the lesson's words
    about = state.get("touched") if state.get("touched") in pts and pts[state["touched"]]["status"] != "clear" else None
    if sig.asks_answer or sig.orders:
        return "decline", about or state["focus"]
    if sig.gives_up:
        return "stuck", about or state["focus"] or next((p for p, s in pts.items() if s["status"] != "clear"), None)
    if sig.says_done and state.get("said_done"):
        return "wrap", None  # said twice that they are done
    by_asks = lambda want: sorted((p for p, s in pts.items() if s["status"] == want and s["asked"] < MAX_ASKS),  # noqa: E731
                                  key=lambda p: pts[p]["asked"])
    wrong, vague = by_asks("wrong"), by_asks("vague")
    if wrong:
        return "challenge", wrong[0]
    if vague:
        return "why", vague[0]
    unseen = [p for p, s in pts.items() if s["status"] == "unseen" and s["asked"] < MAX_ASKS]
    last = state.get("focus")
    gave_up_on_last = bool(last and pts[last]["status"] in ("wrong", "vague") and pts[last]["asked"] >= MAX_ASKS)
    if unseen:  # leaving a point that got nowhere is said out loud, so the talk does not circle around it
        return ("move_on" if gave_up_on_last and state["line"]["move"] != "move_on" else "next"), unseen[0]
    return "wrap", None


def hear(state: dict, lesson: Lesson, message: str, brain: Brain, spoken: object = None) -> dict:
    """First half of a turn: the learner's message is judged and the map changes. What the friend will do next
    is decided here and kept in `state["pending"]`; `reply` then writes the line. Split so the page can show
    the map as soon as the judgement is in, while the line is still being written.

    `spoken` is the turn timings of a turn said out loud (`delivery.measure_turn`). The turn's log entry keeps
    the numbers as `delivery` and the points the message was about as `about`; neither changes a verdict."""
    if state["done"] or state.get("pending"):
        return state
    message = " ".join(str(message or "").split())[:4000]
    state["turn"] += 1
    state["hint"] = None
    sig = signals.read(message, lesson)
    if state.get("lang") == "same" and message:
        state["lang_now"] = "zh" if sig.chinese else "en"
    state["said_terms"] = sorted(set(state["said_terms"]) | set(sig.said_terms))
    entry = {"who": "you", "text": message, "turn": state["turn"], "signals": sig.notes(), "about": []}
    measured = delivery.measure_turn(spoken, message)
    if measured:
        entry["delivery"] = measured
    state["log"].append(entry)
    ran = _run_case(state, lesson)
    points = [p for p in lesson.points if p["id"] in state["points"]]
    last_line = state["line"]["text"] if state.get("line") else ""
    rows = brain.judge(lesson, points, state["points"], message, last_line, sig.notes()) if message else []
    state.pop("borrowed", None)
    newly = merge(state, lesson, rows, message, sig, entry["about"])
    move, focus = pick_move(state, sig)
    if _needs_help(state, sig, move, focus, message):
        last = state.get("focus")
        stay = last if move == "move_on" else focus
        move, focus = "help", stay if stay in state["points"] and state["points"][stay]["status"] != "clear" else help_point(state)
    if sig.says_done:
        state["said_done"] = True
    if state["turn"] >= state.get("max_turns", 12):
        move, focus = "wrap", None
    state["pending"] = {"move": move, "focus": focus, "message": message, "newly": newly, "got": _got_it(state, move, newly)}
    if ran:
        state["pending"]["ran"] = ran
    return state


RANK = {"unseen": 0, "named": 1, "wrong": 1, "vague": 1, "partial": 2, "clear": 3}


def _needs_help(state: dict, sig, move: str, focus: str | None, message: str) -> bool:
    """Whether the friend steps in with more help now, instead of asking again. Nobody presses a button: the
    signs are the learner saying they are stuck or need help, asking for the answer a second time on the same
    part, or a part asked about twice already that has not moved since."""
    last = state.get("focus")
    if move == "move_on" and last in state["points"] and state["points"][last]["status"] != "clear" \
            and state["points"][last]["hint"] < 4:
        return True  # about to leave a part that got nowhere: help with it instead, until the notes were read out
    pid = focus if focus in state["points"] else help_point(state)
    if pid is None or move in ("wrap", "own_words") or state["points"][pid]["status"] == "clear":
        return False
    st = state["points"][pid]
    if sig.gives_up or (wants_help(message) and not sig.asks_answer):
        return True
    if sig.asks_answer or sig.orders:
        st["begged"] = st.get("begged", 0) + 1
        return st["begged"] >= 2
    return (move in ("why", "challenge", "stuck") and st["asked"] >= 2
            and RANK.get(st["status"], 0) <= RANK.get(st.get("asked_status", "unseen"), 0))


def _got_it(state: dict, move: str, newly) -> str:
    """The fixed opener said when a point has just become clear, chosen as soon as the move is known so the
    page can voice it while the rest of the line is still being written. Never before a refusal: that would
    confirm a guess."""
    if not (newly and move in ("why", "challenge", "next")):
        return ""
    variants = GOT_IT_ZH if _lang(state) == "zh" else GOT_IT[state["friend"]]
    state["got_count"] = state.get("got_count", 0) + 1
    return variants[(state["got_count"] - 1) % len(variants)]


# a model line that starts with its own "got it" after the fixed opener: dropped from what is voiced
OWN_ACK = re.compile(r"^\s*(?:(?:got it|okay|ok|right|i see|a+h+|o+h+|m+|nice|cool)[,.!]+\s*)+", re.I)
OWN_ACK_ZH = re.compile(r"^\s*(?:(?:懂了|明白了|明白|好的|好|嗯|哦|啊|噢)[，,。.!！]+\s*)+")


def _rest(opener: str, text: str) -> str:
    """The line after the opener, with an acknowledgement of the model's own that would repeat it taken off."""
    rest = text[len(opener):] if opener and text.startswith(opener) else text
    if not opener:
        return rest
    cut = (OWN_ACK_ZH if re.search(r"[\u4e00-\u9fff]", opener) else OWN_ACK).sub("", rest)
    return cut if cut.strip() else rest


def reply(state: dict, lesson: Lesson, brain: Brain) -> dict:
    """Second half of a turn: the friend's line for the move `hear` chose, written and passed through the guard."""
    pending = state.pop("pending", None)
    if state["done"] or not pending:
        return state
    move, focus, message, newly = pending["move"], pending["focus"], pending["message"], pending["newly"]
    if move == "help":
        return step_in(state, lesson, brain, focus)
    ran = pending.get("ran")
    text = _line(state, lesson, move, focus, message, brain, ran)
    if focus and move in ("why", "challenge", "next", "move_on", "stuck"):
        state["points"][focus]["asked"] += 1
        if move == "stuck":
            state["points"][focus]["stuck"] = state["points"][focus].get("stuck", 0) + 1
        if move in ("why", "challenge"):
            state["points"][focus]["question"] = text
        state["points"][focus]["asked_status"] = state["points"][focus]["status"]
    got = pending["got"] if "got" in pending else _got_it(state, move, newly)  # a turn heard before this field existed
    _say(state, move, got + text, focus, got=bool(newly), opener=got)
    if ran:
        state["line"]["run"] = ran
    if state.get("case_open"):  # the input the friend just asked about, shown beside the code until it is run
        case = lesson.point(state["case_open"])["case"]
        state["line"]["try"] = {"point": state["case_open"], "call": case.get("call", "").strip(), "stdin": case.get("stdin", "")}
    if move == "wrap":
        finish(state)
    return state


def turn(state: dict, lesson: Lesson, message: str, brain: Brain, spoken: object = None) -> dict:
    """One learner message, both halves. Changes and returns the state."""
    hear(state, lesson, message, brain, spoken)
    return reply(state, lesson, brain)


def _again(state: dict, move: str, text: str) -> str:
    """`text`, or in the app another way of saying it when the friend said `text` just before."""
    last = next((e["text"] for e in reversed(state["log"]) if e["who"] == "friend"), "")
    options = AGAIN.get(state["friend"], {}).get(move) if state.get("vary") and _lang(state) == "en" else None
    if not options or last != text:
        return text
    state["again_count"] = state.get("again_count", 0) + 1
    again = options[(state["again_count"] - 1) % len(options)]
    return code_words(again) if state.get("code") else again


def lost(state: dict) -> dict:
    """The line for a message that could not be judged: the friend asks for it again; nothing is counted."""
    return {"text": LOST, "move": "lost", "mood": "thinking", "clip": None}


def _run_case(state: dict, lesson) -> dict | None:
    """The input the friend asked about last turn, now tried on the learner's program, after they said what they
    expect. The run is kept with the session and shown beside the code."""
    pid = state.pop("case_open", None)
    point = lesson.point(pid) if pid and lesson.code else None
    if not point or not point.get("case"):
        return None
    from .coderun import run_python

    case = point["case"]
    result = run_python(lesson.code["text"], case.get("call", ""), case.get("stdin", ""))
    ran = {"point": pid, "turn": state["turn"], "call": case.get("call", "").strip(), "stdin": case.get("stdin", ""), **result}
    state["cases"][pid] = ran
    return ran


def _case_ask(state: dict, lesson, move: str, focus: str | None) -> str:
    """The friend's question about an input to try, the first time it asks about a point that has one."""
    point = lesson.point(focus) if focus and state.get("code") else None
    if not point or not point.get("case") or focus in state["cases"] or move not in ("why", "challenge", "next", "stuck"):
        return ""
    state["case_open"] = focus
    state["cases"][focus] = None  # asked; the run comes with the next message
    return point["case"]["ask"]


def _line(state: dict, lesson, move: str, focus: str | None, message: str, brain, ran: dict | None = None) -> str:
    """The friend's line for this move: fixed for moves that need no model, else written and guarded."""
    if move == "wrap" and any(st["status"] != "clear" for st in state["points"].values()):
        return _fixed(state)["wrap_open"]
    fixed = _fixed(state)
    if move not in ("why", "challenge", "next", "stuck") or not focus:
        return _again(state, move, fixed[move].format(title=spoken_title(lesson.title)))
    if not ran:
        asked = _case_ask(state, lesson, move, focus)
        if asked:
            return asked
    who = FRIENDS[state["friend"]]
    said = set(state["said_terms"])
    avoid = guard.open_terms(lesson, state["points"], said)
    reason = ""
    for _ in range(3):
        try:
            recent = [e["text"] for e in state["log"] if e["who"] == "friend" and e["turn"] > 0][-3:]
            # in the app, a message in another language gets an English answer that says so (the friend speaks English)
            other = {"other_language": True} if state.get("vary") and _lang(state) == "en" and signals.HAN.search(message or "") else {}
            if ran:
                other["ran"] = ran
            draft = brain.speak(who, lesson, move, lesson.point(focus), state["points"], message, avoid, reason, recent=recent,
                                **_in(state), **other)
        except Exception as exc:  # noqa: BLE001 - a failed model call must not end the session
            state["held"].append({"turn": state["turn"], "kind": "error", "reason": "The friend could not think of a line.",
                                  "detail": type(exc).__name__, "draft": ""})
            break
        heard = "\n".join(e["text"] for e in state["log"] if e["who"] == "you")
        try:
            refusal = guard.check(draft, lesson, state["points"], said, heard, brain)
        except Exception as exc:  # noqa: BLE001 - a line that could not be checked is not said
            state["held"].append({"turn": state["turn"], "kind": "error", "reason": "The line could not be checked, so it was not said.",
                                  "detail": type(exc).__name__, "draft": draft})
            break
        if refusal is None:
            return draft
        state["held"].append({"turn": state["turn"], "draft": draft, **refusal})
        if refusal["kind"] == "unchecked":
            break  # no check here reads this language: writing it again would not help
        reason = guard.redo_note(refusal)
    return fixed[move]


def step_in(state: dict, lesson: Lesson, brain: Brain, pid: str | None = None) -> dict:
    """More help from the friend on one part, one level more than last time, when `_needs_help` says the learner
    is stuck there. The levels are amounts of guidance, all said in the friend's voice: 1 a more concrete
    question, 2 the part of the code or handout it is in, 3 the idea taught on a different example (the sentence
    with gaps without a model), 4 the notes read out. Reading the notes back does not count as explaining."""
    pid = pid if pid in state["points"] else help_point(state)
    if state["done"] or pid is None:
        return state
    st, point = state["points"][pid], lesson.point(pid)
    st["begged"] = 0
    level = min(4, st["hint"] + 1)
    st["hint"] = level
    section = lesson.section(point["section"])
    who, fixed = FRIENDS[state["friend"]], _fixed(state)
    recent = [e["text"] for e in state["log"] if e["who"] == "friend" and e["turn"] > 0][-3:]
    if level == 1:
        said = set(state["said_terms"])
        heard = "\n".join(e["text"] for e in state["log"] if e["who"] == "you")
        text, reason = "", ""
        for _ in range(3):
            try:
                text = brain.hint(who, lesson, point, st["quotes"], guard.open_terms(lesson, state["points"], said), reason, recent=recent, **_in(state))
                refusal = guard.check(text, lesson, state["points"], said, heard, brain)
            except Exception:  # noqa: BLE001 - help that could not be written or checked is not said
                text = ""
                break
            if refusal is None:
                break
            state["held"].append({"turn": state["turn"], "draft": text, **refusal})
            reason, text = guard.redo_note(refusal), ""
            if refusal["kind"] == "unchecked":
                break
        line, shown = text or fixed["stuck"], {"kind": "direction", "text": ""}
    elif level == 2:
        line = fixed["help2"]
        shown = {"kind": "section", "heading": section.heading if section else "", "text": section.text if section else ""}
    elif level == 3:
        text, reason = "", ""
        for _ in range(3):
            try:
                text = brain.teach(who, lesson, point, st["quotes"], reason, recent=recent, **_in(state))
            except Exception:  # noqa: BLE001 - no model line: the sentence with gaps instead
                text = ""
                break
            reason = guard.teach_shape(text, point["statement"]) if text else ""
            if not reason:
                break
            state["held"].append({"turn": state["turn"], "kind": "teach", "reason": reason, "draft": text})
            text = ""
        line, shown = (text, {"kind": "direction", "text": ""}) if text else (fixed["help3"], {"kind": "blanks", "text": point["cloze"]})
    else:
        st["told"] = True
        line, shown = fixed["help4"], {"kind": "told", "text": point["statement"] + " " + point["why"]}
    state["hint"] = {"level": level, "point": pid, **shown}
    state["focus"] = pid
    mood, clip = ("curious", "notebook") if level >= 2 else ("curious", "ask")
    state["line"] = {"text": line, "move": "help", "mood": mood, "clip": clip}
    state["log"].append({"who": "hint", "turn": state["turn"], "level": level, "point": pid})
    state["log"].append({"who": "friend", "text": line, "turn": state["turn"], "move": "help", "focus": pid,
                         "open": [p for p, s in state["points"].items() if s["status"] != "clear"]})
    return state


def help_point(state: dict) -> str | None:
    """The point more help is about: the open point the friend's current line is about, else the open point the
    learner last spoke about, else the first open point. The page shows the next step for this same point."""
    open_ = [p for p, s in state["points"].items() if s["status"] != "clear"]
    return next((p for p in (state["focus"], state.get("touched")) if p in open_), open_[0] if open_ else None)


def finish(state: dict, now: float | None = None) -> dict:
    if not state["done"]:
        state["done"], state["ended"] = True, now or time.time()
        if state["line"]["move"] != "wrap":
            done_all = all(st["status"] == "clear" for st in state["points"].values())
            _say(state, "wrap", _fixed(state)["wrap" if done_all else "wrap_open"], None)
    return state


def _label(st: dict) -> str:
    """A few of the learner's own words for a point that is not clear yet, in place of its name."""
    quote = st["quotes"][-1] if st["quotes"] else ""
    if signals.is_chinese(quote):  # no spaces to cut at
        return quote[:12] + ("…" if len(quote) > 12 else "")
    words = quote.split()
    return " ".join(words[:5]) + ("…" if len(words) > 5 else "")


RECAP = {  # the spoken recap's sentences; {names} is a point's short name, with a count when there are more
    "en": {"own": "You explained {names} on your own.",
           "stuck": "You got stuck on {names}.", "unseen": "{names} never came up.", "none": "Nothing tripped you up.",
           "more": "{name} and {n} more", "one": "{name}"},
    "zh": {"own": "你自己讲清楚了{names}。",
           "stuck": "卡住的地方是{names}。", "unseen": "{names}还没讲到。", "none": "没有卡住的地方。",
           "more": "「{name}」等 {total} 个要点", "one": "「{name}」"},
}
RECAP_SECONDS = 8.0
SPOKEN_PER_SECOND = 2.6  # words of a friend's voice in a second, on the slow side


def recap_seconds(text: str) -> float:
    """About how long the recap takes to say."""
    return signals.spoken_words(text) / SPOKEN_PER_SECOND


def recap(state: dict, lesson: Lesson) -> str:
    """What the friend says at the end: what the learner explained without help, and where they got stuck. Two
    short sentences at most, under RECAP_SECONDS spoken. Built here from the session's statuses, with no model
    call. It names a point by its rubric name and says nothing else about any point, so it cannot give one away."""
    words = RECAP[_lang(state)]
    pts = state["points"]
    own = sorted((p for p, st in pts.items() if st["status"] == "clear" and st["hint"] == 0), key=lambda p: pts[p]["clear_turn"] or 0)
    order = {"wrong": 0, "vague": 1, "clear": 2, "unseen": 3}
    rest = sorted((p for p in pts if p not in own), key=lambda p: order[pts[p]["status"]])

    def build(counts: bool) -> str:
        def names(ids):
            name = lesson.point(ids[0])["name"]
            return words["more" if counts and len(ids) > 1 else "one"].format(name=name, n=len(ids) - 1, total=len(ids))
        first = words["own"].format(names=names(own)) if own else ""
        if not rest:
            second = words["none"]
        else:
            second = words["unseen" if pts[rest[0]]["status"] == "unseen" else "stuck"].format(names=names(rest))
        return " ".join(x for x in (first, second) if x)

    text = build(True)
    return text if recap_seconds(text) < RECAP_SECONDS else build(False)


def mastery(state: dict, lesson: Lesson) -> dict:
    """The map after a session: one row per point, with the learner's words and the help used. Never the
    lesson's own sentence for a point: the page shows where to re-read instead."""
    rows = []
    for pid, st in state["points"].items():
        p = lesson.point(pid)
        sec = lesson.section(p["section"])
        own = st["status"] == "clear" and st["hint"] == 0
        rows.append({"id": pid, "name": p["name"], "status": st["status"], "hint": st["hint"], "told": st["told"],
                     "quote": st["quotes"][-1] if st["quotes"] else "", "claim": st["claim"],
                     "section": sec.heading if sec else "", "on_your_own": own, **({"lines": p["lines"]} if p.get("lines") else {})})
    counts = {s: sum(r["status"] == s for r in rows) for s in ("clear", "vague", "wrong", "unseen")}
    out = {"points": rows, "counts": counts, "on_your_own": sum(r["on_your_own"] for r in rows), "total": len(rows)}
    said = delivery.by_point(state)
    if said:  # only for points explained by voice; a session without the microphone has no such key
        out["delivery"] = [{"id": r["id"], "name": r["name"], "verdict": said[r["id"]]["verdict"],
                            "reason": said[r["id"]]["reason"], "turn": said[r["id"]]["turn"],
                            "speaking_ms": said[r["id"]]["speaking_ms"], "pauses": said[r["id"]]["pauses"]}
                           for r in rows if r["id"] in said]
    spoken = delivery.turns(state)
    if spoken:  # every turn said out loud, for playing it back; absent without the microphone
        out["turns"] = spoken
    return out


def view(state: dict, lesson: Lesson) -> dict:
    """The session as the page may see it. No drafts. A point's name appears only once the learner has
    explained it (or the session is over): until then a vague or wrong point is shown by a few of the
    learner's own words, since many names contain the very words the learner is supposed to produce."""
    names = {p["id"]: p["name"] for p in lesson.points}
    out = {
        "id": state["id"], "lesson": {"id": state["lesson"], "title": state["title"]}, "friend": state["friend"],
        "review": state["review"], "turn": state["turn"], "max_turns": state.get("max_turns", 12), "done": state["done"],
        "pending": bool(state.get("pending")),
        # the fixed opener of the line still being written, so the page can say it at once
        **({"opener": state["pending"]["got"]} if (state.get("pending") or {}).get("got") else {}),
        "line": state["line"],
        "focus": state["focus"], "hint": state["hint"],
        **({"code": {"lang": lesson.code["lang"], "lines": lesson.code["text"].splitlines()}} if state.get("code") and lesson.code else {}),
        "help": {"point": help_point(state), "level": state["points"][help_point(state)]["hint"] if help_point(state) else 0},
        "held": [{"turn": h["turn"], "reason": h["reason"]} for h in state["held"]
                 if h["turn"] == state["turn"] and h.get("kind") != "error"],
        "held_total": sum(h.get("kind") != "error" for h in state["held"]),
        "map": [{"id": pid, "status": st["status"], "hint": st["hint"],
                 "name": names[pid] if st["status"] == "clear" or state["done"] else None,
                 "label": _label(st) if st["status"] in ("vague", "wrong") else "",
                 "quote": st["quotes"][-1] if st["quotes"] else "",
                 **({"lines": lesson.point(pid)["lines"]} if state.get("code") and (lesson.point(pid) or {}).get("lines") else {})}
                for pid, st in state["points"].items()],
        "log": [{"who": e["who"], "text": e.get("text", ""), "turn": e["turn"], "level": e.get("level"),
                 **({"marked": e["marked"]} if e.get("marked") else {})} for e in state["log"]],
    }
    if state["done"]:
        out["mastery"] = mastery(state, lesson)
        out["recap"] = recap(state, lesson)
    return out
