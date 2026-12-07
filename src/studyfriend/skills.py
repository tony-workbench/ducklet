"""Which programming skills a program uses, read from its code, so results can be added up across problems.

The skill map on the first page shows, for each skill, how the learner did on every problem that uses it: tests
passed when writing, predictions right when tracing, parts explained well. Skills are found by reading the
program's syntax tree, never by a model, so the same program always counts toward the same skills.
"""

from __future__ import annotations

import ast

SKILLS = [
    ("input", "Input and output"),
    ("strings", "Strings"),
    ("branches", "If and else"),
    ("loops", "Loops"),
    ("lists", "Lists"),
    ("dicts", "Dictionaries"),
    ("recursion", "Recursion"),
    ("functions", "Functions as values"),
    ("classes", "Classes and objects"),
]
NAMES = dict(SKILLS)


def skills_of(code: str) -> list[str]:
    """The skills the program uses, in the order of SKILLS."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    tree.body = [n for n in tree.body if not (isinstance(n, ast.If) and "__name__" in ast.unparse(n.test))]
    found = set()
    defs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for node in ast.walk(tree):
        if isinstance(node, (ast.For, ast.While, ast.comprehension)):
            found.add("loops")
        elif isinstance(node, (ast.If, ast.IfExp)):
            found.add("branches")
        elif isinstance(node, (ast.List, ast.ListComp)) or (isinstance(node, ast.Subscript) and not isinstance(node.slice, (ast.Constant, ast.Slice))):
            found.add("lists")
        elif isinstance(node, (ast.Dict, ast.DictComp)):
            found.add("dicts")
        elif isinstance(node, ast.JoinedStr) or (isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.strip()):
            found.add("strings")
        elif isinstance(node, ast.Lambda):
            found.add("functions")
        elif isinstance(node, ast.ClassDef):
            found.add("classes")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id == "input":
                found.add("input")
            elif node.func.id in ("dict",):
                found.add("dicts")
            elif node.func.id in ("list", "append"):
                found.add("lists")
        elif isinstance(node, ast.Attribute) and node.attr in ("append", "pop", "extend", "sort"):
            found.add("lists")
        elif isinstance(node, ast.Attribute) and node.attr in ("items", "keys", "values", "setdefault", "get"):
            found.add("dicts")
        elif isinstance(node, ast.Attribute) and node.attr in ("replace", "split", "strip", "lower", "upper", "join", "lstrip", "rstrip"):
            found.add("strings")
    for name, fn in defs.items():
        inner = list(ast.walk(fn))
        if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name for n in inner):
            found.add("recursion")
        if any(isinstance(n, (ast.FunctionDef, ast.Lambda)) and n is not fn for n in inner):
            found.add("functions")
        if any(isinstance(n, ast.Return) and isinstance(n.value, ast.Name) and n.value.id in defs for n in inner):
            found.add("functions")
    return [key for key, _ in SKILLS if key in found]
