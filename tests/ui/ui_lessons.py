"""The small code lessons the page checks run on: their files, tests and points, and words the rules judge as clear."""

from __future__ import annotations

import json
from pathlib import Path


def _point(pid, name, statement, why, keywords, terms, misconception, lines):
    return {
        "id": pid,
        "name": name,
        "statement": statement,
        "why": why,
        "section": "s2",
        "terms": terms,
        "keywords": keywords,
        "misconceptions": [misconception],
        "cloze": statement.split(" ", 1)[0] + " ____.",
        "links": [],
        "lines": lines,
    }


LESSONS = {
    ("code", "running-total"): (
        "Running total of a list",
        "Write a function that gives, for a list of numbers, the total so far at every place. Missing entries are left out. A second function gives the last total, or 0 for no numbers.",
        """def running_totals(numbers):
    \"\"\"Each total is the sum of every number up to that place.\"\"\"
    totals = []
    total = 0
    for value in numbers:
        if value is None:
            continue
        total += value
        totals.append(total)
    return totals


def last_total(numbers):
    totals = running_totals(numbers)
    if not totals:
        return 0
    return totals[-1]""",
        [
            _point(
                "p1",
                "Starting from zero",
                "The total starts at zero before the loop.",
                "Any other start would shift every total by that amount.",
                [["zero"], ["accumulator", "starting value"]],
                ["accumulator"],
                "I think the total could start at the first number with no change.",
                [4, 4],
            ),
            _point(
                "p2",
                "Skipping gaps",
                "A missing entry is skipped and adds nothing.",
                "Adding None to a number would stop the program with an error.",
                [["skip", "skips", "skipped"], ["missing", "gaps"]],
                ["missing entries"],
                "I believe a missing entry counts as a one in the totals.",
                [6, 7],
            ),
            _point(
                "p3",
                "Keeping each total",
                "Every new total is appended to the list inside the loop.",
                "So the list holds the history of totals, one per number.",
                [["append", "appends"], ["history", "every step"]],
                ["appended"],
                "I think the list only keeps the final sum once the loop has ended.",
                [9, 9],
            ),
            _point(
                "p4",
                "Empty input",
                "With no numbers the last total is 0.",
                "An empty list has no last element, so asking for one would fail.",
                [["empty", "no numbers"], ["default", "fallback"]],
                ["empty list"],
                "I think an empty input just returns None by itself here.",
                [15, 16],
            ),
            _point(
                "p5",
                "Last element",
                "The last total is read with index minus one.",
                "Minus one counts from the end, so it is always the latest total.",
                [["minus one", "last index"], ["latest", "final entry"]],
                ["negative index"],
                "I believe minus one reads the first total of the list.",
                [17, 17],
            ),
        ],
    ),
    ("code", "largest"): (
        "Largest number in a list",
        "Write a function that gives the largest number of a list, and refuses a list with no numbers.",
        """def largest(numbers):
    if not numbers:
        raise ValueError("no numbers")
    best = numbers[0]
    for value in numbers[1:]:
        if value > best:
            best = value
    return best""",
        [
            _point(
                "p1",
                "First as the guess",
                "The first item is the guess before the loop.",
                "Every later number is compared with a real candidate from the list.",
                [["first item", "first element"], ["candidate", "guess"]],
                ["candidate"],
                "I think the guess should start at zero for any list.",
                [4, 4],
            ),
            _point(
                "p2",
                "Strict comparison",
                "A number replaces the guess only when it is greater.",
                "Equal numbers change nothing, so the guess stays the same.",
                [["greater than", "bigger"], ["replace", "swap in"]],
                ["comparison"],
                "I believe equal numbers must take over as the new best one.",
                [6, 7],
            ),
            _point(
                "p3",
                "Refusing empty input",
                "An empty list raises an error at once.",
                "There is nothing to compare, so no answer would be right.",
                [["raise", "error"], ["nothing to compare", "no items"]],
                ["exception"],
                "I think an empty list should quietly give back zero.",
                [2, 3],
            ),
            _point(
                "p4",
                "Skipping the first",
                "The loop starts from index one with a slice.",
                "The first item is already the guess, so checking it again is wasted work.",
                [["slice", "from index one"], ["double check", "twice"]],
                ["slicing"],
                "I believe the slice drops the last number of the list.",
                [5, 5],
            ),
            _point(
                "p5",
                "Handing back the best",
                "After the loop the best number found is returned.",
                "By then every number has been looked at once.",
                [["hand back", "returned"], ["winner", "champion"]],
                ["result"],
                "I think it gives back the position where the number sits.",
                [8, 8],
            ),
            _point(
                "p6",
                "Looking at all",
                "The loop visits the rest of the numbers one by one.",
                "A number it skipped could be the largest.",
                [["one by one"], ["visit", "visits"]],
                ["iteration"],
                "I think the loop stops as soon as it meets a large one.",
                [5, 7],
            ),
        ],
    ),
    ("code", "reverse-words"): (
        "Reverse the words",
        "Write a function that gives a sentence with its words in the opposite order.",
        """def reverse_words(sentence):
    words = sentence.split()
    words.reverse()
    return " ".join(words)""",
        [
            _point(
                "p1",
                "Splitting",
                "The sentence is split into words at the spaces.",
                "Only separate words can be put in another order.",
                [["split"], ["pieces", "tokens"]],
                ["splitting"],
                "I think split keeps the spaces inside every word.",
                [2, 2],
            ),
            _point(
                "p2",
                "Reversing in place",
                "The list of words is reversed in place.",
                "The reverse method changes the list itself and gives back nothing.",
                [["in place", "reverse method"], ["backwards", "opposite order"]],
                ["reversal"],
                "I believe reverse gives back a new list to keep.",
                [3, 3],
            ),
            _point(
                "p3",
                "Joining",
                "The words are joined with one space between them.",
                "Join puts the separator only between the words, not at the ends.",
                [["join", "glue"], ["single space", "one space"]],
                ["joining"],
                "I think join adds a space after the last word too.",
                [4, 4],
            ),
        ],
    ),
    ("extra", "fizz-buzz"): (
        "Fizz buzz",
        "Write a function that says Fizz, Buzz or the number for each number up to n.",
        """def fizz_buzz(n):
    out = []
    for i in range(1, n + 1):
        if i % 15 == 0:
            out.append("FizzBuzz")
        elif i % 3 == 0:
            out.append("Fizz")
        elif i % 5 == 0:
            out.append("Buzz")
        else:
            out.append(str(i))
    return out""",
        [
            _point(
                "p1",
                "Both at once first",
                "Multiples of fifteen are tested before three and five.",
                "Otherwise they would only ever get Fizz.",
                [["fifteen"], ["first test", "earlier"]],
                ["ordering"],
                "I think the order of the tests does not matter.",
                [4, 5],
            ),
            _point(
                "p2",
                "Remainder test",
                "The remainder operator tells whether a number divides evenly.",
                "A remainder of zero means no part is left over.",
                [["remainder", "modulo"], ["divides evenly", "left over"]],
                ["modulo"],
                "I believe percent here means a percentage of the number.",
                [6, 9],
            ),
            _point(
                "p3",
                "Counting from one",
                "The range runs from one up to and including n.",
                "Range stops before its end, so the end is n plus one.",
                [["plus one", "inclusive"], ["stops before", "exclusive end"]],
                ["range end"],
                "I think range already includes its last number.",
                [3, 3],
            ),
        ],
    ),
    ("extra", "count-vowels"): (
        "Count the vowels",
        "Write a function that counts the vowels of a text, in upper or lower case.",
        """def count_vowels(text):
    count = 0
    for ch in text.lower():
        if ch in "aeiou":
            count += 1
    return count""",
        [
            _point(
                "p1",
                "Lower case first",
                "The text is turned to lower case before the loop.",
                "So capital vowels match the small vowels too.",
                [["lower", "lowercase"], ["capital", "uppercase"]],
                ["case folding"],
                "I believe the in test ignores capitals by itself.",
                [3, 3],
            ),
            _point(
                "p2",
                "Membership test",
                "Each letter is checked with in against the vowels.",
                "In on a string is true only for one of its letters.",
                [["membership", "contained"], ["aeiou", "vowel string"]],
                ["membership"],
                "I think in compares the whole word at once.",
                [4, 4],
            ),
            _point(
                "p3",
                "Counting up",
                "The count grows by one for every vowel.",
                "So the result is the number of vowels seen.",
                [["grows", "plus equals"], ["tally", "how many"]],
                ["tally"],
                "I think the count adds the letter itself each time.",
                [5, 5],
            ),
        ],
    ),
}
# the tests that mark the learner's code (a lesson is listed only with them), and a wrong first try for the Write step
TESTS = {
    "running-total": [
        ("totals so far", "print(running_totals([1, 2, None, 3]))", "[1, 3, 6]"),
        ("no numbers", "print(last_total([]))", "0"),
    ],
    "largest": [("three numbers", "print(largest([3, 9, 2]))", "9"), ("one number", "print(largest([-5]))", "-5")],
    "reverse-words": [("three words", "print(reverse_words('one two three'))", "three two one")],
    "fizz-buzz": [("up to five", "print(fizz_buzz(5))", "['1', '2', 'Fizz', '4', 'Buzz']")],
    "count-vowels": [("mixed case", "print(count_vowels('Hello World'))", "3")],
}
RUBRICS = {
    lesson: {
        "lesson": lesson,
        "title": title,
        "points": points,
        "starter": code.split("\n", 1)[0],
        "tests": [{"name": n, "call": c, "stdin": "", "expect": e + "\n"} for n, c, e in TESTS[lesson]],
    }
    for (_, lesson), (title, _, code, points) in LESSONS.items()
}
SET = {lesson: lesson_set for lesson_set, lesson in LESSONS}
MAIN, SECOND, SHORT, UNTRIED = "running-total", "largest", "reverse-words", "fizz-buzz"
PATH = [MAIN, SECOND, SHORT]  # the code set's path.json: "Start here"; the extra set goes under "More problems"


def lesson_file(title: str, problem: str, code: str) -> str:
    return f"# {title}\n\n## The problem\n\n{problem}\n\n## Your code\n\n```python\n{code}\n```\n"


def write_lessons(folder: Path) -> None:
    """The code lessons and their rubrics, the way codelessons.py and prep.code_points make them."""
    for (lesson_set, lesson), (title, problem, code, _) in LESSONS.items():
        (folder / lesson_set).mkdir(parents=True, exist_ok=True)
        (folder / lesson_set / f"{lesson}.md").write_text(lesson_file(title, problem, code), encoding="utf-8")
        (folder / lesson_set / f"{lesson}.rubric.json").write_text(json.dumps(RUBRICS[lesson]), encoding="utf-8")
    (folder / "code" / "path.json").write_text(json.dumps({"path": PATH}), encoding="utf-8")


def own_words(point: dict) -> str:
    """A message the built-in rules judge as clear: one word from every keyword group, in a sentence that is
    not in the lesson (the lesson's own sentences do not count as the learner's words)."""
    return (
        "My way to put it: "
        + ", then ".join(group[0] for group in point["keywords"])
        + ", and that is how it fits together for me."
    )


def points_of(lesson: str) -> list[dict]:
    return RUBRICS[lesson]["points"]
