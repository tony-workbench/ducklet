"""Review audio and noise cleanup: the friend who made a card asks it, then the learner's own words for points
they explained on their own come back in their cloned voice, the lesson's sentence is never read, and the Voice
Isolator request is the documented one, with the original recording heard when it fails. No real network."""

import json
import time

from conftest import Wire, http_error, no_network

from ducklet import elevenlabs, review_audio
from ducklet.app import App
from ducklet.store import DAY, Store
from ducklet.voice_settings import VoiceSettings

KEY = "el-" + "made-up-" * 3 + "4321"  # built at run time: not a real key
KAI, MIA, ME = "Kai000Voice111Id22", "Mia000Voice111Id22", "Me0000Voice111Id22"
STATEMENT = "The same leaves can be brewed again if all the water is poured off."
NOW = time.mktime((2026, 12, 3, 12, 0, 0, 0, 0, -1))  # noon, local time


def point(status, quotes, hint=0):
    return {"status": status, "quotes": quotes, "hint": hint, "question": ""}


def card(pid, front, due):
    return {
        "id": f"demo/tea#{pid}",
        "lesson": "demo/tea",
        "title": "Tea",
        "point": pid,
        "name": pid,
        "front": front,
        "back": "",
        "section": "",
        "status": "vague",
        "hint": 0,
        "box": 0,
        "due": due,
        "made": NOW - 5 * DAY,
        "history": [],
    }


def setup(settings, narrator=True, due=True):
    store = Store(settings.state_dir)
    store.save_session(
        {
            "id": "s-000000000001",
            "lesson": "demo/tea",
            "friend": "kai",
            "done": True,
            "turn": 4,
            "started": 1,
            "cards_made": ["demo/tea#p1"],
            "points": {"p1": point("vague", ["it is hot water I think"]), "p2": point("clear", ["older words"])},
        }
    )
    store.save_session(
        {
            "id": "s-000000000002",
            "lesson": "demo/tea",
            "friend": "mia",
            "done": True,
            "turn": 5,
            "started": 2,
            "points": {
                "p1": point("vague", ["still not sure"]),
                "p2": point("clear", ["steep it one or two minutes only"]),
                "p3": point("clear", [STATEMENT]),
            },
        }
    )  # the lesson's own sentence: never
    store.save_session(
        {
            "id": "s-000000000003",
            "lesson": "demo/tea",
            "friend": "mia",
            "done": False,
            "turn": 1,
            "started": 3,
            "points": {"p3": point("clear", ["unfinished session"])},
        }
    )
    (settings.state_dir / "cards.json").write_text(
        json.dumps(
            ([card("p1", "Why not boiling water?", NOW - DAY)] if due else [])
            + [{**card("p3", "x", NOW + 3 * DAY), "id": "demo/tea#later"}]
        )
    )  # not today
    voices = VoiceSettings(settings.state_dir, env={"ELEVENLABS_API_KEY": KEY})
    voices.save_voices({"kai": KAI, "mia": MIA})
    if narrator:
        (settings.state_dir / "narrator_voice.json").write_text(json.dumps({"voice_id": ME}))
    return voices


class Ffmpeg:
    def __init__(self):
        self.calls = []

    def __call__(self, args, check, timeout, stdin):
        assert check and timeout
        self.calls.append(args)


def test_the_plan_asks_the_due_cards_then_plays_back_what_you_explained_well(settings):
    setup(settings)
    made = review_audio.plan(settings, now=NOW)
    assert [(i["card"]["point"], i["friend"], i["question"]) for i in made["cards"]] == [
        ("p1", "kai", "Why not boiling water?")
    ]
    assert made["own"] == [
        {
            "lesson": "demo/tea",
            "point": "p2",
            "friend": "mia",  # the latest words, not the older ones
            "lead": "You explained Short steep well. Here is how you put it.",
            "words": "steep it one or two minutes only",
        }
    ]
    short = review_audio.plan(settings, minutes=0.1, now=NOW)
    assert len(short["cards"]) == 1 and len(short["own"]) == 1  # at least one of each when any exists
    assert review_audio.plan(settings, now=NOW, own_voice=False)["own"] == []


