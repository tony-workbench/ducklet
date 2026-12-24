"""What the Settings page keeps for the voice service beside the AI service, ElevenLabs. Kept in
`.ducklet/voice_settings.json`; the designed voices in `.ducklet/elevenlabs_voices.json`.

- Nothing here is needed to run the app. With no key the voice is Gemini's.
- The key belongs to one service with one fixed host (elevenlabs.HOST): there is no address to set, so the key
  cannot be sent anywhere else. A key from the environment (`ELEVENLABS_API_KEY`) is used when none is saved,
  for that same host only.
- Keys are stored encrypted (secret_box.py) and shown back masked. A masked value sent back keeps the saved key.
- Cleaning up a recording's background noise (`denoise`, ElevenLabs only) is off until the learner turns it on.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .aiservice import mask
from .config import FRIENDS, environment
from .elevenlabs import VOICE_ID
from .files import read_json, write_json
from .log import warn
from .secret_box import SecretBox

FORMAT = 1
DEFAULTS = {"voice_service": "gemini", "elevenlabs_key": "", "denoise": False}
VOICE_SERVICES = ("gemini", "elevenlabs")
SECRET_KEYS = {"elevenlabs_key": "ELEVENLABS_API_KEY"}  # field -> environment name
LOCK = threading.Lock()


class VoiceSettings:
    def __init__(self, state_dir: Path, env: Mapping[str, str] | None = None) -> None:
        self.dir = Path(state_dir)
        self.path = self.dir / "voice_settings.json"
        self.first_path = self.dir / "partners.json"  # the file's first name: taken over once
        self.voices_path = self.dir / "elevenlabs_voices.json"
        self.env = environment() if env is None else env
        self._box: SecretBox | None = None

    @property
    def box(self) -> SecretBox:
        if self._box is None:
            self._box = SecretBox(self.dir)
        return self._box

    def saved(self) -> dict[str, Any]:
        """The stored values with the keys opened. Never sent to the page."""
        values: dict[str, Any] = dict(DEFAULTS)
        if not self.path.exists() and self.first_path.is_file():
            self.first_path.replace(self.path)
        stored = read_json(self.path, {}, newest=FORMAT)
        values.update({k: v for k, v in stored.items() if k in DEFAULTS and isinstance(v, type(DEFAULTS[k]))})
        for key in SECRET_KEYS:
            if values[key]:
                try:
                    values[key] = self.box.open(values[key])
                except Exception as exc:  # noqa: BLE001 - sealed with another secret.key: there is no key to use
                    warn("key_unreadable", exc, service="ElevenLabs")
                    values[key] = ""
        return values

    def key(self, field: str) -> str:
        """A service's key: the saved one, else the one in the environment."""
        return self.saved()[field] or str(self.env.get(SECRET_KEYS[field], "") or "").strip()

    def voice_service(self) -> str:
        """ "elevenlabs" only when the learner chose it and a key is there; otherwise the voice is Gemini's."""
        return (
            "elevenlabs" if self.saved()["voice_service"] == "elevenlabs" and self.key("elevenlabs_key") else "gemini"
        )

    def cleans_noise(self) -> bool:
        """The learner turned on "Clean up background noise", and the voice service is ElevenLabs."""
        return self.voice_service() == "elevenlabs" and self.saved()["denoise"]

    def voices(self) -> dict[str, str]:
        """friend -> ElevenLabs voice id, as scripts/design_voices.py wrote them."""
        return {
            k: v
            for k, v in read_json(self.voices_path, {}, newest=FORMAT).items()
            if k in FRIENDS and isinstance(v, str) and VOICE_ID.match(v)
        }

    def save_voices(self, voices: dict[str, str]) -> dict[str, str]:
        with LOCK:
            merged = {**self.voices(), **{k: v for k, v in voices.items() if k in FRIENDS and VOICE_ID.match(v or "")}}
            write_json(self.voices_path, {"format": FORMAT, **merged})
        return merged

    def public(self) -> dict:
        """What the page gets: keys masked, and which friends have an ElevenLabs voice."""
        saved = self.saved()
        return {
            "voice_service": saved["voice_service"],
            "elevenlabs_key": mask(saved["elevenlabs_key"]),
            "elevenlabs_ready": bool(self.key("elevenlabs_key")),
            "elevenlabs_voices": sorted(self.voices()),
            "denoise": saved["denoise"],
        }

    def with_changes(self, changes: dict) -> dict[str, Any]:
        """What saving the form would keep, without saving it. Raises ValueError with the reason in words."""
        values = self.saved()
        for name, value in (changes or {}).items():
            if name == "denoise":
                values[name] = value is True
            elif name in SECRET_KEYS and isinstance(value, str) and not value.startswith("•"):
                values[name] = _key(value)  # a masked key that comes back unchanged keeps the saved one
            elif name == "voice_service" and value in VOICE_SERVICES:
                values[name] = value
        if values["voice_service"] == "elevenlabs" and not (
            values["elevenlabs_key"] or self.env.get(SECRET_KEYS["elevenlabs_key"])
        ):
            raise ValueError("Paste your ElevenLabs key to use the ElevenLabs voice.")
        return values

    def update(self, changes: dict) -> dict[str, Any]:
        """Save the form. Raises ValueError with the reason in words; then nothing is saved."""
        with LOCK:
            values = self.with_changes(changes)
            sealed = {k: self.box.seal(values[k]) for k in SECRET_KEYS}
            write_json(self.path, {"format": FORMAT, **values, **sealed})
            return values


def _key(value: str) -> str:
    value = value.strip()
    if len(value) > 400 or any(ord(c) < 33 or ord(c) > 126 for c in value):
        raise ValueError("That does not look like an API key.")
    return value
