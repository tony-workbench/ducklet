"""What every eval that asks a real model shares: where the model is, a hard cap on calls, a run that can be stopped
and gone on with, retries, and what a report says about itself.

A run has an id made from everything that can change its result (the cases, prompts, models, service, settings and the
app's code). Its finished cases and every call it makes are written at once to `.local/evals/`, which git ignores: a
run that was stopped goes on where it was, and no finished case is paid for twice. Keys are read from the
environment and never written or printed. Progress goes to stderr; stdout holds one JSON summary.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from auth_proxy import SCHEMES, AuthProxy, json_object  # noqa: E402

from ducklet import prompting, providers  # noqa: E402
from ducklet.calls import NEEDS_YOU, DailyCap  # noqa: E402
from ducklet.config import Settings, load_settings  # noqa: E402
from ducklet.llm import AnyModel, ChatModel, ModelError, make_model  # noqa: E402

FORMAT = 2
LOCAL = ROOT / ".local" / "evals"
RESULTS = ROOT / "results"
DAY_CAP = 6000  # calls in one UTC day, over every eval on this machine
WAITS = (5.0, 20.0, 60.0)  # seconds before a case that met a busy service is tried again
FAILING = 5  # this many cases in a row without an answer from the service: stop and keep the rest for later
FATAL = {"stopped"} | NEEDS_YOU  # no use going on
PASSING = {"busy", "timeout", "unreachable"}  # the service gave no answer: not a result, and asked for again
REASK = PASSING | {"bad_answer"}  # an answer nobody can read is asked for again too, but it is a result in the end


def say(*words: object) -> None:
    print(*words, file=sys.stderr, flush=True)


def finish(summary: Mapping[str, Any]) -> None:
    """The one line on stdout, for a person or a program."""
    print(json.dumps(summary, ensure_ascii=False))


class SetupError(Exception):
    """The run cannot start; the words say what to do. The script exits with 2."""


class StopRun(Exception):
    """The run has to stop; what is finished is kept. The script exits with 3."""


# --- arguments -----------------------------------------------------------------------------------------------------


def folder(text: str) -> Path:
    path = Path(text)
    if not path.is_dir():
        raise argparse.ArgumentTypeError(f"{text} is not a folder")
    return path


def file(text: str) -> Path:
    path = Path(text)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"{text} is not a file")
    return path


def count(text: str) -> int:
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number above 0")
    return int(text)


def service_url(text: str) -> str:
    problem = providers.address_problem(text)
    if problem or not text:
        raise argparse.ArgumentTypeError(problem or "the address is empty")
    return text.rstrip("/")


def variable(text: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", text):
        raise argparse.ArgumentTypeError("name an environment variable here, never the key itself")
    return text


def add_route_args(parser: argparse.ArgumentParser, *, grader: bool = True) -> None:
    """Which service answers. Without --ai-url it is the one in the environment or .env, as for the app."""
    group = parser.add_argument_group("the AI service")
    group.add_argument("--ai-url", type=service_url, help="an OpenAI-compatible service, up to /v1")
    group.add_argument("--ai-model", default="", help="its model for the friend and the checks")
    group.add_argument("--key-env", type=variable, metavar="NAME", help="the environment variable with its key")
    group.add_argument("--auth", choices=SCHEMES, default="bearer", help="how it wants the key: `Bearer x` or `Key x`")
    group.add_argument(
        "--ai-extra", type=json_object, default={}, metavar="JSON", help="put into the body of every request"
    )
    if not grader:
        return
    group.add_argument(
        "--grader-model",
        "--grader",
        default="",
        help="the grading model (default: the auditor model); never the friend's",
    )
    group.add_argument(
        "--self-graded",
        action="store_true",
        help="let the grader be the friend's own model, when there is no other; the report says so",
    )
    group.add_argument("--grader-url", type=service_url, help="another service for the grader")
    group.add_argument("--grader-key-env", type=variable, metavar="NAME", help="the variable with its key")


def add_run_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("the run")
    group.add_argument("--dry-run", action="store_true", help="say what would be asked and how often; ask nothing")
    group.add_argument("--yes", action="store_true", help="agree to the calls the dry run shows, without a question")
    group.add_argument("--max-calls", type=count, default=None, help="stop at this many calls (default: from the plan)")
    group.add_argument("--max-calls-day", type=count, default=DAY_CAP, help=f"for all evals in a day ({DAY_CAP})")
    group.add_argument(
        "--resume", action=argparse.BooleanOptionalAction, default=True, help="go on with a stopped run (the default)"
    )
    group.add_argument("--parallel", type=count, default=4, help="cases at the same time (default: 4)")


# --- where the model is --------------------------------------------------------------------------------------------


@dataclass
class Service:
    settings: Settings = field(repr=False)  # holds the key
    provider: str
    host: str
    kind: str  # "official", "gateway" (an OpenAI-compatible service), "local" or "program" (the claude program)
    proxy: AuthProxy | None = field(default=None, repr=False)
    extra: Mapping[str, Any] = field(default_factory=dict)  # put into every request

    def public(self) -> dict[str, str]:
        return {"provider": self.provider, "host": self.host, "host_kind": self.kind}

    def close(self) -> None:
        if self.proxy:
            self.proxy.stop()


OFFICIAL = {
    "gemini": "generativelanguage.googleapis.com",
    "openai": "api.openai.com",
    "anthropic": "api.anthropic.com",
    "claude-cli": "the claude program on this computer",
}
FAMILY = {
    "gemini": ("gemini", "gemma"),
    "anthropic": ("claude",),
    "claude-cli": ("claude",),
    "openai": ("gpt", "o", "chatgpt", "ft:"),
}


def misplaced(service: Service, model: str) -> str:
    """Why this model cannot be meant for this service: with a key swapped but not the address, a request for one
    provider's model still goes to another."""
    if service.kind in ("official", "program") and not model.lower().startswith(FAMILY[service.provider]):
        return f"{model} is not a model of {service.host}. Name one of its models, or give the service with --ai-url."
    return ""


