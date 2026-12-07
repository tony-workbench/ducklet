import json
import shutil
from pathlib import Path

import pytest

from studyfriend.config import load_settings
from studyfriend.lessons import find_lesson

FIXTURES = Path(__file__).parent / "fixtures" / "lessons"


@pytest.fixture(autouse=True)
def no_partner_keys(monkeypatch):
    """A key in the developer's own environment must not reach a test."""
    for name in ("ELEVENLABS_API_KEY",):
        monkeypatch.delenv(name, raising=False)


class Wire:
    """Stands in for the network: keeps every request and answers from a list (bytes, a dict sent as JSON, or
    an exception to raise). Use it in place of a module's `_open`."""

    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def __call__(self, request, timeout):
        self.requests.append(request)
        answer = self.answers.pop(0) if self.answers else {}
        if isinstance(answer, Exception):
            raise answer
        return _Answer(answer if isinstance(answer, bytes) else json.dumps(answer).encode())


class _Answer:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n=-1):
        return self.data if n < 0 else self.data[:n]


def http_error(code: int, body: dict | None = None):
    import io
    import urllib.error

    return urllib.error.HTTPError("https://service.example/", code, "error", {}, io.BytesIO(json.dumps(body or {}).encode()))


def no_network(request, timeout):
    raise AssertionError(f"a request was sent to {request.full_url}")


@pytest.fixture
def settings(tmp_path):
    s = load_settings(root=tmp_path, env={})
    s.lessons_dir = tmp_path / "lessons"  # a copy: explaining a problem writes a lesson of its own
    shutil.copytree(FIXTURES, s.lessons_dir)
    return s


@pytest.fixture
def lesson():
    return find_lesson(FIXTURES, "tea")


CODE_LESSON = """# Count the vowels

## The problem

Write a function that counts how many vowels a piece of text has, in upper or lower case.

## Your code

```python
def count_vowels(text):
    count = 0
    for ch in text.lower():
        if ch in "aeiou":
            count += 1
    return count
```
"""

CODE_POINTS = [
    {"id": "p1", "name": "Running count", "statement": "The count starts at zero and grows by one for every vowel found.",
     "why": "A counter that starts anywhere else would be off for every text.", "terms": ["counter", "starts at zero"],
     "keywords": [["zero", "0", "starts at"], ["counter", "count", "grows by one"]],
     "misconceptions": ["I think the count can start at one because every text has a vowel."],
     "cloze": "The ____ starts at ____ and grows by one per vowel.", "links": [], "lines": [2, 2]},
    {"id": "p2", "name": "Lower case first", "statement": "The loop walks over the text in lower case so capital vowels count too.",
     "why": "Without lower() an A or an E would not match the string of small vowels.", "terms": ["lower case", "capital"],
     "keywords": [["lower", "lowercase", "lower case"], ["capital", "upper", "uppercase"]],
     "misconceptions": ["I believe the in test already ignores whether a letter is a capital."],
     "cloze": "The text is turned to ____ case so ____ vowels count too.", "links": ["p1"], "lines": [3, 3]},
    {"id": "p3", "name": "Membership test", "statement": "Each character is checked with in against the five vowels.",
     "why": "The in test on a string is true only when the character is one of its letters.", "terms": ["membership", "five vowels"],
     "keywords": [["in", "membership", "contained"], ["aeiou", "five vowels", "vowel string"]],
     "misconceptions": ["I think in compares the whole word with aeiou at once."],
     "cloze": "Each character is checked with ____ against the ____.", "links": ["p2"], "lines": [4, 5]},
]


def make_code_lesson(folder: Path, name: str = "vowels"):
    """A tiny code lesson and its rubric in `folder`, the way codelessons.py and prep.code_points make them."""
    from studyfriend.lessons import load_lesson

    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.md").write_text(CODE_LESSON, encoding="utf-8")
    points = [{**p, "section": "s2"} for p in CODE_POINTS]
    (folder / f"{name}.rubric.json").write_text(json.dumps({"lesson": name, "title": "Count the vowels", "points": points}), encoding="utf-8")
    return load_lesson(folder / f"{name}.md")


@pytest.fixture
def code_lesson(tmp_path):
    return make_code_lesson(tmp_path / "lessons" / "code")


def clear_text(point):
    return point["statement"] + " " + point["why"]
