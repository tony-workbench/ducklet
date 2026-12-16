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
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable, Iterator

from .llm import ModelError
from .providers import _open

HOST = "api.elevenlabs.io"
VOICE_MODEL = "eleven_v4"          # text to speech
EARS_MODEL = "scribe_v3"           # speech to text
DESIGN_MODEL = "eleven_ttv_v3"     # a voice from a description
SOUND_MODEL = "eleven_text_to_sound_v3"  # a sound effect from a description
SOUND_FORMAT = "mp3_44100_128"
SPEECH_FORMAT = "pcm_24000"        # 16-bit mono samples at 24 kHz, wrapped as WAV by voice.py
MAX_ANSWER = 8 * 1024 * 1024       # bytes read from an answer
VOICE_ID = re.compile(r"^[A-Za-z0-9]{8,64}$")
# How a line is delivered, as an audio tag in square brackets before the words. Only tags the documentation
# lists, and only for the models that read them; any other model would say the tag out loud.
MOOD_TAGS = {"curious": "[curious]", "gotit": "[excited]"}
TAG_MODELS = ("eleven_v4", "eleven_v3")
MAX_KEYTERMS = 100                 # more than 100 raises the smallest billed length of a recording
EXTENSIONS = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/mpeg": "mp3", "audio/aac": "aac"}  # a recording's file name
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
        if term and len(term) <= 50 and len(term.split()) <= 5 and not KEYTERM_BANNED.search(term) and term.lower() not in {t.lower() for t in out}:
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
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode() for name, value in fields]
    name, mime, data = file
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{part}"; filename="{name}"\r\n'
                 f"Content-Type: {mime}\r\n\r\n".encode() + data + b"\r\n")
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


