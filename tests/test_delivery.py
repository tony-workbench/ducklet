"""How a spoken turn came out: the numbers, the verdict per point, what is stored, the optional card."""

import json

from conftest import clear_text

from ducklet import delivery, session
from ducklet.app import App
from ducklet.brain import MockBrain
from ducklet.lessons import find_lesson
from ducklet.store import Store

BRAIN = MockBrain()
WORDS = "so the water has to be cooler than boiling or the leaves burn and it goes bitter"  # 17 words


def stretch(transcript=WORDS, speaking_ms=8000, pauses=()):
    return {
        "speaking_ms": speaking_ms,
        "transcript": transcript,
        "pauses": [{"start_ms": start, "length_ms": length} for start, length in pauses],
    }


def entry(turn, measured, about=()):
    return {
        "who": "you",
        "turn": turn,
        "text": "",
        "delivery": measured,
        "about": [{"id": p, "verdict": "clear"} for p in about],
    }


def steady(turn, about=()):
    """A spoken turn at 150 words a minute with one short pause and no fillers."""
    return entry(turn, delivery.measure_turn([stretch("word " * 20, 8500, [(3000, 500)])]), about)


def test_pace_is_words_per_minute_of_voiced_time():
    m = delivery.measure_turn([stretch(pauses=[(1000, 400), (4000, 2600)])])
    assert m["speaking_ms"] == 8000 and m["voiced_ms"] == 5000 and m["words"] == 17
    assert m["pace_wpm"] == round(17 * 60000 / 5000)
    assert m["pauses"] == [{"start_ms": 1000, "length_ms": 400}, {"start_ms": 4000, "length_ms": 2600}]
    assert delivery.measure_turn([stretch("yes", 300)])["pace_wpm"] is None  # too short to have a pace


def test_two_holds_of_the_button_are_one_turn():
    m = delivery.measure_turn([stretch("one two three", 2000, [(500, 300)]), stretch("four five", 1000, [(200, 400)])])
    assert m["speaking_ms"] == 3000 and m["words"] == 5
    assert m["pauses"] == [{"start_ms": 500, "length_ms": 300}, {"start_ms": 2200, "length_ms": 400}]


def test_fillers_are_whole_words_from_one_list():
    found = delivery.count_fillers(
        "Um, so, like, you know, it is kind of like a filter. Uhh, I mean, ummm, sort of. Hmm."
    )
    assert found == {"um": 2, "like": 2, "you know": 1, "kind of": 1, "uh": 1, "i mean": 1, "sort of": 1, "hmm": 1}
    assert delivery.count_fillers("The umbrella is likely unlike her summer album; mankind often likes it.") == {}
    assert set(found) <= set(delivery.FILLERS)
    assert delivery.measure_turn([stretch("um it is like tea")])["fillers"] == {"um": 1, "like": 1}


def test_timings_that_make_no_sense_are_dropped_not_guessed():
    for bad in (
        None,
        "x",
        7,
        {},
        [],
        [None],
        [{"speaking_ms": 5000}],
        [stretch("")],
        [stretch(speaking_ms=0)],
        [stretch(speaking_ms=-5)],
        [stretch(speaking_ms="8000")],
        [stretch(speaking_ms=10**12)],
        [stretch(speaking_ms=float("nan"))],
        [stretch(speaking_ms=True)],
        [{"speaking_ms": 5000, "transcript": ["a"]}],
    ):
        assert delivery.measure_turn(bad) is None, bad
    m = delivery.measure_turn(
        [
            {
                "speaking_ms": 5000,
                "transcript": WORDS,
                "pauses": [
                    {"start_ms": 1000, "length_ms": 100},  # shorter than a pause
                    {"start_ms": 4800, "length_ms": 900},  # runs past the end
                    {"start_ms": -1, "length_ms": 500},
                    {"start_ms": "1", "length_ms": 500},
                    "pause",
                    None,
                    {"start_ms": 2000, "length_ms": 1000},
                    {"start_ms": 2500, "length_ms": 600},  # the second lies over the first
                    {"start_ms": 300, "length_ms": 400},
                ],
            }
        ]
    )
    assert m["pauses"] == [{"start_ms": 300, "length_ms": 400}, {"start_ms": 2000, "length_ms": 1000}]
    assert delivery.measure_turn([stretch(pauses=[(0, 300)] * 1000)])["pauses"] == [{"start_ms": 0, "length_ms": 300}]
    assert (
        len(delivery.measure_turn([stretch()] * 50)["pauses"]) == 0
        and delivery.measure_turn([stretch()] * 50)["speaking_ms"] == 8000 * delivery.MAX_STRETCHES
    )


