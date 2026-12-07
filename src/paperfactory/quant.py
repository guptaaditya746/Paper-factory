"""Numbers made by code, never by the writer model (merged from paperfactory and paper-builder, 7 Dec 2026).

  pooled        inverse-variance fixed-effect pool of estimates with 95% CIs, Cochran's Q and I^2 (facts.py reads
                a compare answer's pooled change with it). Rows of different measures or settings are refused.
  draw          one value inside a [low, high] range with a fixed number of decimals, never equal to a forbidden
                value (the real published values kept as range evidence in packs/webis/ranges.jsonl).
  number_text   how a paper prints a number: the fact's own decimals, thousands separators from 10,000 on.

The old field-pack number maker (entity numbers and effects from packs/fields/*.json, ClinicalTrials.gov ranges) was
medicine-specific and is removed with the field packs.
"""
from __future__ import annotations

import json
import math
import random
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

Z = 1.959964


def _rnd(x: float, d: int) -> float:
    return round(x + 0.0, d)


def _canon(x: float | str, decimals: int) -> Decimal:
    return Decimal(str(x)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_EVEN)


def draw(low: float, high: float, decimals: int, rng: random.Random,
         forbidden: list[float] | tuple[float, ...] = (), tries: int = 1000) -> float:
    """A value in [low, high] printed with `decimals` decimals that differs, at that precision, from every
    forbidden value. Raises ValueError when the range holds no allowed value."""
    if not low <= high:
        raise ValueError(f"empty range [{low}, {high}]")
    bad = {_canon(v, decimals) for v in forbidden}
    for _ in range(tries):
        v = _canon(rng.uniform(low, high), decimals)
        if Decimal(str(low)) <= v <= Decimal(str(high)) and v not in bad:
            return float(v)
    raise ValueError(f"no value in [{low}, {high}] with {decimals} decimals avoids the forbidden values")


def number_text(value: float | int | str, decimals: int | None = None) -> str:
    """The printed form of a number: `decimals` decimals (None: as few as the value needs, at most six significant
    digits), thousands separators from 10,000 on for whole numbers. Text values are returned unchanged."""
    if isinstance(value, str):
        return value
    if decimals is None:
        if float(value) == int(value):
            decimals = 0
        else:
            decimals = max(0, min(6, -Decimal(str(value)).normalize().as_tuple().exponent))
    d = _canon(value, decimals)
    if decimals == 0 and abs(d) >= 10000:
        return f"{int(d):,}"
    return format(d, "f")


def pooled(rows: list[dict[str, Any]], eff: dict[str, Any]) -> dict[str, Any]:
    """Inverse-variance fixed-effect pool of estimates with 95% CIs (log scale for ratios), Cochran's Q and I^2 (%).
    rows: [{"estimate", "ci_low", "ci_high"}, optional "key"], at least 2. Rows pool only when they measure the same
    thing: a row's "key" names its measure, unit and setting, and rows with different keys are refused."""
    keys = {json.dumps(x["key"], sort_keys=True) for x in rows if "key" in x}
    if len(keys) > 1 or (keys and any("key" not in x for x in rows)):
        raise ValueError(f"refusing to pool results of different measures or settings: {sorted(keys)}")
    d = eff.get("decimals", 2)
    ratio = eff["scale"] == "ratio"
    tf = math.log if ratio else (lambda x: x)
    ys, ws = [], []
    for x in rows:
        se = (tf(x["ci_high"]) - tf(x["ci_low"])) / (2 * Z)
        ys.append(tf(x["estimate"]))
        ws.append(1 / max(se, 1e-9) ** 2)
    m = sum(w_ * y for w_, y in zip(ws, ys)) / sum(ws)
    se = math.sqrt(1 / sum(ws))
    q = sum(w_ * (y - m) ** 2 for w_, y in zip(ws, ys))
    i2 = max(0.0, (q - (len(ys) - 1)) / q) * 100 if q > 0 else 0.0
    back = math.exp if ratio else (lambda x: x)
    return {"estimate": _rnd(back(m), d), "ci_low": _rnd(back(m - Z * se), d), "ci_high": _rnd(back(m + Z * se), d),
            "studies": len(ys), "q": _rnd(q, 2), "i2": _rnd(i2, 1)}
