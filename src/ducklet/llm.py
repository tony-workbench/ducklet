"""One door to the model. Every Gemini request can be recorded and replayed by its hash, so tests and CI need no
key.

`ask_json(task, system, user)` returns the model's JSON answer as a dict; `ask_text` returns text. `task` names the
piece of text that is asked for: it labels the usage count and the trace, and the attempts of a `Budget` are
counted per task. A Gemini request is a pure function of (model, body), so the same conversation replays to the
same answers. Waiting, retrying and the kinds of failure are in calls.py.
"""

from __future__ import annotations

import copy
import hashlib
import json
import threading
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .calls import Budget, Call, DailyCap, ModelError, budget_now, calling, collecting, fetch, redact, within
from .claude_cli import ClaudeProgram
from .files import write_json
from .limits import LONG_SECONDS
from .providers import (
    GEMINI,
    OPENAI,
    AnthropicProvider,
    OpenAICompatibleProvider,
    Reply,
    _count,
    _open,
)

if TYPE_CHECKING:
    from .config import Settings

__all__ = [
    "AnyModel",
    "Budget",
    "ChatModel",
    "Model",
    "ModelError",
    "ReplayMiss",
    "Transport",
    "budget_now",
    "collecting",
    "make_model",
    "make_transport",
    "redact",
    "within",
]
LONG_ANSWER = 5000  # a longer answer (a whole lesson's points) is given LONG_SECONDS when nobody set a budget
MOST_TOKENS = 32_000  # an answer cut at its limit is asked for again with twice the room, up to this
Check = Callable[[dict], str]


class ReplayMiss(RuntimeError):
    """Replay mode has no recorded answer for a request: the prompt, the input or a setting changed."""


class GeminiTransport:
    """POSTs one generateContent request. The key goes in a header, never in the URL."""

    def __init__(self, api_key: str, timeout: float = 90.0, cap: DailyCap | None = None) -> None:
        self.api_key, self.timeout, self.cap = api_key, timeout, cap

    def post(self, model: str, body: dict) -> dict:
        url = f"{GEMINI}/v1beta/models/{urllib.parse.quote(model, safe='.-_')}:generateContent"
        headers = {"x-goog-api-key": self.api_key, "content-type": "application/json"}
        request = urllib.request.Request(url, json.dumps(body).encode("utf-8"), headers, method="POST")
        raw = fetch(request, _open, service="Gemini", timeout=self.timeout, keys=(self.api_key,), cap=self.cap)
        try:
            answer = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError) as exc:
            raise ModelError("the answer from Gemini is not JSON", "bad_answer", "Gemini") from exc
        if not isinstance(answer, dict):
            raise ModelError("the answer from Gemini is not a JSON object", "bad_answer", "Gemini")
        return answer


