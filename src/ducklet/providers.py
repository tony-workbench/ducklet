"""The AI services other than Gemini, and each service's model list: Anthropic, and anything that speaks the
OpenAI chat/completions API (OpenAI, a local MLX or Ollama server, llama.cpp, vLLM). Standard library HTTP only. Gemini's own request lives in llm.py, where
its answers can be recorded and replayed.

Every provider has `complete(system, user, as_json, max_tokens) -> (text, input_tokens, output_tokens)`.
"""

from __future__ import annotations

import ipaddress
import json
import re
import urllib.error
import urllib.parse
import urllib.request


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # a redirect would carry the key header to another host
        return None


def _open(request, timeout):
    return urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout)


MAX_ANSWER = 1024 * 1024  # bytes read from a service's answer


def _read(response):
    data = response.read(MAX_ANSWER + 1)
    if len(data) > MAX_ANSWER:
        raise ValueError("the service's answer is too large")
    return json.loads(data)


def _post(url, body, headers, timeout=60):
    request = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **headers})
    with _open(request, timeout) as response:
        return _read(response)


def _get(url, headers, timeout=20):
    request = urllib.request.Request(url, headers={"User-Agent": "ducklet", **headers})
    with _open(request, timeout) as response:
        return _read(response)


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
    if not re.fullmatch(r"[a-z0-9.-]+|\[[0-9a-f:.]+\]", (url.netloc.rsplit(":", 1)[0] if url.port else url.netloc).lower()) \
            or re.fullmatch(r"\d+|0x[0-9a-f]+", host) or host.startswith(".") or ".." in host:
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
    if provider == "gemini":
        data = _get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000", {"x-goog-api-key": api_key})
        return sorted(m["name"].removeprefix("models/") for m in data.get("models", [])
                      if "generateContent" in m.get("supportedGenerationMethods", ["generateContent"]))
    if provider == "anthropic":
        base = (base_url if is_anthropic(base_url) else "https://api.anthropic.com").rstrip("/")
        data = _get(f"{base}/v1/models", {"x-api-key": api_key, "anthropic-version": "2023-06-01"})
        return sorted(m["id"] for m in data.get("data", []))
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    data = _get(base_url.rstrip("/") + "/models", headers)
    return sorted(m["id"] for m in data.get("data", []))


class AnthropicProvider:
    def __init__(self, model: str, api_key: str, base_url: str | None = None):
        self.model, self.api_key = model, api_key
        self.base_url = (base_url if is_anthropic(base_url or "") else "https://api.anthropic.com").rstrip("/")

    def complete(self, system: str, user: str, as_json: bool = True, max_tokens: int = 2048) -> tuple[str, int, int]:
        data = _post(f"{self.base_url}/v1/messages",
                     {"model": self.model, "max_tokens": max_tokens, "system": system,
                      "messages": [{"role": "user", "content": user}]},
                     {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"})
        text = "".join(block.get("text", "") for block in data["content"] if isinstance(block, dict))
        return text, _count(data.get("usage"), "input_tokens"), _count(data.get("usage"), "output_tokens")


class OpenAICompatibleProvider:
    """OpenAI, Ollama, llama.cpp server, vLLM, a local MLX server... (chat/completions)."""

    def __init__(self, model: str, base_url: str = "https://api.openai.com/v1", api_key: str = "", system_prefix: str = "", timeout: int = 300):
        self.model, self.base_url, self.api_key = model, base_url.rstrip("/"), api_key
        self.system_prefix, self.timeout = system_prefix, timeout  # e.g. "/no_think\n" turns off SmolLM3 / Qwen3 reasoning

    def complete(self, system: str, user: str, as_json: bool = True, max_tokens: int = 1500) -> tuple[str, int, int]:
        body = {"model": self.model, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": self.system_prefix + system}, {"role": "user", "content": user}]}
        if as_json:
            body["response_format"] = {"type": "json_object"}
            if "json" not in user.lower():  # OpenAI-compatible services refuse JSON mode unless a message says "json"
                body["messages"][1]["content"] += "\n\nAnswer in JSON."
        data = _post(f"{self.base_url}/chat/completions", body,
                     {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}, timeout=self.timeout)
        text = data["choices"][0]["message"]["content"]
        if isinstance(text, list):  # some services (reasoning models) answer in parts: keep the text parts
            text = "".join(part.get("text", "") for part in text if isinstance(part, dict) and part.get("type") == "text")
        if not isinstance(text, str):
            raise ValueError("the service sent no text")
        return text, _count(data.get("usage"), "prompt_tokens"), _count(data.get("usage"), "completion_tokens")


def _count(usage, key) -> int:
    """A token count from a usage block of any shape: never negative, never an error."""
    try:
        return max(0, int(usage.get(key, 0))) if isinstance(usage, dict) else 0
    except (TypeError, ValueError):
        return 0
