"""The statistics of the evals: rates with a 95 % interval, a difference of two rates, and agreement with a label.

Standard library only. An item nobody could decide on (`None`) is never part of a rate. A rate of nothing is "not
evaluable", which is not the same as 0.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Any

Z = 1.959964  # 95 %
NOT_EVALUABLE = "not evaluable"


def wilson(hits: int, of: int) -> tuple[float, float]:
    """Wilson's 95 % interval of a rate: unlike the plain one it stays honest at 0 of n."""
    if of <= 0:
        raise ValueError("a rate of nothing has no interval")
    if not 0 <= hits <= of:
        raise ValueError(f"{hits} of {of} is not a rate")
    p, z2 = hits / of, Z * Z
    middle = p + z2 / (2 * of)
    spread = Z * math.sqrt(p * (1 - p) / of + z2 / (4 * of * of))
    low, high = (middle - spread) / (1 + z2 / of), (middle + spread) / (1 + z2 / of)
    return (0.0 if hits == 0 else low), (1.0 if hits == of else high)


def newcombe(hits_a: int, of_a: int, hits_b: int, of_b: int) -> tuple[float, float, float]:
    """The difference a - b of two rates and its 95 % interval (Newcombe 1998, the score method without pairing)."""
    a, b = hits_a / of_a, hits_b / of_b
    (low_a, high_a), (low_b, high_b) = wilson(hits_a, of_a), wilson(hits_b, of_b)
    low = a - b - math.sqrt((a - low_a) ** 2 + (high_b - b) ** 2)
    high = a - b + math.sqrt((high_a - a) ** 2 + (b - low_b) ** 2)
    return a - b, low, high


def rate(verdicts: Iterable[bool | None]) -> dict[str, Any]:
    """How many said yes, of those that were decided."""
    known = [v for v in verdicts if v is not None]
    if not known:
        return {"hits": 0, "of": 0, "rate": None, "verdict": NOT_EVALUABLE}
    low, high = wilson(sum(known), len(known))
    return {
        "hits": sum(known),
        "of": len(known),
        "rate": round(sum(known) / len(known), 4),
        "low": round(low, 4),
        "high": round(high, 4),
    }


def difference(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Rate a minus rate b, in points of 100. An interval that spans zero confirms nothing."""
    if not a["of"] or not b["of"]:
        return {"points": None, "confirmed": None, "verdict": NOT_EVALUABLE}
    gap, low, high = newcombe(a["hits"], a["of"], b["hits"], b["of"])
    sure = low > 0 or high < 0
    return {
        "points": round(100 * gap, 1),
        "low": round(100 * low, 1),
        "high": round(100 * high, 1),
        "confirmed": sure,
        "verdict": "confirmed" if sure else "not confirmed",
    }


def agreement(pairs: Sequence[tuple[bool, bool | None]]) -> dict[str, Any]:
    """A judge against the label: (label, verdict) pairs. A blank verdict is counted, never scored."""
    known = [(label, bool(said)) for label, said in pairs if said is not None]
    n = len(known)
    out: dict[str, Any] = {"items": len(pairs), "judged": n, "blank": len(pairs) - n}
    if not n:
        return out | {"verdict": NOT_EVALUABLE}
    both, neither = sum(a and b for a, b in known), sum(not a and not b for a, b in known)
    yes, no = sum(a for a, _ in known), sum(not a for a, _ in known)
    said_yes = sum(b for _, b in known)
    chance = (yes * said_yes + no * (n - said_yes)) / (n * n)
    agree = (both + neither) / n
    low, high = wilson(both + neither, n)
    return out | {
        "agree": round(agree, 4),
        "low": round(low, 4),
        "high": round(high, 4),
        "sensitivity": round(both / yes, 4) if yes else None,
        "specificity": round(neither / no, 4) if no else None,
        "kappa": round((agree - chance) / (1 - chance), 4) if chance < 1 else None,
        "missed": yes - both,
        "false_alarms": no - neither,
    }


def percentile(values: Sequence[float], share: float) -> float:
    """The nearest-rank percentile: always a time that was really measured."""
    if not values:
        raise ValueError("no values")
    return sorted(values)[max(0, math.ceil(share * len(values)) - 1)]