def request_key(model: str, body: dict) -> str:
    canonical = json.dumps({"model": model, "body": body}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class Recordings:
    """A folder of model answers: `<sha256>.json` for the first time a request is sent, `<sha256>.<n>.json`
    for its n-th repeat. A file holds the provider's answer only: no key, no headers, no request."""

    def __init__(self, folder: Path) -> None:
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
    def __init__(self, inner: Transport, folder: Path) -> None:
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
        write_json(path, dict(sorted(kept.items())))
        return answer


class ReplayTransport(Recordings):
    def post(self, model: str, body: dict) -> dict:
        path = self.path_for(model, body)
        if not path.is_file():
            raise ReplayMiss(f"no recorded answer {path.name} in {self.folder}")
        return json.loads(path.read_text(encoding="utf-8"))


def answer_text(answer: dict) -> str:
    """The words of a Gemini answer; ModelError when it holds none."""
    cands = answer.get("candidates") or []
    if not cands:
        why = (answer.get("promptFeedback") or {}).get("blockReason", "empty")
        raise ModelError(f"the model gave no answer ({why})", "bad_answer", "Gemini")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text.strip():
        why = cands[0].get("finishReason", "no reason")
        raise ModelError(f"the model's answer is empty ({why})", "bad_answer", "Gemini")
    return text


def parse_json(text: str) -> dict:
    """The JSON object in an answer, also when a code fence or a sentence stands around it."""
    body = text.strip()
    try:
        data = json.loads(body)
    except ValueError:
        start, end = body.find("{"), body.rfind("}")
        data = json.loads(body[start : end + 1] if 0 <= start < end else body)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


class _Asker:
    """What every model shares: one call at a time counted and timed, and an answer that cannot be used asked for
    again with the reason."""

    service = "the AI service"

    def __init__(self, name: str) -> None:
        self.name = name
        self.usage: dict[str, dict] = {}
        self.lock = threading.Lock()

    def _reply(self, system: str, user: str, as_json: bool, max_tokens: int) -> Reply:
        raise NotImplementedError

    def _ask(
        self, task: str, system: str, user: str, as_json: bool, max_tokens: int, budget: Budget
    ) -> tuple[Reply, Call]:
        with calling(task, self.name, self.service, budget, system) as call:
            reply = self._reply(system, user, as_json, max_tokens)
            call.input, call.output, call.cached = reply.input, reply.output, reply.cached
        with self.lock:
            row = self.usage.setdefault(
                task, {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "seconds": 0.0}
            )
            row["calls"] += 1
            row["input_tokens"] += reply.input
            row["output_tokens"] += reply.output
            row["cached_tokens"] += reply.cached
            row["seconds"] = round(row["seconds"] + call.seconds, 2)
        return reply, call

    @staticmethod
    def _budget(budget: Budget | None, max_tokens: int) -> Budget:
        return budget or budget_now() or (Budget(LONG_SECONDS) if max_tokens > LONG_ANSWER else Budget())

    def ask_text(self, task: str, system: str, user: str, max_tokens: int = 1200, budget: Budget | None = None) -> str:
        reply, _ = self._ask(task, system, user, False, max_tokens, self._budget(budget, max_tokens))
        return reply.text.strip()

    def ask_json(
        self,
        task: str,
        system: str,
        user: str,
        max_tokens: int = 4000,
        reasks: int = 1,
        check: Check | None = None,
        budget: Budget | None = None,
    ) -> dict:
        """The answer as a dict. An answer that is not JSON, or that `check` finds a problem with ("" is none), is
        asked for again with the reason, up to `reasks` times and never beyond the budget."""
        budget, prompt = self._budget(budget, max_tokens), user
        for attempt in range(reasks + 1):
            reply, call = self._ask(task, system, prompt, True, max_tokens, budget)
            try:
                data = parse_json(reply.text)
                problem = check(data) if check else ""
                cause: Exception | None = None
            except (ValueError, RecursionError) as exc:
                data, cause = {}, exc
                problem = "it was cut off" if reply.cut else "it could not be read as one JSON object"
            if not problem:
                return data
            call.unusable(problem)
            if attempt == reasks or not budget.more(task):
                code = "bad_answer" if attempt == reasks else "attempts"
                raise ModelError(f"{task}: the answer could not be used: {problem}", code, self.service) from cause
            if reply.cut:
                max_tokens = min(max_tokens * 2, MOST_TOKENS)
            prompt = f"{user}\n\nYour last answer could not be used: {problem}. Answer with the whole JSON object only."
        raise AssertionError("the loop above always ends")


class Model(_Asker):
    """A Gemini model: its name, a transport, and `thinking`, Gemini's thinking level."""

    service = "Gemini"

    def __init__(self, name: str, transport: Transport, thinking: str = "low", temperature: float = 1.0) -> None:
        super().__init__(name)
        self.transport, self.thinking, self.temperature = transport, thinking, temperature

    def body(self, system: str, user: str, as_json: bool, max_tokens: int) -> dict:
        config: dict[str, Any] = {"maxOutputTokens": max_tokens, "temperature": self.temperature}
        if as_json:
            config["responseMimeType"] = "application/json"
        if self.thinking:
            config["thinkingConfig"] = {"thinkingLevel": self.thinking}
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": config,
        }

    def _reply(self, system: str, user: str, as_json: bool, max_tokens: int) -> Reply:
        answer = self.transport.post(self.name, self.body(system, user, as_json, max_tokens))
        try:
            cut = (answer.get("candidates") or [{}])[0].get("finishReason") == "MAX_TOKENS"
            usage = answer.get("usageMetadata")
            return Reply(
                self._text(answer, cut) if as_json else answer_text(answer),
                _count(usage, "promptTokenCount"),
                _count(usage, "candidatesTokenCount") + _count(usage, "thoughtsTokenCount"),
                _count(usage, "cachedContentTokenCount"),
                cut,
            )
        except (AttributeError, TypeError, KeyError, IndexError) as exc:
            raise ModelError("the answer from Gemini has another shape", "bad_answer", self.service) from exc

    @staticmethod
    def _text(answer: dict, cut: bool) -> str:
        """The words, or "" for half an answer or none, which `ask_json` then asks for again."""
        try:
            return "" if cut else answer_text(answer)
        except ModelError:
            return ""


