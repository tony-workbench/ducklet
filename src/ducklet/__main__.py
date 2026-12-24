"""`python -m ducklet <command>`: serve the app, list the problems, prepare a problem, make problems from homework
pages, list flagged lines, show a session's trace, make the review audio of the cards due today, clear up."""

from __future__ import annotations

import argparse
import re
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from . import __version__
from .config import Settings, SettingsError, load_settings


def _say(text: str) -> None:
    print(text, file=sys.stderr)


def _with_service(settings: Settings, run: Callable[[Settings], int]) -> int:
    """For commands that ask the model: with the service saved on the Settings page, if any."""
    from .aiservice import AIService
    from .llm import ModelError

    settings = AIService(settings.state_dir).apply(settings)
    if not (settings.uses_model and settings.key_set()):
        _say("This needs an AI service. Open Settings in the app and save one, or put GEMINI_API_KEY in .env.")
        return 1
    try:
        return run(settings)
    except ModelError as exc:
        _say(f"The AI service did not answer: {exc}")
        return 1


def prep(settings: Settings, args: argparse.Namespace) -> int:
    from .prep import prep as write

    def run(ready: Settings) -> int:
        print(write(ready, args.lesson))
        return 0

    return _with_service(settings, run)


def code_lessons(settings: Settings, args: argparse.Namespace) -> int:
    from .codelessons import make_code_lessons

    if not re.fullmatch(r"mine(-[a-z0-9]+)*", args.into):
        _say("Your own lessons go in a set named mine or mine-<name>.")
        return 1

    def run(ready: Settings) -> int:
        make_code_lessons(ready, args.folder, args.into)
        return 0

    return _with_service(settings, run)


def serve(settings: Settings, args: argparse.Namespace) -> int:
    from . import web
    from .housekeeping import clean_at_start

    if args.rules:
        settings = replace(settings, llm="mock")
    removed = clean_at_start(settings)
    if removed:
        print(f"Removed {removed} recorded lines and traces older than {settings.keep_days} days.")
    try:
        web.serve(settings, args.port)
    except (OSError, OverflowError) as exc:
        _say(f"Port {args.port} cannot be used ({getattr(exc, 'strerror', None) or exc}). Choose another with --port.")
        return 1
    return 0


def lessons(settings: Settings, args: argparse.Namespace) -> int:
    from .lessons import list_lessons

    for lesson in list_lessons(settings.lessons_dir):
        print(f"{lesson.set}/{lesson.id}\t{len(lesson.points)} points\t{lesson.title}")
    return 0


def feedback(settings: Settings, args: argparse.Namespace) -> int:
    from .feedback import Feedback, export, listing

    flags = Feedback(settings.state_dir).all()
    print(listing(flags))
    if args.export and flags:
        written = export(flags, args.export)
        print(f"Wrote {len(written)} {'file' if len(written) == 1 else 'files'} to {args.export / 'conversations'}")
    return 0


def trace(settings: Settings, args: argparse.Namespace) -> int:
    from . import trace as traces

    if args.all or args.since is not None:
        print(traces.timeline(settings.state_dir, time.time() - args.since * 60 if args.since is not None else None))
        return 0
    if args.session is None:
        found = traces.traced(settings.state_dir)
        print("\n".join(found) or "Nothing has a trace. Start the app with DUCKLET_TRACE=1 to write one.")
        return 0
    lines = traces.read(settings.state_dir, args.session)
    if lines is None:
        _say(f"No trace for {args.session}.")
        return 1
    print(traces.show(lines))
    return 0


def review_audio(settings: Settings, args: argparse.Namespace) -> int:
    from .review_audio import build, make_own_voice

    if not 0.5 <= args.minutes <= 30:
        _say("--minutes must be between 0.5 and 30.")
        return 2
    if args.sample and make_own_voice(settings, args.sample):
        return 1
    return build(settings, args.out, args.minutes)


def clean(settings: Settings, args: argparse.Namespace) -> int:
    from .housekeeping import BY_AGE, not_ours, old_files, remove, size

    days = settings.keep_days if args.days is None else args.days
    if days < 1:
        _say("Say how old: ducklet clean --days 30, or set DUCKLET_KEEP_DAYS.")
        return 2
    old = old_files(settings, days)
    _left_alone(not_ours(settings, BY_AGE))
    if not old:
        print(f"No recorded line, trace or review audio is older than {days} days.")
        return 0
    about = f"{len(old)} {'file' if len(old) == 1 else 'files'}, {size(old) / 1e6:.1f} MB, older than {days} days"
    if not args.yes:
        print(f"Would remove {about}. Sessions and cards stay. Add --yes to do it.")
        return 0
    left = remove(old)
    print(f"Removed {about}." if not left else f"{len(left)} files could not be removed.")
    return 1 if left else 0


