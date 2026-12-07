"""`python -m studyfriend <command>`: serve the app, list the problems, prepare a problem, make problems from homework
pages, list flagged lines, show a session's trace, make the review audio of the cards due today."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from .config import FRIENDS, load_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="studyfriend", description="Learn to program: write your code, trace it, and explain it to a friend who only asks questions.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="serve the app at http://127.0.0.1:8765/")
    s.add_argument("--port", type=int, default=8765, help="the port to serve on (default: 8765)")
    s.add_argument("--rules", action="store_true", help="use the built-in rules, no model, even if a key is set")
    sub.add_parser("lessons", help="list the problems")
    p = sub.add_parser("prep", help="write a problem's points, tests and starter line with the model")
    p.add_argument("lesson", type=Path, help="the lesson's Markdown file")
    c = sub.add_parser("code-lessons", help="make problems from the Python programs on homework pages")
    c.add_argument("folder", type=Path, help="a lesson set folder, for example lessons/mine-homework")
    c.add_argument("--into", default="mine-code", help="the lesson set to write them into (default: mine-code)")
    fb = sub.add_parser("feedback", help="list the lines flagged with \"That gave too much\"")
    fb.add_argument("--export", type=Path, default=None, metavar="FOLDER",
                    help="also write them as JSON files into FOLDER/conversations/, one per session")
    t = sub.add_parser("trace", help="show the trace of a session (written when STUDYFRIEND_TRACE=1)")
    t.add_argument("session", nargs="?", default=None, help="a session id, for example s-0123456789ab (default: list the traced sessions)")
    r = sub.add_parser("review-audio", help="one MP3 of the cards due today: your friend asks, you answer out loud, you hear your own words")
    r.add_argument("--out", type=Path, default=None, help="the MP3 to write (default: .studyfriend/review-<date>.mp3)")
    r.add_argument("--minutes", type=float, default=2.0, help="about how long it should be (default: 2)")
    r.add_argument("--sample", type=Path, default=None,
                   help="a recording of your own voice (about a minute): makes your cloned voice first, for the second part")
    args = parser.parse_args(argv)
    settings = load_settings()
    if args.cmd in ("prep", "code-lessons"):  # these call the model: use the service saved on the Settings page, if any
        from .aiservice import AIService
        from .llm import ModelError

        AIService(settings.state_dir).apply(settings)
        if not (settings.uses_model and settings.key_set()):
            print("This needs an AI service. Open Settings in the app and save one, or put GEMINI_API_KEY in .env.", file=sys.stderr)
            return 1
        try:
            if args.cmd == "prep":
                from .prep import prep

                print(prep(settings, args.lesson))
            else:
                from .codelessons import make_code_lessons

                if not re.fullmatch(r"mine(-[a-z0-9]+)*", args.into):
                    print("Your own lessons go in a set named mine or mine-<name>.", file=sys.stderr)
                    return 1
                make_code_lessons(settings, args.folder, args.into)
        except ModelError as exc:
            print(f"The AI service did not answer: {exc}", file=sys.stderr)
            return 1
        return 0

    if args.cmd == "serve":
        from .web import serve

        if args.rules:
            settings.llm = "mock"
        serve(settings, args.port)
        return 0
    if args.cmd == "lessons":
        from .lessons import list_lessons

        for lesson in list_lessons(settings.lessons_dir):
            print(f"{lesson.set}/{lesson.id}\t{len(lesson.points)} points\t{lesson.title}")
        return 0
    if args.cmd == "feedback":
        from .feedback import Feedback, export, listing

        flags = Feedback(settings.state_dir).all()
        print(listing(flags))
        if args.export and flags:
            written = export(flags, args.export)
            print(f"Wrote {len(written)} {'file' if len(written) == 1 else 'files'} to {args.export / 'conversations'}")
        return 0
    if args.cmd == "trace":
        from . import trace

        if args.session is None:
            found = trace.traced(settings.state_dir)
            print("\n".join(found) if found else "No session has a trace. Start the app with STUDYFRIEND_TRACE=1 to write one.")
            return 0
        lines = trace.read(settings.state_dir, args.session)
        if lines is None:
            print(f"No trace for {args.session}.", file=sys.stderr)
            return 1
        print(trace.show(lines))
        return 0
    if args.cmd == "review-audio":
        from .review_audio import build, make_own_voice

        if not 0.5 <= args.minutes <= 30:
            print("--minutes must be between 0.5 and 30.", file=sys.stderr)
            return 2
        if args.sample and make_own_voice(settings, args.sample):
            return 1
        return build(settings, args.out, args.minutes)
    return 2


if __name__ == "__main__":
    sys.exit(main())
