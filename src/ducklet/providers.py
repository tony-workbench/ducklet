"""The AI services other than Gemini, and each service's model list: Anthropic, and anything that speaks the
OpenAI chat/completions API (OpenAI, a local MLX or Ollama server, llama.cpp, vLLM). Standard library HTTP only.
Gemini's own request lives in llm.py, where its answers can be recorded and replayed.

Every provider has `complete(system, user, as_json, max_tokens) -> Reply`. Sending, waiting and trying again is
calls.fetch for all of them.
"""

from __future__ import annotations

import ipaddress
import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from .calls import DailyCap, ModelError, fetch
from .pool import open_url

ANTHROPIC = "https://api.anthropic.com"
OPENAI = "https://api.openai.com/v1"
GEMINI = "https://generativelanguage.googleapis.com"
JSON_ONLY = "Answer with one JSON object and nothing else: no words before or after it, no code fence."


@dataclass(frozen=True)
class Reply:
    """What a model answered, in one shape whatever the service: the text, the tokens, and whether the answer was
    cut at its length limit. `cached` is the part of `input` the service had read before."""

    text: str
    input: int = 0
    output: int = 0
    cached: int = 0
    cut: bool = False


def _open(request: urllib.request.Request, timeout: float) -> Any:
    return open_url(request, timeout)


def _json(request: urllib.request.Request, service: str, timeout: float, key: str, cap: DailyCap | None = None) -> Any:
    raw = fetch(request, _open, service=service, timeout=timeout, keys=(key,), cap=cap)
    try:
        return json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ModelError(f"the answer from {service} is not JSON", "bad_answer", service) from exc


def _post(
    url: str,
    body: dict,
    headers: dict,
    *,
    service: str,
    key: str = "",
    timeout: float = 60,
    cap: DailyCap | None = None,
) -> Any:
    sent = {"Content-Type": "application/json", "User-Agent": "ducklet", **headers}
    return _json(
        urllib.request.Request(url, json.dumps(body).encode(), sent, method="POST"), service, timeout, key, cap
    )


def _get(url: str, headers: dict, *, service: str, key: str = "", timeout: float = 20) -> Any:
    return _json(urllib.request.Request(url, headers={"User-Agent": "ducklet", **headers}), service, timeout, key)


def host_of(address: str) -> str:
    return (urllib.parse.urlsplit(address or "").hostname or "").lower()


def endpoint_of(address: str) -> str:
    """host:port of an address, with the scheme's usual port when none is given."""
    url = urllib.parse.urlsplit(address or "")
    try:
        port = url.port
    except ValueError:
        port = None
    host = (url.hostname or "").lower()
    return f"{host}:{port or (443 if url.scheme == 'https' else 80)}" if host else ""


def is_local(host: str) -> bool:
    """This computer or a private network address, where plain http is normal for a local model server."""
    if host in ("localhost",) or host.endswith(".localhost") or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (ip.is_loopback or ip.is_private) and not ip.is_link_local


def address_problem(address: str) -> str:
    """Why an Address cannot be used, in words; empty when it is fine. An empty address is fine (the default)."""
    if not address:
        return ""
    url = urllib.parse.urlsplit(address)
    host = (url.hostname or "").lower()
    if url.scheme not in ("http", "https") or not host:
        return "The address must start with http:// or https://."
    if url.username or url.password or "@" in address or "\\" in address:
        return "The address must not contain a user name or password."
    if (
        not re.fullmatch(
            r"[a-z0-9.-]+|\[[0-9a-f:.]+\]", (url.netloc.rsplit(":", 1)[0] if url.port else url.netloc).lower()
        )
        or re.fullmatch(r"\d+|0x[0-9a-f]+", host)
        or host.startswith(".")
        or ".." in host
    ):
        return "The address has a host name that cannot be used."
    if url.query or url.fragment:
        return "The address must not contain ? or #."
    try:
        if ipaddress.ip_address(host).is_link_local:
            return "That address cannot be used."
    except ValueError:
        pass
    if url.scheme == "http" and not is_local(host):
        return "Use https:// for a service that is not on this computer or your own network."
    return ""


def is_anthropic(address: str) -> bool:
    host = host_of(address)
    return host == "anthropic.com" or host.endswith(".anthropic.com")


