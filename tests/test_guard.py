"""What the friend may not say."""

from conftest import clear_text

from ducklet import guard, session
from ducklet.brain import MockBrain

BRAIN = MockBrain()


def refused(draft, lesson, state=None, said=()):
    state = state or session.new_state(lesson, "mia")
    return guard.check(draft, lesson, state["points"], set(said), "", BRAIN)


def test_a_plain_question_passes(lesson):
    assert refused("Wait, why does the water matter so much?", lesson) is None


def test_a_key_word_the_learner_has_not_said_is_refused(lesson):
    assert refused("Is it because of the tannins?", lesson)["kind"] == "term"
    assert refused("Is it because of the tannins?", lesson, said={"tannins"}) is None


def test_a_key_word_of_a_clear_point_is_free(lesson):
    state = session.new_state(lesson, "mia")
    session.turn(state, lesson, clear_text(lesson.point("p2")), BRAIN)
    assert guard.check("So what do the tannins do to the taste?", lesson, state["points"], set(), "", BRAIN) is None


def test_grading_is_refused(lesson):
    for draft in (
        "That's right! What else?",
        "Correct. And then?",
        "Yes, and why is that?",
        "Not quite, what else could it be?",
        "Good job, what comes next?",
        "I honestly don't know, maybe B? What makes you pick that one?",
        "I'd guess the first one, but why would that be?",
        "Oh, exactly! And why is that?",
        "You've got it! What next?",
        "Hmm, that sounds right to me, but why?",
        "Great point! What happens after?",
        "Oh yes, totally. And then?",
        "Hmm, no, I don't think so. What else could it be?",
        "I'm picking A, but why would it be that?",
    ):
        assert refused(draft, lesson)["kind"] == "grade", draft
    for fine in (
        "What exactly happens right after you pour it?",
        "Wait, is there no way to use them again?",
        "So what is the right moment to stop, and how do you know?",
        "Does it get better or worse if you wait?",
        "No worries, take your time. Which part do you remember?",
        "Okay, no rush. What comes after that?",
        "Totally fine! What do you remember about the water?",
        "Right after you add the water, what happens to the leaves?",
        "Wait. Right before that step, what do you do?",
        "No idea what you mean by that part, can you give me an example?",
        "Oh, right, the leaves. What about them?",
        "If that isn't there, what breaks?",
        "Close the lid for a second: what changes inside?",
        "Almost every cup I make tastes harsh, so what am I doing?",
        "What would a perfect cup need?",
        "How would you correct for water that is too hot?",
        "Yes or no questions aside, why does the time matter?",
        "Okay, that makes sense so far. What comes next?",
    ):
        assert refused(fine, lesson) is None, fine
    for graded in (
        "Nice! And then?",
        "Good thinking. What next?",
        "Bingo! Why is that?",
        "Yup, and what else?",
        "I agree, but why?",
        "True. And what happens after?",
        "No, that's the other way round, isn't it?",
        "Correct! What else?",
    ):
        assert refused(graded, lesson)["kind"] == "grade", graded


def test_a_statement_is_refused(lesson):
    assert refused("I see, so the water has to be cooler.", lesson)["kind"] == "no_question"


def test_an_explanation_is_refused(lesson):
    assert refused(" ".join(["word"] * 50) + "?", lesson)["kind"] == "long"


def test_a_line_that_says_the_point_is_refused(lesson):
    draft = "So you use cooler water or it would burn, is that it?"
    assert refused(draft, lesson)["kind"] == "leak"


def test_after_three_refusals_the_friend_says_the_fixed_line(lesson):
    class Leaky(MockBrain):
        def speak(self, *args, **kwargs):
            return "Is it because of the tannins?"

    state = session.new_state(lesson, "mia")
    session.turn(state, lesson, "You use water at 75 degrees.", Leaky())
    assert state["line"]["text"] == {**session.FIXED["mia"], **session.FIRST["mia"]}["why"]
    assert len(state["held"]) == 3 and all(h["kind"] == "term" for h in state["held"])
    view = session.view(state, lesson)
    assert view["held"] and all("draft" not in h for h in view["held"])  # the page never gets a refused draft


def test_the_title_may_be_said(lesson):
    assert "green tea" not in guard.open_terms(lesson, session.new_state(lesson, "mia")["points"], set())


def test_a_key_word_is_caught_in_its_other_forms(lesson):
    for draft in (
        "Is it because of the tannin?",
        "Does it matter how long it steeps?",
        "Is it about steeping it too long?",
        "What if you poured off the water?",
        "What if you pour it off first?",
    ):
        assert refused(draft, lesson)["kind"] == "term", draft
    assert refused("What would make the cup taste harsh?", lesson) is None


def test_word_forms():
    from ducklet.signals import has_term

    for text, term in (
        ("many queries at once", "query"),
        ("the model is biased", "bias"),
        ("it is overfitting badly", "overfit"),
        ("the leaves open up", "leaf"),
        ("two frequencies", "frequency"),
        ("a dot-product score", "dot product"),
    ):
        assert has_term(text, term), (text, term)
    for text, term in (("the keyboard is new", "key"), ("an orderly room", "order"), ("a steeple", "steep")):
        assert not has_term(text, term), (text, term)


def test_the_key_word_guard_needs_no_model_call_and_still_refuses_a_point_said_outright(lesson):
    """In the app the leak check is the key-word rule (settings.guard = "script"): no call to the check model,
    so the line is said sooner; a line with a word from every key-word group of an open point is still refused."""
    from ducklet.brain import ModelBrain

    class NoCalls:
        def ask_json(self, *a, **k):
            raise AssertionError("the key-word guard must not call a model")

    brain = ModelBrain(NoCalls(), NoCalls(), NoCalls(), leak_by="script")
    points = {p["id"]: {"status": "unseen"} for p in lesson.points}
    p1 = lesson.points[0]
    said = {t.lower() for p in lesson.points for t in p["terms"]}  # no term check here: only the leak rule
    leak = " ".join(group[0] for group in p1["keywords"])
    assert guard.check(f"So is it about {leak}?", lesson, points, said, "", brain)["kind"] == "leak"
    assert guard.check("Wait, what happens first, and why does that matter?", lesson, points, said, "", brain) is None