def _service(url: str, model: str, key_env: str | None, auth: str, extra: Mapping[str, Any]) -> Service:
    host = providers.host_of(url)
    local = providers.is_local(host)
    key = os.environ.get(key_env, "") if key_env else ""
    if key_env and not key:
        raise SetupError(f"{key_env} is not set: put the key of {host} in it.")
    if not key and not local:
        raise SetupError(f"Name the environment variable that holds the key of {host} with --key-env.")
    proxy = AuthProxy(url, key, auth=auth, extra=extra).start() if auth != "bearer" or extra else None
    settings = replace(
        load_settings(ROOT),
        llm="openai",
        base_url=proxy.url if proxy else url,
        api_key="" if proxy else key,
        model=model,
        fast_model=model,
        check_model=model,
    )
    kind = "local" if local else "official" if host == OFFICIAL["openai"] else "gateway"
    return Service(settings, "openai" if kind == "official" else "openai-compatible", host, kind, proxy, extra)


@dataclass
class Route:
    """The friend and the checks on one service, the grader on the same or another one."""

    friend: Service
    grader: Service
    grader_model: str

    @property
    def settings(self) -> Settings:
        return self.friend.settings

    def models(self) -> dict[str, str]:
        s = self.settings
        return {"friend": s.fast_model, "check": s.check_model, "judge": s.model, "grader": self.grader_model}

    def close(self) -> None:
        self.friend.close()
        self.grader.close()


def open_friend(args: argparse.Namespace) -> Service:
    """The service the app itself would ask, or a SetupError in one line."""
    settings = load_settings(ROOT)  # also reads .env, so a key can be kept there
    if args.ai_url:
        if not args.ai_model:
            raise SetupError("Name the service's model with --ai-model.")
        return _service(args.ai_url, args.ai_model, args.key_env, args.auth, args.ai_extra)
    if settings.llm == "anthropic" and args.key_env:  # the app itself takes this key from the Settings page only
        settings = replace(settings, api_key=os.environ.get(args.key_env, ""))
    if not settings.uses_model or not settings.key_set():
        raise SetupError(
            "No AI service: set GEMINI_API_KEY in .env, or DUCKLET_LLM=anthropic with --key-env, or name one with "
            "--ai-url and --key-env."
        )
    if settings.llm == "claude-cli":
        return Service(settings, settings.llm, OFFICIAL[settings.llm], "program")
    host = providers.host_of(settings.base_url) or OFFICIAL[settings.llm]
    kind = "official" if host == OFFICIAL[settings.llm] else "local" if providers.is_local(host) else "gateway"
    return Service(settings, settings.llm, host, kind)