class ChatModel(_Asker):
    """The same door for the services in providers.py and the claude program (claude_cli.py). Not recorded or
    replayed."""

    def __init__(self, name: str, provider: AnthropicProvider | OpenAICompatibleProvider | ClaudeProgram) -> None:
        super().__init__(name)
        self.provider = provider
        self.service = getattr(provider, "service", self.service)

    def _reply(self, system: str, user: str, as_json: bool, max_tokens: int) -> Reply:
        try:
            return self.provider.complete(system, user, as_json=as_json, max_tokens=max_tokens)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
            raise ModelError("the service sent an answer that cannot be read", "bad_answer", self.service) from exc


Transport = GeminiTransport | RecordingTransport | ReplayTransport
AnyModel = Model | ChatModel


def daily_cap(settings: Settings) -> DailyCap | None:
    """The cap on requests per day, when one is set (DUCKLET_MAX_CALLS_PER_DAY)."""
    most = settings.max_calls_per_day
    return DailyCap(Path(settings.state_dir) / "usage.json", most) if most else None


def make_transport(settings: Settings, key: str | None = None) -> Transport:
    """Replay folder > recording around the real transport > the real transport."""
    if settings.replay_dir:
        return ReplayTransport(settings.replay_dir)
    key = key or settings.gemini_key()
    if not key:
        raise ModelError("GEMINI_API_KEY is not set", "no_key", "Gemini")
    inner = GeminiTransport(key, cap=daily_cap(settings))
    return RecordingTransport(inner, settings.record_dir) if settings.record_dir else inner


NO_THINKING_LEVEL = ("flash-lite", "transcribe", "gemma")  # models that take no thinkingLevel


def make_model(
    settings: Settings, name: str | None = None, transport: Transport | None = None, thinking: str | None = None
) -> AnyModel:
    name, cap = name or settings.model, daily_cap(settings)
    if transport is None and settings.llm == "anthropic":
        if not settings.api_key:
            raise ModelError("no key is set for Anthropic", "no_key", "Anthropic")
        return ChatModel(name, AnthropicProvider(name, settings.api_key, settings.base_url, cap=cap))
    if transport is None and settings.llm == "claude-cli":
        return ChatModel(name, ClaudeProgram(name, thinking or settings.thinking, cap=cap))
    if transport is None and settings.llm == "openai":
        address = settings.base_url or OPENAI
        return ChatModel(
            name, OpenAICompatibleProvider(name, address, settings.api_key, settings.system_prefix, cap=cap)
        )
    level = "" if any(tag in name for tag in NO_THINKING_LEVEL) else (thinking or settings.thinking)
    return Model(name, transport or make_transport(settings), level)
