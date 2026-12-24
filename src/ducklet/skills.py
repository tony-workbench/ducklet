"""Which programming skills a program uses, read from its code, so results can be added up across problems.

The skill map shows, for each skill, how the learner did on every problem that uses it: tests passed when
writing and predictions right when tracing. Skills are found by reading the
program's syntax tree, never by a model, so the same program always counts toward the same skills.
"""

from __future__ import annotations

import ast
from collections.abc import Container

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


METHODS = {  # a method that is only used on this kind of value
    **dict.fromkeys(("append", "pop", "extend", "sort"), "lists"),
    **dict.fromkeys(("items", "keys", "values", "setdefault", "get"), "dicts"),
    **dict.fromkeys(("replace", "split", "strip", "lower", "upper", "join", "lstrip", "rstrip"), "strings"),
}
CALLS = {"input": "input", "dict": "dicts", "list": "lists", "append": "lists"}


def _skill_of(node: ast.AST) -> str | None:
    """The skill that one piece of the syntax tree shows, if any."""
    if isinstance(node, (ast.For, ast.While, ast.comprehension)):
        return "loops"
    if isinstance(node, (ast.If, ast.IfExp)):
        return "branches"
    if isinstance(node, (ast.List, ast.ListComp)):
        return "lists"
    if isinstance(node, ast.Subscript):
        return None if isinstance(node.slice, (ast.Constant, ast.Slice)) else "lists"
    if isinstance(node, (ast.Dict, ast.DictComp)):
        return "dicts"
    if isinstance(node, ast.JoinedStr):
        return "strings"
    if isinstance(node, ast.Constant):
        return "strings" if isinstance(node.value, str) and node.value.strip() else None
    if isinstance(node, ast.Lambda):
        return "functions"
    if isinstance(node, ast.ClassDef):
        return "classes"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return CALLS.get(node.func.id)
    return METHODS.get(node.attr) if isinstance(node, ast.Attribute) else None


def _skills_of_function(fn: ast.AST, name: str, defs: Container[str]) -> set[str]:
    """What only shows in a function as a whole: it calls itself, holds another function, or hands one back."""
    found, inner = set(), list(ast.walk(fn))
    if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name for n in inner):
        found.add("recursion")
    if any(isinstance(n, (ast.FunctionDef, ast.Lambda)) and n is not fn for n in inner):
        found.add("functions")
    if any(isinstance(n, ast.Return) and isinstance(n.value, ast.Name) and n.value.id in defs for n in inner):
        found.add("functions")
    return found


def skills_of(code: str) -> list[str]:
    """The skills the program uses, in the order of SKILLS."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    tree.body = [n for n in tree.body if not (isinstance(n, ast.If) and "__name__" in ast.unparse(n.test))]
    found = {_skill_of(node) for node in ast.walk(tree)}
    defs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for name, fn in defs.items():
        found |= _skills_of_function(fn, name, defs)
    return [key for key, _ in SKILLS if key in found]
