"""The app starts with no key and serves its page, and its address opens the API."""

from __future__ import annotations

import os
import tempfile
import urllib.request
from pathlib import Path

from common import run
from pagekit import AppServer, Client


def check(root: Path) -> list[str]:
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    with tempfile.TemporaryDirectory(prefix="ducklet-verify-") as state:
        with AppServer(Path(state), lessons=root / "lessons", env=env) as server:
            with urllib.request.urlopen(server.url, timeout=10) as answer:
                page = answer.read().decode()
            wrong = [] if "Ducklet" in page else ["the page has no Ducklet in it"]
            lessons = Client(server.open_url).call("GET", "/lessons")
            if lessons.status != 200:
                wrong.append(f"the API answers {lessons.status} to the list of problems")
    return wrong


if __name__ == "__main__":
    raise SystemExit(run(check, __doc__))
