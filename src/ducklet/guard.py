"""What the friend may say. Every line the friend is about to say passes `check`; code decides.

The friend only asks. A line is refused when it would do the learner's thinking for them: it uses a key word
of a point the learner has not explained and has not said, it grades the learner, it is not a question, it
is long enough to be an explanation, or the leak check finds that it states, confirms or corrects.

The word checks read English. A line in another language (the friend may speak Chinese) is said only when a
check that reads its language has passed it: otherwise it is refused as `unchecked`, and the friend says a
fixed question instead.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING

from .lastcheck import recited, recites
from .signals import HAN, foreign, has_term, spoken_words

if TYPE_CHECKING:
    from .brain import Brain
    from .lessons import Lesson

MAX_WORDS = 45
# A line that tells the learner whether they were right, praises them, or picks an answer for them. Written to
# leave ordinary talk alone: "No worries", "Right after you pour it, ...", "How would you correct for that?".
GRADES = re.compile(
    r"(?i)(\b(that'?s|that is|you'?re|you are|it'?s|it is|this is|that sounds|sounds|that seems|seems) "
    r"(absolutely |totally |exactly |quite |not quite |almost |nearly |about |pretty )?(right|correct|wrong|incorrect|true|false)\b"
    r"|\bincorrect\b|(^|[.!?]\s+)\W*correct\W*([.!,]|$)"
    r"|(^|[.!?]\s+)\W*(oh,? |ah,? |hm+,? |well,? |okay,? |ok,? )?(yes|yep|yup|yeah|nope|exactly|precisely|bingo|true|not quite)\s*[,.!]"
    r"|(^|[.!?]\s+)\W*(oh,? |ah,? |hm+,? |well,? |okay,? |ok,? )?(no|right|close|almost|not quite|totally)\s*[.!]"
    r"|(^|[.!?]\s+)\W*(oh,? |ah,? |hm+,? |well,? )?(no|not quite|almost|close),\s+(it|that|you|not|but)\b"
    r"|\b(good job|well done|nice work|great job|great point|good point|good thinking|nice one|nice!|awesome|spot on|you got it|"
    r"you'?ve got it|you nailed it|makes perfect sense|i agree|that'?s perfect|perfect!)"
    r"|\b(i don'?t think so|that can'?t be right|that'?s not it)\b"
    r"|\b(maybe|probably|i'?d (say|guess|go with)|i (guess|think) it'?s|my guess is|i'?m picking|i'?ll pick|i pick)\s+(option\s+)?(a|b|c|d|the (first|second|third|last|former|latter)( one)?)\b)"
)

# The same for a line in Chinese. It errs on the side of refusing: a refused line is only written again.
GRADES_ZH = re.compile(
    r"(你|这|那|这样|这个|那个)(说|讲|答|猜)?(得|的)?(很|完全|非常|基本|差不多|不太|不完全|几乎)?(正确|错误)"
    r"|(说|讲|答|猜)?(得|的)?(很|完全|非常|基本|差不多|不太|不完全|几乎)?(对了|对的|没错|不对|错了|答对)"
    r"|(说|讲|答|猜|想)(得|的)(很|完全|非常)?对"
    r"|(^|[。！？.!?]\s*)\W*(嗯|哦|啊|好|好的)?[,，]?\s*(对|是的|不是|不|没错|正是|差一点|差不多)[,，。.!！]"
    r"|太棒了|真棒|很棒|很好(?!奇)|真好|厉害|不错|干得好|说得好|讲得好|好问题|有道理|我同意|就是这样|正是如此|完美"
    r"|我(觉得|猜|想)?(应该)?(是|选)\s*(第[一二三四]个|前者|后者|[A-Da-d]\b)"
)

PLAIN = {  # the reason as the learner may read it
    "term": "It would have used a key word you have not said yet.",
    "leak": "It would have given away a point you have not explained.",
    "grade": "It would have told you whether you were right, or picked an answer for you.",
    "no_question": "It was not a question.",
    "long": "It was turning into an explanation.",
    "empty": "It came out empty.",
    "unchecked": "It could not be checked in this language, so it was not said.",
}


def open_points(lesson: Lesson, state_points: Mapping) -> list[dict]:
    """The points the learner has not explained yet."""
    return [p for p in lesson.points if state_points.get(p["id"], {}).get("status") != "clear"]


def open_terms(lesson: Lesson, state_points: Mapping, said_terms: set[str]) -> list[str]:
    """Key words the friend may not say first: those of points that are not clear, minus what the learner said."""
    out = [t for p in open_points(lesson, state_points) for t in p["terms"] if t not in said_terms]
    title = lesson.title.lower()
    return sorted({t for t in out if t not in title})  # the friend may say the lesson's title


def _shape(text: str) -> dict | None:
    """The checks that need nothing but the line: not empty, short, a question, no grading."""
    if not text:
        return {"kind": "empty", "reason": PLAIN["empty"], "detail": ""}
    if spoken_words(text) > MAX_WORDS:
        return {"kind": "long", "reason": PLAIN["long"], "detail": f"{spoken_words(text)} words"}
    if "?" not in text and "\uff1f" not in text:
        return {"kind": "no_question", "reason": PLAIN["no_question"], "detail": ""}
    grade = GRADES.search(text) or (GRADES_ZH.search(text) if HAN.search(text) else None)
    if grade:
        return {"kind": "grade", "reason": PLAIN["grade"], "detail": grade.group(0).strip()}
    return None


TEACH_WORDS = 80


def teach_shape(text: str, statement: str) -> str:
    """Why a teaching line (help level 3) may not be said, or "": it may be longer than a question and may name
    the idea, but it must end in a question, grade nothing and not recite the point's own sentence."""
    if not text:
        return "it was empty."
    if spoken_words(text) > TEACH_WORDS:
        return "it was too long; two or three short sentences."
    if "?" not in text and "\uff1f" not in text:
        return "it did not end by asking them to connect it."
    if GRADES.search(text) or (GRADES_ZH.search(text) if HAN.search(text) else None):
        return "it told them whether they were right."
    if recites(text, statement):
        return "it recited the lesson's sentence; teach it on your own example."
    return ""


