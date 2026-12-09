"""Step 1: request → claim plan (model), checked by code."""
from __future__ import annotations

import json
import re

TYPES = ("method", "comparison", "reproduction", "resource", "user_study")
SIZES = ("large", "small", "none")
KINDS = ("finding", "condition", "explanation", "method")
RELATIONS = ("supports", "qualifies", "contradicts")
OUTCOMES = {
    "a_wins": "the proposed or newer approach is clearly better everywhere it is tested",
    "mixed": "it depends: each approach wins under some conditions, and the papers together explain when",
    "disagree": "the papers disagree: an early paper reports a clear gain and a later paper finds a much smaller one",
    "baseline_holds": "the newer approach barely beats the simple baseline",
}

PLAN_V1 = """Task: turn a research idea into a claim plan for {n} made-up research papers in information retrieval.

Input:
- idea: {idea}
- paper types, in publication order: {types}
- expected outcome across the papers: {outcome}
- optional details from the user (use them when given; invent the rest): {details}

Output: one JSON object, nothing else, with these fields:
- "field": the research area in a few words.
- "metric": the one effectiveness measure all papers report (for example "nDCG@10").
- "systems": 3 to 5 systems. Each: {{"name", "family" ("lexical", "dense", "hybrid" or "learned-sparse"), "desc" (one sentence)}}.
  Include "BM25" as the lexical baseline. Invent short one-word names for the others (no real system names).
- "collections": 2 or 3 test collections. Each: {{"name" (invented, one or two words), "desc" (one sentence),
  "doc_length" ("short" or "long")}}.
- "papers": one per type, in the order given. Each: {{"key" ("A", "B", "C", ...), "type", "title", "proposes"
  (the system the paper introduces, or null), "evaluates" (system names it reports), "on" (collection names it uses)}}.
- "claims": 5 to 8 per paper. Each:
  {{"id" ("C1", "C2", ... unique over all papers), "paper" (key), "kind", "text", "compare", "cites", "relation"}}
  kind: "finding" (a result of the paper's own experiment), "condition" (when a finding holds or fails),
        "explanation" (why it happens), "method" (how the proposed system works).
  text: one plain sentence a reader could check against the paper. No numbers in it.
  compare: for a finding that compares two systems on one collection,
        {{"better", "worse", "on", "size" ("large", "small" or "none" for a tie)}}; otherwise null.
        Both systems must be in the paper's "evaluates" and the collection in its "on".
  cites: ids of claims of EARLIER papers that this claim restates, builds on or questions; otherwise [].
  relation: with cites, "supports", "qualifies" or "contradicts"; otherwise null.

Rules:
- Every paper has at least 2 findings with a compare, and every method paper has at least 1 "method" claim.
- Every paper after the first has at least 2 claims that cite claims of earlier papers.
- Two compares of the same two systems on the same collection must agree (same better system), across all papers.
- The claims together must show the expected outcome.

Example (a different idea; shows the shape only):
{{"field": "medical search", "metric": "nDCG@10",
 "systems": [{{"name": "BM25", "family": "lexical", "desc": "Classic term-matching baseline."}},
             {{"name": "Medex", "family": "dense", "desc": "A dense retriever trained on clinical questions."}}],
 "collections": [{{"name": "Trialset", "desc": "Clinical trial records.", "doc_length": "long"}},
                 {{"name": "Askmed", "desc": "Short patient questions with answers.", "doc_length": "short"}}],
 "papers": [{{"key": "A", "type": "method", "title": "Medex: Dense Retrieval for Clinical Questions", "proposes": "Medex",
              "evaluates": ["BM25", "Medex"], "on": ["Askmed", "Trialset"]}}],
 "claims": [{{"id": "C1", "paper": "A", "kind": "finding", "text": "Medex retrieves better answers than BM25 for short patient questions.",
             "compare": {{"better": "Medex", "worse": "BM25", "on": "Askmed", "size": "large"}}, "cites": [], "relation": null}},
            {{"id": "C2", "paper": "A", "kind": "condition", "text": "On long trial records the gain of Medex over BM25 disappears.",
             "compare": {{"better": "BM25", "worse": "Medex", "on": "Trialset", "size": "none"}}, "cites": [], "relation": null}}]}}
"""

REPAIR_V1 = """Your claim plan failed these checks. Return the whole corrected JSON object, nothing else.

Failed checks:
{fails}

Your plan:
{plan}
"""


def prompt(req: dict) -> str:
    details = {k: v for k, v in req.items() if k not in ("idea", "types", "outcome", "id") and v}
    return PLAN_V1.format(n=len(req["types"]), idea=req["idea"], types=", ".join(req["types"]),
                          outcome=OUTCOMES.get(req["outcome"], req["outcome"]),
                          details=json.dumps(details, ensure_ascii=False) if details else "none")


