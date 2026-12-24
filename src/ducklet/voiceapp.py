"""The voice part of the API: the friend's lines read out, the learner's recordings written down. Part of `App`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import session, voice
from .elevenlabs import ElevenLabs, tagged
from .errors import Answer, fail, from_model
from .llm import ModelError, Transport, daily_cap, make_transport
from .log import warn
from .state import SessionId

if TYPE_CHECKING:
    from .config import Settings
    from .lessons import Lesson
    from .voice_settings import VoiceSettings
    from .voicestream import Voices

NO_SESSION = SessionId("")
NO_VOICE = "The voice needs the Gemini service or ElevenLabs (Settings)."


class VoiceApp:
    """Mixed into App."""

    settings: Settings
    voice_settings: VoiceSettings
    voices: Voices
    _transport: Transport | None

    if TYPE_CHECKING:

        def _load(self, sid: SessionId) -> tuple[dict, Lesson] | tuple[None, None]: ...

    def transport(self) -> Transport:
        """Made when it is needed, so a key saved on the page works without a restart."""
        return self._transport or make_transport(self.settings)

    def eleven(self) -> ElevenLabs | None:
        """ElevenLabs when the learner chose it as the voice service, else None (Gemini)."""
        if self.voice_settings.voice_service() != "elevenlabs":
            return None
        return ElevenLabs(self.voice_settings.key("elevenlabs_key"), cap=daily_cap(self.settings))

    def can_talk(self) -> bool:
        return self.voice_settings.voice_service() == "elevenlabs" or self.settings.has_voice()

    def speak(self, body: dict) -> Answer:
        text = body.get("text", "").strip()
        if not text:
            return fail(400, "Nothing to say.")
        if not self.can_talk():
            return fail(409, NO_VOICE, "no_voice")
        friend = body.get("friend") or "mia"
        try:
            eleven = self.eleven()
            if eleven is None:
                return 200, voice.speak(self.settings, self.transport(), text, friend)
            voice_id = self.voice_settings.voices().get(friend)
            if not voice_id:
                words = f"{friend.capitalize()} has no ElevenLabs voice yet. Run scripts/design_voices.py."
                return fail(404, words, "no_voice")
            return 200, voice.speak_elevenlabs(self.settings, eleven, voice_id, text, body.get("mood") or "")
        except ModelError as exc:
            warn(exc.code, exc, task="speak")
            return from_model(exc)

    def speak_stream(self, body: dict) -> Answer:
        """`{"url"}`: where the page plays the line while ElevenLabs is still making it (voicestream.py), or
        `{"url": null}` when the voice is not ElevenLabs; the page then asks `speak`, which says why not."""
        text = body.get("text", "").strip()
        if not text:
            return fail(400, "Nothing to say.")
        ticket = self._voice_ticket(body.get("friend") or "mia", text, body.get("mood") or "")
        return 200, {"url": f"api/v1/voice/{ticket}" if ticket else None}

    def _voice_ticket(self, friend: str, text: str, mood: str) -> str | None:
        eleven = self.eleven()
        voice_id = self.voice_settings.voices().get(friend) if eleven is not None else None
        if eleven is None or not voice_id:
            return None
        model = self.settings.eleven_voice_model
        said = tagged(voice.spoken(text), mood, model)
        return self.voices.start(f"elevenlabs|{model}|{voice_id}|{said}", lambda: eleven.stream(voice_id, said, model))

    def _warm_openers(self, state: dict) -> None:
        """The friend's fixed "got it" openers and "let me think" lines are made when a session starts, so the
        one a turn needs plays at once."""
        if state.get("lang", "en") != "en":
            return
        try:
            for text in session.GOT_IT.get(state["friend"], []):
                self._voice_ticket(state["friend"], text, "gotit")
            for text in session.THINK_ALOUD:
                self._voice_ticket(state["friend"], text, "thinking")
        except Exception as exc:  # noqa: BLE001 - a voice made late is still made; the session never waits for it
            warn("voice_not_ready", exc, session=state["id"])

    def transcribe(self, audio: bytes, mime: str, sid: SessionId = NO_SESSION) -> Answer:
        """`{"text", "words"}`: the words of a recording, and their timings when the voice service gives them
        (voice.py). `sid` names the session, so the lesson's terms can be given to the service as likely words.
        With "Clean up background noise" on, ElevenLabs takes the noise out first."""
        if not self.can_talk():
            return fail(
                409, "Talking needs the Gemini service or ElevenLabs (Settings). You can type instead.", "no_voice"
            )
        try:
            eleven = self.eleven()
            lesson = self._load(sid)[1] if eleven is not None and sid else None
            return 200, voice.transcribe_timed(
                self.settings,
                None if eleven else self.transport(),
                audio,
                mime,
                eleven,
                [t for p in lesson.points for t in p["terms"]] if lesson else [],
                clean=eleven is not None and self.voice_settings.cleans_noise(),
            )
        except ValueError as exc:
            return fail(400, str(exc))
        except ModelError as exc:
            warn(exc.code, exc, task="transcribe", session=sid)
            return from_model(exc, f"Could not hear that. {exc.words} You can type instead.")
