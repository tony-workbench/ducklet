"""The captions of the demo video, and that its script, clips and word times belong together."""

import json

import filmkit as kit
import pytest

KEPT = kit.KEPT
WORDS = json.loads((KEPT / "words.json").read_text(encoding="utf-8"))


def test_a_caption_is_one_line_and_ends_where_the_voice_rests():
    text = (
        "Line 5 goes wrong. It turns 472 into 47.2, but your plan wants 47 there, so change only that line and run it."
    )
    words = text.split()
    times = [[word, n * 0.3, n * 0.3 + 0.25] for n, word in enumerate(words)]
    lines = kit.phrases(text, times, 9.0)
    assert " ".join(line for _, _, line in lines) == text
    assert lines[0] == (0.0, times[3][2], "Line 5 goes wrong.")
    assert all(len(line) <= kit.LONGEST_CAPTION for _, _, line in lines)
    assert all(a[1] <= b[0] for a, b in zip(lines, lines[1:]))


def test_captions_keep_the_time_when_the_ear_counts_other_words():
    text = "Use // and it becomes 47. Then the loop can end, because nothing is left over."
    lines = kit.phrases(text, [["Use", 0.2, 0.4], ["over.", 5.8, 6.0]], 6.2)
    assert lines[0][0] == 0.2 and lines[-1][1] == pytest.approx(6.0)
    assert [a[1] <= b[0] + 1e-9 for a, b in zip(lines, lines[1:])] == [True] * (len(lines) - 1)


def test_the_words_that_were_heard_alike_keep_their_own_times():
    words = "With f(987), use // here. And why?".split()
    heard = [
        ["With", 0, 0.3],
        ["f", 0.4, 0.5],
        ["987,", 0.6, 3.0],
        ["use", 3.1, 3.3],
        ["slash", 3.4, 3.7],
        ["slash", 3.7, 4],
    ]
    heard += [["here.", 4.1, 4.4], ["And", 5.0, 5.2], ["why?", 5.3, 5.6]]
    said = kit.moments(words, heard, 6.0)
    assert said[0] == (0, 0.3) and said[2] == (3.1, 3.3) and said[4:] == [(4.1, 4.4), (5.0, 5.2), (5.3, 5.6)]
    assert said[1] == pytest.approx((0.3, 3.1)) and said[3] == pytest.approx((3.3, 4.1))


def film_of(*sounds, bubbles=(), seconds=6.0):
    film = kit.Film(None, WORDS, count=round(seconds * kit.FPS))
    film.sounds = [kit.Sound(KEPT / f"{name}.mp3", at, "mia", until) for name, at, until in sounds]
    film.bubbles = list(bubbles)
    return film


def test_the_film_is_refused_when_page_and_voice_do_not_say_the_same():
    why, own = kit.spoken(kit.LINES["why"]), kit.spoken(kit.LINES["own"])
    long = film_of(("why", 0, None)).seconds_of(KEPT / "why.mp3")
    assert film_of(("why", 0.5, None), bubbles=[(0.2, 5, why)]).problems() == []
    assert "not on the page" in film_of(("why", 0.5, None)).problems()[0]
    assert "cut off" in film_of(("why", 0.5, 1.5), bubbles=[(0.2, 5, why)]).problems()[0]
    assert film_of(("why", 0.5, 0.5 + long + 1), bubbles=[(0.2, 5, why)]).problems() == []  # it had ended by then
    assert "nobody says" in film_of(("why", 0.5, None), bubbles=[(0.2, 5, own)]).problems()[0]
    assert "nobody says" in film_of(("why", 0.5, None), bubbles=[(0.2, 5, f"{why} {own}")]).problems()[0]
    two = film_of(("why", 0.5, None), ("own", 0.7 + long, None), bubbles=[(0.2, 6, f"{why} {own}")], seconds=long + 3)
    assert two.problems() == []  # one line in two clips


def test_the_film_is_refused_when_nobody_speaks_for_long():
    assert any("nobody speaks for" in p for p in film_of(("why", 4.5, None), seconds=8).problems())
    assert any("to the end" in p for p in film_of(("why", 0, None), seconds=12).problems())


def test_a_line_that_is_cut_off_has_no_caption_after_the_cut():
    clip = KEPT / "why.mp3"
    film = kit.Film(None, WORDS)
    film.sounds = [kit.Sound(clip, 2.0, "narrator", until=3.0)]
    lines = kit.captions(film)
    assert lines and lines[-1][1] <= 3.2


def test_the_last_caption_ends_with_its_voice():
    film = film_of(("own", 1.0, None), ("end", 5.0, None))
    film.sounds = [kit.Sound(s.file, s.at, "narrator") for s in film.sounds]
    first, last = kit.captions(film)
    assert last[1] == pytest.approx(5.0 + film.seconds_of(KEPT / "end.mp3"))
    assert first[1] == pytest.approx(1.0 + film.seconds_of(KEPT / "own.mp3") + kit.REST)


def test_the_narrator_and_every_clip_have_their_words_and_times():
    assert WORDS["narrator"] == kit.LINES
    for name in kit.LINES:
        assert WORDS["words"][kit.sha(KEPT / f"{name}.mp3")]["times"], name
    for clip, text in kit.friends_lines().items():
        assert WORDS["words"][kit.sha(clip)]["text"] == text, "run scripts/make_demo_video.py --narrate"


def test_the_film_plays_on_github_and_is_no_longer_than_three_minutes():
    """GitHub shows a film on its page only under 10 MB. A film whose index is at its end starts late in a browser."""
    film = kit.ROOT / "docs" / "ducklet-demo.mp4"
    assert film.stat().st_size < 10_000_000, "render it smaller: filmkit.put_together"
    head = film.read_bytes()[:500_000]
    assert 0 < head.find(b"moov") < (head.find(b"mdat") if b"mdat" in head else len(head))
    listed = json.loads((KEPT / "film.json").read_text(encoding="utf-8"))
    assert listed["seconds"] < 180
    page = (kit.ROOT / "docs" / "production" / "demo-video.md").read_text(encoding="utf-8")
    assert f"{listed['seconds']:.0f} seconds" in page