def parse(reply: str) -> dict:
    m = re.search(r"\{.*\}", reply, re.S)
    if not m:
        raise ValueError("no JSON object in the reply")
    return json.loads(m.group(0))


def check(plan: dict, req: dict) -> list[str]:
    """Every failed rule as one line; empty means the plan is accepted."""
    bad: list[str] = []
    try:
        sys = {s["name"]: s for s in plan["systems"]}
        col = {c["name"]: c for c in plan["collections"]}
        papers = plan["papers"]
        claims = plan["claims"]
    except (KeyError, TypeError) as e:
        return [f"missing field {e}"]
    if "BM25" not in sys:
        bad.append("BM25 is not among the systems")
    if [p.get("type") for p in papers] != list(req["types"]):
        bad.append(f"paper types must be exactly {req['types']} in that order")
    keys = [p.get("key") for p in papers]
    order = {k: i for i, k in enumerate(keys)}
    for p in papers:
        for s in p.get("evaluates", []):
            if s not in sys:
                bad.append(f"paper {p['key']} evaluates unknown system {s}")
        for c in p.get("on", []):
            if c not in col:
                bad.append(f"paper {p['key']} uses unknown collection {c}")
        if p.get("proposes") and p["proposes"] not in sys:
            bad.append(f"paper {p['key']} proposes unknown system {p['proposes']}")
    ids = [c.get("id") for c in claims]
    if len(ids) != len(set(ids)):
        bad.append("claim ids are not unique")
    by = {c["id"]: c for c in claims if c.get("id")}
    seen: dict[tuple, str] = {}
    for p in papers:
        mine = [c for c in claims if c.get("paper") == p["key"]]
        if not 5 <= len(mine) <= 8:
            bad.append(f"paper {p['key']} has {len(mine)} claims (5 to 8 needed)")
        if sum(1 for c in mine if c.get("compare")) < 2:
            bad.append(f"paper {p['key']} has fewer than 2 findings with a compare")
        if p["type"] == "method" and not any(c.get("kind") == "method" for c in mine):
            bad.append(f"method paper {p['key']} has no method claim")
        if order[p["key"]] > 0 and sum(1 for c in mine if c.get("cites")) < 2:
            bad.append(f"paper {p['key']} cites fewer than 2 claims of earlier papers")
    for c in claims:
        cid = c.get("id")
        if c.get("kind") not in KINDS:
            bad.append(f"{cid}: kind must be one of {KINDS}")
        if re.search(r"\d", re.sub("|".join(map(re.escape, sys)) or "^$", "", c.get("text", ""))):
            bad.append(f"{cid}: the text contains a number")
        p = next((x for x in papers if x["key"] == c.get("paper")), None)
        if p is None:
            bad.append(f"{cid}: unknown paper {c.get('paper')}")
            continue
        cmp = c.get("compare")
        if cmp:
            if cmp.get("size") not in SIZES:
                bad.append(f"{cid}: size must be one of {SIZES}")
            for s in (cmp.get("better"), cmp.get("worse")):
                if s not in p.get("evaluates", []):
                    bad.append(f"{cid}: {s} is not evaluated in paper {p['key']}")
            if cmp.get("on") not in p.get("on", []):
                bad.append(f"{cid}: collection {cmp.get('on')} is not used in paper {p['key']}")
            if cmp.get("better") == cmp.get("worse"):
                bad.append(f"{cid}: better and worse are the same system")
            pair = (frozenset((cmp.get("better"), cmp.get("worse"))), cmp.get("on"))
            way = cmp.get("better") if cmp.get("size") != "none" else "tie"
            if pair in seen and seen[pair] != way:
                bad.append(f"{cid}: disagrees with another compare of the same systems on {cmp.get('on')}")
            seen.setdefault(pair, way)
        for x in c.get("cites") or []:
            if x not in by:
                bad.append(f"{cid}: cites unknown claim {x}")
            elif order.get(by[x]["paper"], 99) >= order[p["key"]]:
                bad.append(f"{cid}: cites {x}, which is not from an earlier paper")
        if c.get("cites") and c.get("relation") not in RELATIONS:
            bad.append(f"{cid}: relation must be one of {RELATIONS}")
    if req["outcome"] == "mixed":
        fam = {n: s.get("family") for n, s in sys.items()}
        wins = {fam.get(c["compare"]["better"]) for c in claims if c.get("compare") and c["compare"].get("size") != "none"}
        ties = any(c.get("compare") and c["compare"].get("size") == "none" for c in claims)
        if not ("lexical" in wins or ties) or not (wins - {"lexical"}):
            bad.append("outcome is 'mixed' but the compares do not show each side winning (or tying) somewhere")
        if not any(c.get("kind") in ("condition", "explanation") for c in claims):
            bad.append("outcome is 'mixed' but no claim states a condition or an explanation")
    return bad