def test_words_that_were_typed_over_do_not_count_as_spoken():
    assert delivery.measure_turn([stretch()], WORDS + " and I typed a little more") is not None
    assert delivery.measure_turn([stretch()], "Something else entirely, written by hand.") is None


def test_two_long_pauses_make_a_turn_hesitant():
    usual = delivery.own_usual([steady(1)])
    one = delivery.measure_turn([stretch(pauses=[(1000, 2400)])])
    two = delivery.measure_turn([stretch(pauses=[(1000, 2400), (5000, 2000)])])
    assert delivery.turn_verdict(one, usual) == {"verdict": "fluent", "reason": "no long pauses"}
    assert delivery.turn_verdict(two, usual) == {"verdict": "hesitant", "reason": "two pauses over 2 s"}
    very = delivery.measure_turn([stretch(pauses=[(1000, 4500)])])
    assert delivery.turn_verdict(very, usual) == {"verdict": "hesitant", "reason": "one pause of 4.5 s"}


def test_the_bar_for_a_long_pause_follows_the_learners_own_pauses():
    slow = [
        entry(i, delivery.measure_turn([stretch("word " * 20, 20000, [(1000, 1500), (5000, 1600), (9000, 1700)])]))
        for i in (1, 2)
    ]
    usual = delivery.own_usual(slow)
    assert usual["long_pause_ms"] == 3200  # twice their median pause of 1.6 s
    two = delivery.measure_turn([stretch(speaking_ms=12000, pauses=[(1000, 2400), (5000, 2500)])])
    assert delivery.turn_verdict(two, usual)["verdict"] == "fluent"
    assert (
        delivery.turn_verdict(two, delivery.own_usual(slow[:1]))["verdict"] == "hesitant"
    )  # too few pauses for an own bar
    longer = delivery.measure_turn([stretch(speaking_ms=12000, pauses=[(1000, 3300), (6000, 3400)])])
    assert delivery.turn_verdict(longer, usual)["reason"] == "two pauses over 3.2 s"


def test_pace_is_compared_with_the_learners_own_median_not_a_fixed_speed():
    half = delivery.measure_turn([stretch("word " * 20, 16500, [(3000, 500)])])  # 75 words a minute
    assert delivery.turn_verdict(half, delivery.own_usual([steady(1), steady(2), entry(3, half)])) == {
        "verdict": "hesitant",
        "reason": "about half your usual pace",
    }
    two_thirds = delivery.measure_turn([stretch("word " * 20, 12500, [(3000, 500)])])  # 100 words a minute
    assert (
        delivery.turn_verdict(two_thirds, delivery.own_usual([steady(1), steady(2), entry(3, two_thirds)]))["reason"]
        == "about two thirds of your usual pace"
    )
    # a learner who always talks at 75 words a minute is at their usual pace
    assert delivery.turn_verdict(half, delivery.own_usual([entry(1, half), entry(2, half), entry(3, half)])) == {
        "verdict": "fluent",
        "reason": "no long pauses, at your usual pace",
    }
    # two spoken turns are not a "usual" yet, and a turn of a few words has no steady pace
    assert delivery.turn_verdict(half, delivery.own_usual([steady(1), entry(2, half)]))["verdict"] == "fluent"
    few = delivery.measure_turn([stretch("it gets bitter", 4000)])
    assert delivery.turn_verdict(few, delivery.own_usual([steady(1), steady(2), entry(3, few)])) == {
        "verdict": "fluent",
        "reason": "no long pauses",
    }


