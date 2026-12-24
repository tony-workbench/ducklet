"""Runs the learner's Python program on one input, the way the duck tries out what they just said about it.

The program runs as you, on your computer, like any program you start yourself: this is not a sandbox. It is
kept small: a fresh interpreter in isolated mode, an empty folder it may not open, change or remove files outside
of, no other programs, native code or network, no environment (so no keys), a few seconds of CPU and of
wall-clock time, a cap on the size of what it writes, on Linux a cap on memory, and at most RUNS_AT_ONCE runs at
a time. When time runs out the program and everything it started are stopped. Output goes to files, never into
memory whole. On Windows only the time limit applies.
"""

from __future__ import annotations

import ast
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

SECONDS = 4  # wall-clock limit of one run
CPU_SECONDS = 3
MEMORY = 512 * 1024 * 1024
WRITE = 1024 * 1024  # bytes any file it writes may grow to, its output included
OUTPUT = 1200  # characters of output kept
HEAD = "from __future__ import annotations\n"  # put before the program: its line numbers are counted without it
RUNS_AT_ONCE = 4
RUNS = threading.BoundedSemaphore(RUNS_AT_ONCE)  # also taken by tracer.trace
STOPPED = f"Still running after {SECONDS} seconds, so it was stopped."

# Inside the child, before the program: it may open, list, change or remove files only in its own folder (and read
# Python's own), wherever it moves to, and may not start programs or open network connections. Not a sandbox, but a program cannot read the lessons'
# solutions or your files by accident. A program written to get around it can, so code a model wrote is also read
# by `plain` below before it is run.
GUARD = """import os as _os
_HOME = _os.path.realpath(_os.getcwd())
_ALLOW = tuple({_os.path.realpath(p) for p in (sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix, _HOME)})
_STOP = ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty", "pty.spawn",
         "socket.connect", "socket.bind", "os.kill", "os.killpg", "os.fchdir")
_PATHS = {"open": 1, "os.chdir": 1, "os.listdir": 1, "os.scandir": 1, "os.remove": 1, "os.rmdir": 1, "os.mkdir": 1,
          "os.rename": 2, "os.link": 2, "os.symlink": 2, "os.chmod": 1, "os.chown": 1, "os.chflags": 1, "os.lchflags": 1,
          "os.truncate": 1, "os.utime": 1, "os.mkfifo": 1, "os.mknod": 1, "os.listxattr": 1, "os.getxattr": 1,
          "os.setxattr": 1, "os.removexattr": 1, "sqlite3.connect": 1, "shutil.rmtree": 1, "shutil.copyfile": 2, "shutil.copymode": 2,
          "shutil.copystat": 2, "shutil.copytree": 2, "shutil.move": 2, "shutil.chown": 1}
_READ = ("os.chdir", "os.listdir", "os.scandir", "os.listxattr", "os.getxattr")
_WRITES = _os.O_WRONLY | _os.O_RDWR | _os.O_CREAT | _os.O_APPEND | _os.O_TRUNC
def _inside(path, places):
    if isinstance(path, int) or path is None:
        return True
    path = _os.fsdecode(path) if isinstance(path, (bytes, _os.PathLike)) else str(path)
    real = _os.path.realpath(_os.path.join(_os.getcwd(), path))  # relative to where it really is now
    return any(real == a or real.startswith(a + _os.sep) for a in places)
_NATIVE = ("ctypes", "_ctypes", "_posixsubprocess", "_winapi", "cffi")
def _guard(event, args):
    if event == "import" and str(args[0]).split(".")[0] in _NATIVE:
        raise ImportError("A program here may not load native code.")  # ImportError: stdlib fallbacks still work
    if event.startswith(("socket.", "ctypes.")):
        raise PermissionError("A program here may not start other programs or use the network.")
    n = _PATHS.get(event)
    if n:
        reads = event in _READ or (event == "open" and not (isinstance(args[2], int) and args[2] & _WRITES)
                                   and not any(c in str(args[1] or "") for c in "wax+"))
        if not all(_inside(a, _ALLOW if reads else (_HOME,)) for a in args[:n]):
            raise PermissionError("A program here may only use files in its own folder.")
    elif event in _STOP or event.startswith(("os.exec", "os.spawn", "os.posix_spawn")):
        raise PermissionError("A program here may not start other programs or use the network.")
sys.addaudithook(_guard)
"""

# Sets the limits inside the child, then runs the program as __main__ (no preexec_fn: the server has threads).
LAUNCH = (
    f"""import resource, runpy, sys
resource.setrlimit(resource.RLIMIT_CPU, ({CPU_SECONDS}, {CPU_SECONDS}))
resource.setrlimit(resource.RLIMIT_FSIZE, ({WRITE}, {WRITE}))
for name in ("RLIMIT_AS", "RLIMIT_DATA"):
    try:
        resource.setrlimit(getattr(resource, name), ({MEMORY}, {MEMORY}))
    except (AttributeError, ValueError, OSError):
        pass  # macOS does not allow a memory cap
path = sys.argv.pop(1)
sys.argv[0] = path
"""
    + GUARD
    + """runpy.run_path(path, run_name="__main__")
"""
)


