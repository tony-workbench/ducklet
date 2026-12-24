"""ElevenLabs as the second voice service: the requests are the ones its API reference describes, the key goes
to its host only and never into an error, and without a key nothing changes and nothing is sent."""

import io
import json
import urllib.error
import wave
from dataclasses import replace

import pytest
from conftest import Wire, http_error, no_network

from ducklet import elevenlabs, providers, voice
from ducklet.app import App
from ducklet.calls import Budget, within
from ducklet.elevenlabs import ElevenLabs
from ducklet.llm import ModelError
from ducklet.voice_settings import VoiceSettings

KEY = "el-" + "made-up-" * 3 + "9876"  # built at run time: not a real key
VOICE = "Abc123Def456Ghi789Jk"
PCM = b"\x01\x00" * 2400  # a tenth of a second of sound


def header(request, name):
    return {k.lower(): v for k, v in request.header_items()}.get(name.lower())


def form_parts(request) -> list[tuple[str, bytes]]:
    """(name, value) of every part of a multipart body, in order."""
    boundary = header(request, "Content-Type").split("boundary=")[1].encode()
    out = []
    for part in request.data.split(b"--" + boundary)[1:-1]:
        head, _, value = part.partition(b"\r\n\r\n")
        out.append((head.split(b'name="')[1].split(b'"')[0].decode(), value[:-2]))
    return out


def test_speaking_sends_the_documented_request(monkeypatch, settings):
    wire = Wire(PCM)
    monkeypatch.setattr(elevenlabs, "_open", wire)
    wav = voice.speak_elevenlabs(settings, ElevenLabs(KEY), VOICE, "  Wait,   why is that?  ", mood="curious")
    request = wire.requests[0]
    assert request.full_url == f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE}?output_format=pcm_24000"
    assert request.get_method() == "POST" and header(request, "xi-api-key") == KEY
    assert header(request, "Content-Type") == "application/json"
    assert json.loads(request.data) == {"text": "[curious] Wait, why is that?", "model_id": "eleven_v4"}
    with wave.open(io.BytesIO(wav)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.readframes(w.getnframes())) == (
            24000,
            1,
            2,
            PCM,
        )
    assert voice.speak_elevenlabs(settings, ElevenLabs(KEY), VOICE, "Wait, why is that?", mood="curious") == wav
    assert len(wire.requests) == 1  # the same line again comes from the cache
    voice.speak_elevenlabs(settings, ElevenLabs(KEY), VOICE, "Wait, why is it that?", mood="curious")
    assert len(wire.requests) == 2  # a line with other words never gets the old recording


def test_audio_tags_only_where_the_model_reads_them():
    assert elevenlabs.tagged("Hi.", "gotit", "eleven_v4") == "[excited] Hi."
    assert elevenlabs.tagged("Hi.", "curious", "eleven_v3") == "[curious] Hi."
    assert elevenlabs.tagged("Hi.", "curious", "eleven_multilingual_v2") == "Hi."  # it would read the tag out loud
    assert (
        elevenlabs.tagged("Hi.", "thinking", "eleven_v4") == "Hi."
        and elevenlabs.tagged("Hi.", "[shouts]", "eleven_v4") == "Hi."
    )


def test_transcribing_sends_the_documented_form_and_returns_word_timings(monkeypatch):
    wire = Wire(
        {
            "language_code": "en",
            "text": " Tannins  make it bitter. ",
            "words": [
                {"text": "Tannins", "start": 0.42, "end": 0.81, "type": "word", "logprob": -0.1},
                {"text": " ", "start": 0.81, "end": 0.9, "type": "spacing"},
                {"text": "make", "start": 0.9, "end": 1.1, "type": "word"},
                {"text": "(laughter)", "start": 1.1, "end": 1.4, "type": "audio_event"},
                {"text": "it", "start": 2, "end": 2.1, "type": "word"},
                {"text": "bitter.", "start": None, "end": None, "type": "word"},
            ],
        }
    )
    monkeypatch.setattr(elevenlabs, "_open", wire)
    heard = ElevenLabs(KEY).transcribe(
        b"RIFFaudio", "audio/webm", ["tannins", "steep time", "tannins", "bad [term]", "x" * 51]
    )
    request = wire.requests[0]
    assert request.full_url == "https://api.elevenlabs.io/v1/speech-to-text" and request.get_method() == "POST"
    assert header(request, "xi-api-key") == KEY and header(request, "Content-Type").startswith(
        "multipart/form-data; boundary="
    )
    assert form_parts(request) == [
        ("model_id", b"scribe_v3"),
        ("timestamps_granularity", b"word"),
        ("tag_audio_events", b"false"),
        ("keyterms", b"tannins"),
        ("keyterms", b"steep time"),
        ("file", b"RIFFaudio"),
    ]
    assert b'filename="speech.webm"\r\nContent-Type: audio/webm' in request.data
    assert heard == {
        "text": "Tannins make it bitter.",
        "words": [
            {"word": "Tannins", "start": 0.42, "end": 0.81},
            {"word": "make", "start": 0.9, "end": 1.1},
            {"word": "it", "start": 2.0, "end": 2.1},
        ],
    }


