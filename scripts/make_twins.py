"""Make the twins of each sample problem (twins.py): a worked example in the problem's rubric, and three practice
problems in lessons/practice, each with tests and points. Uses the AI service in .env or the Settings page.

    python scripts/make_twins.py --lessons lessons/samples --dry-run   # which problems still need them
    python scripts/make_twins.py --lessons lessons/samples             # make only what is missing
    python scripts/make_twins.py --lessons lessons/samples --ids 04-digit-sum --again

A problem that has its example and its practice problems is left alone, so a stopped run goes on where it was.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import evalkit

from ducklet import twins
from ducklet.aiservice import AIService
from ducklet.coding import problem_of, solution_of
from ducklet.config import Settings, load_settings
from ducklet.files import write_json
from ducklet.lessons import load_lesson
from ducklet.llm import AnyModel, ModelError, make_model
from ducklet.prep import prep

PRACTICE = 3
TRIES = 3  # the model sometimes writes an example that does not run


def read(path: Path) -> dict[str, Any]:
    """The rubric, or {} when there is none yet. One that cannot be read stops the run: writing over it would lose its
    points and tests."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise evalkit.StopRun(f"{path.name} cannot be read: put it right or delete it, then run this again") from exc
    if not isinstance(data, dict):
        raise evalkit.StopRun(f"{path.name} holds no rubric")
    return data


def finished(folder: Path, lesson_id: str) -> bool:
    """The worked example is there, and every practice problem has its tests, its points and its tie to this one."""
    source, base = f"{folder.name}/{lesson_id}", twins.slug_of(lesson_id)
    made = [read(folder.parent / twins.PRACTICE / f"{base}-{n}.rubric.json") for n in range(1, PRACTICE + 1)]
    ready = all(r.get("twin_of") == source and r.get("tests") and r.get("points") for r in made)
    return ready and bool(read(folder / f"{lesson_id}.rubric.json").get("example"))


def one(settings: Settings, model: AnyModel, folder: Path, lesson_id: str) -> str:
    rubric_path = folder / f"{lesson_id}.rubric.json"
    read(rubric_path)  # a damaged one stops the run before anything is paid for
    lesson = load_lesson(folder / f"{lesson_id}.md")
    made: dict[str, Any] = {"example": None, "practice": []}
    for _ in range(TRIES):
        made = twins.make_twins(model, lesson.title, problem_of(lesson), solution_of(lesson))
        if made["example"] and len(made["practice"]) >= PRACTICE:
            break
    practice = made["practice"][:PRACTICE]
    if made["example"]:
        rubric = read(rubric_path) | {"example": made["example"]}
        write_json(rubric_path, rubric)
    source = f"{folder.name}/{lesson_id}"
    paths = twins.write_practice(folder.parent, source, practice)
    for path in paths:
        prep(settings, path, tests=False)  # the points the Explain step asks about; it rewrites the rubric
    twins.write_practice(folder.parent, source, practice)  # so the tests and the tie come back
    return f"{lesson_id}: example {'yes' if made['example'] else 'NO'}, practice {len(paths)}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lessons", type=evalkit.folder, required=True, help="the folder with the problems")
    parser.add_argument("--ids", nargs="*", help="only these problems (default: the folder's path.json)")
    parser.add_argument("--again", action="store_true", help="make them again where they are there already")
    parser.add_argument("--yes", action="store_true", help="agree to what the dry run shows, without a question")
    parser.add_argument("--dry-run", action="store_true", help="say which problems would be asked about; ask nothing")
    args = parser.parse_args(argv)

    def work() -> int:
        ids = args.ids or json.loads((args.lessons / "path.json").read_text(encoding="utf-8"))["path"]
        todo = [i for i in ids if args.again or not finished(args.lessons, i)]
        # one call for the twins and one for the points of each practice problem, when nothing has to be asked again
        evalkit.say(f"{len(todo)} of {len(ids)} problems to make, about {len(todo) * (1 + PRACTICE)} calls")
        if args.dry_run or not todo:
            evalkit.finish({"todo": todo})
            return 0
        loaded = load_settings()
        settings = AIService(loaded.state_dir).apply(loaded)
        if not (settings.uses_model and settings.key_set()):
            evalkit.say("This needs an AI service: set GEMINI_API_KEY in .env or save one on the Settings page.")
            return 2
        expected = len(todo) * (1 + PRACTICE)
        by = evalkit.agreed(args.yes, f"About {expected} calls to {settings.llm}.")
        model = make_model(settings, thinking="medium")
        failed = []
        try:
            model.ask_json("probe", 'Answer with {"ok": true}.', "Ready?", max_tokens=300)
        except ModelError as exc:
            evalkit.say(f"The AI service did not answer: {exc}")
            return 1

        def make(lesson_id: str) -> None:
            try:
                evalkit.say(one(settings, model, args.lessons, lesson_id))
            except ModelError as exc:
                failed.append(lesson_id)
                evalkit.say(f"{lesson_id}: not made ({exc})")

        try:
            with ThreadPoolExecutor(3) as pool:
                list(pool.map(make, todo))
        finally:  # what was used is written down for a stopped run too
            used = sum(int(row.get("calls", 0)) for row in model.usage.values())
            evalkit.spent("make_twins", by, "calls", expected, used)
        evalkit.finish({"made": [i for i in todo if i not in failed], "failed": failed, "usage": model.usage})
        return 1 if failed else 0

    return evalkit.guarded(work)


if __name__ == "__main__":
    raise SystemExit(main())
