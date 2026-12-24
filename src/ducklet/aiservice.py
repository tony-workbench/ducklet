"""The AI service, set on the Settings page: Service, Address, Model, API key, System prompt prefix and one
"Check Connection & Save".

- Services: OpenAI-compatible (a local MLX or Ollama server, or OpenAI), Anthropic, Gemini, the claude program on this
  computer (offered when it is there; it has no address and no key), or AI features off (the built-in rules).
- "Check Connection & Save" saves what is in the form, then sends one tiny request to the service. On success
  the page is offered the service's model list.
- The key is stored encrypted (secret_box.py) and only ever shown back as eight dots and its last four
  characters. A masked value sent back unchanged keeps the saved key.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from . import claude_cli, providers
from .calls import ModelError, redact
from .config import CLAUDE_MODEL, DEFAULT_MODEL, Settings
from .files import read_json, write_json
from .log import warn
from .secret_box import SecretBox

if TYPE_CHECKING:
    from .llm import AnyModel

FORMAT = 1
PROVIDERS = ("openai", "anthropic", "claude-cli", "gemini", "none")
DEFAULT_AI = {
    "provider": "none",
    "base_url": "http://127.0.0.1:8089/v1",
    "model": "default_model",
    "api_key": "",
    "system_prefix": "",
}
SUGGESTED = {  # what the form fills in when a service is picked and the fields still hold another service's values
    "openai": {"base_url": "http://127.0.0.1:8089/v1", "model": "default_model"},
    "anthropic": {"base_url": "https://api.anthropic.com", "model": CLAUDE_MODEL},
    "claude-cli": {"base_url": "", "model": CLAUDE_MODEL},
    "gemini": {"base_url": "", "model": DEFAULT_MODEL},
    "none": {"base_url": "", "model": ""},
}
SECRET_KEYS = ("api_key",)
MASK = "•" * 8
LIMITS = {"base_url": 300, "model": 120, "api_key": 400, "system_prefix": 200}
LABELS = {"base_url": "address", "model": "model name", "api_key": "key", "system_prefix": "system prompt prefix"}
LOCK = threading.Lock()
OK = re.compile(r'"ok"\s*:\s*true', re.IGNORECASE)


def mask(key: str) -> str:
    """Eight dots and the last four characters; a short key shows dots only."""
    return (MASK + (key[-4:] if len(key) >= 12 else "")) if key else ""


class AIService:
    def __init__(self, state_dir: Path) -> None:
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
        stored = read_json(self.path, {}, newest=FORMAT)
        values.update({k: v for k, v in stored.items() if k in DEFAULT_AI and isinstance(v, str)})
        for key in SECRET_KEYS:
            if values[key]:
                try:
                    values[key] = self.box.open(values[key])
                except Exception as exc:  # noqa: BLE001 - sealed with another secret.key: there is no key to use
                    warn("key_unreadable", exc, service=values["provider"])
                    values[key] = ""
        return values

    def public_settings(self) -> dict:
        values = self.settings()
        for key in SECRET_KEYS:
            values[key] = mask(values[key])
        offered = [p for p in PROVIDERS if p != "claude-cli" or p == values["provider"] or claude_cli.command()]
        return {**values, "suggested": SUGGESTED, "offered": offered}

    def with_changes(self, changes: dict) -> dict:
        """What saving the form would keep, without saving it. Raises ValueError with the reason in words.

        A masked key sent back unchanged keeps the saved key, but only for the same service at the same
        address (host and port): a key is never carried along to another service or host."""
        before = self.settings()
        values, new_key = _changed(before, changes or {})
        if values["provider"] == "claude-cli":
            values.update(base_url="", api_key="", system_prefix="", model=values["model"] or CLAUDE_MODEL)
            if not claude_cli.MODEL_NAME.fullmatch(values["model"]):
                raise ValueError("That is not the name of a Claude model.")
            return values
        problem = providers.address_problem(values["base_url"])
        if problem:
            raise ValueError(problem)
        elsewhere = values["base_url"] and not providers.is_anthropic(values["base_url"])
        if values["provider"] == "anthropic" and elsewhere and "base_url" in (changes or {}):
            raise ValueError(f"Anthropic's address is {providers.ANTHROPIC}. For another, choose OpenAI-compatible.")
        moved = values["provider"] != "none" and (  # turning AI off sends the key nowhere
            values["provider"] != before["provider"]
            or providers.endpoint_of(values["base_url"]) != providers.endpoint_of(before["base_url"])
        )
        if moved and before["api_key"] and not new_key:  # only a key typed now goes to the new place
            raise ValueError(
                "Paste the key for this service again: a saved key is not sent to another service or address."
            )
        if values["provider"] == "anthropic" and elsewhere:  # the form left the last service's address standing
            values["base_url"] = providers.ANTHROPIC
        return values

    def update_settings(self, changes: dict) -> dict:
        """Save the form. Raises ValueError with the reason in words; then nothing is saved."""
        with LOCK:
            values = self.with_changes(changes)
            sealed = {k: self.box.seal(values[k]) for k in SECRET_KEYS}
            write_json(self.path, {"format": FORMAT, **values, **sealed})
            return values

    def apply(self, settings: Settings) -> Settings:
        """The settings with the stored service in them. Without a stored service the environment decides
        (GEMINI_API_KEY in `.env` or the shell) and they come back as they are."""
        if not self.saved():
            return settings
        s = self.settings()
        off = s["provider"] == "none"
        model = "" if off else s["model"]
        return replace(
            settings,
            llm="mock" if off else s["provider"],
            api_key=s["api_key"],
            base_url=s["base_url"],
            system_prefix=s["system_prefix"],
            model=model or settings.model,
            fast_model=model or settings.fast_model,
            check_model=model or settings.check_model,
        )

    def list_models(self) -> dict:
        s = self.settings()
        if s["provider"] == "none":
            return {"models": []}
        try:
            return {"models": providers.list_models(s["provider"], base_url=s["base_url"], api_key=s["api_key"])}
        except Exception as exc:  # noqa: BLE001 - the page shows the reason
            return {"models": [], **_failed(exc)}

    def check_connection(self, settings: Settings, make_model: Callable[..., AnyModel]) -> dict:
        """ "Check Connection & Save": one tiny request to the configured AI."""
        if not settings.uses_model:
            return {"ok": False, "error": "AI is turned off. Choose an AI service in Settings.", "code": "ai_off"}
        try:
            reply = make_model(settings).ask_text(
                "check",
                'This is a connection check. Return only the JSON object {"ok":true}.',
                'Return {"ok":true}.',
                max_tokens=400,
            )
        except Exception as exc:  # noqa: BLE001 - the page shows the reason
            return {"ok": False, **_failed(exc)}
        if not OK.search(str(reply)):
            said = "The service answered, but not what was asked. Check the model name."
            return {"ok": False, "error": said, "code": "bad_answer"}
        return {"ok": True}


def _changed(before: dict[str, str], changes: dict) -> tuple[dict[str, str], bool]:
    """The saved values with the form's changes in them, and whether a key was typed."""
    values, new_key = dict(before), False
    for name, value in changes.items():
        if name not in DEFAULT_AI or not isinstance(value, str):
            continue
        if name in SECRET_KEYS and value.startswith("•"):
            continue
        if name == "provider" and value not in PROVIDERS:
            continue
        value = value if name == "system_prefix" else value.strip()
        if len(value) > LIMITS.get(name, 40):
            raise ValueError(f"The {LABELS.get(name, name)} is too long.")
        new_key = new_key or name in SECRET_KEYS
        values[name] = value
    if any(ord(c) < 33 or ord(c) > 126 for c in values["api_key"]):
        raise ValueError("That does not look like an API key.")
    return values, new_key


def _failed(exc: Exception) -> dict[str, str]:
    """The reason in words for the page; the service's own words only go to the terminal as a code."""
    warn(getattr(exc, "code", "internal"), exc, task="check")
    known = exc if isinstance(exc, ModelError) else ModelError(redact(str(exc)), "bad_answer")
    return {"error": known.words, "code": known.code}