def open_route(args: argparse.Namespace) -> Route:
    """The services and models of a run, or a SetupError in one line."""
    friend = open_friend(args)
    grader_model = args.grader_model or ("" if args.ai_url else friend.settings.auditor_model)
    try:
        if not grader_model:
            raise SetupError("Name the grading model with --grader-model.")
        grader = (
            _service(args.grader_url, grader_model, args.grader_key_env, "bearer", {}) if args.grader_url else friend
        )
        for service, model in ((friend, friend.settings.fast_model), (grader, grader_model)):
            if problem := misplaced(service, model):
                raise SetupError(problem)
        if grader_model == friend.settings.fast_model and not args.self_graded:
            raise SetupError(
                "The grader must be another model than the friend's: it would grade itself. With no other model at hand, "
                "--self-graded allows it and the report says so."
            )
    except SetupError:
        friend.close()
        raise
    return Route(friend, grader, grader_model)


# --- calls ---------------------------------------------------------------------------------------------------------


def private(path: Path) -> Path:
    """A folder only its owner can read, with this path in it."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def append(path: Path, line: Mapping[str, Any]) -> None:
    """Adds a line. One that a crash cut short is ended first, so that it does not take this one with it."""
    fd = os.open(private(path), os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "r+b") as out:
        torn = False
        if out.seek(0, os.SEEK_END):
            out.seek(-1, os.SEEK_END)
            torn = out.read(1) != b"\n"
        out.write(b"\n" * torn + json.dumps(line, ensure_ascii=False).encode("utf-8", "replace") + b"\n")


def read_lines(path: Path) -> list[dict[str, Any]]:
    """The lines of a JSONL file. One that a crash cut short is left out."""
    out = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    for line in text.split("\n"):
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Meter:
    """Counts every request on its way out, writes it down first, and lets none pass once a cap is reached."""

    def __init__(self, run: str, max_calls: int, max_day: int = DAY_CAP, book: Path | None = None) -> None:
        self.run, self.max_calls, self.max_day = run, max_calls, max_day
        self.book = book or LOCAL / "calls.jsonl"
        self.lock = threading.Lock()
        self.stopped = ""
        lines = read_lines(self.book)
        self.calls = sum(line.get("run") == run for line in lines)
        self.today = sum(str(line.get("at", ""))[:10] == now()[:10] for line in lines)
        self.new = 0

    def stop(self, why: str) -> None:
        self.stopped = self.stopped or why

    def _over(self, count: int) -> str:
        """Why this many more calls may not be made, or ""."""
        if self.calls + count > self.max_calls:
            return f"the cap of {self.max_calls} calls for this run is reached (--max-calls)"
        if self.today + count > self.max_day:
            return f"the cap of {self.max_day} calls for one day is reached (--max-calls-day)"
        return ""

    def _count(self, model: str) -> None:
        append(self.book, {"at": now(), "run": self.run, "model": model})
        self.calls, self.today, self.new = self.calls + 1, self.today + 1, self.new + 1

    def take(self, model: str) -> None:
        with self.lock:
            self.stopped = self.stopped or self._over(1)
            if self.stopped:
                raise ModelError(self.stopped, "stopped")
            self._count(model)

    def take_all(self, model: str, count: int) -> None:
        """Counts the requests of one batch, or none of them when they do not all fit under the caps."""
        with self.lock:
            why = self.stopped or self._over(count)
            if why:
                raise StopRun(f"{why}: the batch holds {count}")
            for _ in range(count):
                self._count(model)


class Counted:
    """The app's cap on requests, kept by the meter: `take` runs before every single one, retries included."""

    def __init__(self, meter: Meter, model: str) -> None:
        self.meter, self.model = meter, model

    def take(self) -> None:
        self.meter.take(self.model)


def counted_model(service: Service, name: str, meter: Meter) -> AnyModel:
    settings, cap = service.settings, cast(DailyCap, Counted(meter, name))
    model = make_model(settings, name)
    door = model.provider if isinstance(model, ChatModel) else model.transport
    if not hasattr(door, "cap"):  # recorded answers: nothing is sent
        raise SetupError("The evals measure a real service: unset DUCKLET_RECORD and DUCKLET_REPLAY.")
    setattr(door, "cap", cap)  # noqa: B010 - each kind of door has one
    return model


