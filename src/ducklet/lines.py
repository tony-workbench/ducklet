"""Every fixed line of an explanation, in each friend's voice and in Chinese: what is said when no model is needed, or
when no line of a model may be said."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .state import SessionState

MOODS = {  # move -> (sprite, clip)
    "hello": ("gotit", "wave"),
    "why": ("curious", "ask"),
    "next": ("curious", "ask"),
    "challenge": ("confused", "puzzled"),
    "own_words": ("confused", "puzzled"),
    "decline": ("holdback", "holdback"),
    "stuck": ("curious", None),
    "wrap": ("gotit", "wave"),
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
    "mia": [
        "Ohh, okay, now I get that part. ",
        "Oh nice, that clicked. ",
        "Okay, yes, that makes sense now. ",
        "Ahh, got it. ",
    ],
    "leo": ["Ah. Okay, that part makes sense now. ", "Right, I see it. ", "Okay, that one landed. ", "Mm, got it. "],
    "rin": [
        "I see, that part is clear now. ",
        "Good, that part follows for me. ",
        "That part makes sense to me now. ",
        "That part I understand, thank you. ",
    ],
    "kai": [
        "Ohh, nice, now I get that part. ",
        "Whoa, okay, that part clicked. ",
        "Okay, that part makes sense now. ",
        "Boom, got that part. ",
    ],
    "roxy": [
        "Huh, okay, that part I get. ",
        "Okay, that part makes sense now. ",
        "Right, that part is clear. ",
        "Mm, fine, got that part. ",
    ],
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
# Sessions of the test runs keep the one line, so recorded runs replay as they were recorded.
AGAIN = {
    "mia": {
        "decline": [
            "Nope, I really wasn't there, so you're the expert here! What do you think it could be?",
            "Still can't, promise! Just take a guess, what feels right to you?",
        ],
        "own_words": [
            "Still sounds a lot like the handout to me. How would you tell it to a friend over lunch?",
            "Try it without the handout's words, like you're explaining it to me on the bus?",
        ],
    },
    "leo": {
        "decline": [
            "I really don't know it either. What would you guess, and why?",
            "I'd only be guessing too. What's your hunch?",
        ],
        "own_words": [
            "Still sounds close to the handout. Can you put it in plain words?",
            "Try it without the handout's wording. How would you put it simply?",
        ],
    },
    "rin": {
        "decline": [
            "I'm afraid I don't know it either. What would you guess, and why?",
            "I truly wasn't there. What do you think it might be?",
        ],
        "own_words": [
            "That still sounds close to the handout. Could you put it more simply, in your own way?",
            "Could you try it once more without the handout's words?",
        ],
    },
    "kai": {
        "decline": [
            "Nope, total blank over here! What's your guess?",
            "Still no clue on my end, I swear! What do you think it is?",
        ],
        "own_words": [
            "Ha, still sounds like the handout! How would you say it to me like a normal person?",
            "Okay, now try it with zero handout words. How would you put it?",
        ],
    },
    "roxy": {
        "decline": [
            "Still don't know. I skipped, remember? What's your guess?",
            "Not happening, I wasn't there. What do you think?",
        ],
        "own_words": [
            "Still sounds like the handout. Say it like you'd actually say it?",
            "Try again without the handout's words?",
        ],
    },
}
AGAIN_ZH = {  # the same in Chinese, one set for every friend
    "decline": [
        "\u6211\u771f\u7684\u4e0d\u77e5\u9053\u5440\u3002\u4f60\u731c\u4f1a\u662f\u4ec0\u4e48\uff0c\u4e3a\u4ec0\u4e48\uff1f",
        "\u6211\u8fd8\u662f\u7b54\u4e0d\u4e0a\u6765\u3002\u51ed\u611f\u89c9\u8bf4\u8bf4\uff0c\u4f60\u89c9\u5f97\u662f\u4ec0\u4e48\uff1f",
    ],
    "own_words": [
        "\u542c\u7740\u8fd8\u662f\u5f88\u50cf\u8bb2\u4e49\u3002\u5e73\u5e38\u804a\u5929\u7684\u8bdd\uff0c\u4f60\u4f1a\u600e\u4e48\u8bf4\uff1f",
        "\u4e0d\u7528\u8bb2\u4e49\u91cc\u7684\u8bcd\uff0c\u518d\u8bf4\u4e00\u904d\u8bd5\u8bd5\uff1f",
    ],
}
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
CODE_WORDS = [
    ("this part of the handout", "this part of your code"),
    ("the sentence from the handout", "the sentence from my notes"),
    ("the handout's wording", "the wording of my notes"),
    ("the handout's words", "the words of my notes"),
    ("what the handout says", "what my notes say"),
    ("the handout", "my notes"),
    ("zero handout words", "none of my notes' words"),
    ("in the lesson", "in your code"),
    ("the lesson", "your code"),
    ("讲义的这一段", "你代码的这一段"),
    ("\u5f88\u50cf\u8bb2\u4e49", "\u5f88\u50cf\u6211\u7684\u7b14\u8bb0"),
    ("\u8bb2\u4e49\u91cc\u7684\u8bcd", "\u6211\u7b14\u8bb0\u91cc\u7684\u8bcd"),
    ("讲义上那句话", "我笔记上那句话"),
    ("讲义上是这么写的", "我笔记上是这么写的"),
    ("讲义上的原话", "我笔记上的原话"),
    ("课上接下来讲了什么", "你的代码接下来做了什么"),
    ("课上接下来要解决的是什么问题", "你的代码接下来要解决的是什么问题"),
]


def code_words(text: str) -> str:
    for old, new in CODE_WORDS:
        text = text.replace(old, new)
    return text


# shown when the judgement could not be made: the message is not counted and stays in the box (App.say)
LOST = "Sorry, I lost my train of thought for a second. Could you say that again?"
LOST_ZH = "\u62b1\u6b49\uff0c\u6211\u521a\u624d\u8d70\u795e\u4e86\u4e00\u4e0b\u3002\u4f60\u80fd\u518d\u8bf4\u4e00\u904d\u5417\uff1f"

# said by the page when the friend's line is slow to come (ui/session.js THINK_ALOUD, the same words)
THINK_ALOUD = ["Hmm, let me think.", "Hold on, let me think about that.", "Mm, give me a second."]
GOT_IT_ZH = ["哦，这部分我懂了。", "啊，明白了。", "好，这下说得通了。", "嗯，懂了。"]


def spoken_title(title: str) -> str:
    """A lesson's title as the friend says it: the topic only. A lesson that is one part of a longer one is titled
    "Topic, part 2: Section" (or "Topic, part 2"), and a title may end in its own question mark or full stop."""
    topic = re.sub(r",\s*part\s+\d+\s*(:.*)?$", "", title.strip(), flags=re.I)
    return topic.rstrip(" .?!:;") or title.strip()


def speaks(state: SessionState) -> str:
    """The language of the friend's next line: "en" or "zh"."""
    lang = state.get("lang", "en")
    return state.get("lang_now", "en") if lang == "same" else lang


def fixed_lines(state: SessionState) -> dict[str, str]:
    """This friend's fixed lines, in the language and for the kind of session this is."""
    zh = speaks(state) == "zh"
    lines = {**(FIXED_ZH if zh else FIXED[state["friend"]]), **(FIRST_ZH if zh else FIRST[state["friend"]])}
    if state.get("code"):
        lines = {k: code_words(v) for k, v in {**lines, **(CODE_FIXED_ZH if zh else CODE_FIXED)}.items()}
    return lines


def other_ways(state: SessionState, move: str) -> list[str]:
    """Other ways of saying the line of this move, for when it was said just before. Empty when there is one way."""
    options = AGAIN_ZH if speaks(state) == "zh" else AGAIN.get(state["friend"], {})
    lines = options.get(move, [])
    return [code_words(line) for line in lines] if state.get("code") else lines


def got_it_lines(state: SessionState) -> list[str]:
    return GOT_IT_ZH if speaks(state) == "zh" else GOT_IT[state["friend"]]


def lost_line(state: SessionState) -> str:
    return LOST_ZH if speaks(state) == "zh" else LOST
