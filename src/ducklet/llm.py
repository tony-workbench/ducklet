"""One door to the model. Every request can be recorded and replayed by its hash, so tests, CI and the
published scores need no key.

`Model.ask_json(task, system, user)` returns the model's JSON answer as a dict; `ask_text` returns text.
`task` is only a label for the usage count. A request is a pure function of (model, body), so the same
conversation replays to the same answers.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .config import Settings
    from .providers import AnthropicProvider, OpenAICompatibleProvider

HOST = "generativelanguage.googleapis.com"


class ModelError(RuntimeError):
    """The model could not be reached or did not give a usable answer."""


class ReplayMiss(RuntimeError):
    """Replay mode has no recorded answer for a request: the prompt, the input or a setting changed."""


MAX_ANSWER = 8 * 1024 * 1024  # bytes read from the model's answer (speech comes back as base64 audio)
MAX_WAIT = 30  # seconds: the longest wait a busy service can ask for while a learner waits


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # a redirect would carry the key header to another host
        return None


def redact(text: str, *keys: str) -> str:
    for key in (os.environ.get("GEMINI_API_KEY", ""), *keys):
        if key:
            text = text.replace(key, "***")
    return text


class GeminiTransport:
    """POSTs one generateContent request. The key goes in a header, never in the URL. 429 and 5xx answers and
    dropped connections are tried again with backoff; anything else is a ModelError."""

    RETRY_STATUS = {429, 500, 502, 503, 504}

    def __init__(self, api_key: str, timeout: float = 90.0, retries: int = 3, backoff: float = 1.5, sleep: Callable[[float], object] = time.sleep):
        self.api_key, self.timeout, self.retries, self.backoff, self.sleep = api_key, timeout, retries, backoff, sleep

    def post(self, model: str, body: dict) -> dict:
        import http.client
        import urllib.error
        import urllib.parse
        import urllib.request

        url = f"https://{HOST}/v1beta/models/{urllib.parse.quote(model, safe='.-_')}:generateContent"
        data = json.dumps(body).encode("utf-8")
        for attempt in range(self.retries + 1):
            req = urllib.request.Request(url, data=data, method="POST",
                                         headers={"x-goog-api-key": self.api_key, "content-type": "application/json"})
            try:
                with urllib.request.build_opener(_NoRedirect).open(req, timeout=self.timeout) as resp:
                    raw = resp.read(MAX_ANSWER + 1)
                    if len(raw) > MAX_ANSWER:
                        raise ModelError("the API answer is too large")
                    answer = json.loads(raw.decode("utf-8"))
                if not isinstance(answer, dict):
                    raise ModelError("the API answer is not a JSON object")
                return answer
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = json.loads(exc.read().decode("utf-8", "replace")).get("error", {}).get("message", "")
                except Exception:  # noqa: BLE001 - the status code is enough
                    pass
                if exc.code in self.RETRY_STATUS and attempt < self.retries:
                    asked = exc.headers.get("Retry-After", "") if exc.headers else ""  # seconds; a date is left out
                    self.sleep(max(self.backoff * (2 ** attempt), min(int(asked) if asked.isdecimal() else 0, MAX_WAIT)))
                    continue
                raise ModelError(f"API error {exc.code}: {redact(detail, self.api_key)[:200]}") from exc
            except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
                if attempt < self.retries:
                    self.sleep(self.backoff * (2 ** attempt))
                    continue
                raise ModelError("could not reach the service") from exc
            except ValueError as exc:
                raise ModelError("the API answer is not JSON") from exc
        raise ModelError("unreachable")


def request_key(model: str, body: dict) -> str:
    canonical = json.dumps({"model": model, "body": body}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class Recordings:
    """A folder of model answers: `<sha256>.json` for the first time a request is sent, `<sha256>.<n>.json`
    for its n-th repeat. A file holds the provider's answer only: no key, no headers, no request."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.seen: dict[str, int] = {}
        self.lock = threading.Lock()

    def path_for(self, model: str, body: dict) -> Path:
        key = request_key(model, body)
        with self.lock:
            n = self.seen.get(key, 0) + 1
            self.seen[key] = n
        return self.folder / (f"{key}.json" if n == 1 else f"{key}.{n}.json")


