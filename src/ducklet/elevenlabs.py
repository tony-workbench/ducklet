"""ElevenLabs, the second voice service: the friend's voice, the learner's words with word timings, a recording
with its background noise taken out, voices designed from a description, and sound effects from a description.
Standard library HTTP only. API reference: https://elevenlabs.io/docs/api-reference

Every request goes to `HOST` and nowhere else, with the key in the `xi-api-key` header. A redirect is not
followed, and an error never holds the key.
"""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.parse
import urllib.request
from collections.abc import Iterable, Iterator

from .calls import Budget, DailyCap, ModelError, budget_now, calling, fetch, stream
from .providers import _open

HOST = "api.elevenlabs.io"
VOICE_MODEL = "eleven_v4"  # text to speech
EARS_MODEL = "scribe_v3"  # speech to text
DESIGN_MODEL = "eleven_ttv_v3"  # a voice from a description
SOUND_MODEL = "eleven_text_to_sound_v3"  # a sound effect from a description
SOUND_FORMAT = "mp3_44100_128"
SPEECH_FORMAT = "pcm_24000"  # 16-bit mono samples at 24 kHz, wrapped as WAV by voice.py
MAX_ANSWER = 8 * 1024 * 1024  # bytes read from an answer
VOICE_ID = re.compile(r"^[A-Za-z0-9]{8,64}$")
# How a line is delivered, as an audio tag in square brackets before the words. Only tags the documentation
# lists, and only for the models that read them; any other model would say the tag out loud.
MOOD_TAGS = {"curious": "[curious]", "gotit": "[excited]"}
TAG_MODELS = ("eleven_v4", "eleven_v3")
MAX_KEYTERMS = 100  # more than 100 raises the smallest billed length of a recording
EXTENSIONS = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/mpeg": "mp3",
    "audio/aac": "aac",
}  # a recording's file name
KEYTERM_BANNED = re.compile(r"[<>{}\[\]\\]")


def tagged(text: str, mood: str, model: str) -> str:
    """The words with the mood's audio tag in front, for a model that reads tags."""
    tag = MOOD_TAGS.get(mood, "")
    return f"{tag} {text}" if tag and model.startswith(TAG_MODELS) else text


def keyterms(terms: Iterable[str]) -> list[str]:
    """The lesson's terms as the service accepts them: at most 50 characters and five words each, none of the
    characters it refuses, no doubles."""
    out: list[str] = []
    for term in terms or ():
        term = " ".join(str(term).split())
        if (
            term
            and len(term) <= 50
            and len(term.split()) <= 5
            and not KEYTERM_BANNED.search(term)
            and term.lower() not in {t.lower() for t in out}
        ):
            out.append(term)
    return out[:MAX_KEYTERMS]


def word_timings(answer: dict) -> list[dict]:
    """`[{"word": "tannins", "start": 0.42, "end": 0.81}, ...]` from a transcript: spoken words only, in order,
    times in seconds from the start of the recording."""
    out = []
    for item in answer.get("words") or []:
        if not isinstance(item, dict) or item.get("type", "word") != "word":
            continue
        start, end = item.get("start"), item.get("end")
        if isinstance(item.get("text"), str) and isinstance(start, (int, float)) and isinstance(end, (int, float)):
            out.append({"word": item["text"], "start": float(start), "end": float(end)})
    return out


def audio_type(audio: bytes) -> str:
    """The type of audio the service sent back, from its first bytes. The Voice Isolator's reference does not
    name the format, so it is read from the data; MP3 when nothing else matches."""
    if audio[:4] == b"RIFF":
        return "audio/wav"
    if audio[:4] == b"OggS":
        return "audio/ogg"
    if audio[:4] == b"\x1aE\xdf\xa3":
        return "audio/webm"
    if audio[4:8] == b"ftyp":
        return "audio/mp4"
    return "audio/mpeg"


def _form(fields: list[tuple[str, str]], file: tuple[str, str, bytes], part: str = "file") -> tuple[bytes, str]:
    """A multipart/form-data body. A list is sent as one part per value under the same name."""
    boundary = "ducklet" + os.urandom(12).hex()
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        for name, value in fields
    ]
    name, mime, data = file
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{part}"; filename="{name}"\r\n'
        f"Content-Type: {mime}\r\n\r\n".encode()
        + data
        + b"\r\n"
    )
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