def _left_alone(paths: list[Path]) -> None:
    if paths:
        print("Not Ducklet's, so left alone:\n" + "\n".join(f"  {path}" for path in paths))


def delete_all(settings: Settings, args: argparse.Namespace) -> int:
    from .housekeeping import delete_all as delete
    from .housekeeping import not_ours, places, size

    found = places(settings)
    print("Everything Ducklet keeps about you:" if found else "Ducklet keeps nothing here.")
    for place in found:
        print(f"  {place.path}  ({size(place.own) / 1e6:.1f} MB)")
    _left_alone(not_ours(settings))
    print("Not on this computer: a cloned voice at ElevenLabs. Delete it there, under Voices.")
    if not found:
        return 0
    if not args.yes:
        print("Nothing was removed. Stop the app, then add --yes to remove all of it. It cannot be undone.")
        return 0
    left = delete(settings)
    print("All of it was removed." if not left else "Could not remove: " + ", ".join(str(p) for p in left))
    return 1 if left else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ducklet",
        description="Learn to program: write your code, trace it, and explain it to a friend who helps you, and leaves the writing to you.",
    )
    parser.add_argument("--version", action="version", version=f"ducklet {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def command(name: str, run: Callable[[Settings, argparse.Namespace], int], words: str) -> argparse.ArgumentParser:
        made = sub.add_parser(name, help=words)
        made.set_defaults(run=run)
        return made

    s = command("serve", serve, "serve the app at http://127.0.0.1:8765/")
    s.add_argument("--port", type=int, default=8765, help="the port to serve on (default: 8765)")
    s.add_argument("--rules", action="store_true", help="use the built-in rules, no model, even if a key is set")
    command("lessons", lessons, "list the problems")
    p = command("prep", prep, "write a problem's points, tests and starter line with the model")
    p.add_argument("lesson", type=Path, help="the lesson's Markdown file")
    c = command("code-lessons", code_lessons, "make problems from the Python programs on homework pages")
    c.add_argument("folder", type=Path, help="a lesson set folder, for example lessons/mine-homework")
    c.add_argument("--into", default="mine-code", help="the lesson set to write them into (default: mine-code)")
    f = command("feedback", feedback, 'list the lines flagged with "That gave too much"')
    said = "also write them as JSON files into FOLDER/conversations/, one per session"
    f.add_argument("--export", type=Path, metavar="FOLDER", help=said)
    t = command("trace", trace, "show the trace of a session or an attempt (written when DUCKLET_TRACE=1)")
    t.add_argument("session", nargs="?", help="an id such as s-0123456789ab (default: list what has a trace)")
    t.add_argument("--all", action="store_true", help="one timeline of everything, server errors included")
    t.add_argument("--since", type=float, metavar="MINUTES", help="the timeline of the last minutes only")
    r = command("review-audio", review_audio, "one MP3 of the cards due today: your friend asks, you answer out loud")
    r.add_argument("--out", type=Path, help="the MP3 to write (default: .ducklet/review-<date>.mp3)")
    r.add_argument("--minutes", type=float, default=2.0, help="about how long it should be (default: 2)")
    said = "a recording of your own voice (about a minute): makes your cloned voice first, for the second part"
    r.add_argument("--sample", type=Path, help=said)
    k = command("clean", clean, "remove old recorded lines, traces and review audio; sessions and cards stay")
    k.add_argument("--days", type=int, help="how many days to keep (default: DUCKLET_KEEP_DAYS)")
    k.add_argument("--yes", action="store_true", help="remove them; without it they are only counted")
    d = command("delete-all", delete_all, "list everything Ducklet keeps about you, and remove it with --yes")
    d.add_argument("--yes", action="store_true", help="remove all of it; it cannot be undone")
    return parser


def main(argv: list[str] | None = None) -> int:
    from .files import StorageError

    args = _parser().parse_args(argv)
    try:
        return args.run(load_settings(), args)
    except SettingsError as exc:
        _say(str(exc))
        return 1
    except StorageError as exc:
        _say(f"{exc.words} ({exc})")
        return 1


if __name__ == "__main__":
    sys.exit(main())
