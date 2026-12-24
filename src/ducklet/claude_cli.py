"""Claude through the `claude` program the learner is signed in to on this computer: no key, their own Claude plan.

Each call starts the program once, in an empty folder of its own, with no tools, no MCP servers, none of the user's
settings or instructions, and no saved session. Ducklet's instructions are in a private file and the learner's words
go in by stdin, so neither shows in the list of processes. The program gets only the few variables in KEPT: a key or
an address for Anthropic in the environment never reaches it. Which program is run and how is fixed here; the page
chooses the model's name only.

Waiting, trying again and stopping are those of calls.py; a stopped or late call ends the program and all it started.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any

from .calls import Budget, DailyCap, ModelError, trying
from .config import environment
from .limits import MAX_MODEL_ANSWER
from .providers import JSON_ONLY, Reply, _count

SERVICE = "Claude"
MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}")  # it stands in the command line
AT_ONCE = 3  # programs running at the same time: each is a whole process, and they share one plan
RUNNING = threading.BoundedSemaphore(AT_ONCE)
EFFORT = {"minimal": "low"}  # Ducklet's thinking levels are the program's, but for this one
KEPT = (
    *("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR"),
    *("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy", "NODE_EXTRA_CA_CERTS"),
    # Windows
    *("USERPROFILE", "USERNAME", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES"),
    *("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "CLAUDE_CODE_GIT_BASH_PATH"),
)
# What the program would do by itself with words in the text: attach a file, think longer, answer with another model.
QUIET = {
    "CLAUDE_CODE_DISABLE_ATTACHMENTS": "1",
    "CLAUDE_CODE_DISABLE_FILE_MENTIONS": "1",
    "CLAUDE_CODE_DISABLE_ULTRATHINK": "1",
    "CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_MAX_RETRIES": "1",  # Ducklet tries again itself, within the time of the request
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
}
# "@" and a path in the text is read by the program as "attach this file". The switches above turn that off; a blank
# after the "@" keeps it off in a version that does not know them. `@property` and `a @ b` stay as they are.
MENTION = re.compile(r"""@(?=["'(<]?(?:\.|~|[^\s"']*[/\\:])|["'])""")
MAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]*\w")
FOLDER = "duck-claude-"
SIGNED_OUT = re.compile(
    r"not logged in|please run /login|invalid authentication|oauth token|authentication_error", re.I
)
USED_UP = re.compile(
    r"(hit|reached) your .{0,40}limit|usage limit|limit reached|out of (extra )?usage|limit .{0,5}resets", re.I
)


def command() -> list[str]:
    """The program as it is found on the PATH, or [] when it is not there. One in the current folder does not count."""
    found = shutil.which("claude")
    return [found] if found and os.path.isabs(found) else []


def as_words(text: str) -> str:
    """The text as nothing but words: no file is named to the program, and no line of it is one of its commands."""
    text = MENTION.sub("@ ", text)
    return f"The text:\n{text}" if text.lstrip()[:1] in ("/", "!", "#") else text


def told_by_the_program(said: str, sent: str) -> bool:
    """Does the answer repeat what the program adds to every call by itself: the account's e-mail address, the folder,
    today's date? What stands in the text that was sent may be repeated."""
    today = date.today()
    days = (today.isoformat(), f"{today:%B} {today.day}", f"{today.day} {today:%B}")
    mails = {mail.lower() for mail in MAIL.findall(said)} - {mail.lower() for mail in MAIL.findall(sent)}
    return bool(mails) or any(word in said and word not in sent for word in (FOLDER, *days))


def _environment() -> dict[str, str]:
    now = environment()
    return {name: now[name] for name in KEPT if name in now} | QUIET


