"""The AI service, set on the Settings page: Service, Address, Model, API key, System prompt prefix and one
"Check Connection & Save".

- Services: OpenAI-compatible (a local MLX or Ollama server, or OpenAI), Anthropic, Gemini, or AI features off
  (the built-in rules).
- "Check Connection & Save" saves what is in the form, then sends one tiny request to the service. On success
  the page is offered the service's model list.
- The key is stored encrypted (secret_box.py) and only ever shown back as eight dots and its last four
  characters. A masked value sent back unchanged keeps the saved key.
"""

from __future__ import annotations

import json
import os
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from . import providers
from .config import DEFAULT_MODEL, Settings
from .secret_box import SecretBox

if TYPE_CHECKING:
    from .llm import AnyModel

PROVIDERS = ("openai", "anthropic", "gemini", "none")
DEFAULT_AI = {"provider": "none", "base_url": "http://127.0.0.1:8089/v1", "model": "default_model", "api_key": "",
              "system_prefix": ""}
SUGGESTED = {  # what the form fills in when a service is picked and the fields still hold another service's values
    "openai": {"base_url": "http://127.0.0.1:8089/v1", "model": "default_model"},
    "anthropic": {"base_url": "https://api.anthropic.com", "model": "claude-sonnet-5-5"},
    "gemini": {"base_url": "", "model": DEFAULT_MODEL},
    "none": {"base_url": "", "model": ""},
}
SECRET_KEYS = ("api_key",)
MASK = "•" * 8
LIMITS = {"base_url": 300, "model": 120, "api_key": 400, "system_prefix": 200}
LOCK = threading.Lock()
OK = re.compile(r'"ok"\s*:\s*true', re.IGNORECASE)


def mask(key: str) -> str:
    """Eight dots and the last four characters; a short key shows dots only."""
    return (MASK + (key[-4:] if len(key) >= 12 else "")) if key else ""


class AIService:
    def __init__(self, state_dir: Path):
        self.dir = Path(state_dir)
        self.path = self.dir / "ai.json"
        self._box: SecretBox | None = None

    @property
    def box(self) -> SecretBox:
        if self._box is None:
            self._box = SecretBox(self.dir)
        return self._box

    def saved(self) -> bool:
        return self.path.is_file()

    def settings(self) -> dict:
        """The stored values with the key opened. Never sent to the page."""
        values = dict(DEFAULT_AI)
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stored = {}
        values.update({k: v for k, v in stored.items() if k in DEFAULT_AI and isinstance(v, str)})
        for key in SECRET_KEYS:
            try:
                values[key] = self.box.open(values[key])
            except Exception:  # noqa: BLE001 - a key sealed with another secret.key cannot be read: treat as none
                values[key] = ""
        return values

    def public_settings(self) -> dict:
        values = self.settings()
        for key in SECRET_KEYS:
            values[key] = mask(values[key])
        return {**values, "suggested": SUGGESTED}

    def update_settings(self, changes: dict) -> dict:
        """Save the form. Raises ValueError with the reason in words; then nothing is saved.

        A masked key sent back unchanged keeps the saved key, but only for the same service at the same
        address (host and port): a key is never carried along to another service or host."""
        with LOCK:
            before = self.settings()
            values = dict(before)
            keep_key = False
            for key, value in (changes or {}).items():
                if key not in DEFAULT_AI or not isinstance(value, str):
                    continue
                if key in SECRET_KEYS and value.startswith("•"):
                    keep_key = True
                    continue
                if key == "provider" and value not in PROVIDERS:
                    continue
                values[key] = value[:LIMITS[key]] if key == "system_prefix" else value.strip()[:LIMITS.get(key, 40)]
            problem = providers.address_problem(values["base_url"])
            if problem:
                raise ValueError(problem)
            if any(ord(c) < 33 or ord(c) > 126 for c in values["api_key"]):
                raise ValueError("That does not look like an API key.")
            moved = values["provider"] != "none" and (  # turning AI off sends the key nowhere
                values["provider"] != before["provider"]
                or providers.endpoint_of(values["base_url"]) != providers.endpoint_of(before["base_url"]))
            if moved and before["api_key"] and (keep_key or "api_key" not in (changes or {})):
                raise ValueError("Paste the key for this service again: a saved key is not sent to another service or address.")
            stored = {**values, **{k: self.box.seal(values[k]) for k in SECRET_KEYS}}
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(f"ai.{os.getpid()}.{os.urandom(4).hex()}.tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                out.write(json.dumps(stored, ensure_ascii=False, indent=1) + "\n")
            tmp.replace(self.path)
            return values

    def apply(self, settings: Settings) -> None:
        """Make the running app use the stored service. Without a stored service the environment decides
        (GEMINI_API_KEY in `.env` or the shell)."""
        if not self.saved():
            return
        s = self.settings()
        settings.llm = "mock" if s["provider"] == "none" else s["provider"]
        settings.api_key, settings.base_url, settings.system_prefix = s["api_key"], s["base_url"], s["system_prefix"]
        if s["provider"] != "none" and s["model"]:
            settings.model = settings.fast_model = settings.check_model = s["model"]

    def list_models(self) -> dict:
        s = self.settings()
        if s["provider"] == "none":
            return {"models": []}
        try:
            return {"models": providers.list_models(s["provider"], base_url=s["base_url"], api_key=s["api_key"])}
        except Exception as error:  # noqa: BLE001 - the page shows the reason
            return {"models": [], "error": _plain(error, s["api_key"])}

    def check_connection(self, settings: Settings, make_model: Callable[..., AnyModel]) -> dict:
        """"Check Connection & Save": one tiny request to the configured AI."""
        s = self.settings()
        if s["provider"] == "none":
            return {"ok": False, "error": "AI is turned off. Choose an AI service in Settings."}
        try:
            model = make_model(settings)
            reply = model.ask_text("check", 'This is a connection check. Return only the JSON object {"ok":true}.', 'Return {"ok":true}.',
                                   max_tokens=400)
            if not OK.search(str(reply)):
                return {"ok": False, "error": f"Unexpected reply from the AI: {str(reply)[:80]}"}
            return {"ok": True, "reply": str(reply)[:40]}
        except Exception as error:  # noqa: BLE001 - the page shows the reason
            return {"ok": False, "error": _plain(error, s["api_key"])}


def _plain(error: Exception, key: str) -> str:
    """The reason in words, never with the key in it."""
    import urllib.error

    if isinstance(error, urllib.error.HTTPError):
        text = f"the service answered HTTP {error.code}" + (" (it refused the key)" if error.code in (401, 403) else "")
    elif isinstance(error, urllib.error.URLError):
        text = f"could not reach the service ({type(error.reason).__name__})"
    else:
        text = str(error)[:300] or type(error).__name__
    return text.replace(key, "***") if key else text
