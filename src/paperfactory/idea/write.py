"""Paper layouts from real-paper forms, and made-up author names."""
from __future__ import annotations

import json
import random
import re
from pathlib import Path


PACK = Path(__file__).resolve().parents[1] / "packs" / "webis"
GENERIC = {"intro": "Introduction", "related": "Related Work", "method": "Method", "setup": "Experimental Setup",
           "collection": "Test Collections", "results": "Results", "analysis": "Analysis", "discussion": "Discussion",
           "limitations": "Limitations", "conclusion": "Conclusion", "other": "Discussion"}
SECOND = {"results": "Further Results", "analysis": "Further Analysis", "method": "Implementation Details",
          "setup": "Further Setup Details", "other": "Further Discussion"}
FIRST = ["Ines", "Malte", "Sofia", "Jonas", "Amara", "Lena", "Tobias", "Mira", "Karim", "Elif", "Hanna", "Ruben"]
LAST = ["Lindqvist", "Okafor", "Haverkamp", "Brandt", "Castell", "Mertens", "Novak", "Garbers", "Sandoval", "Iwu"]
BACKGROUND = ["probabilistic term weighting for ranking", "dense passage retrieval with dual encoders",
              "evaluation of ranking with graded relevance", "domain adaptation of neural retrievers",
              "re-ranking with cross-encoders", "test collections for professional search"]
COMMON = {"introduction", "related", "work", "background", "conclusion", "conclusions", "and", "future", "results",
          "discussion", "limitations", "evaluation", "experimental", "experiments", "setup", "experiment", "analysis",
          "ethics", "statement", "summary", "outlook", "settings", "findings", "the", "of", "prior", "research"}


# ---------- layout ----------

def layout(paper: dict, rng: random.Random, words: int) -> list[dict]:
    want = {"method": "method", "comparison": "other", "reproduction": "other", "resource": "collection"}.get(paper["type"], "other")
    forms = [json.loads(x) for x in (PACK / "forms.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    ok = [f for f in forms if f["type"] == want and {s["kind"] for s in f["sections"]} >= {"intro", "conclusion"}
          and {s["kind"] for s in f["sections"]} & {"results", "analysis"} and 4 <= len(f["sections"]) <= 9]
    form = rng.choice(ok)
    secs = [{"h": "Abstract", "kind": "abstract", "words": 180}]
    total = sum(s["share"] for s in form["sections"]) or 1
    for s in form["sections"]:
        t = s["title"]
        if s["kind"] in ("method", "collection", "other", "analysis") or re.search(r"\d", t) \
                or not set(re.findall(r"[a-z]+", t.lower())) <= COMMON:   # real headings only when generic
            t = GENERIC.get(s["kind"], "Discussion")
        if t in {x["h"] for x in secs}:               # two sections of one kind: give the second its own name
            t = SECOND.get(s["kind"], "")
        if not t or t in {x["h"] for x in secs}:
            continue
        secs.append({"h": t, "kind": s["kind"], "words": max(150, int(words * s["share"] / total))})
    if paper["type"] != "method":                       # a comparison describes its collections; give it a home
        if not any(s["kind"] in ("setup", "collection") for s in secs):
            i = next(i for i, s in enumerate(secs) if s["kind"] in ("results", "analysis"))
            secs.insert(i, {"h": "Experimental Setup", "kind": "setup", "words": int(words * 0.12)})
    return secs


# ---------- names ----------

def people(rng: random.Random, n: int) -> list[str]:
    return [f"{rng.choice(FIRST)} {rng.choice(LAST)}" for _ in range(n)]