class ElevenLabs:
    def __init__(self, api_key: str, timeout: float = 60.0):
        self.api_key, self.timeout = api_key, timeout

    def _send(self, method: str, path: str, *, query: dict | None = None, body: bytes | None = None,
              content_type: str = "application/json") -> bytes:
        if not self.api_key:
            raise ModelError("no ElevenLabs key is set")
        url = f"https://{HOST}{path}" + ("?" + urllib.parse.urlencode(query) if query else "")
        headers = {"xi-api-key": self.api_key, "User-Agent": "ducklet"}
        if body is not None:
            headers["Content-Type"] = content_type
        request = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with _open(request, self.timeout) as response:
                data = response.read(MAX_ANSWER + 1)
        except urllib.error.HTTPError as exc:
            # 403 is also how the service refuses a feature the plan lacks, so its own words are kept for it
            raise ModelError(f"ElevenLabs answered HTTP {exc.code}" + (" (it refused the key)" if exc.code == 401 else
                                                                      self._detail(exc) or (" (it refused the key)" if exc.code == 403 else ""))) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModelError(f"could not reach ElevenLabs ({type(getattr(exc, 'reason', exc)).__name__})") from None
        if len(data) > MAX_ANSWER:
            raise ModelError("ElevenLabs sent an answer that is too large")
        return data

    def _detail(self, exc) -> str:
        """The service's own words for an error, without the key."""
        try:
            detail = json.loads(exc.read(4096).decode("utf-8", "replace")).get("detail")
            if isinstance(detail, list):
                detail = detail[0] if detail else {}
            text = str(detail.get("message") or detail.get("msg") or "") if isinstance(detail, dict) else str(detail or "")
        except Exception:  # noqa: BLE001 - the status code is enough
            return ""
        text = " ".join(text.split()).replace(self.api_key, "***")[:160]  # the key goes before the cut, so no part of it stays
        return f": {text}" if text else ""

    def _json(self, method: str, path: str, payload: dict | None = None, form: tuple[bytes, str] | None = None) -> dict:
        body, content_type = form or (json.dumps(payload).encode("utf-8"), "application/json")
        data = self._send(method, path, body=body, content_type=content_type)
        try:
            answer = json.loads(data)
        except ValueError:
            raise ModelError("ElevenLabs sent an answer that cannot be read") from None
        if not isinstance(answer, dict):
            raise ModelError("ElevenLabs sent an answer that cannot be read")
        return answer

    def check(self) -> int:
        """One small request that needs the key: how many models the key can use."""
        data = self._send("GET", "/v1/models")
        try:
            return len(json.loads(data))
        except (ValueError, TypeError):
            raise ModelError("ElevenLabs sent an answer that cannot be read") from None

    def speak(self, voice_id: str, text: str, model: str = VOICE_MODEL, audio_format: str = SPEECH_FORMAT) -> bytes:
        """The words as raw 16-bit mono samples at 24 kHz, or in another `audio_format` the service offers."""
        if not VOICE_ID.match(voice_id or ""):
            raise ModelError("that is not an ElevenLabs voice id")
        audio = self._send("POST", f"/v1/text-to-speech/{voice_id}", query={"output_format": audio_format},
                           body=json.dumps({"text": text, "model_id": model}).encode("utf-8"))
        if not audio:
            raise ModelError("ElevenLabs sent no audio")
        return audio

    def stream(self, voice_id: str, text: str, model: str = VOICE_MODEL, audio_format: str = "mp3_44100_128") -> Iterator[bytes]:
        """The words as MP3, in pieces as the service makes them: the first piece comes in about half a second,
        the whole clip in one to several seconds. A generator; errors are ModelErrors, as for `speak`."""
        if not VOICE_ID.match(voice_id or ""):
            raise ModelError("that is not an ElevenLabs voice id")
        if not self.api_key:
            raise ModelError("no ElevenLabs key is set")
        url = f"https://{HOST}/v1/text-to-speech/{voice_id}/stream?" + urllib.parse.urlencode({"output_format": audio_format})
        request = urllib.request.Request(url, data=json.dumps({"text": text, "model_id": model}).encode("utf-8"), method="POST",
                                         headers={"xi-api-key": self.api_key, "User-Agent": "ducklet", "Content-Type": "application/json"})
        total = 0
        try:
            with _open(request, self.timeout) as response:
                while True:
                    piece = response.read1(16384) if hasattr(response, "read1") else response.read(16384)
                    if not piece:
                        break
                    total += len(piece)
                    if total > MAX_ANSWER:
                        raise ModelError("ElevenLabs sent an answer that is too large")
                    yield piece
        except urllib.error.HTTPError as exc:
            raise ModelError(f"ElevenLabs answered HTTP {exc.code}" + (" (it refused the key)" if exc.code == 401 else self._detail(exc))) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModelError(f"could not reach ElevenLabs ({type(getattr(exc, 'reason', exc)).__name__})") from None
        if not total:
            raise ModelError("ElevenLabs sent no audio")

    def transcribe(self, audio: bytes, mime: str, terms: Iterable[str] = (), model: str = EARS_MODEL) -> dict:
        """`{"text": ..., "words": [{"word", "start", "end"}, ...]}` for a recording. `terms` are words the
        speaker is likely to say; the service leans towards them."""
        fields = [("model_id", model), ("timestamps_granularity", "word"), ("tag_audio_events", "false")]
        fields += [("keyterms", term) for term in keyterms(terms)]
        ext = EXTENSIONS.get(mime, "wav")
        answer = self._json("POST", "/v1/speech-to-text", form=_form(fields, (f"speech.{ext}", mime, audio)))
        if not isinstance(answer.get("text"), str):
            raise ModelError("ElevenLabs sent no text")
        return {"text": " ".join(answer["text"].split()), "words": word_timings(answer)}

    def isolate(self, audio: bytes, mime: str) -> tuple[bytes, str]:
        """The recording with the background noise taken out (Voice Isolator), and the type of the audio sent
        back. It is billed by the minute of audio."""
        ext = EXTENSIONS.get(mime, "wav")
        body, content_type = _form([], (f"speech.{ext}", mime, audio), part="audio")
        clean = self._send("POST", "/v1/audio-isolation", body=body, content_type=content_type)
        if not clean:
            raise ModelError("ElevenLabs sent no audio")
        return clean, audio_type(clean)

    def sound_effect(self, text: str, seconds: float | None = None, prompt_influence: float = 0.3, loop: bool = False,
                     model: str = SOUND_MODEL, audio_format: str = SOUND_FORMAT) -> bytes:
        """A sound made from a description, as MP3 (or another `audio_format` the service offers). `seconds` is
        0.5 to 30, or None to let the service choose; `prompt_influence` from 0 to 1 is how closely it follows
        the words; `loop` asks for a sound whose end runs into its start without a seam."""
        if seconds is not None and not 0.5 <= seconds <= 30:
            raise ModelError("a sound effect lasts 0.5 to 30 seconds")
        if not 0 <= prompt_influence <= 1:
            raise ModelError("prompt influence is a number from 0 to 1")
        payload = {"text": text, "model_id": model, "duration_seconds": seconds, "prompt_influence": prompt_influence, "loop": loop}
        audio = self._send("POST", "/v1/sound-generation", query={"output_format": audio_format},
                           body=json.dumps(payload).encode("utf-8"))
        if not audio:
            raise ModelError("ElevenLabs sent no audio")
        return audio

    def design_voice(self, name: str, description: str, sample: str, model: str = DESIGN_MODEL) -> tuple[str, bytes]:
        """A new voice in the account, made from a description. Returns its voice id and a preview (MP3) of it
        saying `sample`. Two requests: the service proposes previews, and the first one is kept as a voice."""
        proposed = self._json("POST", "/v1/text-to-voice/design",
                              {"voice_description": description, "model_id": model, "text": sample})
        try:
            first = proposed["previews"][0]
            generated, preview = str(first["generated_voice_id"]), first.get("audio_base_64") or ""
        except (KeyError, IndexError, TypeError):
            raise ModelError("ElevenLabs proposed no voice") from None
        made = self._json("POST", "/v1/text-to-voice",
                          {"voice_name": name, "voice_description": description, "generated_voice_id": generated})
        voice_id = made.get("voice_id")
        if not isinstance(voice_id, str) or not VOICE_ID.match(voice_id):
            raise ModelError("ElevenLabs sent no voice id")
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
            raise ModelError("ElevenLabs sent no voice id")
        return voice_id