def error_code(exc: BaseException) -> str:
    """One word for what went wrong. A quota per minute is a busy service; a quota that is used up ends the run."""
    code = str(getattr(exc, "code", "") or "bad_answer")
    return "busy" if code == "quota" and getattr(exc, "transient", False) else code


class Watched:
    """A model for one case: the same `ask_json`, with every failure written down. The app says a fixed line when a
    call fails, which is right for a learner and would look like a perfect line here."""

    def __init__(self, model: AnyModel, meter: Meter, errors: list[str]) -> None:
        self._model, self._meter, self.errors = model, meter, errors

    def __getattr__(self, name: str) -> Any:
        return getattr(self._model, name)

    def _ask(self, method: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return getattr(self._model, method)(*args, **kwargs)
        except Exception as exc:
            code = error_code(exc)
            self.errors.append(code)
            if code in FATAL:
                self._meter.stop(f"the service answered: {code}")
            raise

    def ask_json(self, *args: Any, **kwargs: Any) -> Any:
        return self._ask("ask_json", *args, **kwargs)

    def ask_text(self, *args: Any, **kwargs: Any) -> Any:
        return self._ask("ask_text", *args, **kwargs)


@dataclass
class Tried:
    value: Any
    error: str  # "" when the value can be used


@dataclass
class Bench:
    """The models of a run, and how often a case that met a busy service is tried again."""

    models: Mapping[str, AnyModel]
    meter: Meter
    waits: Sequence[float] = WAITS
    sleep: Callable[[float], object] = time.sleep

    def attempt(self, work: Callable[..., Any], roles: Sequence[str], good: Callable[[Any], bool] = bool) -> Tried:
        """`work(model, ...)` with the models of these roles. A result that is not `good` after a passing failure is
        tried again, each time after a longer wait; a refused key or an empty account stops the whole run."""
        value, error = None, ""
        for pause in (0.0, *self.waits):
            if pause:
                self.sleep(pause)
            errors: list[str] = []
            try:
                value = work(*(Watched(self.models[role], self.meter, errors) for role in roles))
                if good(value):
                    return Tried(value, "")
            except ModelError as exc:
                value = None
                errors = errors or [error_code(exc)]
            if self.meter.stopped:
                raise StopRun(self.meter.stopped)
            error = next((e for e in errors if e in PASSING), errors[-1] if errors else "bad_answer")
            if error not in REASK:
                break
        return Tried(value, error)


def probe(route: Route, bench: Bench) -> None:
    """Before the real work: does each service take the key and offer the model? The model list costs nothing; one
    short question does the rest."""
    for role, service, name in (
        ("friend", route.friend, route.settings.fast_model),
        ("grader", route.grader, route.grader_model),
    ):
        settings = service.settings
        key = settings.gemini_key() if settings.llm == "gemini" else settings.api_key
        base = settings.base_url or "https://api.openai.com/v1"
        try:
            offered = providers.list_models(settings.llm, base_url=base, api_key=key)
        except Exception:  # noqa: BLE001 - not every service has a list; the question below decides
            offered = []
        if offered and name not in offered:
            raise SetupError(f"{service.host} does not offer {name}.")
        ask = lambda m: m.ask_json("probe", 'Answer with {"ok": true}.', "Ready?", max_tokens=300)  # noqa: E731
        tried = bench.attempt(ask, [role], good=lambda v: isinstance(v, dict))
        if tried.error:
            raise StopRun(f"{service.host} did not answer for {name}: {tried.error}")
        say(f"{role}: {name} at {service.host} answers")


# --- a run that can go on -------------------------------------------------------------------------------------------


def digest(value: object, size: int = 12) -> str:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:size]


def lessons_version(folder: Path, ids: Iterable[str]) -> str:
    """A hash of the lessons a run is about: their texts, and their points, tests and starter lines."""
    files = [folder / f"{i}{end}" for i in sorted(set(ids)) for end in (".md", ".rubric.json")]
    return digest([(f.name, f.read_text(encoding="utf-8") if f.is_file() else None) for f in files])


def code_version() -> str:
    """A hash of the app's Python code. A commit can be rewritten; the code it holds cannot."""
    files = sorted((ROOT / "src" / "ducklet").rglob("*.py"))
    return digest("\n".join(f"{f.relative_to(ROOT)} {digest(f.read_text(encoding='utf-8'), 64)}" for f in files))


