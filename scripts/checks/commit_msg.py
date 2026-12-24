"""The commit-msg hook: is the message in the agreed form, and is a fix the one that was verified?

    type(scope): what changes, under 70 characters

A `fix` also says how it was found and checked, in its last lines, and its files must be the ones the last
./verify.sh that passed has seen:

    Bug-Case: the case that showed it, or the name of its test
    QA-Pending: what still has to be looked at by hand, or none
    Independent-Review: who or what else read it, or none and why

`python scripts/dev.py up` turns the hook on for a clone.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from common import ROOT, git
from verified import kept

TYPES = ("feat", "fix", "docs", "style", "refactor", "perf", "test", "build", "ci", "chore", "revert")
SUBJECT = re.compile(rf"({'|'.join(TYPES)})(\([a-z0-9._/-]+\))?!?: \S.*")
FROM_GIT = re.compile(r"(Merge |Revert \"|fixup! |squash! |amend! )")
LONGEST = 69
FIX_LINES = ("Bug-Case", "QA-Pending", "Independent-Review")
CUT = "# ------------------------ >8 ------------------------"


def message_problems(text: str) -> list[str]:
    lines = [line.rstrip() for line in text.split(CUT)[0].splitlines() if not line.startswith("#")]
    while lines and not lines[0]:
        lines.pop(0)
    subject = lines[0] if lines else ""
    if FROM_GIT.match(subject):
        return []
    found = SUBJECT.fullmatch(subject)
    if not found:
        return [f"start with `type: what changes`, where type is one of {', '.join(TYPES)}"]
    wrong = []
    if len(subject) > LONGEST:
        wrong.append(f"the first line has {len(subject)} characters; keep it under {LONGEST + 1}")
    if len(lines) > 1 and lines[1]:
        wrong.append("leave the second line empty")
    if found[1] == "fix":
        said = {name for name, value in re.findall(r"^([A-Za-z-]+): *(\S.*)$", "\n".join(lines[1:]), re.M) if value}
        wrong += [f"a fix needs a line `{name}: ...`" for name in FIX_LINES if name not in said]
    return wrong


def is_fix(text: str) -> bool:
    first = next((line for line in text.splitlines() if line.strip() and not line.startswith("#")), "")
    return bool(re.match(r"fix(\(|!|:)", first))


def content_problems(root: Path) -> list[str]:
    """The staged files that are not what the last passing ./verify.sh saw."""
    seen = kept(root)
    if seen is None:
        return ["run ./verify.sh first: a fix is committed as it was verified"]
    parent = git(root, "rev-parse", "--verify", "-q", "HEAD").strip() if _has_commit(root) else _empty_tree(root)
    fields = git(root, "diff", "--cached", "--raw", "-z", "--no-abbrev", "--no-renames", parent).split("\0")
    wrong = []
    for info, name in zip(fields[::2], fields[1::2]):
        staged = "" if info.split()[4] == "D" else info.split()[3]
        if staged != seen.get(name, ""):
            wrong.append(f"{name} is not as it was when ./verify.sh passed: run it again")
    return wrong


def _has_commit(root: Path) -> bool:
    return bool(git(root, "rev-list", "-n", "1", "--all").strip())


def _empty_tree(root: Path) -> str:
    return git(root, "hash-object", "-t", "tree", "--stdin", text="").strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("message", type=Path, help="the file with the commit message")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    text = args.message.read_text(encoding="utf-8")
    wrong = message_problems(text)
    if not wrong and is_fix(text):
        wrong = content_problems(args.root)
    for line in wrong:
        print(f"commit message: {line}")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