def test_building_asks_in_the_friends_voices_and_answers_in_your_own(monkeypatch, settings):
    voices = setup(settings)
    wire = Wire(b"ID3ask1", b"ID3lead", b"ID3own1")
    monkeypatch.setattr(elevenlabs, "_open", wire)
    monkeypatch.setattr(review_audio.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    ffmpeg, said = Ffmpeg(), []
    out = settings.state_dir / "review.mp3"
    assert review_audio.build(settings, out, now=NOW, voice_settings=voices, run=ffmpeg, say=said.append) == 0
    sent = [(r.full_url.split("/v1/text-to-speech/")[1], json.loads(r.data)["text"]) for r in wire.requests]
    assert sent == [
        (f"{KAI}?output_format=mp3_44100_128", "[curious] Why not boiling water?"),
        (f"{MIA}?output_format=mp3_44100_128", "You explained Short steep well. Here is how you put it."),
        (f"{ME}?output_format=mp3_44100_128", "steep it one or two minutes only"),
    ]
    assert all(STATEMENT not in r.data.decode() for r in wire.requests)
    assert {r.host for r in wire.requests} == {"api.elevenlabs.io"} and all(
        {k.lower(): v for k, v in r.header_items()}["xi-api-key"] == KEY for r in wire.requests
    )
    args = ffmpeg.calls[0]
    assert args[0] == "ffmpeg" and args[-1] == str(out)
    inputs = [args[i + 1] for i, a in enumerate(args) if a == "-i"]
    pauses = [args[i + 1] for i, a in enumerate(args) if a == "-t"]
    assert len(inputs) == 3 + 3 and pauses == ["6", "1", "1"]  # ask, pause, gap, lead, gap, own words
    assert "concat=n=6:v=0:a=1[out]" in args[args.index("-filter_complex") + 1]
    assert said == [f"Wrote {out}: 1 card, then 1 point in your own words."] and KEY not in " ".join(said + args)
    monkeypatch.setattr(elevenlabs, "_open", no_network)  # the same clips again come from the cache
    assert review_audio.build(settings, out, now=NOW, voice_settings=voices, run=Ffmpeg(), say=said.append) == 0


def test_with_no_card_due_the_file_holds_only_your_own_words(monkeypatch, settings):
    voices = setup(settings, due=False)
    wire = Wire(b"ID3lead", b"ID3own")
    monkeypatch.setattr(elevenlabs, "_open", wire)
    monkeypatch.setattr(review_audio.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    said = []
    assert review_audio.build(settings, now=NOW, voice_settings=voices, run=Ffmpeg(), say=said.append) == 0
    assert [json.loads(r.data)["text"] for r in wire.requests] == [
        "You explained Short steep well. Here is how you put it.",
        "steep it one or two minutes only",
    ]
    assert said[-1].endswith("0 cards, then 1 point in your own words.")


def test_without_a_cloned_voice_your_words_are_left_out_and_it_says_so(monkeypatch, settings):
    voices = setup(settings, narrator=False)
    wire = Wire(b"ID3a")
    monkeypatch.setattr(elevenlabs, "_open", wire)
    monkeypatch.setattr(review_audio.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    said = []
    assert review_audio.build(settings, now=NOW, voice_settings=voices, run=Ffmpeg(), say=said.append) == 0
    assert said[0] == review_audio.NO_OWN_VOICE and len(wire.requests) == 1 and ME not in wire.requests[0].full_url
    assert said[1].endswith("1 card, then 0 points in your own words.") and "review-2026-12-03.mp3" in said[1]


def test_nothing_is_sent_without_a_key_anything_to_play_or_a_friends_voice(monkeypatch, settings):
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    monkeypatch.setattr(review_audio.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    said = []
    assert (
        review_audio.build(settings, now=NOW, voice_settings=VoiceSettings(settings.state_dir, env={}), say=said.append)
        == 1
    )
    assert "ElevenLabs key" in said[-1]
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    (settings.state_dir / "narrator_voice.json").write_text(json.dumps({"voice_id": ME}))
    keyed = VoiceSettings(settings.state_dir, env={"ELEVENLABS_API_KEY": KEY})
    assert review_audio.build(settings, now=NOW, voice_settings=keyed, say=said.append) == 0 and said[-1].startswith(
        "Nothing is due today"
    )
    voices = setup(settings)
    (settings.state_dir / "elevenlabs_voices.json").write_text(json.dumps({"mia": MIA}))
    assert review_audio.build(settings, now=NOW, voice_settings=voices, run=Ffmpeg(), say=said.append) == 1
    assert said[-1] == "No ElevenLabs voice yet for Kai: run scripts/design_voices.py."
    monkeypatch.setattr(review_audio.shutil, "which", lambda name: None)
    assert review_audio.build(settings, now=NOW, voice_settings=voices, say=said.append) == 1 and "ffmpeg" in said[-1]


def test_a_failed_clip_makes_no_file_and_keeps_the_key_out(monkeypatch, settings):
    voices = setup(settings)
    monkeypatch.setattr(elevenlabs, "_open", Wire(http_error(401, {"detail": {"message": KEY}})))
    monkeypatch.setattr(review_audio.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    said, ffmpeg = [], Ffmpeg()
    assert review_audio.build(settings, now=NOW, voice_settings=voices, run=ffmpeg, say=said.append) == 1
    assert not ffmpeg.calls and "key refused" in said[-1] and KEY not in said[-1]


# noise cleanup ------------------------------------------------------------------------------------------------


def form_parts(request):
    boundary = {k.lower(): v for k, v in request.header_items()}["content-type"].split("boundary=")[1].encode()
    return [
        (p.split(b'name="')[1].split(b'"')[0].decode(), p.partition(b"\r\n\r\n")[2][:-2])
        for p in request.data.split(b"--" + boundary)[1:-1]
    ]


def eleven_app(settings, denoise):
    app = App(settings)
    status, body = app.save_settings(
        {"voice_settings": {"voice_service": "elevenlabs", "elevenlabs_key": KEY, "denoise": denoise}}
    )
    assert status == 200 and body["voice_settings"]["denoise"] is denoise
    return app


def test_noise_cleanup_sends_the_documented_request_then_hears_the_clean_audio(monkeypatch, settings):
    app = eleven_app(settings, True)
    wire = Wire(b"ID3clean-mp3", {"text": "Steep it briefly.", "words": []})
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert app.transcribe(b"noisy", "audio/webm;codecs=opus") == (200, {"text": "Steep it briefly.", "words": []})
    isolate, hear = wire.requests
    assert isolate.full_url == "https://api.elevenlabs.io/v1/audio-isolation" and isolate.get_method() == "POST"
    assert (
        form_parts(isolate) == [("audio", b"noisy")]
        and b'filename="speech.webm"\r\nContent-Type: audio/webm' in isolate.data
    )
    assert ("file", b"ID3clean-mp3") in form_parts(
        hear
    ) and b'filename="speech.mp3"\r\nContent-Type: audio/mpeg' in hear.data


def test_a_failed_cleanup_hears_the_original(monkeypatch, settings):
    app = eleven_app(settings, True)
    wire = Wire(http_error(422, {"detail": [{"msg": f"too short {KEY}"}]}), {"text": "Hi.", "words": []})
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert app.transcribe(b"noisy", "audio/ogg") == (200, {"text": "Hi.", "words": []})
    assert ("file", b"noisy") in form_parts(wire.requests[1]) and b"Content-Type: audio/ogg" in wire.requests[1].data


def test_cleanup_is_off_by_default_and_only_with_elevenlabs(monkeypatch, settings):
    app = eleven_app(settings, False)
    wire = Wire({"text": "Hi.", "words": []})
    monkeypatch.setattr(elevenlabs, "_open", wire)
    app.transcribe(b"noisy", "audio/webm")
    assert [r.full_url for r in wire.requests] == ["https://api.elevenlabs.io/v1/speech-to-text"]
    app.save_settings({"voice_settings": {"denoise": True, "voice_service": "gemini"}})
    assert app.voice_settings.saved()["denoise"] and not app.voice_settings.cleans_noise() and app.eleven() is None
    assert VoiceSettings(settings.state_dir).public()["denoise"] is True


def test_the_returned_audio_type_is_read_from_its_bytes():
    assert [
        elevenlabs.audio_type(b)
        for b in (b"RIFF....", b"OggS....", b"\x1aE\xdf\xa3..", b"....ftypM4A ", b"ID3...", b"\xff\xfb..")
    ] == ["audio/wav", "audio/ogg", "audio/webm", "audio/mp4", "audio/mpeg", "audio/mpeg"]


def test_words_taken_from_the_lesson_are_not_read_as_the_learners_own():
    from ducklet.review_audio import quote_of

    point = {
        "statement": "Scores are divided by the square root of the key dimension.",
        "why": "Large scores saturate softmax.",
    }
    lesson = "Before softmax the scores are divided by the square root of the key dimension so they stay in a range where gradients flow."
    own = "you shrink the scores so softmax does not get stuck giving almost all weight to one word"
    copied = (
        "the scores are divided by the square root of the key dimension so they stay in a range where gradients flow"
    )
    assert quote_of({"quotes": [own, copied]}, point, lesson) == own
    assert quote_of({"quotes": [copied]}, point, lesson) == ""


def test_audio_tools_are_given_a_time_limit(tmp_path):
    ran = []
    review_audio.join([0.5, tmp_path / "a.mp3"], tmp_path / "out.mp3", run=lambda args, **how: ran.append(how))
    assert ran[0]["timeout"] == review_audio.JOIN_SECONDS == 120 and ran[0]["check"] is True