def _git(*args: str) -> str:
    """What git says. A report must not say "nothing changed" because git failed."""
    try:
        done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        raise StopRun(
            f"git {args[0]} did not run ({type(exc).__name__}): a report names the commit it is from"
        ) from exc
    if done.returncode:
        raise StopRun(f"git {args[0]} failed ({done.returncode}): a report names the commit it is from")
    return done.stdout.strip()


def made() -> dict[str, Any]:
    """When a report was made (UTC) and from which code, so a number can be traced to what gave it."""
    return {
        "at": now(),
        "commit": _git("rev-parse", "--short", "HEAD"),
        "changed": bool(_git("status", "--porcelain", "--", "src", "scripts", "lessons")),
        "code": code_version(),
    }


TRIAL: dict[str, str] = {}  # texts prompt_ab.py has put in place of the app's, by name


def prompt_texts() -> dict[str, str]:
    """Every prompt of the app, by name (prompting.py), with the ones under trial in place of theirs."""
    return {name: prompt.text for name, prompt in prompting.prompts().items()} | TRIAL


def prompt_versions(texts: Mapping[str, str] | None = None) -> dict[str, str]:
    return {name: digest(text) for name, text in sorted((texts or prompt_texts()).items())}


def rubric_version(name: str, *texts: str) -> str:
    """A name for the grader's question that changes with its words, so scores of two rubrics are never mixed."""
    return f"{name}-{digest(chr(10).join(texts), 8)}"


class Progress:
    """The finished cases of one run, one JSON line each, written the moment a case is done."""

    def __init__(
        self, kind: str, identity: Mapping[str, Any], *, resume: bool = True, home: Path | None = None
    ) -> None:
        home = home or LOCAL
        self.run = f"{kind}-{digest(identity)}"
        n = 1
        while not resume and (home / f"{self.run}.jsonl").exists():
            n += 1
            self.run = f"{kind}-{digest(identity)}-{n}"
        self.path = home / f"{self.run}.jsonl"
        self.lock = threading.Lock()
        self.done: dict[str, Any] = {}
        self.notes: dict[str, Any] = {}
        lines = read_lines(self.path)
        for line in lines:
            if "done" in line:
                self.done[line["done"]] = line["row"]
            elif "note" in line:
                self.notes[line["note"]] = line["value"]
        if not lines:
            append(self.path, {"run": self.run, "at": now(), "identity": digest(identity)})

    def keep(self, key: str, row: object) -> None:
        with self.lock:
            append(self.path, {"done": key, "at": now(), "row": row})
            self.done[key] = row

    def note(self, name: str, value: object) -> None:
        with self.lock:
            append(self.path, {"note": name, "at": now(), "value": value})
            self.notes[name] = value


def run_all(
    items: Mapping[str, Any],
    work: Callable[[str, Any], tuple[Any, bool]],
    progress: Progress,
    *,
    parallel: int = 4,
    label: str = "cases",
) -> dict[str, Any]:
    """`work(key, item) -> (row, final)` for every item that is not finished yet. A row that is not final (the service
    gave no answer) is in the result and asked for again next time."""
    rows = {key: progress.done[key] for key in items if key in progress.done}
    left = [key for key in items if key not in rows]
    if rows and left:
        say(f"{label}: going on, {len(rows)} of {len(items)} are finished")
    in_a_row = 0
    with ThreadPoolExecutor(parallel) as pool:
        waiting: dict[Future[tuple[Any, bool]], str] = {}
        queue = iter(left)
        try:
            while True:
                for key in queue:
                    waiting[pool.submit(work, key, items[key])] = key
                    if len(waiting) >= parallel:
                        break
                if not waiting:
                    return {key: rows[key] for key in items}
                for future in wait(waiting, return_when=FIRST_COMPLETED).done:
                    key = waiting.pop(future)
                    rows[key], final = future.result()
                    in_a_row = 0 if final else in_a_row + 1
                    if final:
                        progress.keep(key, rows[key])
                    say(f"{label}: {len(rows)} of {len(items)}{'' if final else f' ({key}: no answer)'}")
                if in_a_row >= FAILING:
                    raise StopRun(f"{FAILING} {label} in a row got no answer from the service")
        finally:
            for future, key in waiting.items():  # what is already on its way is paid for: keep it
                try:
                    row, final = future.result()
                except Exception:  # noqa: BLE001 - the run is stopping for a reason of its own
                    continue
                if final:
                    progress.keep(key, row)