def test_fillers_count_only_when_far_above_the_learners_own_share():
    many = delivery.measure_turn([stretch("um so like the water um is cooler you know or it burns", 5000)])
    assert delivery.turn_verdict(many, delivery.own_usual([steady(1), steady(2), entry(3, many)])) == {
        "verdict": "hesitant",
        "reason": "four filler words, more than in your other turns",
    }
    assert (
        delivery.turn_verdict(many, delivery.own_usual([entry(1, many), entry(2, many), entry(3, many)]))["verdict"]
        == "fluent"
    )
    assert delivery.turn_verdict(many, delivery.own_usual([entry(1, many)]))["verdict"] == "fluent"  # no usual yet
    some = delivery.measure_turn(
        [stretch("um the water is cooler like seventy five degrees so that the leaves do not burn and go bitter", 7000)]
    )
    assert (
        delivery.turn_verdict(some, delivery.own_usual([steady(1), steady(2), entry(3, some)]))["verdict"] == "fluent"
    )


def test_the_wording_never_judges_the_voice_or_the_learner():
    turns = [
        steady(1),
        steady(2),
        entry(
            3,
            delivery.measure_turn(
                [stretch("um um like you know " + "word " * 10, 40000, [(1000, 5000), (9000, 6000)])]
            ),
        ),
    ]
    reason = delivery.turn_verdict(turns[2]["delivery"], delivery.own_usual(turns))["reason"]
    assert reason == "two pauses over 2 s, about half your usual pace, four filler words, more than in your other turns"
    for word in ("accent", "voice", "pronunciation", "bad", "poor", "wrong", "nervous", "should", "too "):
        assert word not in reason


def spoken_session(lesson, hesitant_point="p2"):
    """All three points explained, one per turn: p1 and p3 spoken steadily, `hesitant_point` with two long pauses."""
    state = session.new_state(lesson, "mia")
    for point in lesson.points:
        text = clear_text(point)
        long_pauses = [(1000, 2500), (5000, 2200)] if point["id"] == hesitant_point else [(1000, 400)]
        session.turn(state, lesson, text, BRAIN, [stretch(text, 12000, long_pauses)])
    return state


def test_a_spoken_turn_is_linked_to_the_points_it_was_judged_to_be_about(lesson):
    state = spoken_session(lesson)
    mine = [e for e in state["log"] if e["who"] == "you"]
    assert all({"id": p["id"], "verdict": "clear"} in e["about"] for p, e in zip(lesson.points, mine))
    assert all(
        a["id"] in state["points"] and a["verdict"] in ("named", "partial", "clear", "wrong")
        for e in mine
        for a in e["about"]
    )
    assert all(e["delivery"]["words"] and "transcript" not in json.dumps(e["delivery"]) for e in mine)
    said = delivery.by_point(state)
    assert {pid: v["verdict"] for pid, v in said.items()} == {"p1": "fluent", "p2": "hesitant", "p3": "fluent"}
    assert {k: said["p2"][k] for k in ("turn", "verdict", "reason")} == {
        "turn": 2,
        "verdict": "hesitant",
        "reason": "two pauses over 2 s",
    }
    assert said["p2"]["speaking_ms"] > 0 and len(said["p2"]["pauses"]) == 2  # what the summary draws the turn from
    rows = session.mastery(state, lesson)["delivery"]
    assert all(r["speaking_ms"] > 0 and isinstance(r["pauses"], list) and r["turn"] for r in rows)
    rows = [{k: r[k] for k in ("id", "name", "verdict", "reason")} for r in rows]
    assert rows == [
        {
            "id": "p1",
            "name": lesson.point("p1")["name"],
            "verdict": "fluent",
            "reason": "no long pauses, at your usual pace",
        },
        {"id": "p2", "name": lesson.point("p2")["name"], "verdict": "hesitant", "reason": "two pauses over 2 s"},
        {
            "id": "p3",
            "name": lesson.point("p3")["name"],
            "verdict": "fluent",
            "reason": "no long pauses, at your usual pace",
        },
    ]


