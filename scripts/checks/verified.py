"""Which files verify.sh saw when every check passed: the commit hook compares a fix with them.

python scripts/checks/verified.py seen FILE    # before the checks: what every file holds now
python scripts/checks/verified.py keep FILE    # after them: kept in .local/verified.json if nothing changed since
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import ROOT, git

KEPT = Path(".local") / "verified.json"


def contents(root: Path) -> dict[str, str]:
    """Every file git tracks or would add, by its git hash."""
    names = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    files = sorted({n for n in names if n and (root / n).is_file()})
    hashes = git(root, "hash-object", "--stdin-paths", text="\n".join(files) + "\n").split() if files else []
    return dict(zip(files, hashes))


def kept(root: Path) -> dict[str, str] | None:
    try:
        return json.loads((root / KEPT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("seen", "keep"))
    parser.add_argument("file", type=Path)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    now = contents(args.root)
    if args.what == "seen":
        args.file.write_text(json.dumps(now), encoding="utf-8")
        return 0
    if json.loads(args.file.read_text(encoding="utf-8")) != now:
        print("files changed while the checks ran: run ./verify.sh again before you commit a fix")
        return 1
    (args.root / KEPT).parent.mkdir(exist_ok=True)
    (args.root / KEPT).write_text(json.dumps(now), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