def test_key_terms_are_kept_within_the_service_limits():
    assert elevenlabs.keyterms(["Query", "query", " key  vector ", "one two three four five six", "a<b", ""]) == [
        "Query",
        "key vector",
    ]
    assert len(elevenlabs.keyterms(f"term{i}" for i in range(300))) == 100


def test_designing_a_voice_proposes_then_keeps_the_first_preview(monkeypatch):
    import base64

    wire = Wire(
        {
            "previews": [
                {"generated_voice_id": "gen1", "audio_base_64": base64.b64encode(b"mp3").decode()},
                {"generated_voice_id": "gen2", "audio_base_64": ""},
            ],
            "text": "x",
        },
        {"voice_id": VOICE, "name": "Ducklet Mia"},
    )
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert ElevenLabs(KEY).design_voice("Ducklet Mia", "A warm young woman.", "Hi! " * 30) == (VOICE, b"mp3")
    design, create = wire.requests
    assert design.full_url == "https://api.elevenlabs.io/v1/text-to-voice/design" and design.get_method() == "POST"
    assert json.loads(design.data) == {
        "voice_description": "A warm young woman.",
        "model_id": "eleven_ttv_v3",
        "text": "Hi! " * 30,
    }
    assert create.full_url == "https://api.elevenlabs.io/v1/text-to-voice"
    assert json.loads(create.data) == {
        "voice_name": "Ducklet Mia",
        "voice_description": "A warm young woman.",
        "generated_voice_id": "gen1",
    }
    assert all(header(r, "xi-api-key") == KEY for r in wire.requests)


def test_a_sound_effect_sends_the_documented_request(monkeypatch):
    wire = Wire(b"ID3mp3", b"")
    monkeypatch.setattr(elevenlabs, "_open", wire)
    assert ElevenLabs(KEY).sound_effect("A quiet room.", 20, 0.4, loop=True) == b"ID3mp3"
    request = wire.requests[0]
    assert request.full_url == "https://api.elevenlabs.io/v1/sound-generation?output_format=mp3_44100_128"
    assert (
        request.get_method() == "POST"
        and header(request, "xi-api-key") == KEY
        and header(request, "Content-Type") == "application/json"
    )
    assert json.loads(request.data) == {
        "text": "A quiet room.",
        "model_id": "eleven_text_to_sound_v3",
        "duration_seconds": 20,
        "prompt_influence": 0.4,
        "loop": True,
    }
    with pytest.raises(ModelError, match="no audio"):
        ElevenLabs(KEY).sound_effect("A chime.")
    assert json.loads(wire.requests[1].data)["duration_seconds"] is None  # the service chooses the length
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    for seconds, influence in ((0.2, 0.3), (31, 0.3), (1, 1.5), (1, -0.1)):
        with pytest.raises(ModelError):
            ElevenLabs(KEY).sound_effect("A chime.", seconds, influence)


def test_errors_are_plain_and_never_hold_the_key(monkeypatch):
    cases = [
        (
            http_error(401, {"detail": {"status": "invalid_api_key", "message": f"Invalid API key {KEY}"}}),
            "key refused",
            "key_refused",
        ),
        (
            http_error(
                403,
                {
                    "detail": {
                        "code": "feature_not_available",
                        "message": "Creating a voice through the API is only available on a paid plan.",
                    }
                },
            ),
            "HTTP 403: Creating a voice through the API is only available on a paid plan.",
            "no_access",
        ),
        (http_error(403), "HTTP 403 (no access)", "no_access"),
        (
            http_error(403, {"detail": {"message": "x" * 140 + f" {KEY}"}}),
            "HTTP 403: " + "x" * 140 + " ***",
            "no_access",
        ),
        (
            http_error(
                422, {"detail": [{"loc": ["body", "text"], "msg": f"too long for {KEY}", "type": "value_error"}]}
            ),
            "HTTP 422: too long for ***",
            "bad_request",
        ),
        (
            http_error(429, {"detail": {"status": "quota_exceeded", "message": "This request exceeds your quota."}}),
            "exceeds your quota",
            "quota",
        ),
        (http_error(500), "HTTP 500", "busy"),
        (urllib.error.URLError(TimeoutError()), "ElevenLabs did not answer in", "timeout"),
        (b"x" * (elevenlabs.MAX_ANSWER + 1), "too large", "bad_answer"),
    ]
    for answer, words, code in cases:
        monkeypatch.setattr(elevenlabs, "_open", Wire(answer))
        with pytest.raises(ModelError) as caught, within(Budget(attempts=1)):
            ElevenLabs(KEY).speak(VOICE, "Hi.")
        assert words in str(caught.value) and KEY not in str(caught.value) + caught.value.words
        assert caught.value.code == code and caught.value.service == "ElevenLabs"
    monkeypatch.setattr(elevenlabs, "_open", Wire(b"not json"))
    with pytest.raises(ModelError, match="cannot be read") as caught:
        ElevenLabs(KEY).transcribe(b"audio", "audio/webm")
    assert isinstance(caught.value.__cause__, ValueError)  # what went wrong underneath is kept
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    for bad_voice in ("", "../v1/user", "a b", "x" * 80):
        with pytest.raises(ModelError, match="voice id"):
            ElevenLabs(KEY).speak(bad_voice, "Hi.")
    with pytest.raises(ModelError, match="no ElevenLabs key"):
        ElevenLabs("").speak(VOICE, "Hi.")


