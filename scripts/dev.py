"""One place to set up and run Ducklet on this computer, kept apart from any Ducklet you use yourself.

    python scripts/dev.py doctor    # what is here and what is missing; changes nothing
    python scripts/dev.py up        # .venv with the locked packages, and the commit hook of this clone
    python scripts/dev.py setup     # walks you through the keys and tools only a person can get
    python scripts/dev.py seed      # a state folder with an attempt in it, for development
    python scripts/dev.py serve     # the app on that folder (add --rules to run it without a model)
    python scripts/dev.py reset     # empties that folder, after a question
    python scripts/dev.py down      # stops the app that `serve` started; the folder stays

The development state is in .local/dev/, which git ignores: .ducklet/ and the lessons in lessons/ stay as they are.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///

from __future__ import annotations

import argparse
import getpass
import os
import re
import shutil
import signal
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / ".local" / "dev"
MARK = "made by scripts/dev.py"  # only a folder with this note in it is ever emptied
KEYS = {
    "GEMINI_API_KEY": ("Gemini, the friends' words and voices", "https://aistudio.google.com/apikey"),
    "ELEVENLABS_API_KEY": ("ElevenLabs, a warmer voice (not needed)", "https://elevenlabs.io/app/settings/api-keys"),
}
TOOLS = {
    "git": "needed for the checks",
    "uv": "makes .venv from the lock file (or use pip): https://docs.astral.sh/uv/",
    "node": "only for the checks of the page code: https://nodejs.org",
    "ffmpeg": "only for the page checks and the audio review: https://ffmpeg.org",
}


def venv_python(venv: Path = ROOT / ".venv") -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def port(text: str) -> int:
    if not text.isdecimal() or not 1024 <= int(text) <= 65535:
        raise argparse.ArgumentTypeError(f"{text!r} is not a port from 1024 to 65535")
    return int(text)


def run(*command: str | Path) -> int:
    print("$", " ".join(str(part) for part in command), flush=True)
    return subprocess.run([str(part) for part in command], cwd=ROOT, timeout=1800).returncode


# --- doctor and up -------------------------------------------------------------------------------------------------


def saved_keys(path: Path) -> set[str]:
    """The names of the keys that have a value in this .env. The values are not read into anything else."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return set()
    return {name for name in KEYS if re.search(rf"^\s*{name}\s*=\s*\S", text, re.M)}


def hook_on() -> bool:
    try:
        done = subprocess.run(["git", "config", "core.hooksPath"], cwd=ROOT, capture_output=True, text=True, timeout=10)
    except OSError:
        return False
    return done.stdout.strip() == ".githooks"


def doctor() -> int:
    """Ends with 1 only when something Ducklet itself needs is missing."""
    keys = saved_keys(ROOT / ".env") | {name for name in KEYS if os.environ.get(name)}
    new_enough = sys.version_info >= (3, 10)
    print(f"{'ok     ' if new_enough else 'MISSING'} Python {sys.version.split()[0]} (3.10 or newer)")
    for tool, why in TOOLS.items():
        print(f"{'ok     ' if shutil.which(tool) else 'not here'} {tool}{'' if shutil.which(tool) else ': ' + why}")
    ready = venv_python().exists()
    print(f"{'ok     ' if ready else 'MISSING'} .venv{'' if ready else ': run `python scripts/dev.py up`'}")
    print(f"{'ok     ' if hook_on() else 'not on '} the commit hook")
    for name, (what, _) in KEYS.items():
        print(f"{'ok     ' if name in keys else 'not set'} {name}: {what}")
    if "GEMINI_API_KEY" not in keys:
        print("        Without a key the app runs on built-in rules, or on the service saved on its Settings page.")
    return 0 if new_enough and ready else 1


def up() -> int:
    """The same packages as everywhere else: from the lock file, checked by hash."""
    if shutil.which("uv"):
        steps: list[tuple[str | Path, ...]] = [("uv", "sync", "--locked", "--extra", "dev")]
    else:
        python = venv_python()
        steps = [] if python.exists() else [(sys.executable, "-m", "venv", ".venv")]
        steps += [
            (python, "-m", "pip", "install", "--require-hashes", "-r", "requirements/pages.txt"),
            (python, "-m", "pip", "install", "--no-deps", "-e", "."),
        ]
    if (ROOT / ".git").exists():
        steps.append(("git", "config", "core.hooksPath", ".githooks"))
    for step in steps:
        if run(*step):
            print("This step failed; the ones before it are done.", file=sys.stderr)
            return 1
    print("\nReady. `python scripts/dev.py setup` for a key, `python scripts/dev.py serve` to start.")
    return 0


# --- the steps only a person can do --------------------------------------------------------------------------------


