"""The style sheets take their values from tokens.css; a value written out says why in an `ad-hoc:` note.

A raw value is a length, a time, a colour or a curve. Free of a note are 0, borders and outlines of 1 or 2 px, and the
whole window (100vw, 100dvh). One note in a rule covers that rule. A space that has a token never stays raw.
"""

from __future__ import annotations

import re
from pathlib import Path

from common import run

RAW = re.compile(
    r"(?<![\w.#-])-?(?:\d+\.?\d*|\.\d+)(?:px|em|rem|ch|vw|vh|dvh|svh|ms|s)\b|#[0-9a-fA-F]{3,8}\b"
    r"|(?:rgba?|hsla?|cubic-bezier)\([^)]*\)"
)
SPACES = {"4px", "8px", "12px", "16px", "24px", "32px", "48px", "96px"}
SPACED = re.compile(r"(?:padding|margin|scroll-margin)(?:-[a-z]+)*|(?:row-|column-)?gap")
LINES = re.compile(r"(?:border|outline)(?:-[a-z]+)*")
PIECE = re.compile(r"/\*.*?\*/|\"[^\"]*\"|'[^']*'|[{};]|[^{};\"'/]+|/", re.S)


def raw_values(name: str, value: str) -> list[str]:
    found = [m[0] for m in RAW.finditer(re.sub(r"\"[^\"]*\"|'[^']*'", "", value))]
    free = {"0px", "0s", "100vw", "100dvh"} | ({"1px", "2px"} if LINES.fullmatch(name) else set())
    return [v for v in found if v not in free]


def faults(text: str) -> list[tuple[int, str]]:
    """(line, what is wrong) for each declaration of one sheet."""
    wrong: list[tuple[int, str]] = []
    rules: list[dict] = []  # the rules that are open here, the innermost last
    words, start = "", 1
    line = 1

    def declared() -> None:
        if not rules or ":" not in words:
            return
        name, value = (part.strip() for part in words.split(":", 1))
        raw = raw_values(name, value)
        if SPACED.fullmatch(name) and SPACES & set(raw):
            wrong.append((start, f"{name}: {', '.join(sorted(SPACES & set(raw)))} has a token"))
        elif raw:
            rules[-1]["raw"].append((start, f"{name}: {', '.join(raw)} has no token and no ad-hoc: note"))

    for piece in PIECE.findall(text):
        if piece.startswith("/*"):
            if rules and "ad-hoc:" in piece:
                rules[-1]["noted"] = True
        elif piece == "{":
            frames = bool(rules) and rules[-1]["head"].startswith("@keyframes")
            rules.append({"head": words.strip(), "raw": [], "noted": frames and rules[-1]["noted"]})
            words = ""
        elif piece in ";}":
            declared()
            words = ""
            if piece == "}" and rules:
                closed = rules.pop()
                wrong += [] if closed["noted"] else closed["raw"]
        else:
            if not words.strip():
                start = line + piece[: len(piece) - len(piece.lstrip())].count("\n")
            words += piece
        line += piece.count("\n")
    return sorted(wrong)


def check(root: Path) -> list[str]:
    ui = root / "src" / "ducklet" / "ui"
    sheets = [p for p in sorted(ui.glob("*.css")) if p.name != "tokens.css"]
    return [f"{p.relative_to(root)}:{at}: {what}" for p in sheets for at, what in faults(p.read_text(encoding="utf-8"))]


if __name__ == "__main__":
    raise SystemExit(run(check, __doc__))
