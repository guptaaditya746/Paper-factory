"""What the planner knows before any question: names, ids, bounds and built-in ranges (code only).

- Real names come from the Webis pack (`vocab.json`: datasets, measures, baselines, encoders, tests) and its
  `ranges.jsonl`. They are `origin: "webis"`. Names a proposal adds are `origin: "synthetic"`.
- `eid(name)`: the entity id of a name (lower-case letters and digits joined by `_`), the same for every run.
- Measure bounds and decimals: 0-1 for most IR measures (3 decimals); correlations -1..1; user-study measures from
  a closed list (task time in seconds, success rate, SUS, Likert mean) are built in and need no pack range.
- Count fields by group (`count` facts) and the default ranges code draws them from. A proposal never gives
  numbers; counts always come from these ranges and the rules in build.py (kept = recruited - excluded, ...).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PACK = Path(__file__).resolve().parents[1] / "packs" / "webis"

PAPER_TYPES = ("method", "collection", "comparison", "user_study", "notebook")
# the ~20 papers (plan, 7 Dec): ids P1..P20 in this order
PAPER_COUNTS = {"method": 10, "collection": 4, "comparison": 2, "user_study": 2, "notebook": 2}
LEVELS = ("D1", "D2", "D3", "D4")
QUESTION_TYPES = ("lookup", "effect", "best", "trend", "list", "conflict", "absent", "near_miss", "out_of_scope")
NOT_REPORTED = ("absent", "near_miss", "out_of_scope")
ENTITY_KINDS = ("method", "baseline", "dataset", "condition", "run")   # kinds a proposal may add
ABOUT_KINDS = ("method", "baseline", "condition", "run")
# what `about` means per paper type (facts-and-questions.md): comparison -> existing system (baseline);
# user study -> condition; notebook -> run id
ABOUT_BY_PAPER = {"method": ("method", "baseline"), "collection": ("method", "baseline"),
                  "comparison": ("baseline", "method"), "user_study": ("condition",),
                  "notebook": ("run", "baseline")}
COUNT_FIELDS = {
    "collection": ("documents", "queries", "judgments", "judgment_depth", "agreement_kappa", "label_levels",
                   "label_share"),
    "study": ("recruited", "excluded", "kept", "group_size", "scale_points"),
    "campaign": ("teams", "runs_submitted", "topics", "rank"),
}
COUNT_PAPER = {"collection": "collection", "study": "user_study", "campaign": "notebook"}
# field -> (low, high, decimals, unit)
COUNT_RANGES: dict[str, tuple[float, float, int, str]] = {
    "documents": (20000, 4000000, 0, "documents"), "queries": (50, 3000, 0, "queries"),
    "judgments": (2000, 90000, 0, "judgments"), "judgment_depth": (10, 100, 0, "documents per query"),
    "agreement_kappa": (0.32, 0.86, 2, ""), "label_levels": (2, 5, 0, "levels"), "label_share": (0.05, 0.55, 2, ""),
    "recruited": (18, 160, 0, "participants"), "excluded": (1, 14, 0, "participants"),
    "kept": (0, 0, 0, "participants"), "group_size": (0, 0, 0, "participants"), "scale_points": (5, 7, 0, "points"),
    "teams": (6, 28, 0, "teams"), "runs_submitted": (14, 120, 0, "runs"), "topics": (25, 100, 0, "topics"),
    "rank": (0, 0, 0, ""),
}
COMPUTED_COUNTS = ("kept", "group_size", "rank")     # never drawn: kept = recruited - excluded, groups split kept

# user-study measures (closed list, built in; synthetic names allowed nowhere else)
STUDY_MEASURES = {"task time": {"bounds": (1, 3600), "decimals": 1, "unit": "s", "higher_is_better": False,
                                "range": (35.0, 420.0)},
                  "success rate": {"bounds": (0, 1), "decimals": 2, "unit": "", "higher_is_better": True,
                                   "range": (0.35, 0.95)},
                  "SUS": {"bounds": (0, 100), "decimals": 1, "unit": "", "higher_is_better": True,
                          "range": (48.0, 88.0)},
                  "Likert mean": {"bounds": (1, 7), "decimals": 2, "unit": "", "higher_is_better": True,
                                  "range": (2.1, 4.7)}}
CORRELATIONS = ("Kendall's tau", "Spearman's rho", "Pearson's r", "Krippendorff's alpha", "Fleiss' kappa",
                "Cohen's kappa")
T_TESTS = ("t-test", "paired t-test")
ALPHA = 0.05
RUNS = {"method": 5, "collection": 1, "comparison": 1, "user_study": 1, "notebook": 1}
STUDY_N = 20      # participants per condition for a user-study t-test when no `kept` count is planned


def eid(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower().replace("@", "_at_")).strip("_")
    return s or "x"


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


@dataclass
class Known:
    """Names the world may use: real (pack) and built-in, by kind; their alias patterns; the pack ranges."""
    names: dict[str, dict[str, Any]] = field(default_factory=dict)          # name -> {kind, aliases, origin}
    patterns: list[tuple[str, re.Pattern[str]]] = field(default_factory=list)  # (real name, alias regex)
    ranges: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)  # (dataset, measure) -> range
    forbidden: list[float] = field(default_factory=list)

    def kind(self, name: str) -> str | None:
        e = self.names.get(name)
        return e["kind"] if e else None

    def by_kind(self, kind: str) -> list[str]:
        return [n for n, e in self.names.items() if e["kind"] == kind]


VOCAB_KIND = {"datasets": "dataset", "measures": "measure", "baselines": "baseline", "encoders": "encoder",
              "tests": "test"}


def load_known(pack: Path = PACK) -> Known:
    """The pack's names (vocab.json) and ranges (ranges.jsonl), read directly so the planner does not depend on
    another agent's loader changes; plus the built-in user-study measures."""
    k = Known()
    vocab = json.loads((pack / "vocab.json").read_text(encoding="utf-8"))
    for key, kind in VOCAB_KIND.items():
        for v in vocab.get(key, []):
            k.names.setdefault(v["name"], {"kind": kind, "aliases": [], "origin": "webis"})
            for a in v.get("aliases", []):
                try:
                    k.patterns.append((v["name"], re.compile(a)))
                except re.error:
                    pass
    for name, m in STUDY_MEASURES.items():
        k.names.setdefault(name, {"kind": "measure", "aliases": [], "origin": "builtin"})
    for line in (pack / "ranges.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["high"] > r["low"]:        # one-value "ranges" (low == high) cannot be drawn from
            k.ranges[(r["dataset"], r["measure"])] = {"low": r["low"], "high": r["high"], "origin": "webis"}
        k.forbidden += [s["value"] for s in r.get("sources", []) if isinstance(s.get("value"), (int, float))]
    return k


def measure_bounds(measure: str) -> tuple[float, float]:
    if measure in STUDY_MEASURES:
        return STUDY_MEASURES[measure]["bounds"]
    if measure in CORRELATIONS:
        return (-1.0, 1.0)
    return (0.0, 1.0)


def measure_decimals(measure: str) -> int:
    if measure in STUDY_MEASURES:
        return STUDY_MEASURES[measure]["decimals"]
    return 3


def measure_entity(measure: str) -> dict[str, Any]:
    m = STUDY_MEASURES.get(measure)
    up = m["higher_is_better"] if m else True
    return {"higher_is_better": up, "better": "higher" if up else "lower"}


def unit_of(measure: str) -> str:
    m = STUDY_MEASURES.get(measure)
    return m["unit"] if m else ""