class RecordingTransport(Recordings):
    def __init__(self, inner: GeminiTransport, folder: Path):
        super().__init__(folder)
        self.inner = inner
        self.folder.mkdir(parents=True, exist_ok=True)

    def post(self, model: str, body: dict) -> dict:
        answer = self.inner.post(model, body)
        path = self.path_for(model, body)
        kept = copy.deepcopy(answer)
        for cand in kept.get("candidates", []) if isinstance(kept, dict) else []:
            for part in (cand.get("content") or {}).get("parts", []):
                part.pop("thoughtSignature", None)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(kept, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(path)
        return answer


class ReplayTransport(Recordings):
    def post(self, model: str, body: dict) -> dict:
        path = self.path_for(model, body)
        if not path.is_file():
            raise ReplayMiss(f"no recorded answer {path.name} in {self.folder}")
        return json.loads(path.read_text(encoding="utf-8"))


def answer_text(answer: dict) -> str:
    cands = answer.get("candidates") or []
    if not cands:
        raise ModelError("the model gave no answer (" + str((answer.get("promptFeedback") or {}).get("blockReason", "empty")) + ")")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text.strip():
        raise ModelError(f"the model's answer is empty ({cands[0].get('finishReason', 'no reason')})")
    return text


def parse_json(text: str) -> dict:
    body = text.strip()
    if body.startswith("```"):
        body = body.split("\n", 1)[1] if "\n" in body else ""
        body = body.rsplit("```", 1)[0]
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


class Model:
    """A model name, a transport and a usage count. `thinking` is Gemini's thinking level."""

    def __init__(self, name: str, transport: Transport, thinking: str = "low", temperature: float = 1.0):
        self.name, self.transport, self.thinking, self.temperature = name, transport, thinking, temperature
        self.usage: dict[str, dict] = {}
        self.lock = threading.Lock()

    def body(self, system: str, user: str, as_json: bool, max_tokens: int) -> dict:
        config: dict = {"maxOutputTokens": max_tokens, "temperature": self.temperature}
        if as_json:
            config["responseMimeType"] = "application/json"
        if self.thinking:
            config["thinkingConfig"] = {"thinkingLevel": self.thinking}
        return {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": config}

    def _count(self, task: str, answer: dict, seconds: float) -> None:
        usage = answer.get("usageMetadata") or {}
        with self.lock:
            row = self.usage.setdefault(task, {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0})
            row["calls"] += 1
            row["input_tokens"] += int(usage.get("promptTokenCount") or 0)
            row["output_tokens"] += int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
            row["seconds"] = round(row["seconds"] + seconds, 2)

    def ask_text(self, task: str, system: str, user: str, max_tokens: int = 1200) -> str:
        t0 = time.monotonic()
        answer = self.transport.post(self.name, self.body(system, user, False, max_tokens))
        self._count(task, answer, time.monotonic() - t0)
        return answer_text(answer).strip()

    def ask_json(self, task: str, system: str, user: str, max_tokens: int = 4000, reasks: int = 1) -> dict:
        """The answer as a dict. An answer that is not JSON is asked for once more with the reason."""
        prompt = user
        for attempt in range(reasks + 1):
            t0 = time.monotonic()
            answer = self.transport.post(self.name, self.body(system, prompt, True, max_tokens))
            self._count(task, answer, time.monotonic() - t0)
            try:
                return parse_json(answer_text(answer))
            except (ValueError, ModelError) as exc:
                if attempt == reasks:
                    raise ModelError(f"{task}: the answer could not be read ({type(exc).__name__})") from exc
                prompt = user + "\n\nYour last answer could not be read as one JSON object. Answer with the JSON object only."
        raise ModelError("unreachable")


class ChatModel:
    """The same door for Anthropic and OpenAI-compatible services (providers.py). Not recorded or replayed."""

    def __init__(self, name: str, provider: AnthropicProvider | OpenAICompatibleProvider):
        self.name, self.provider = name, provider
        self.usage: dict[str, dict] = {}
        self.lock = threading.Lock()

    def _ask(self, task: str, system: str, user: str, as_json: bool, max_tokens: int) -> str:
        import urllib.error

        t0 = time.monotonic()
        try:
            text, tokens_in, tokens_out = self.provider.complete(system, user, as_json=as_json, max_tokens=max_tokens)
        except urllib.error.HTTPError as exc:
            raise ModelError(f"the service answered HTTP {exc.code}" + (" (it refused the key)" if exc.code in (401, 403) else "")) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModelError(f"could not reach the service ({type(getattr(exc, 'reason', exc)).__name__})") from exc
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
            raise ModelError("the service sent an answer that cannot be read") from exc
        with self.lock:
            row = self.usage.setdefault(task, {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0})
            row["calls"] += 1
            row["input_tokens"] += tokens_in if isinstance(tokens_in, int) and tokens_in > 0 else 0
            row["output_tokens"] += tokens_out if isinstance(tokens_out, int) and tokens_out > 0 else 0
            row["seconds"] = round(row["seconds"] + time.monotonic() - t0, 2)
        return text or ""

    def ask_text(self, task: str, system: str, user: str, max_tokens: int = 1200) -> str:
        return self._ask(task, system, user, False, max_tokens).strip()

    def ask_json(self, task: str, system: str, user: str, max_tokens: int = 4000, reasks: int = 1) -> dict:
        prompt = user
        for attempt in range(reasks + 1):
            text = self._ask(task, system, prompt, True, max_tokens)
            try:
                start, end = text.find("{"), text.rfind("}")
                return parse_json(text[start:end + 1] if 0 <= start < end else text)
            except ValueError as exc:
                if attempt == reasks:
                    raise ModelError(f"{task}: the answer could not be read") from exc
                prompt = user + "\n\nYour last answer could not be read as one JSON object. Answer with the JSON object only."
        raise ModelError("unreachable")


Transport = GeminiTransport | RecordingTransport | ReplayTransport
AnyModel = Model | ChatModel


def make_transport(settings: Settings, key: str | None = None) -> Transport:
    """Replay folder > recording around the real transport > the real transport."""
    if settings.replay_dir:
        return ReplayTransport(settings.replay_dir)
    key = key or settings.gemini_key()
    if not key:
        raise ModelError("GEMINI_API_KEY is not set")
    inner = GeminiTransport(key)
    return RecordingTransport(inner, settings.record_dir) if settings.record_dir else inner


NO_THINKING_LEVEL = ("flash-lite", "transcribe", "gemma")  # models that take no thinkingLevel


def make_model(settings: Settings, name: str | None = None, transport: Transport | None = None, thinking: str | None = None) -> AnyModel:
    name = name or settings.model
    if settings.llm in ("anthropic", "openai") and transport is None:
        from .providers import AnthropicProvider, OpenAICompatibleProvider

        if settings.llm == "anthropic":
            return ChatModel(name, AnthropicProvider(name, settings.api_key, settings.base_url))
        return ChatModel(name, OpenAICompatibleProvider(name, settings.base_url or "https://api.openai.com/v1", settings.api_key,
                                                        settings.system_prefix))
    level = "" if any(tag in name for tag in NO_THINKING_LEVEL) else (thinking or settings.thinking)
    return Model(name, transport or make_transport(settings), level)