def save_key(path: Path, name: str, value: str) -> None:
    """Puts NAME=value into .env, readable by its owner only, and leaves every other line as it is."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines = [line for line in lines if not re.match(rf"\s*{name}\s*=", line)] + [f"{name}={value}"]
    half = path.with_name(path.name + ".part")
    fd = os.open(half, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")
    half.replace(path)


def setup(ask: Callable[[str], str] = input, secret: Callable[[str], str] = getpass.getpass) -> int:
    """One step at a time; Enter skips a step. A key is typed unseen, kept in .env and never printed."""
    env = ROOT / ".env"
    print("Enter skips a step. Keys go into .env on this computer, which git ignores.\n")
    for name, (what, where) in KEYS.items():
        if name in saved_keys(env):
            print(f"{name} is in .env already.\n")
            continue
        print(f"{what}\n  Get a key at {where}")
        value = secret(f"  Paste {name} (not shown): ").strip()
        if value and not re.fullmatch(r"[\x21-\x7e]{12,300}", value):
            print("  That does not look like a key. Nothing was saved.\n")
        elif value:
            save_key(env, name, value)
            print("  Saved. Settings in the app can check that it works.\n")
        else:
            print("  Skipped.\n")
    for tool in ("node", "ffmpeg"):
        if not shutil.which(tool):
            print(f"{tool} is not installed: {TOOLS[tool]}\n")
    if venv_python().exists() and ask("Install the browser for the page checks (about 150 MB)? [y/N] ").lower() == "y":
        return run(venv_python(), "-m", "playwright", "install", "chromium")
    print("Done. `python scripts/dev.py doctor` shows where things stand.")
    return 0


# --- the development state -----------------------------------------------------------------------------------------


def seed(home: Path = HOME) -> int:
    """A state folder and its own copy of the lessons, with one attempt that has been run once."""
    if (home / "state").exists():
        print(f"{home} is there already; `reset` empties it.")
        return 0
    home.mkdir(parents=True, exist_ok=True)
    (home / "README").write_text(MARK + "\n", encoding="utf-8")
    for name in ("samples", "practice"):
        shutil.copytree(ROOT / "lessons" / name, home / "lessons" / name)
    from pagekit import AppServer, Client  # the attempt is made the way a page makes it

    with AppServer(home / "state", lessons=home / "lessons", log=home / "server.log") as server:
        client = Client(server.open_url)
        body = {"lesson": "samples/04-digit-sum", "friend": "mia"}
        attempt = client.call("POST", "/code", body).data["id"]
        code = "def digit_sum(n):\n    total = 0\n    return total"
        client.call("POST", f"/code/{attempt}/run", {"code": code})
    print(f"A sample state is in {home.relative_to(ROOT) if home.is_relative_to(ROOT) else home}.")
    return 0


def serve(at: int, rules: bool, home: Path = HOME) -> int:
    if seed(home):
        return 1
    python = venv_python() if venv_python().exists() else Path(sys.executable)
    env = os.environ | {
        "PYTHONPATH": str(ROOT / "src"),
        "DUCKLET_STATE": str(home / "state"),
        "DUCKLET_LESSONS": str(home / "lessons"),
    }
    command = [str(python), "-m", "ducklet", "serve", "--port", str(at), *(["--rules"] if rules else [])]
    app = subprocess.Popen(command, cwd=ROOT, env=env)
    note = home / "serve.pid"
    note.write_text(str(app.pid), encoding="utf-8")
    try:
        return app.wait()
    except KeyboardInterrupt:
        app.wait(10)
        return 0
    finally:
        note.unlink(missing_ok=True)


def command_of(pid: int) -> str:
    done = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=10)
    return done.stdout


def down(home: Path = HOME) -> int:
    """Stops the app that `serve` started, and no other: the number must still belong to a Ducklet."""
    try:
        pid = int((home / "serve.pid").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("No app from `serve` is running.")
        return 0
    if os.name != "nt" and "ducklet serve" not in command_of(pid):
        print("The app from `serve` has ended already.")
    else:
        os.kill(pid, signal.SIGINT if os.name != "nt" else signal.SIGTERM)
        print("Stopped. The development state is kept.")
    (home / "serve.pid").unlink(missing_ok=True)
    return 0


def reset(ask: Callable[[str], str] = input, home: Path = HOME) -> int:
    note = home / "README"
    if not home.exists():
        print("There is no development state.")
        return 0
    if not note.is_file() or MARK not in note.read_text(encoding="utf-8"):
        print(f"{home} was not made by this script, so it is left alone.", file=sys.stderr)
        return 1
    if (home / "serve.pid").exists():
        print("The app is running on it: `down` first.", file=sys.stderr)
        return 1
    if ask("Delete the development state (attempts, sessions, cards)? Type yes: ").strip().lower() != "yes":
        print("Nothing was deleted.")
        return 1
    shutil.rmtree(home)
    print("Deleted. `seed` makes a new one.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("doctor", "up", "setup", "seed", "serve", "reset", "down"))
    parser.add_argument("--port", type=port, default=8766, help="for serve (default: 8766)")
    parser.add_argument("--rules", action="store_true", help="for serve: built-in rules, no model")
    args = parser.parse_args(argv)
    if args.what == "serve":
        return serve(args.port, args.rules)
    commands: dict[str, Callable[[], int]] = {
        "doctor": doctor,
        "up": up,
        "setup": setup,
        "seed": seed,
        "reset": reset,
        "down": down,
    }
    return commands[args.what]()


if __name__ == "__main__":
    raise SystemExit(main())