def list_models(provider: str, *, base_url: str = "", api_key: str = "") -> list[str]:
    """Model IDs the configured service offers."""
    if provider == "claude-cli":
        return []  # the program does not list them
    if provider == "gemini":
        url = f"{GEMINI}/v1beta/models?pageSize=1000"
        data = _get(url, {"x-goog-api-key": api_key}, service="Gemini", key=api_key)
        return sorted(
            m["name"].removeprefix("models/")
            for m in data.get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", ["generateContent"])
        )
    if provider == "anthropic":
        url = f"{anthropic_address(base_url)}/v1/models"
        headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
        return sorted(m["id"] for m in _get(url, headers, service="Anthropic", key=api_key).get("data", []))
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    data = _get(base_url.rstrip("/") + "/models", headers, service="the AI service", key=api_key)
    return sorted(m["id"] for m in data.get("data", []))


def anthropic_address(address: str | None) -> str:
    """Anthropic's own address, or the given one when it is Anthropic's too. Any other is an error: the key is not
    sent there, and nothing else is asked in its place."""
    if not address:
        return ANTHROPIC
    if not is_anthropic(address):
        raise ModelError("the address is not one of Anthropic's", "bad_address", "Anthropic")
    return address.rstrip("/")


class AnthropicProvider:
    service = "Anthropic"

    def __init__(
        self, model: str, api_key: str, base_url: str | None = None, timeout: float = 90, cap: DailyCap | None = None
    ) -> None:
        self.model, self.api_key, self.timeout, self.cap = model, api_key, timeout, cap
        self.base_url = anthropic_address(base_url)

    def complete(self, system: str, user: str, as_json: bool = True, max_tokens: int = 2048) -> Reply:
        # The service has no JSON switch without a full schema, and its newest models refuse a forced tool or a
        # begun answer, so the wish is a sentence at the end of the system prompt.
        body = {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": f"{system}\n\n{JSON_ONLY}" if as_json else system,
            "messages": [{"role": "user", "content": user}],
        }
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
        url = f"{self.base_url}/v1/messages"
        data = _post(url, body, headers, service=self.service, key=self.api_key, timeout=self.timeout, cap=self.cap)
        if data.get("stop_reason") == "refusal":
            raise ModelError("Anthropic's model refused to answer", "bad_answer", self.service)
        text = "".join(b.get("text", "") for b in data["content"] if isinstance(b, dict) and b.get("type") == "text")
        usage = data.get("usage")
        read, wrote = _count(usage, "cache_read_input_tokens"), _count(usage, "cache_creation_input_tokens")
        return Reply(
            text,
            _count(usage, "input_tokens") + read + wrote,  # this service counts the cached part apart
            _count(usage, "output_tokens"),
            read,
            data.get("stop_reason") == "max_tokens",
        )


class OpenAICompatibleProvider:
    """OpenAI, Ollama, llama.cpp server, vLLM, a local MLX server... (chat/completions)."""

    service = "the AI service"

    def __init__(
        self,
        model: str,
        base_url: str = OPENAI,
        api_key: str = "",
        system_prefix: str = "",
        timeout: float = 300,
        cap: DailyCap | None = None,
    ) -> None:
        self.model, self.base_url, self.api_key = model, base_url.rstrip("/"), api_key
        self.system_prefix = system_prefix  # e.g. "/no_think\n" turns off SmolLM3 / Qwen3 reasoning
        self.timeout, self.cap = timeout, cap

    def complete(self, system: str, user: str, as_json: bool = True, max_tokens: int = 1500) -> Reply:
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": self.system_prefix + system}, {"role": "user", "content": user}],
        }
        if as_json:
            body["response_format"] = {"type": "json_object"}
            if "json" not in user.lower():  # OpenAI-compatible services refuse JSON mode unless a message says "json"
                body["messages"][1]["content"] += "\n\nAnswer in JSON."
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        url = f"{self.base_url}/chat/completions"
        data = _post(url, body, headers, service=self.service, key=self.api_key, timeout=self.timeout, cap=self.cap)
        choice = data["choices"][0]
        text = choice["message"]["content"]
        if isinstance(text, list):  # some services (reasoning models) answer in parts: keep the text parts
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict) and p.get("type") == "text")
        cut = choice.get("finish_reason") == "length"
        if not isinstance(text, str) and not cut:
            raise ValueError("the service sent no text")
        usage = data.get("usage")
        details = usage.get("prompt_tokens_details") if isinstance(usage, dict) else None
        return Reply(
            text or "",
            _count(usage, "prompt_tokens"),
            _count(usage, "completion_tokens"),
            _count(details, "cached_tokens"),
            cut,
        )


def _count(usage: object, key: str) -> int:
    """A token count from a usage block of any shape: never negative, never an error."""
    try:
        return max(0, int(usage.get(key, 0))) if isinstance(usage, dict) else 0
    except (TypeError, ValueError):
        return 0
