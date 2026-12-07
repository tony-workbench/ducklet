"""What a Python program does, step by step: the line, every function call's variables, and the lists, dicts
and objects they point to. The page draws it the way Python Tutor does (frames on the left, objects on the right,
arrows between them) and the friend stops at chosen steps to ask what a value will be.

The program runs in the same walled-off child process as coderun.py. A tracer inside the child records a
snapshot each time a line of the learner's program is about to run, each time one of its functions returns, and
when it stops with an error. At most MAX_STEPS steps are kept.

A snapshot: {"line", "event": "line" | "return" | "error", "frames": [{"name", "vars": {name: value}, "ret"?}],
"heap": {id: object}, "out": what was printed so far, "error"?}. A value is a number, string, bool or None as
{"v": ...}, or {"ref": id} for an object in the heap. An object is {"type": "list" | "tuple" | "set" | "dict" |
"object" | "function", "items": [...]} (dict items are [key, value] pairs; an object's are [attribute, value]).
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from .coderun import CPU_SECONDS, GUARD, HEAD, MEMORY, RUNS, SECONDS, WRITE

MAX_STEPS = 400
DUMP = 32 * 1024 * 1024  # the trace's own file grows with every step: a larger cap than a program's

TRACE = r'''import io, json, resource, runpy, sys, types
resource.setrlimit(resource.RLIMIT_CPU, (@@CPU@@, @@CPU@@))
resource.setrlimit(resource.RLIMIT_FSIZE, (@@WRITE@@, @@WRITE@@))
for name in ("RLIMIT_AS", "RLIMIT_DATA"):
    try:
        resource.setrlimit(getattr(resource, name), (@@MEMORY@@, @@MEMORY@@))
    except (AttributeError, ValueError, OSError):
        pass
main, dump = sys.argv[1], sys.argv[2]
@@GUARD@@out = io.StringIO()
real_out = sys.stdout
steps = []
SIMPLE = (int, float, bool, str, type(None), complex)

class Full(Exception):
    pass

def value(x, heap, depth=0):
    if isinstance(x, SIMPLE):
        if isinstance(x, str) and len(x) > 200:
            x = x[:200] + "…"
        if isinstance(x, (float, complex)) or (type(x) is int and abs(x) > 2 ** 53):
            return {"r": repr(x)}  # as Python prints it: JSON would turn 2.0 into 2, lose big ints, refuse nan
        return {"v": x}
    key = str(id(x))
    if key not in heap and depth < 6 and len(heap) < 80:
        heap[key] = None
        if isinstance(x, (list, tuple, set, frozenset)):
            items = list(x)[:60]
            kind = "list" if isinstance(x, list) else "tuple" if isinstance(x, tuple) else "set"
            heap[key] = {"type": kind, "items": [value(i, heap, depth + 1) for i in items], "more": len(x) > 60}
        elif isinstance(x, dict):
            pairs = list(x.items())[:60]
            heap[key] = {"type": "dict", "items": [[value(k, heap, depth + 1), value(v, heap, depth + 1)] for k, v in pairs]}
        elif isinstance(x, (types.FunctionType, types.BuiltinFunctionType, type)):
            heap[key] = {"type": "function", "name": getattr(x, "__name__", "?")}
        else:
            attrs = [[k, value(v, heap, depth + 1)] for k, v in list(getattr(x, "__dict__", {}).items())[:30]]
            heap[key] = {"type": "object", "name": type(x).__name__, "items": attrs}
    return {"ref": key}

def snapshot(frame, event, arg=None, error=None):
    chain = []
    f = frame
    while f is not None:
        if f.f_code.co_filename == main:
            chain.append(f)
        f = f.f_back
    chain.reverse()
    heap, frames = {}, []
    for f in chain:
        names = f.f_globals if f.f_code.co_name == "<module>" else f.f_locals
        shown = {}
        for k, v in list(names.items()):
            if k.startswith("__") or isinstance(v, types.ModuleType) or k in ("annotations",):
                continue
            shown[k] = value(v, heap)
        frames.append({"name": "global" if f.f_code.co_name == "<module>" else f.f_code.co_name, "vars": shown})
    if event == "return" and frames:
        frames[-1]["ret"] = value(arg, heap)
    step = {"line": frame.f_lineno - @@HEAD@@, "event": event, "frames": frames, "heap": heap, "out": out.getvalue()[-2000:]}
    if error:
        step["error"] = error
    steps.append(step)
    if len(steps) >= @@LIMIT@@:
        raise Full()

raising = set()  # frames an error is passing through: their "return" gives back nothing

def tracer(frame, event, arg):
    if frame.f_code.co_filename != main:
        return None
    if event == "line":
        raising.discard(id(frame))
        snapshot(frame, event, arg)
    elif event == "return":
        if id(frame) not in raising:
            snapshot(frame, event, arg)
        raising.discard(id(frame))
    elif event == "exception" and arg[0] is not Full:
        raising.add(id(frame))
    return tracer

def finish(error=None, stopped=False):
    sys.settrace(None)
    with open(dump, "w", encoding="utf-8") as f:
        json.dump({"steps": steps, "out": out.getvalue(), "error": error, "stopped": stopped}, f)

sys.argv = [main]
sys.stdout = out
sys.settrace(tracer)
try:
    runpy.run_path(main, run_name="__main__")
    finish()
except Full:
    finish(stopped=True)
except SystemExit as exc:
    if exc.code in (None, 0):
        finish()
    else:
        sys.settrace(None)
        finish(error=f"SystemExit: {exc.code}")
except BaseException as exc:
    sys.settrace(None)
    tb = exc.__traceback__
    last = None
    while tb is not None:
        if tb.tb_frame.f_code.co_filename == main:
            last = tb
        tb = tb.tb_next
    message = f"{type(exc).__name__}: {exc}".strip().rstrip(":")
    if last is not None:
        try:
            snapshot(last.tb_frame, "error", error=message)
        except Full:
            pass
    finish(error=message)
'''


def trace(code: str, call: str = "", stdin: str = "") -> dict:
    """{"steps": [...], "out": all it printed, "error": "" or the error, "stopped": True when MAX_STEPS ran out}."""
    with tempfile.TemporaryDirectory(prefix="duck-trace-") as folder:
        main = Path(folder) / "main.py"
        dump = Path(folder) / ".trace.json"
        main.write_text(HEAD + code.rstrip() + ("\n\n" + call.strip() if call.strip() else "") + "\n", encoding="utf-8")
        script = TRACE
        script = script.replace("@@GUARD@@", GUARD)
        for key, val in (("CPU", CPU_SECONDS), ("WRITE", DUMP), ("MEMORY", MEMORY), ("HEAD", HEAD.count("\n")), ("LIMIT", MAX_STEPS)):
            script = script.replace(f"@@{key}@@", str(val))
        with RUNS:
            proc = subprocess.Popen([sys.executable, "-I", "-B", "-c", script, str(main), str(dump)], cwd=folder,
                                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    env={"PYTHONIOENCODING": "utf-8"}, start_new_session=True)
            try:
                proc.communicate((stdin or "").encode("utf-8"), timeout=SECONDS + 2)
            except subprocess.TimeoutExpired:
                pass
            finally:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
                proc.wait()
        try:
            data = json.loads(dump.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"steps": [], "out": "", "error": "It ran too long, or held too much, to show step by step.", "stopped": True}
    count = len(code.rstrip().splitlines())
    data["steps"] = [s for s in data["steps"] if 1 <= s["line"] <= count or s["event"] == "error"]
    data["error"] = data.get("error") or ""
    return data


def render(value: dict, heap: dict, depth: int = 0) -> str:
    """A traced value as Python would print it."""
    if "r" in value:
        return value["r"]
    if "v" in value:
        return repr(value["v"])
    obj = heap.get(value.get("ref", ""))
    if not obj or depth > 4:
        return "…"
    items = obj.get("items") or []
    if obj["type"] == "list":
        return "[" + ", ".join(render(i, heap, depth + 1) for i in items) + ("…" if obj.get("more") else "") + "]"
    if obj["type"] == "tuple":
        return "(" + ", ".join(render(i, heap, depth + 1) for i in items) + ("," if len(items) == 1 else "") + ")"
    if obj["type"] == "set":
        return "{" + ", ".join(render(i, heap, depth + 1) for i in items) + "}" if items else "set()"
    if obj["type"] == "dict":
        return "{" + ", ".join(f"{render(k, heap, depth + 1)}: {render(v, heap, depth + 1)}" for k, v in items) + "}"
    if obj["type"] == "function":
        return f"<function {obj.get('name', '?')}>"
    return f"{obj.get('name', 'object')}(" + ", ".join(f"{k}={render(v, heap, depth + 1)}" for k, v in items) + ")"


def stops(data: dict, most: int = 3) -> list[dict]:
    """Where the friend pauses a trace to ask what comes next: a variable changing for the second time in a loop,
    what a function returns, and the line that fails; when none of these exist, what the last printing line prints. Chosen by code, so a session can be replayed exactly.
    Each stop: {"at": the step shown while asking, "reveal": the step that shows the answer, "ask", "answer": what
    really came out, as {"out": text, "error": text} for predict.predicted}."""
    steps = data.get("steps") or []
    out, used = [], set()

    def var(step, frame_index, name):
        frames = step["frames"]
        if frame_index >= len(frames) or name not in frames[frame_index]["vars"]:
            return None
        return render(frames[frame_index]["vars"][name], step["heap"])

    # 1. a variable that keeps changing inside a function: ask about its second change
    changes: dict[tuple, list[int]] = {}
    for i in range(1, len(steps)):
        a, b = steps[i - 1], steps[i]
        if b["event"] != "line" or len(a["frames"]) != len(b["frames"]) or len(b["frames"]) < 2:
            continue
        depth = len(b["frames"]) - 1
        for name in b["frames"][depth]["vars"]:
            before, after = var(a, depth, name), var(b, depth, name)
            if before is not None and before != after:
                changes.setdefault((b["frames"][depth]["name"], name), []).append(i)
    busy = sorted(changes.items(), key=lambda kv: -len(kv[1]))
    if busy and len(busy[0][1]) >= 3:
        (fn, name), seen = busy[0]
        i = seen[1]
        out.append({"at": i - 1, "reveal": i, "kind": "value",
                    "ask": f"When line {steps[i - 1]['line']} has run, what will {name} be?",
                    "answer": {"out": var(steps[i], len(steps[i]['frames']) - 1, name), "error": ""}, "name": name})
        used.add(i)
    # 2. what the first call of the program's function gives back
    for i, s in enumerate(steps):
        if s["event"] == "return" and len(s["frames"]) == 2 and "ret" in s["frames"][-1] and i > 0 and i not in used:
            fn = s["frames"][-1]["name"]
            out.append({"at": i - 1, "reveal": i, "kind": "return", "ask": f"What will {fn} return?",
                        "answer": {"out": render(s["frames"][-1]["ret"], s["heap"]), "error": ""}, "name": fn})
            break
    # 3. the line that fails
    if steps and steps[-1]["event"] == "error" and len(steps) > 1:
        i = len(steps) - 1
        out.append({"at": i - 1, "reveal": i, "kind": "error", "ask": f"What happens when line {steps[i - 1]['line']} runs?",
                    "answer": {"out": "", "error": steps[i]["error"]}, "name": ""})
    # 4. nothing above to ask (a short top-level program): what the last line that prints will print
    if not out:
        for i in range(len(steps) - 1, 0, -1):
            before, after = steps[i - 1].get("out", ""), steps[i].get("out", "")
            added = after[len(before):] if after.startswith(before) else ""
            if added.strip():
                out.append({"at": i - 1, "reveal": i, "kind": "print", "ask": f"What will line {steps[i - 1]['line']} print?",
                            "answer": {"out": added.strip(), "error": "", "exact": True,
                                       "lead": before.split("\n")[-1].strip()}, "name": ""})
                break
    return sorted(out, key=lambda s: s["at"])[:most]
