"""Make the twins of each sample problem (twins.py): a worked example in the problem's rubric, and three practice
problems in lessons/practice, each with tests and points. Needs an AI service in .env.

    python scripts/make_twins.py --lessons lessons/samples
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studyfriend import twins  # noqa: E402
from studyfriend.coding import problem_of, solution_of  # noqa: E402
from studyfriend.config import load_settings  # noqa: E402
from studyfriend.lessons import load_lesson  # noqa: E402
from studyfriend.llm import make_model  # noqa: E402
from studyfriend.prep import prep  # noqa: E402


def one(settings, folder: Path, lesson_id: str) -> str:
    lesson = load_lesson(folder / f"{lesson_id}.md")
    made = {"example": None, "practice": []}
    for _ in range(3):  # the model sometimes writes an example that does not run; ask again
        made = twins.make_twins(make_model(settings, thinking="medium"), lesson.title, problem_of(lesson), solution_of(lesson))
        if made["example"] and len(made["practice"]) >= 3:
            break
    rubric_path = folder / f"{lesson_id}.rubric.json"
    rubric = json.loads(rubric_path.read_text(encoding="utf-8"))
    if made["example"]:
        rubric["example"] = made["example"]
        rubric_path.write_text(json.dumps(rubric, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    source = f"{folder.name}/{lesson_id}"
    paths = twins.write_practice(folder.parent, source, made["practice"][:3])
    for path in paths:
        prep(settings, path, tests=False)  # the points the Explain step asks about; it rewrites the rubric
    twins.write_practice(folder.parent, source, made["practice"][:3])  # so the tests and the tie come back
    return f"{lesson_id}: example {'yes' if made['example'] else 'NO'}, practice {len(paths)}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lessons", type=Path, required=True)
    ap.add_argument("--ids", nargs="*")
    args = ap.parse_args()
    ids = args.ids or json.loads((args.lessons / "path.json").read_text())["path"]
    settings = load_settings()
    with ThreadPoolExecutor(3) as pool:
        for line in pool.map(lambda i: one(settings, args.lessons, i), ids):
            print(line)


if __name__ == "__main__":
    main()
