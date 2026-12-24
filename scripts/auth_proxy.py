"""A small door on this computer to an OpenAI-compatible service that wants its key in another way than `Bearer`.

    FAL_KEY=... python scripts/auth_proxy.py --to https://fal.run/openrouter/router/openai/v1 --key-env FAL_KEY --auth key

It prints an address to use as the service's address (`--ai-url`, or the Address on the Settings page). It listens on
the loopback address only, behind a random path, adds the key to each request on the way out, and passes on chat
completions and the model list, nothing else. The key is read from the environment and never printed. The evals start
the same door themselves when `--auth key` or `--ai-extra` is given.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MAX_BODY = 4 * 1024 * 1024
MAX_ANSWER = 8 * 1024 * 1024
SCHEMES = {"bearer": "Bearer", "key": "Key"}
ROUTES = {("POST", "/chat/completions"), ("GET", "/models")}


def json_object(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError('expected a JSON object, for example {"service_tier": "flex"}')
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # a redirect would carry the key to another host
        return None


class AuthProxy:
    def __init__(
        self,
        to: str,
        key: str,
        *,
        auth: str = "bearer",
        extra: Mapping[str, Any] | None = None,
        port: int = 0,
        timeout: float = 300,
    ) -> None:
        self.to, self.extra, self.timeout = to.rstrip("/"), dict(extra or {}), timeout
        self.stumbles = 0  # so many of the next questions are answered with "busy": what does the app do then?
        self._header = f"{SCHEMES[auth]} {key}"
        self._path = "/" + secrets.token_urlsafe(16)
        self._server = ThreadingHTTPServer(("127.0.0.1", port), self._handler())
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}{self._path}"

    def start(self) -> AuthProxy:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def serve_forever(self) -> None:
        self._server.serve_forever()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def forward(self, method: str, route: str, body: bytes) -> tuple[int, bytes]:
        if self.stumbles > 0:
            self.stumbles -= 1
            return 503, b'{"error": {"message": "busy"}}'
        if body and self.extra:
            body = json.dumps(json.loads(body) | self.extra).encode()
        request = urllib.request.Request(
            self.to + route,
            data=body or None,
            method=method,
            headers={"Authorization": self._header, "Content-Type": "application/json", "User-Agent": "ducklet"},
        )
        try:
            with urllib.request.build_opener(_NoRedirect).open(request, timeout=self.timeout) as answer:
                return answer.status, answer.read(MAX_ANSWER)
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(MAX_ANSWER)
        except (OSError, ValueError):
            return 502, b'{"error": {"message": "the service could not be reached"}}'

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass

            def _pass_on(self) -> None:
                route = self.path.removeprefix(proxy._path)
                length = int(self.headers.get("Content-Length") or 0)
                if not self.path.startswith(proxy._path + "/") or (self.command, route) not in ROUTES:
                    status, data = 404, b"{}"
                elif not 0 <= length <= MAX_BODY:
                    status, data = 413, b"{}"
                else:
                    status, data = proxy.forward(self.command, route, self.rfile.read(length))
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _pass_on  # noqa: N815

        return Handler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--to", required=True, help="the service's address, up to and with /v1")
    parser.add_argument("--key-env", required=True, help="the environment variable that holds the key")
    parser.add_argument("--auth", choices=SCHEMES, default="key", help="the word before the key in the header")
    parser.add_argument("--extra", type=json_object, default={}, help="JSON put into every request's body")
    parser.add_argument("--port", type=int, default=0, help="the port (default: a free one)")
    args = parser.parse_args(argv)
    key = os.environ.get(args.key_env, "")
    if not key:
        print(f"{args.key_env} is not set.", file=sys.stderr)
        return 2
    if not args.to.startswith("https://"):
        print("--to must start with https://, so the key is never sent in the clear.", file=sys.stderr)
        return 2
    proxy = AuthProxy(args.to, key, auth=args.auth, extra=args.extra, port=args.port)
    print(proxy.url, flush=True)
    try:
        proxy.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
