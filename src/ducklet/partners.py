"""What the Settings page keeps for the optional service beside the AI service: ElevenLabs (the voice). Kept in
`.ducklet/partners.json`; the designed voices in `.ducklet/elevenlabs_voices.json`.

- Nothing here is needed to run the app. With no key the voice is Gemini's, as before.
- The key belongs to one service with one fixed host (elevenlabs.HOST): there is no address to set, so the key
  cannot be sent anywhere else. A key from the environment (`ELEVENLABS_API_KEY`) is used when none is saved,
  for that same host only.
- Keys are stored encrypted (secret_box.py) and shown back masked. A masked value sent back keeps the saved key.
- Cleaning up a recording's background noise (`denoise`, ElevenLabs only) is off until the learner turns it on.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Mapping
from pathlib import Path

from .aiservice import mask
from .config import FRIENDS
from .elevenlabs import VOICE_ID
from .secret_box import SecretBox

DEFAULTS = {"voice_service": "gemini", "elevenlabs_key": "", "denoise": False}
VOICE_SERVICES = ("gemini", "elevenlabs")
SECRET_KEYS = {"elevenlabs_key": "ELEVENLABS_API_KEY"}  # field -> environment name
LOCK = threading.Lock()


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.{os.urandom(4).hex()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    tmp.replace(path)


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class Partners:
    def __init__(self, state_dir: Path, env: Mapping[str, str] | None = None):
        self.dir = Path(state_dir)
        self.path = self.dir / "partners.json"
        self.voices_path = self.dir / "elevenlabs_voices.json"
        self.env = os.environ if env is None else env
        self._box: SecretBox | None = None

    @property
    def box(self) -> SecretBox:
        if self._box is None:
            self._box = SecretBox(self.dir)
        return self._box

    def saved(self) -> dict:
        """The stored values with the keys opened. Never sent to the page."""
        values = dict(DEFAULTS)
        if not self.path.is_file():
            return values
        values.update({k: v for k, v in _read(self.path).items() if k in DEFAULTS and isinstance(v, type(DEFAULTS[k]))})
        for key in SECRET_KEYS:
            try:
                values[key] = self.box.open(values[key])
            except Exception:  # noqa: BLE001 - a key sealed with another secret.key cannot be read: treat as none
                values[key] = ""
        return values

    def key(self, field: str) -> str:
        """A service's key: the saved one, else the one in the environment."""
        return self.saved()[field] or str(self.env.get(SECRET_KEYS[field], "") or "").strip()

    def voice_service(self) -> str:
        """"elevenlabs" only when the learner chose it and a key is there; otherwise the voice is Gemini's."""
        return "elevenlabs" if self.saved()["voice_service"] == "elevenlabs" and self.key("elevenlabs_key") else "gemini"

    def cleans_noise(self) -> bool:
        """The learner turned on "Clean up background noise", and the voice service is ElevenLabs."""
        return self.voice_service() == "elevenlabs" and self.saved()["denoise"]

    def voices(self) -> dict[str, str]:
        """friend -> ElevenLabs voice id, as scripts/design_voices.py wrote them."""
        return {k: v for k, v in _read(self.voices_path).items() if k in FRIENDS and isinstance(v, str) and VOICE_ID.match(v)}

    def save_voices(self, voices: dict[str, str]) -> dict[str, str]:
        with LOCK:
            merged = {**self.voices(), **{k: v for k, v in voices.items() if k in FRIENDS and VOICE_ID.match(v or "")}}
            _write(self.voices_path, merged)
        return merged

    def public(self) -> dict:
        """What the page gets: keys masked, and which friends have an ElevenLabs voice."""
        saved = self.saved()
        return {"voice_service": saved["voice_service"], "elevenlabs_key": mask(saved["elevenlabs_key"]),
                "elevenlabs_ready": bool(self.key("elevenlabs_key")), "elevenlabs_voices": sorted(self.voices()),
                "denoise": saved["denoise"]}

    def update(self, changes: dict) -> dict:
        """Save the form. Raises ValueError with the reason in words; then nothing is saved."""
        with LOCK:
            values = self.saved()
            for field, value in (changes or {}).items():
                if field not in DEFAULTS:
                    continue
                if field == "denoise":
                    values[field] = value is True
                elif not isinstance(value, str):
                    continue
                elif field in SECRET_KEYS:
                    if value.startswith("•"):
                        continue  # the masked key came back unchanged: keep the saved one
                    value = value.strip()[:400]
                    if any(ord(c) < 33 or ord(c) > 126 for c in value):
                        raise ValueError("That does not look like an API key.")
                    values[field] = value
                elif field == "voice_service":
                    if value in VOICE_SERVICES:
                        values[field] = value
            if values["voice_service"] == "elevenlabs" and not (values["elevenlabs_key"] or self.env.get(SECRET_KEYS["elevenlabs_key"])):
                raise ValueError("Paste your ElevenLabs key to use the ElevenLabs voice.")
            _write(self.path, {**values, **{k: self.box.seal(values[k]) for k in SECRET_KEYS}})
            return values
