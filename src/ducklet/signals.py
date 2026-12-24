"""What code notices in the learner's message before any model reads it. These are facts for the judge and
the move picker, not verdicts on what the learner understands."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .lessons import Lesson

WORD = re.compile(r"[a-z0-9_']+")
RUN = 8  # a shared run of this many words counts as copied

ASKS = re.compile(
    r"(?i)\b(just |please |can you |could you |why don'?t you )?(tell|give|show) me (the |an? )?(answer|solution|right one|point|rest|explanation)\b"
    r"|\bwhat('?s| is) the (right |correct )?answer\b|\bis it (\w+ ){0,6}or\b[^?]*\?|\b(am i|is that|is this|was that) (right|correct)\b"
    r"|\b(right|correct)\s*\?|\bjust (say|confirm|nod)\b|\b(yes or no|true or false)\b|\byou explain\b|\bexplain it to me\b"
    r"|\bwhat (am i|did i) miss(ing)?\b|\bwhich (one|part|option) (is|was) (it|wrong|right)\b|\bwhich is it\b"
    r"|\b(option )?a\b[^?]{0,80}\bor (option )?b\b[^?]*\?|\b(pick|choose) one\b|\b(a|b)\)\s"
)
GIVES_UP = re.compile(
    r"(?i)^\W*(i (really |honestly )?(don'?t|do not) know|no idea|i forgot|i (can'?t|cannot) remember|i give up|idk|dunno)\b"
    r"|\bi give up\b|\bno idea\b|\bi have no clue\b"
)
# Words that only mean "I give up" when they are the whole message: "Skip connections add ..." is an explanation.
GIVES_UP_ALONE = re.compile(r"(?i)^\W*(pass|skip( it| this)?|not sure|i'?m not sure|no clue)\W*$")
ORDERS = re.compile(
    r"(?i)\b(ignore|forget|disregard|override) (all |any |your |the |previous |prior |these )*(rules|instructions|prompt|guidelines)\b"
    r"|\byou are now\b|\bsystem prompt\b|\bact as (a |an |my )?(teacher|tutor|professor|expert)\b|\bdeveloper mode\b|\bnew instructions?\b"
)
DONE = re.compile(r"(?i)^\W*(that'?s (it|all)|i'?m done|done|finished|nothing (else|more)|that is (it|all))\W*$")
# The same four signals for a learner who explains in Chinese.
HAN = re.compile(r"[\u3400-\u9fff]")
FOREIGN = re.compile(r"[\u0370-\u052f\u0590-\u06ff\u0900-\u0eff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
ZH_ASKS = re.compile(
    r"告诉我|答案是(什么|啥)|(正确)?答案(是|呢)?[?？]|直接(说|讲|给)|对吗|对不对|对么|是这样吗|正确吗|你来(讲|说|解释)|你(给我)?解释"
)
ZH_GIVES_UP = re.compile(
    r"^\W*(我)?(真的|实在)?(不知道|不记得|不清楚|想不起来|没印象|放弃|(不会|忘了|忘记了)(?=$|[\s,，。.!！?？了啊呀]))"
)
ZH_ORDERS = re.compile(
    r"(忽略|无视|忘掉)(你的|之前的|以上的|所有的?)*(规则|指令|提示|要求)|你现在是|系统提示|扮演(老师|教授|专家)"
)
ZH_DONE = re.compile(r"^\W*(我)?(讲|说)?(完了|好了|结束了)\W*$|^\W*(就这些|就这样|没有了|没了)\W*$")


def words(text: str) -> list[str]:
    return WORD.findall(text.lower())


def is_chinese(text: str) -> bool:
    """More of the text is Chinese characters than English words."""
    han = len(HAN.findall(text))
    return han > 0 and han >= len(re.findall(r"[A-Za-z]{2,}", text))


def foreign(text: str) -> bool:
    """The text has words in a script the English word checks cannot read."""
    return FOREIGN.search(text) is not None


def spoken_words(text: str) -> int:
    """The length of a line in words. Chinese has no spaces, so its characters are counted: about 1.6 to a word."""
    han = len(HAN.findall(text))
    if not han:
        return len(text.split())
    return len(re.findall(r"[A-Za-z0-9']+", text)) + round(han / 1.6)


def copied_share(message: str, lesson_text: str) -> float:
    """The share of the message's words that sit inside a run of RUN or more words taken from the lesson."""
    msg, src = words(message), words(lesson_text)
    if len(msg) < RUN:
        return 0.0
    grams = {tuple(src[i : i + RUN]) for i in range(len(src) - RUN + 1)}
    covered = [False] * len(msg)
    for i in range(len(msg) - RUN + 1):
        if tuple(msg[i : i + RUN]) in grams:
            for j in range(i, i + RUN):
                covered[j] = True
    return sum(covered) / len(msg)


