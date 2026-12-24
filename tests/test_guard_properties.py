"""What must hold for every line a friend could say, tried with many lines made at random: a key word the learner has
not said never gets through, however it is written and whatever stands around it."""

import random

import pytest

from ducklet import guard, session
from ducklet.brain import MockBrain

BEFORE = ["Wait, is it", "So maybe", "Hmm, what about", "I keep thinking of", "Okay, but does it have to do with", ""]
AFTER = ["then?", "or something else?", "when you pour it? I lost you there.", "?", "\nor not?", "in the cup?"]
WAYS = [str.lower, str.upper, str.title, lambda w: f'"{w}"', lambda w: f"({w})", lambda w: f"{w},", lambda w: f"*{w}*"]


@pytest.mark.parametrize("seed", range(5))
def test_an_unsaid_key_word_is_refused_and_a_said_one_is_not(lesson, seed):
    rng, brain = random.Random(seed), MockBrain()
    points = session.new_state(lesson, "mia")["points"]
    unsaid = guard.open_terms(lesson, points, set())
    assert unsaid
    for _ in range(200):
        term = rng.choice(unsaid)
        line = f"{rng.choice(BEFORE)} {rng.choice(WAYS)(term)} {rng.choice(AFTER)}".strip()
        refusal = guard.check(line, lesson, points, set(), "", brain)
        assert refusal is not None, line
        said = guard.check(line, lesson, points, set(unsaid), "", brain)
        assert said is None or said["kind"] != "term", line