def test_requests_go_to_the_official_host_through_the_opener_that_follows_no_redirect():
    assert elevenlabs.HOST == "api.elevenlabs.io"
    assert elevenlabs._open is providers._open  # the opener that refuses redirects, so the key header cannot travel


def test_without_a_key_the_voice_is_as_before_and_nothing_is_sent(monkeypatch, settings):
    monkeypatch.setattr(elevenlabs, "_open", no_network)
    app = App(settings)
    assert app.eleven() is None and not app.can_talk() and app.voice_settings.voice_service() == "gemini"
    assert app.get_settings()[1]["voice_settings"] == {
        "voice_service": "gemini",
        "elevenlabs_key": "",
        "elevenlabs_ready": False,
        "elevenlabs_voices": [],
        "denoise": False,
    }
    assert app.speak({"text": "hi", "friend": "mia"})[0] == 409 and app.transcribe(b"RIFF", "audio/wav")[0] == 409
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)  # a key alone changes nothing: the learner has not chosen the service
    assert App(settings).eleven() is None and not App(settings).can_talk()
    assert not (settings.state_dir / "voice_settings.json").exists()


def test_the_app_speaks_and_hears_through_elevenlabs_when_chosen(monkeypatch, settings):
    app = App(settings)
    status, body = app.save_settings({"voice_settings": {"voice_service": "elevenlabs"}})
    assert status == 400 and "ElevenLabs key" in body["error"] and app.voice_settings.voice_service() == "gemini"
    status, body = app.save_settings({"voice_settings": {"voice_service": "elevenlabs", "elevenlabs_key": KEY}})
    assert (
        status == 200
        and body["can_talk"]
        and body["voice_settings"]["elevenlabs_key"] == "•" * 8 + "9876"
        and KEY not in json.dumps(body)
    )
    assert KEY not in (settings.state_dir / "voice_settings.json").read_text()
    status, body = app.speak({"text": "Hi!", "friend": "mia"})
    assert status == 404 and "scripts/design_voices.py" in body["error"]  # no voice for Mia yet, and nothing was sent
    app.voice_settings.save_voices({"mia": VOICE, "nobody": VOICE, "leo": "../x"})
    assert app.voice_settings.voices() == {"mia": VOICE}
    wire = Wire(
        PCM,
        {"text": "It is about tannins.", "words": [{"text": "It", "start": 0.1, "end": 0.2, "type": "word"}]},
        http_error(401),
    )
    monkeypatch.setattr(elevenlabs, "_open", wire)
    status, wav = app.speak({"text": "Hi!", "friend": "mia", "mood": "gotit"})
    assert status == 200 and wav[:4] == b"RIFF" and json.loads(wire.requests[0].data)["text"] == "[excited] Hi!"
    assert f"/v1/text-to-speech/{VOICE}?" in wire.requests[0].full_url
    monkeypatch.setattr(
        app, "_warm_openers", lambda state: None
    )  # the wire's answers are for the calls below (test_voicestream.py)
    _, started = app.start({"lesson": "demo/tea", "friend": "mia"})
    status, heard = app.transcribe(b"audio", "audio/webm;codecs=opus", started["id"])
    assert status == 200 and heard == {
        "text": "It is about tannins.",
        "words": [{"word": "It", "start": 0.1, "end": 0.2}],
    }
    sent = [value.decode() for name, value in form_parts(wire.requests[1]) if name == "keyterms"]
    lesson_terms = [
        t
        for p in json.loads((settings.lessons_dir / "demo" / "tea.rubric.json").read_text())["points"]
        for t in p["terms"]
    ]
    assert sent == elevenlabs.keyterms(lesson_terms) and sent
    status, body = app.transcribe(b"audio", "audio/webm")
    assert status == 502 and KEY not in json.dumps(body)
    assert app.transcribe(b"audio", "text/plain")[0] == 400
    assert {r.host for r in wire.requests} == {"api.elevenlabs.io"}