def agreed(yes: bool, words: str) -> str:
    """How a person said yes to spending what `words` says, or a SetupError: nothing is spent without it."""
    say(words)
    if yes:
        return "--yes"
    if not sys.stdin.isatty():
        raise SetupError("Nothing was sent. Add --yes to agree to this.")
    say("Start? Type yes: ")
    if sys.stdin.readline().strip().lower() != "yes":
        raise SetupError("Not started.")
    return "typed yes"


def approve(args: argparse.Namespace, plan: Mapping[str, Any], cap: int, progress: Progress) -> None:
    """The yes to this plan is kept with the run, and holds for this run only."""
    made()  # the report needs it at the end: what is missing is found before anything is paid for
    words = f"About {plan['calls_expected']} calls, never more than {cap}, to {plan['service']['host']}."
    by = agreed(args.yes, words)
    progress.note("approved", {"by": by, "at": now(), "expected": plan["calls_expected"], "cap": cap})


def spent(script: str, by: str, unit: str, approved: float | None, used: float) -> None:
    """What a script was allowed to spend and what it did, in .local/evals/spent.jsonl."""
    row = {"at": now(), "script": script, "by": by, "unit": unit, "approved": approved, "used": used}
    append(LOCAL / "spent.jsonl", row)


def usage(models: Iterable[AnyModel]) -> dict[str, int]:
    """Tokens the services reported in this process."""
    rows = [row for model in models for row in model.usage.values()]
    return {k: sum(int(row.get(k, 0)) for row in rows) for k in ("input_tokens", "output_tokens")}


def environment() -> dict[str, Any]:
    """Where something was measured: enough to compare two runs, nothing that names the computer or its owner."""
    return {
        "system": f"{platform.system()} {platform.machine()}",
        "cores": os.cpu_count(),
        "python": platform.python_version(),
    }


def about(route: Route, progress: Progress, bench: Bench) -> dict[str, Any]:
    """What a report says about the run that made it."""
    s = route.settings
    return {
        "format": FORMAT,
        "made": made(),
        "run": progress.run,
        "models": route.models(),
        "services": {"friend": route.friend.public(), "grader": route.grader.public()},
        **({"self_graded": True} if route.grader_model == s.fast_model else {}),
        "thinking": s.thinking
        if s.llm in ("gemini", "claude-cli")
        else str(route.friend.extra.get("reasoning_effort") or "the service's default"),
        "calls": {"made": bench.meter.calls, "cap": bench.meter.max_calls, **usage(set(bench.models.values()))},
        "approved": progress.notes.get("approved"),
        "prompts": prompt_versions(),
    }


def write_report(path: Path, report: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    half = path.with_name(path.name + ".part")
    half.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    half.replace(path)


def log_prompts(report: Mapping[str, Any], result: Mapping[str, Any], out: Path, texts: Mapping[str, str]) -> None:
    """The library of prompts, for reports that are kept in results/: every text a finished run used, once, and one
    line per run with what it scored."""
    if RESULTS.resolve() not in out.resolve().parents:
        return
    home = RESULTS / "prompts"
    home.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        kept = home / f"{name}-{digest(text)}.txt"
        if not kept.exists():
            kept.write_text(text + "\n", encoding="utf-8")
    log = home / "log.jsonl"
    if any(line.get("run") == report["run"] for line in read_lines(log)):
        return
    line = {k: report[k] for k in ("run", "made", "models", "rubric")}
    with log.open("a", encoding="utf-8") as book:
        book.write(json.dumps(line | {"prompts": prompt_versions(texts), "result": result}, ensure_ascii=False) + "\n")


def guarded(work: Callable[[], int]) -> int:
    """Runs a script's work: a set-up problem is one line and exit 2, a stop is one line and exit 3."""
    try:
        return work()
    except SetupError as exc:
        say(str(exc))
        return 2
    except StopRun as exc:
        say(f"Stopped: {exc}. What is finished is kept; the same command goes on from there.")
        finish({"stopped": str(exc)})
        return 3
    except KeyboardInterrupt:
        say("Stopped. What is finished is kept; the same command goes on from there.")
        finish({"stopped": "interrupted"})
        return 3
