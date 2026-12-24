"""The friend's voice (text to speech) and the learner's (speech to text), through one voice service: Gemini,
or ElevenLabs when the learner chose it in Settings and a key is there (elevenlabs.py).

Speech is cached by the hash of (model, voice, text), so a repeated line costs nothing. Without a voice service
the page shows the line as text only and the learner types.

Word timings have one shape, whatever the service: `[{"word": "tannins", "start": 0.42, "end": 0.81}, ...]`,
spoken words in order, times in seconds from the start of the recording. `transcribe_timed` returns them next
to the text, or `None` when the service gives no timings (Gemini).
"""

from __future__ import annotations

import base64
import hashlib
import io
import wave
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from .calls import calling
from .config import FRIENDS, Settings
from .files import StorageError, write_bytes
from .limits import MAX_AUDIO, MAX_SPOKEN_LINE
from .llm import ModelError, Transport
from .log import warn
from .prompting import register

if TYPE_CHECKING:
    from .elevenlabs import ElevenLabs

AUDIO_TYPES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-wav", "audio/aac"}


def to_wav(pcm: bytes, rate: int = 24000) -> bytes:
    if pcm[:4] == b"RIFF":  # already a WAV: keep only its audio, or the header plays as a click
        with wave.open(io.BytesIO(pcm)) as inner:
            rate, pcm = inner.getframerate(), inner.readframes(inner.getnframes())
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


WRITE_DOWN = register(
    "voice.transcribe",
    "Write down exactly what the speaker says, word for word, in the language spoken. Do not correct, "
    "complete, translate or answer anything. If there is no speech, answer with an empty line.",
)


def spoken(text: str) -> str:
    """A line as it is read out: one line of text, and no longer than a line of a friend can be."""
    return " ".join(text.split())[:MAX_SPOKEN_LINE]


def _cached(settings: Settings, name: str, make: Callable[[], bytes], suffix: str = ".wav") -> bytes:
    """The clip called `name` from the cache, made and kept there the first time."""
    cache = Path(settings.state_dir) / "audio" / (hashlib.sha256(name.encode()).hexdigest()[:32] + suffix)
    if cache.is_file():
        return cache.read_bytes()
    clip = make()
    try:
        write_bytes(cache, clip)
    except StorageError as exc:
        warn(exc.code, exc, task="voice")  # it can still be played, just not again for free
    return clip


def speak_elevenlabs(settings: Settings, eleven: ElevenLabs, voice_id: str, text: str, mood: str = "") -> bytes:
    """WAV bytes of an ElevenLabs voice saying `text`. `mood` is the line's mood; it becomes an audio tag."""
    from .elevenlabs import tagged

    model = settings.eleven_voice_model
    text = tagged(spoken(text), mood, model)

    def make() -> bytes:
        try:
            return to_wav(eleven.speak(voice_id, text, model))
        except (wave.Error, EOFError) as exc:
            raise ModelError("the voice service sent no audio", "bad_answer", "ElevenLabs") from exc

    return _cached(settings, f"elevenlabs|{model}|{voice_id}|{text}", make)


def speak(settings: Settings, transport: Transport, text: str, friend: str) -> bytes:
    """WAV bytes of the friend saying `text`, in the friend's Gemini voice."""
    voice = FRIENDS.get(friend, FRIENDS["mia"])["voice"]
    text = spoken(text)
    body = {
        "contents": [{"parts": [{"text": text}]}],  # the words only: this model reads a style instruction out loud
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    }

    def make() -> bytes:
        with calling("speak", settings.voice_model, "Gemini"):
            answer = transport.post(settings.voice_model, body)
        try:
            part = next(p["inlineData"] for p in answer["candidates"][0]["content"]["parts"] if "inlineData" in p)
            return to_wav(base64.b64decode(part["data"]))
        except (KeyError, IndexError, StopIteration, TypeError, ValueError, wave.Error) as exc:
            raise ModelError("the voice model sent no audio", "bad_answer", "Gemini") from exc

    return _cached(settings, f"{settings.voice_model}|{voice}|{text}", make)


def _recording(audio: bytes, mime: str) -> str:
    """The recording's type, or a ValueError in words when it cannot be used."""
    mime = (mime or "").split(";")[0].strip().lower()
    if mime not in AUDIO_TYPES:
        raise ValueError("That is not an audio recording.")
    if not audio or len(audio) > MAX_AUDIO:
        raise ValueError("The recording is empty or too long.")
    return mime


def transcribe_timed(
    settings: Settings,
    transport: Transport | None,
    audio: bytes,
    mime: str,
    eleven: ElevenLabs | None = None,
    terms: Iterable[str] = (),
    clean: bool = False,
) -> dict:
    """`{"text": ..., "words": ...}` for a short recording. With `eleven` (an elevenlabs.ElevenLabs) the words
    come with their timings, and `terms` (the lesson's terms) are words the service should expect to hear.
    With `clean` too, the recording first goes through the Voice Isolator; if that fails, the original is
    heard. Through Gemini `words` is None."""
    if eleven is None:
        if transport is None:
            raise ModelError("no voice service is set", "no_key")
        return {"text": transcribe(settings, transport, audio, mime), "words": None}
    mime = _recording(audio, mime)
    if clean:
        try:
            audio, mime = eleven.isolate(audio, mime)
        except ModelError as exc:
            warn(exc.code, exc, task="denoise")  # the noisy recording is still worth hearing
    return eleven.transcribe(audio, mime, terms, settings.eleven_ears_model)


def transcribe(settings: Settings, transport: Transport, audio: bytes, mime: str) -> str:
    """The words in a short recording, as text, through Gemini. Nothing is added or corrected."""
    mime = _recording(audio, mime)
    body = {
        "contents": [
            {
                "parts": [
                    {"inlineData": {"mimeType": mime, "data": base64.b64encode(audio).decode()}},
                    {"text": WRITE_DOWN},
                ]
            }
        ],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 2000},
    }
    with calling("transcribe", settings.ears_model, "Gemini", system=WRITE_DOWN):
        answer = transport.post(settings.ears_model, body)
    try:
        parts = answer["candidates"][0]["content"]["parts"]
        return " ".join("".join(p.get("text", "") for p in parts if not p.get("thought")).split())
    except (KeyError, IndexError, TypeError) as exc:
        raise ModelError("the model sent no text", "bad_answer", "Gemini") from exc