def test_gemini_gives_text_and_no_timings(settings):
    class Gemini:
        def post(self, model, body):
            return {"candidates": [{"content": {"parts": [{"text": "It is  about tannins."}]}}]}

    assert voice.transcribe_timed(settings, Gemini(), b"audio", "audio/webm") == {
        "text": "It is about tannins.",
        "words": None,
    }


def test_checking_the_key(monkeypatch, settings):
    app = App(settings)
    app.save_settings({"voice_settings": {"voice_service": "elevenlabs", "elevenlabs_key": KEY}})
    wire = Wire(b'[{"model_id": "eleven_v4"}]', http_error(401, {"detail": {"message": KEY}}))
    monkeypatch.setattr(elevenlabs, "_open", wire)
    status, body = app.check_voice()
    assert body["ok"] and "No ElevenLabs voice yet for Leo, Rin, Kai, Roxy, Mia." == body["note"]
    assert wire.requests[0].full_url == "https://api.elevenlabs.io/v1/models" and wire.requests[0].get_method() == "GET"
    status, body = app.check_voice()
    assert status == 200 and body == {
        "ok": False,
        "error": "ElevenLabs refused the key. Paste it again in Settings.",
        "code": "key_refused",
    }


def test_voice_keys_are_encrypted_masked_and_bound_to_their_own_field(settings):
    from_env = VoiceSettings(settings.state_dir, env={"ELEVENLABS_API_KEY": "env-eleven-key-0001"})
    assert from_env.key("elevenlabs_key") == "env-eleven-key-0001"
    assert (
        from_env.public()["elevenlabs_key"] == "" and from_env.public()["elevenlabs_ready"]
    )  # an environment key is never shown
    saved = VoiceSettings(settings.state_dir, env={})
    saved.update({"elevenlabs_key": KEY, "unknown": "x", "voice_service": "other", "denoise": "yes"})
    stored = json.loads(saved.path.read_text())
    assert (
        stored["elevenlabs_key"].startswith("enc:v2:")
        and stored["voice_service"] == "gemini"
        and stored["denoise"] is False
    )
    assert set(stored) == {"format", "voice_service", "elevenlabs_key", "denoise"}
    saved.update({"elevenlabs_key": saved.public()["elevenlabs_key"], "voice_service": "elevenlabs"})
    assert saved.key("elevenlabs_key") == KEY and saved.voice_service() == "elevenlabs"
    with pytest.raises(ValueError, match="API key"):
        saved.update({"elevenlabs_key": "two words"})
    saved.update({"voice_service": "gemini", "elevenlabs_key": ""})
    assert saved.key("elevenlabs_key") == "" and saved.voice_service() == "gemini"


FRIENDS = ("leo", "rin", "kai", "roxy", "mia")
TAGS = {"": "", "warm": "", "thinking": "", "confused": "", "curious": "[curious] ", "gotit": "[excited] "}


@pytest.mark.parametrize("llm", ["mock", "claude-cli"])
@pytest.mark.parametrize("friend", FRIENDS)
def test_the_request_for_each_friends_voice_is_pinned(monkeypatch, settings, friend, llm):
    """The whole of what decides how a line sounds, for the clip and for the stream. A change here changes the voices.
    Which service writes the friend's words makes no difference to it."""
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    voice_id = friend.capitalize() + "Voice0123456789"
    app = App(replace(settings, llm=llm))
    app.voice_settings.update({"voice_service": "elevenlabs"})
    app.voice_settings.save_voices({f: f.capitalize() + "Voice0123456789" for f in FRIENDS})
    for mood, tag in TAGS.items():
        wire = Wire(PCM, PCM)
        monkeypatch.setattr(elevenlabs, "_open", wire)
        body = {"text": f"  Wait,   why {mood}?\n", "friend": friend, "mood": mood}
        assert app.speak(body)[0] == 200
        ticket = app.speak_stream(body)[1]["url"].rsplit("/", 1)[1]
        assert app.voices.get(ticket).whole() == PCM
        words = {"text": f"{tag}Wait, why {mood}?", "model_id": "eleven_v4"}
        address = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
        sent = [(r.get_method(), r.full_url, json.loads(r.data)) for r in wire.requests]
        assert sent == [
            ("POST", f"{address}?output_format=pcm_24000", words),
            ("POST", f"{address}/stream?output_format=mp3_44100_128", words),
        ]