def test_the_judging_of_what_was_said_is_the_same_spoken_or_typed(lesson):
    spoken, typed = spoken_session(lesson), session.new_state(lesson, "mia")
    for point in lesson.points:
        session.turn(typed, lesson, clear_text(point), BRAIN)
    assert {p: s["status"] for p, s in spoken["points"].items()} == {p: s["status"] for p, s in typed["points"].items()}
    assert [e["text"] for e in spoken["log"]] == [e["text"] for e in typed["log"]]
    assert [e.get("about") for e in spoken["log"]] == [e.get("about") for e in typed["log"]]


def test_typed_turns_show_nothing_about_delivery(lesson):
    state = session.new_state(lesson, "mia")
    session.turn(state, lesson, clear_text(lesson.point("p1")), BRAIN)
    session.turn(state, lesson, "It is about tannins.", BRAIN)
    assert all("delivery" not in e for e in state["log"])
    assert state["log"][1]["about"] == [{"id": "p1", "verdict": "clear"}] and state["log"][3]["about"] == [
        {"id": "p2", "verdict": "partial"}
    ]
    session.finish(state)
    assert delivery.by_point(state) == {} and "delivery" not in session.mastery(state, lesson)
    assert "delivery" not in json.dumps(session.view(state, lesson))


def test_a_point_typed_in_a_session_with_the_microphone_gets_no_verdict(lesson):
    state = session.new_state(lesson, "mia")
    text = clear_text(lesson.point("p1"))
    session.turn(state, lesson, text, BRAIN, [stretch(text, 12000, [(1000, 2500), (5000, 2200)])])
    session.turn(state, lesson, clear_text(lesson.point("p2")), BRAIN)  # typed
    session.turn(
        state, lesson, "It is about the second cup.", BRAIN, [stretch("It is about the second cup.", 3000)]
    )  # spoken, not clear
    assert set(delivery.by_point(state)) == {"p1"}
    assert [r["id"] for r in session.mastery(state, lesson)["delivery"]] == ["p1"]


def test_the_numbers_are_stored_with_the_turn_and_no_audio(lesson, tmp_path):
    store = Store(tmp_path)
    state = spoken_session(lesson)
    store.save_session(state)
    kept = store.session(state["id"])
    turn = [e for e in kept["log"] if e["who"] == "you"][1]
    assert {"id": "p2", "verdict": "clear"} in turn["about"]
    assert turn["delivery"] == {
        "speaking_ms": 12000,
        "voiced_ms": 7300,
        "words": delivery.count_words(clear_text(lesson.point("p2"))),
        "pace_wpm": turn["delivery"]["pace_wpm"],
        "fillers": {},
        "pauses": [{"start_ms": 1000, "length_ms": 2500}, {"start_ms": 5000, "length_ms": 2200}],
    }
    assert delivery.by_point(kept) == delivery.by_point(state)
    assert [p.name for p in tmp_path.rglob("*") if p.is_file()] == [
        f"{state['id']}.json"
    ]  # the record is the only file


def test_explained_but_hesitantly_becomes_a_card_the_learner_can_decline(lesson, tmp_path):
    store = Store(tmp_path)
    state = spoken_session(lesson)
    assert state["done"] and all(st["status"] == "clear" and st["hint"] == 0 for st in state["points"].values())
    made = store.add_cards(state, lesson, now=1000.0)
    assert [(c["point"], c["status"], c.get("hesitant")) for c in made] == [("p2", "clear", True)]
    assert made[0]["back"] == state["points"]["p2"]["quotes"][-1] and made[0]["front"].startswith("Explain: ")
    assert not store.decline_card("demo/tea#p1") and store.decline_card(made[0]["id"]) and store.cards() == []
    assert not store.decline_card(made[0]["id"])