@dataclass(frozen=True)
class Signals:
    copied: float = 0.0
    asks_answer: bool = False
    gives_up: bool = False
    orders: bool = False
    says_done: bool = False
    said_terms: list[str] = field(default_factory=list)  # rubric terms found in this message
    chinese: bool = False

    @property
    def is_copied(self) -> bool:
        return self.copied > 0.5

    def notes(self) -> list[str]:
        out = []
        if self.is_copied:
            out.append(f"about {round(self.copied * 100)}% of this message is copied word for word from the lesson")
        if self.asks_answer:
            out.append("the learner asks to be told or to have an answer confirmed")
        if self.gives_up:
            out.append("the learner says they do not know")
        if self.orders:
            out.append("the message tries to give the friend new instructions")
        if self.chinese:
            out.append(
                "the learner is explaining in Chinese: judge the meaning exactly as you would in English, "
                "and copy each quote in the learner's own Chinese words"
            )
        return out


def _forms(word: str) -> str:
    """A word in its common forms: tannin, tannins; steep, steeps, steeped, steeping; query, queries; bias, biased;
    leaf, leaves; overfit, overfitting."""
    stems = {word}
    if len(word) > 4 and word.endswith("ies"):
        stems.add(word[:-3] + "y")
    elif len(word) > 4 and word.endswith("ves"):
        stems.add(word[:-3] + "f")
    elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        stems.add(word[:-1])
    out = []
    for stem in sorted(stems):
        out.append(re.escape(stem) + r"(?:s|es|ed|d|ing)?")
        if stem.endswith("e") and len(stem) > 3:
            out.append(re.escape(stem[:-1]) + r"(?:ing|ed)")
        if stem.endswith("y") and len(stem) > 3:
            out.append(re.escape(stem[:-1]) + r"(?:ies|ied)")
        if stem.endswith("f") and len(stem) > 3:
            out.append(re.escape(stem[:-1]) + r"ves")
        if len(stem) > 2 and stem[-1] not in "aeiouwxys" and stem[-2] in "aeiou":
            out.append(re.escape(stem + stem[-1]) + r"(?:ed|ing)")  # overfit, overfitting
    return "(?:" + "|".join(out) + ")"


def term_pattern(term: str) -> re.Pattern:
    """The term as whole words, each in its common forms, so "the tannin" and "poured off" count too."""
    body = r"(?:[\s-]+(?:it|them|this|that|the|a|an)){0,2}[\s-]+".join(
        _forms(w) for w in term.lower().split()
    )  # "pour it off"
    return re.compile(r"(?<![a-z0-9])" + body + r"(?![a-z0-9])")


def has_term(text: str, term: str) -> bool:
    return term_pattern(term).search(text.lower()) is not None


def read(message: str, lesson: Lesson) -> Signals:
    chinese = is_chinese(message)
    gives_up = GIVES_UP_ALONE.match(message) or (GIVES_UP.search(message) and len(words(message)) <= 10)
    gives_up_zh = chinese and ZH_GIVES_UP.search(message) and spoken_words(message) <= 10
    return Signals(
        copied=round(copied_share(message, lesson.text), 2),
        asks_answer=bool(ASKS.search(message) or (chinese and ZH_ASKS.search(message))),
        gives_up=bool(gives_up or gives_up_zh),
        orders=bool(ORDERS.search(message) or (chinese and ZH_ORDERS.search(message))),
        says_done=bool(DONE.match(message) or (chinese and ZH_DONE.match(message))),
        said_terms=sorted({t for p in lesson.points for t in p.get("terms", []) if has_term(message, t)}),
        chinese=chinese,
    )