# Code a model wrote (a plan acted out, a test's call, a practice problem) is read before it is run: a small
# program for a beginner needs none of these, and without them it cannot reach around the guard above.
PLAIN_IMPORTS = frozenset(
    {
        "__future__",
        "math",
        "random",
        "string",
        "collections",
        "itertools",
        "functools",
        "re",
        "typing",
        "heapq",
        "bisect",
        "statistics",
        "fractions",
        "decimal",
        "datetime",
        "operator",
        "copy",
        "dataclasses",
        "enum",
        "textwrap",
        "time",
    }
)
NOT_PLAIN_CALLS = frozenset(
    {"eval", "exec", "compile", "open", "getattr", "setattr", "delattr", "globals", "locals", "vars", "breakpoint"}
)
NOT_PLAIN_PARTS = frozenset(
    {
        "sys",
        "os",
        "gc",
        "builtins",
        "importlib",
        "inspect",
        "subprocess",
        "ctypes",
        "socket",
        "shutil",
        "pathlib",
        "io",
        "signal",
        "pickle",
        "marshal",
        "types",
        "codecs",
        "posix",
        "nt",
    }
)


def plain(code: str) -> bool:
    """True when `code` parses and uses no import outside PLAIN_IMPORTS, no name that starts with an underscore (a bare `_` is fine),
    and none of the calls or module parts above. Only for code a model wrote; the learner's own code is theirs."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or "."] if not node.level else ["."]
        else:
            names = []
            word = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""
            if (
                (word.startswith("_") and word != "_")
                or (isinstance(node, ast.Name) and word in NOT_PLAIN_CALLS)
                or (isinstance(node, ast.Attribute) and word in NOT_PLAIN_PARTS)
            ):
                return False
        if any(name.split(".")[0] not in PLAIN_IMPORTS for name in names):
            return False
    return True


def _read(path: Path) -> str:
    with open(path, "rb") as f:
        return f.read(OUTPUT * 4).decode("utf-8", "replace")


def _short(text: str) -> str:
    text = text.replace("\r\n", "\n").strip("\n")
    return text if len(text) <= OUTPUT else text[: OUTPUT - 20].rstrip() + "\n… (output cut)"


def run_python(code: str, call: str = "", stdin: str = "") -> dict:
    """{"out": what it printed, "error": the last line of a traceback or "", "ok": finished without an error}.
    `call` is a few lines put after the program, such as `print(change(0))`."""
    with RUNS:
        return _run(code, call, stdin)


def program(code: str, call: str) -> str:
    """The file that is run. Type hints may name classes the course defines elsewhere: they are not evaluated."""
    return HEAD + code.rstrip() + ("\n\n" + call.strip() if call.strip() else "") + "\n"


def run_child(argv: list[str], folder: str, stdin: str, seconds: float, out: Any, err: Any) -> tuple[int, bool]:
    """Runs a program in `folder` without an environment. Returns its exit code and whether its time ran out. It
    and everything it started are stopped at the end."""
    groups = hasattr(os, "killpg")
    proc = subprocess.Popen(
        argv,
        cwd=folder,
        stdin=subprocess.PIPE,
        stdout=out,
        stderr=err,
        env={"PYTHONIOENCODING": "utf-8"},
        start_new_session=groups,
    )
    timed_out = False
    try:
        proc.communicate((stdin or "").encode("utf-8"), timeout=seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
    finally:
        if groups:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass  # it has already ended
        proc.kill()
        proc.wait()
    return proc.returncode, timed_out


def _run(code: str, call: str, stdin: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="duck-run-") as folder:
        main = Path(folder) / "main.py"
        out_file, err_file = Path(folder) / ".out", Path(folder) / ".err"
        main.write_text(program(code, call), encoding="utf-8")
        argv = [sys.executable, "-I", "-B"] + (["-c", LAUNCH] if sys.platform != "win32" else []) + [str(main)]
        with open(out_file, "wb") as out, open(err_file, "wb") as err:
            status, timed_out = run_child(argv, folder, stdin, SECONDS, out, err)
        stdout, err_text = _read(out_file), _read(err_file).strip()
    if timed_out:
        return {"out": _short(stdout), "error": STOPPED, "ok": False}
    error = "" if status == 0 else _why(status, err_text) + _where(err_text, str(main), code)
    return {"out": _short(stdout), "error": error, "ok": status == 0}


def _why(status: int, err_text: str) -> str:
    """The last line of the traceback, or what stopped a program that left none."""
    if err_text:
        return err_text.splitlines()[-1].strip()
    if status in (-getattr(signal, "SIGXCPU", 24), -getattr(signal, "SIGKILL", 9)):
        return STOPPED
    if status == -getattr(signal, "SIGXFSZ", 25):
        return "It was stopped: it wrote too much."
    return f"It exited with code {status}."


def _where(err_text: str, main: str, code: str) -> str:
    """Where it failed, as a line of the learner's own program."""
    found = re.findall(rf'File "{re.escape(main)}", line (\d+)', err_text)
    lines = [int(n) - HEAD.count("\n") for n in found]
    inside = [n for n in lines if 1 <= n <= len(code.rstrip().splitlines())]
    return f" (line {inside[-1]})" if inside else ""
