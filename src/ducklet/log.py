"""One line of JSON on stderr per problem, for whoever started the server: when, how bad, the code, the route or
the task, the kind of error and where it was raised. Never the learner's words, a key, or a service's own text."""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable
from pathlib import Path

also: list[Callable[[dict], object]] = []  # a second place for every line (trace.py adds one when tracing is on)


def raised_at(exc: BaseException) -> str:
    """`file.py:12`, the innermost place of an error, or ""."""
    at = exc.__traceback__
    while at and at.tb_next:
        at = at.tb_next
    return f"{Path(at.tb_frame.f_code.co_filename).name}:{at.tb_lineno}" if at else ""


def log(level: str, code: str, exc: BaseException | None = None, **fields: object) -> dict:
    """Prints the line and returns it. `fields` are names and ids only: route, session, task, service, status."""
    line: dict = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "level": level, "code": code}
    line.update({k: v for k, v in fields.items() if v not in (None, "")})
    if exc is not None:
        line["type"] = type(exc).__name__
        line["at"] = raised_at(exc)
        line.update({k: v for k in ("service", "status") if (v := getattr(exc, k, None))})
    print(json.dumps(line, ensure_ascii=False), file=sys.stderr, flush=True)
    for keep in also:
        keep(line)
    return line


def warn(code: str, exc: BaseException | None = None, **fields: object) -> dict:
    """Something did not work and Ducklet went on without it."""
    return log("warning", code, exc, **fields)


def error(code: str, exc: BaseException | None = None, **fields: object) -> dict:
    return log("error", code, exc, **fields)