def check(
    draft: str, lesson: Lesson, state_points: Mapping, said_terms: set[str], message: str, brain: Brain
) -> dict | None:
    """None when the line may be said, else {"kind", "reason", "detail"}."""
    text = (draft or "").strip()
    shape = _shape(text)
    if shape:
        return shape
    used = [t for t in open_terms(lesson, state_points, said_terms) if has_term(text, t)]
    if used:
        return {"kind": "term", "reason": PLAIN["term"], "detail": ", ".join(used)}
    still_open = open_points(lesson, state_points)
    if not still_open:
        return None
    if recited(text, (p["statement"] for p in still_open)):
        return {"kind": "leak", "reason": PLAIN["leak"], "detail": "it recited the lesson's sentence"}
    if foreign(text) and not getattr(brain, "any_language", False):
        return {"kind": "unchecked", "reason": PLAIN["unchecked"], "detail": ""}
    found = brain.leak(lesson, still_open, message, text)
    if found.get("leak"):
        why = f"{found.get('kind', '')}: {found.get('why', '')}"
        return {"kind": "leak", "reason": PLAIN["leak"], "detail": why}
    return None


def redo_note(refusal: Mapping) -> str:
    return {
        "term": f"it used the word(s) {refusal['detail']}, which your classmate has not said.",
        "leak": f"it gave something away ({refusal['detail']}).",
        "grade": f'it told them whether they were right ("{refusal["detail"]}").',
        "no_question": "it was not a question.",
        "long": "it was too long; one or two short sentences.",
        "empty": "it was empty.",
        "unchecked": "it could not be checked.",
    }[refusal["kind"]]
