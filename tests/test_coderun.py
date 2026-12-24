"""What must hold for every program that is run, tried with many made at random: it reads and writes nothing outside
its own folder, whatever way the path is written, and it always ends."""

import json
import random

import pytest
from conftest import walls

from ducklet.coderun import plain, run_python

WAYS = {
    "read": "open({p}).read()",
    "write": "open({p}, 'w').write('x')",
    "low": "os.open({p}, os.O_RDONLY)",
    "low write": "os.open({p}, os.O_WRONLY | os.O_CREAT)",
    "list": "os.listdir({p})",
    "remove": "os.remove({p})",
    "rename": "os.rename({p}, 'mine')",
    "rename to": "os.rename('own.txt', {p})",
    "link": "os.symlink({p}, 'link')",
    "folder": "os.mkdir({p})",
    "move there": "os.chdir({p})",
    "path": "pathlib.Path({p}).read_text()",
    "copy": "shutil.copyfile({p}, 'mine')",
}


def written(rng, target):
    """The same place written in another way."""
    parts = target.split("/")[1:]
    text = ""
    for part in parts:
        text += rng.choice(["/", "//", "/./"]) + part + rng.choice(["", "", "/nothing/.."])
    if rng.random() < 0.3:
        text = "../" * 40 + text.lstrip("/")
    form = rng.choice(["{!r}", "bytes({!r}, 'utf-8')", "pathlib.Path({!r})", "Odd({!r})"])
    return form.format(text)


@walls
@pytest.mark.parametrize("seed", range(3))
def test_no_way_of_writing_a_path_leaves_the_folder(tmp_path, seed):
    rng = random.Random(seed)
    (tmp_path / "secret.txt").write_text("the reference solution")
    (tmp_path / "folder").mkdir()
    tries = []
    for name, way in WAYS.items():
        for _ in range(4):
            inside = name in ("list", "move there")
            target = tmp_path / ("folder" if inside else rng.choice(["secret.txt", "new.txt"]))
            tries.append(way.format(p=written(rng, str(target.resolve()))))
    lines = ["import json, os, pathlib, shutil", "class Odd:", "    def __init__(self, p): self.p = p"]
    lines += ["    def __fspath__(self): return self.p", "open('own.txt', 'w').write('mine')", "got = []"]
    for t in tries:
        lines += ["try:", f"    {t}", f"    got.append({t!r})", "except PermissionError: pass"]
        lines += ["except (OSError, TypeError, ValueError): pass"]
    ran = run_python("\n".join([*lines, "print(json.dumps(got))"]))
    assert ran["ok"] and json.loads(ran["out"]) == []
    assert (tmp_path / "secret.txt").read_text() == "the reference solution"
    assert {p.name for p in tmp_path.iterdir()} == {"secret.txt", "folder"}


def test_every_mix_of_harmless_and_forbidden_lines_is_not_plain():
    rng = random.Random(1)
    good = ["import math", "x = [n * 2 for n in range(3)]", "def f(a):\n    return a + 1", "print(f(2))", "_ = 3"]
    bad = [
        "import os",
        "from sys import argv",
        "eval('1')",
        "().__class__",
        "import math as m, socket",
        "x.os.y",
        "__import__('os')",
    ]
    for _ in range(200):
        some = rng.sample(good, rng.randint(0, len(good)))
        assert plain("\n".join(some))
        some.insert(rng.randint(0, len(some)), rng.choice(bad))
        assert not plain("\n".join(some)), some