def _end(proc: subprocess.Popen[bytes]) -> None:
    """Ends the program and everything it started."""
    if os.name == "nt":  # `claude` may be a script there, with the real program as its child
        taskkill = Path(environment().get("SYSTEMROOT", r"C:\Windows")) / "System32" / "taskkill.exe"
        try:
            subprocess.run([str(taskkill), "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            pass  # the kill below still ends the program itself
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass  # it has already ended
    proc.kill()


def _answer(out: bytes) -> dict[str, Any]:
    """The result among the lines the program printed; it may warn of something first. {} when there is none."""
    for line in reversed(out.decode("utf-8", "replace").splitlines()):
        try:
            data = json.loads(line) if line.lstrip()[:1] in ("{", "[") else None
        except (ValueError, RecursionError):
            continue
        for row in reversed(data if isinstance(data, list) else [data]):
            if isinstance(row, dict) and row.get("type") == "result":
                return row
    return {}


def _failed(row: dict[str, Any], also: bytes) -> ModelError:
    """What went wrong, from the status and the words of the program. Its words stay out of the message."""
    said = str(row.get("result") or "") or also.decode("utf-8", "replace")[-2000:]
    status = _count(row, "api_error_status")
    if status == 401 or SIGNED_OUT.search(said):
        return ModelError("the claude program is not signed in", "signed_out", SERVICE, status=status)
    if USED_UP.search(said):
        return ModelError("the Claude plan has reached its usage limit", "usage_limit", SERVICE, status=status)
    if status in (403, 404):
        code = "no_model" if status == 404 else "no_access"
        return ModelError(f"the claude program answered {status}", code, SERVICE, status=status)
    if status in (408, 429) or status >= 500:
        return ModelError(f"the claude program answered {status}", "busy", SERVICE, True, status)
    return ModelError("the claude program gave no answer", "bad_answer", SERVICE, status=status)


class ClaudeProgram:
    """One question, one start of the program."""

    service = SERVICE

    def __init__(self, model: str, effort: str = "low", timeout: float = 90, cap: DailyCap | None = None) -> None:
        if not MODEL_NAME.fullmatch(model):
            raise ModelError("that is not the name of a model", "no_model", SERVICE)
        self.model, self.effort, self.timeout, self.cap = model, EFFORT.get(effort, effort), timeout, cap

    def complete(self, system: str, user: str, as_json: bool = True, max_tokens: int = 2048) -> Reply:
        """`max_tokens` is not kept: the program has no such setting. The time limit is what ends a long answer."""
        found = command()
        if not found:
            raise ModelError("there is no claude program", "no_program", SERVICE)
        told = f"{system}\n\n{JSON_ONLY}" if as_json else system
        row = trying(
            lambda seconds, budget: self._one(found, told, as_words(user), seconds, budget),
            service=SERVICE,
            timeout=self.timeout,
            cap=self.cap,
        )
        if row.get("stop_reason") == "refusal":
            raise ModelError("Claude refused to answer", "bad_answer", SERVICE)
        text = str(row.get("result") or "")
        if told_by_the_program(text, told + user):
            raise ModelError("the answer holds what the claude program adds by itself", "bad_answer", SERVICE)
        usage = row.get("usage")
        read = _count(usage, "cache_read_input_tokens")
        return Reply(
            text,
            _count(usage, "input_tokens") + read + _count(usage, "cache_creation_input_tokens"),
            _count(usage, "output_tokens"),
            read,
            row.get("stop_reason") == "max_tokens",
        )

    def _arguments(self, told: Path) -> list[str]:
        return [
            *("-p", "--output-format", "json", "--model", self.model, "--effort", self.effort),
            *("--system-prompt-file", str(told), "--tools", "", "--strict-mcp-config", "--setting-sources", ""),
            *("--no-session-persistence", "--disable-slash-commands", "--no-chrome"),
        ]

    def _one(self, found: list[str], system: str, user: str, seconds: float, budget: Budget) -> dict[str, Any]:
        end = time.monotonic() + seconds
        while not RUNNING.acquire(timeout=0.05):
            budget.check()
            if time.monotonic() >= end:
                raise ModelError("no turn for the claude program came up", "busy", SERVICE, True)
        try:
            with tempfile.TemporaryDirectory(prefix=FOLDER, ignore_cleanup_errors=True) as home:
                told, empty = Path(home) / "system.txt", Path(home) / "empty"
                told.write_text(system, encoding="utf-8")
                empty.mkdir()
                return self._run([*found, *self._arguments(told)], empty, user, end, budget)
        finally:
            RUNNING.release()

    def _run(self, argv: list[str], folder: Path, user: str, end: float, budget: Budget) -> dict[str, Any]:
        try:
            proc = subprocess.Popen(
                argv,
                cwd=folder,
                env=_environment(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=os.name != "nt",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            raise ModelError("the claude program could not be started", "no_program", SERVICE) from exc
        with proc, budget.closing(lambda: _end(proc)):
            try:
                budget.check()  # stopped just before `closing` knew of the program
                out, err = proc.communicate(user.encode("utf-8", "replace"), max(0.05, end - time.monotonic()))
            except subprocess.TimeoutExpired as exc:
                raise ModelError("the claude program did not answer in time", "timeout", SERVICE, True) from exc
            finally:
                if proc.poll() is None:
                    _end(proc)
        budget.check()
        row = _answer(out)
        if not row or row.get("is_error") or proc.returncode:
            raise _failed(row, err)
        if len(out) > MAX_MODEL_ANSWER:
            raise ModelError("the answer from Claude is too large", "bad_answer", SERVICE)
        return row