SERVICE = "ElevenLabs"


def _unreadable(cause: str = "ElevenLabs sent an answer that cannot be read") -> ModelError:
    return ModelError(cause, "bad_answer", SERVICE)


class ElevenLabs:
    def __init__(self, api_key: str, timeout: float = 60.0, cap: DailyCap | None = None) -> None:
        self.api_key, self.timeout, self.cap = api_key, timeout, cap

    def _budget(self) -> Budget:
        """The request's own budget, or one as long as this client waits (the command line gives it minutes)."""
        return budget_now() or Budget(max(self.timeout, 30.0))

    def _request(
        self, method: str, path: str, query: dict | None, body: bytes | None, content_type: str
    ) -> urllib.request.Request:
        if not self.api_key:
            raise ModelError("no ElevenLabs key is set", "no_key", SERVICE)
        url = f"https://{HOST}{path}" + ("?" + urllib.parse.urlencode(query) if query else "")
        headers = {"xi-api-key": self.api_key, "User-Agent": "ducklet"}
        if body is not None:
            headers["Content-Type"] = content_type
        return urllib.request.Request(url, data=body, method=method, headers=headers)

    def _send(
        self,
        method: str,
        path: str,
        *,
        query: dict | None = None,
        body: bytes | None = None,
        content_type: str = "application/json",
    ) -> bytes:
        request = self._request(method, path, query, body, content_type)
        with calling(path.split("/")[2], "", SERVICE, self._budget()):
            return fetch(
                request,
                _open,
                service=SERVICE,
                timeout=self.timeout,
                keys=(self.api_key,),
                cap=self.cap,
                most=MAX_ANSWER,
            )

    def _json(self, method: str, path: str, payload: dict | None = None, form: tuple[bytes, str] | None = None) -> dict:
        body, content_type = form or (json.dumps(payload).encode("utf-8"), "application/json")
        data = self._send(method, path, body=body, content_type=content_type)
        try:
            answer = json.loads(data)
        except ValueError as exc:
            raise _unreadable() from exc
        if not isinstance(answer, dict):
            raise _unreadable()
        return answer

    def check(self) -> int:
        """One small request that needs the key: how many models the key can use."""
        data = self._send("GET", "/v1/models")
        try:
            return len(json.loads(data))
        except (ValueError, TypeError) as exc:
            raise _unreadable() from exc

    def speak(self, voice_id: str, text: str, model: str = VOICE_MODEL, audio_format: str = SPEECH_FORMAT) -> bytes:
        """The words as raw 16-bit mono samples at 24 kHz, or in another `audio_format` the service offers."""
        if not VOICE_ID.match(voice_id or ""):
            raise ModelError("that is not an ElevenLabs voice id", "bad_request", SERVICE)
        audio = self._send(
            "POST",
            f"/v1/text-to-speech/{voice_id}",
            query={"output_format": audio_format},
            body=json.dumps({"text": text, "model_id": model}).encode("utf-8"),
        )
        if not audio:
            raise ModelError("ElevenLabs sent no audio", "bad_answer", SERVICE)
        return audio

    def stream(
        self, voice_id: str, text: str, model: str = VOICE_MODEL, audio_format: str = "mp3_44100_128"
    ) -> Iterator[bytes]:
        """The words as MP3, in pieces as the service makes them: the first piece comes well before
        the whole clip is made. A generator; errors are ModelErrors, as for `speak`."""
        if not VOICE_ID.match(voice_id or ""):
            raise ModelError("that is not an ElevenLabs voice id", "bad_request", SERVICE)
        request = self._request(
            "POST",
            f"/v1/text-to-speech/{voice_id}/stream",
            {"output_format": audio_format},
            json.dumps({"text": text, "model_id": model}).encode("utf-8"),
            "application/json",
        )
        yield from stream(
            request, _open, service=SERVICE, timeout=self.timeout, keys=(self.api_key,), cap=self.cap, most=MAX_ANSWER
        )

    def transcribe(self, audio: bytes, mime: str, terms: Iterable[str] = (), model: str = EARS_MODEL) -> dict:
        """`{"text": ..., "words": [{"word", "start", "end"}, ...]}` for a recording. `terms` are words the
        speaker is likely to say; the service leans towards them."""
        fields = [("model_id", model), ("timestamps_granularity", "word"), ("tag_audio_events", "false")]
        fields += [("keyterms", term) for term in keyterms(terms)]
        ext = EXTENSIONS.get(mime, "wav")
        answer = self._json("POST", "/v1/speech-to-text", form=_form(fields, (f"speech.{ext}", mime, audio)))
        if not isinstance(answer.get("text"), str):
            raise ModelError("ElevenLabs sent no text", "bad_answer", SERVICE)
        return {"text": " ".join(answer["text"].split()), "words": word_timings(answer)}

    def isolate(self, audio: bytes, mime: str) -> tuple[bytes, str]:
        """The recording with the background noise taken out (Voice Isolator), and the type of the audio sent
        back. It is billed by the minute of audio."""
        ext = EXTENSIONS.get(mime, "wav")
        body, content_type = _form([], (f"speech.{ext}", mime, audio), part="audio")
        clean = self._send("POST", "/v1/audio-isolation", body=body, content_type=content_type)
        if not clean:
            raise ModelError("ElevenLabs sent no audio", "bad_answer", SERVICE)
        return clean, audio_type(clean)

    def sound_effect(
        self,
        text: str,
        seconds: float | None = None,
        prompt_influence: float = 0.3,
        loop: bool = False,
        model: str = SOUND_MODEL,
        audio_format: str = SOUND_FORMAT,
    ) -> bytes:
        """A sound made from a description, as MP3 (or another `audio_format` the service offers). `seconds` is
        0.5 to 30, or None to let the service choose; `prompt_influence` from 0 to 1 is how closely it follows
        the words; `loop` asks for a sound whose end runs into its start without a seam."""
        if seconds is not None and not 0.5 <= seconds <= 30:
            raise ModelError("a sound effect lasts 0.5 to 30 seconds", "bad_request", SERVICE)
        if not 0 <= prompt_influence <= 1:
            raise ModelError("prompt influence is a number from 0 to 1", "bad_request", SERVICE)
        payload = {
            "text": text,
            "model_id": model,
            "duration_seconds": seconds,
            "prompt_influence": prompt_influence,
            "loop": loop,
        }
        audio = self._send(
            "POST",
            "/v1/sound-generation",
            query={"output_format": audio_format},
            body=json.dumps(payload).encode("utf-8"),
        )
        if not audio:
            raise ModelError("ElevenLabs sent no audio", "bad_answer", SERVICE)
        return audio

    def design_voice(self, name: str, description: str, sample: str, model: str = DESIGN_MODEL) -> tuple[str, bytes]:
        """A new voice in the account, made from a description. Returns its voice id and a preview (MP3) of it
        saying `sample`. Two requests: the service proposes previews, and the first one is kept as a voice."""
        proposed = self._json(
            "POST", "/v1/text-to-voice/design", {"voice_description": description, "model_id": model, "text": sample}
        )
        try:
            first = proposed["previews"][0]
            generated, preview = str(first["generated_voice_id"]), first.get("audio_base_64") or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise _unreadable("ElevenLabs proposed no voice") from exc
        made = self._json(
            "POST",
            "/v1/text-to-voice",
            {"voice_name": name, "voice_description": description, "generated_voice_id": generated},
        )
        voice_id = made.get("voice_id")
        if not isinstance(voice_id, str) or not VOICE_ID.match(voice_id):
            raise ModelError("ElevenLabs sent no voice id", "bad_answer", SERVICE)
        try:
            return voice_id, base64.b64decode(preview)
        except ValueError:
            return voice_id, b""

    def clone_voice(self, name: str, recording: bytes, filename: str, mime: str) -> str:
        """A new voice in the account that sounds like the speaker of `recording`. Returns its voice id. Only
        for a recording of your own voice, or of someone who agreed to it."""
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename)[-80:] or "sample"
        made = self._json("POST", "/v1/voices/add", form=_form([("name", name)], (safe, mime, recording), part="files"))
        voice_id = made.get("voice_id")
        if not isinstance(voice_id, str) or not VOICE_ID.match(voice_id):
            raise ModelError("ElevenLabs sent no voice id", "bad_answer", SERVICE)
        return voice_id