def test_a_card_for_a_point_that_was_not_explained_cannot_be_declined(lesson, tmp_path):
    store = Store(tmp_path)
    state = session.new_state(lesson, "mia")
    session.turn(
        state, lesson, "It is about tannins.", BRAIN, [stretch("It is about tannins.", 3000, [(500, 2500), (3000, 0)])]
    )
    session.finish(state)
    made = store.add_cards(state, lesson)
    assert len(made) == 3 and not any(c.get("hesitant") for c in made)
    assert not any(store.decline_card(c["id"]) for c in made) and len(store.cards()) == 3


def test_a_hesitant_point_that_already_has_a_card_gets_no_second_one(lesson, tmp_path):
    store = Store(tmp_path)
    first = session.new_state(lesson, "mia")
    session.finish(first)
    store.add_cards(first, lesson, now=1000.0)
    made = store.add_cards(spoken_session(lesson), lesson, now=2000.0)
    assert made == [] and len(store.cards()) == 3 and not any(c.get("hesitant") for c in store.cards())


def test_spoken_turns_over_the_api(settings):
    app = App(settings)
    _, s = app.start({"lesson": "demo/tea", "friend": "mia"})
    for point in find_lesson(settings.lessons_dir, "tea").points:
        text = clear_text(point)
        pauses = [(1000, 2500), (5000, 2200)] if point["id"] == "p2" else []
        status, s = app.say(s["id"], {"text": text, "spoken": [stretch(text, 12000, pauses)]})
        assert status == 200
    assert s["done"] and [r["verdict"] for r in s["mastery"]["delivery"]] == ["fluent", "hesitant", "fluent"]
    assert [(c["id"], c["hesitant"]) for c in s["cards"]] == [("demo/tea#p2", True)]
    assert app.decline("demo/tea#p1")[0] == 404
    assert app.decline(s["cards"][0]["id"]) == (200, {"declined": "demo/tea#p2"})
    assert app.get(s["id"])[1]["cards"] == []
    # a page that sends nonsense with a turn gets an ordinary typed turn
    _, t = app.start({"lesson": "demo/tea", "friend": "mia"})
    for junk in ("loud", [{"speaking_ms": "x"}], {"speaking_ms": 1}, [[1, 2]], None):
        status, t = app.say(t["id"], {"text": "It is about tannins.", "spoken": junk})
        assert status == 200
    assert all("delivery" not in e for e in app.store.session(t["id"])["log"])


def test_every_spoken_turn_is_listed_for_playing_it_back(lesson):
    state = session.new_state(lesson, "mia")
    assert "turns" not in session.mastery(state, lesson)
    session.turn(state, lesson, WORDS, BRAIN, spoken=[stretch(pauses=[(1000, 2600), (5000, 2400)])])
    session.turn(state, lesson, "and then you wait a bit", BRAIN)  # typed
    session.turn(state, lesson, WORDS + " again", BRAIN, spoken=[stretch(WORDS + " again", 6000, [(2000, 400)])])
    rows = session.mastery(session.finish(state), lesson)["turns"]
    assert [r["turn"] for r in rows] == [1, 3]
    assert rows[0] == {
        "turn": 1,
        "speaking_ms": 8000,
        "long_pause_ms": 2000,
        "verdict": "hesitant",
        "reason": "two pauses over 2 s",
        "pauses": [{"start_ms": 1000, "length_ms": 2600}, {"start_ms": 5000, "length_ms": 2400}],
    }
    assert rows[1]["verdict"] == "fluent" and rows[1]["pauses"] == [{"start_ms": 2000, "length_ms": 400}]
