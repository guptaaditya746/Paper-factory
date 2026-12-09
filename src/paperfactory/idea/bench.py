"""Stage 4: benchmark questions. Code picks each target and derives its gold from world.json and the ledger; Haiku
only words the question; a blind call answers it from the published evidence alone, and code compares."""
from __future__ import annotations

import json
import re
from itertools import combinations

from paperfactory.idea.draft import NUM, item_text
from paperfactory.idea.ledger import display_block
from paperfactory.idea.world import BANDS, ask_json, has_digits

FAMILY = {"dense": "dense retrieval", "lexical": "lexical matching (BM25)", "hybrid": "hybrid retrieval",
          "learned-sparse": "learned sparse retrieval"}


# ---------- targets and gold ----------

def _rows(ledger, **kw):
    return [r for r in ledger if all(r.get(k) == v for k, v in kw.items())]


def _cell(ledger, aid, row, col):
    return next((r for r in ledger if r["type"] == "cell" and r["item"] == aid and r["row"] == row and r["col"] == col), None)


def _f(r) -> float:
    return float(r["text"])


def _gap(ledger, a, b, w, col):
    """better-minus-worse from two published cells, and their ledger ids."""
    x, y = _cell(ledger, a["id"], b, col), _cell(ledger, a["id"], w, col)
    if not x or not y:
        return None, []
    return round(_f(x) - _f(y), 3), [x["id"], y["id"]]


def _primary(ledger, iid):
    return [r["id"] for r in ledger if r["type"] == "statement" and r["item"] == iid
            and r["role"] in ("primary", "restate", "admission")]


def targets(world: dict, ledger: list[dict]) -> list[dict]:
    """Candidate targets, by type, each with its gold. A target needs every gold point grounded in the ledger."""
    out: dict[str, list[dict]] = {}
    main = {a["paper"]: a for a in world["artifacts"] if a["kind"] == "main"}
    fam = {s["name"]: s["family"] for s in world["systems"]}

    def add(t: dict) -> None:
        out.setdefault(t["type"], []).append(t)

    # citation accuracy: restatements with a number (the misquote and the accurate one)
    for r in world["restatements"]:
        if not r["number"]:
            continue
        src = item_text(world, r["source"])
        cmp = src["compare"]
        d, cids = _gap(ledger, main[src["paper"]], cmp["better"], cmp["worse"], cmp["on"])
        later = _primary(ledger, r["id"])
        if d is None or not later:
            continue
        add({"type": "citation_accuracy", "key": r["id"], "asks": "fact", "systems": [cmp["better"], cmp["worse"]],
             "collections": [cmp["on"]],
             "about": f"whether a later study's account of how much {cmp['better']} improved over {cmp['worse']} on "
                      f"{cmp['on']} matches what the earlier study that measured it actually published",
             "options": ["accurate", "inaccurate"], "verdict": "accurate" if r["faithful"] else "inaccurate",
             "points": [{"text": f"The later study says the gain was {r['number']['stated']:.3f}.",
                         "value": r["number"]["stated"], "ledger": later},
                        {"text": f"The earlier study's table gives a gain of {d:.3f} ({cmp['better']} minus {cmp['worse']} "
                                 f"on {cmp['on']}).", "value": d, "ledger": cids}],
             "full_credit": [0, 1]})

    # overstated summary: what the author claimed vs what the results support
    g = next((c for c in world["claims"] if c["id"] == "G1"), None)
    if g:
        dsc = next(x for x in world["discrepancies"] if x["item"] == "G1")
        src = item_text(world, g["of"])
        cmp, a = src["compare"], main[g["paper"]]
        grow = [r["id"] for r in ledger if r["type"] == "statement" and r["item"] == "G1"]
        d1, c1 = _gap(ledger, a, cmp["better"], cmp["worse"], dsc["holds_on"])
        d2, c2 = _gap(ledger, a, cmp["better"], cmp["worse"], dsc["fails_on"])
        if grow and d1 is not None and d2 is not None:
            base = {"systems": [cmp["better"], cmp["worse"]], "collections": [dsc["holds_on"], dsc["fails_on"]]}
            add({"type": "claim_reported", "key": "G1", "asks": "reported", **base,
                 "about": f"what the study that introduced {cmp['better']} claims in its abstract about {cmp['better']} "
                          f"versus {cmp['worse']}",
                 "options": ["claims a general advantage", "claims an advantage only under some conditions",
                             "claims no advantage"],
                 "verdict": "claims a general advantage",
                 "points": [{"text": f"The abstract states: {g['text']}", "ledger": grow[:1]}], "full_credit": [0]})
            add({"type": "claim_supported", "key": "G1", "asks": "supported", **base,
                 "about": f"whether the study's own results support its general claim that {g['text'][0].lower()}"
                          f"{g['text'][1:].rstrip('.')}",
                 "options": ["supported", "partly supported", "not supported"], "verdict": "partly supported",
                 "points": [{"text": f"On {dsc['holds_on']} the gain is {d1:.3f}.", "value": d1, "ledger": c1},
                            {"text": f"On {dsc['fails_on']} the difference is {d2:.3f}, so the gain does not hold there.",
                             "value": d2, "ledger": c2},
                            {"text": f"The claim is stated without that condition: {g['text']}", "ledger": grow[:1]}],
                 "full_credit": [0, 1]})

    # was the stated cause tested?
    for u in world.get("admissions", []):
        ex = item_text(world, u["of"])
        e_rows, u_rows = _primary(ledger, ex["id"]), _primary(ledger, u["id"])
        if e_rows and u_rows:
            add({"type": "tested", "key": u["id"], "asks": "supported", "systems": [], "collections": [],
                 "about": f"whether the explanation that {ex['text'][0].lower()}{ex['text'][1:].rstrip('.')} was tested "
                          f"by an experiment",
                 "options": ["tested and confirmed", "tested and refuted", "not tested"], "verdict": "not tested",
                 "points": [{"text": f"The paper gives the explanation: {ex['text']}", "ledger": e_rows},
                            {"text": f"It states that the cause ({u['cause']}) was not varied: {u['text']}",
                             "ledger": u_rows}], "full_credit": [0, 1]})

    # findings checked against their table
    for c in world["claims"]:
        cmp = c.get("compare")
        if not cmp or c["truth"] != "supported":
            continue
        d, cids = _gap(ledger, main[c["paper"]], cmp["better"], cmp["worse"], cmp["on"])
        rows = _primary(ledger, c["id"])
        if d is None or not rows:
            continue
        tie = cmp["size"] == "none"
        add({"type": "finding_check", "key": c["id"], "asks": "supported", "systems": [cmp["better"], cmp["worse"]],
             "collections": [cmp["on"]],
             "about": f"whether {cmp['better']} retrieves better than {cmp['worse']} on {cmp['on']}, according to the "
                      f"published results",
             "options": ["clearly better", "about the same", "worse"],
             "verdict": "about the same" if tie else ("clearly better" if d > 0 else "worse"),
             "points": [{"text": f"The table gives a difference of {d:+.3f}.", "value": d, "ledger": cids},
                        {"text": f"The paper states: {c['text']}", "ledger": rows}], "full_credit": [0]})

    # the same pair across conditions, inside one paper
    for p in world["papers"]:
        a = main[p["id"]]
        if len(a["collections"]) < 2:
            continue
        for b, w in combinations(a["systems"], 2):
            gaps = {c: _gap(ledger, a, b, w, c) for c in a["collections"]}
            if any(v[0] is None for v in gaps.values()):
                continue
            ds = [v[0] for v in gaps.values()]
            if max(ds) - min(ds) < 0.02:
                continue
            add({"type": "across_conditions", "key": f"{p['id']}:{b}:{w}", "asks": "fact", "systems": [b, w],
                 "collections": list(a["collections"]),
                 "about": f"how the difference between {b} and {w} changes between the collections "
                          f"{' and '.join(a['collections'])} within one study",
                 "options": ["the same on all", "changes with the collection"], "verdict": "changes with the collection",
                 "points": [{"text": f"On {c}: {b} minus {w} is {v[0]:+.3f}.", "value": v[0], "ledger": v[1]}
                            for c, v in gaps.items()], "full_credit": list(range(len(gaps)))})

    # the same pair and collection in two papers
    for p1, p2 in combinations(world["papers"], 2):
        a1, a2 = main[p1["id"]], main[p2["id"]]
        for c in set(a1["collections"]) & set(a2["collections"]):
            for b, w in combinations(sorted(set(a1["systems"]) & set(a2["systems"])), 2):
                (x, i1), (y, i2) = _gap(ledger, a1, b, w, c), _gap(ledger, a2, b, w, c)
                if x is None or y is None:
                    continue
                way = lambda d: "tie" if abs(d) <= BANDS["none"][1] else ("pos" if d > 0 else "neg")  # noqa: E731
                agree = way(x) == way(y)
                add({"type": "across_papers", "key": f"{c}:{b}:{w}", "asks": "fact", "systems": [b, w],
                     "collections": [c],
                     "about": f"whether two studies agree on whether {b} or {w} works better on {c}",
                     "options": ["agree", "disagree"], "verdict": "agree" if agree else "disagree",
                     "points": [{"text": f"The earlier study: {b} minus {w} is {x:+.3f}.", "value": x, "ledger": i1},
                                {"text": f"The later study: {b} minus {w} is {y:+.3f}.", "value": y, "ledger": i2}],
                     "full_credit": [0, 1]})

    # query-length breakdown
    for a in world["artifacts"]:
        if a["kind"] != "breakdown":
            continue
        base = next(m for m in main.values() if m["paper"] == a["paper"])["baseline"]
        for s in a["systems"]:
            if s == base:
                continue
            for c in a["collections"]:
                cols = [f"{c}, {lab}" for lab in a["groups"].values()]
                (gs, ids_s), (gl, ids_l) = _gap(ledger, a, s, base, cols[0]), _gap(ledger, a, s, base, cols[1])
                if gs is None or gl is None:
                    continue
                v = ("no clear dependence" if abs(gs - gl) < 0.015 else
                     "larger for short queries" if gs > gl else "larger for long queries")
                add({"type": "breakdown", "key": f"{s}:{c}", "asks": "fact", "systems": [s, base], "collections": [c],
                     "about": f"whether the difference between {s} and {base} on {c} depends on query length",
                     "options": ["larger for short queries", "larger for long queries", "no clear dependence"],
                     "verdict": v,
                     "points": [{"text": f"Short queries: {gs:+.3f}.", "value": gs, "ledger": ids_s},
                                {"text": f"Long queries: {gl:+.3f}.", "value": gl, "ledger": ids_l}],
                     "full_credit": [0, 1]})

    # ablation
    for a in world["artifacts"]:
        if a["kind"] != "ablation":
            continue
        for c in a["collections"]:
            full = _cell(ledger, a["id"], f"{a['system']} (full)", c)
            vs = [(v["removes"], _cell(ledger, a["id"], f"{a['system']} without {v['removes']}", c)) for v in a["variants"]]
            if not full or any(r is None for _, r in vs):
                continue
            drops = sorted(((round(_f(full) - _f(r), 3), rm, r["id"]) for rm, r in vs), reverse=True)
            if drops[0][0] - drops[1][0] < 0.005:
                continue
            add({"type": "ablation", "key": f"{a['id']}:{c}", "asks": "fact", "systems": [a["system"]], "collections": [c],
                 "about": f"which component of {a['system']} matters most on {c}, judged by how much removing it hurts",
                 "options": [rm for rm, _ in vs], "verdict": drops[0][1],
                 "points": [{"text": f"Removing {rm} costs {d:.3f}.", "value": d, "ledger": [full["id"], rid]}
                            for d, rm, rid in drops], "full_credit": [0]})

    # synthesis across all papers: dense vs lexical by collection
    dense = [s for s, f in fam.items() if f == "dense"]
    if dense and "BM25" in fam:
        pts = []
        for p in world["papers"]:
            a = main[p["id"]]
            for s in dense:
                if s in a["systems"] and "BM25" in a["systems"]:
                    for c in a["collections"]:
                        d, ids = _gap(ledger, a, s, "BM25", c)
                        if d is not None:
                            pts.append({"text": f"{p['id']} on {c}: {s} minus BM25 is {d:+.3f}.", "value": d, "ledger": ids})
        if pts and {p["value"] > 0.01 for p in pts} == {True, False}:
            add({"type": "synthesis", "key": "dense-vs-lexical", "asks": "fact", "systems": dense + ["BM25"],
                 "collections": [c["name"] for c in world["collections"]],
                 "about": "across all the studies, on which kinds of documents dense retrieval beats lexical matching "
                          "and on which it does not",
                 "options": ["always better", "always worse or equal", "depends on the collection"],
                 "verdict": "depends on the collection", "points": pts, "full_credit": list(range(len(pts)))})
    return [t for ts in out.values() for t in ts]


def pick(cands: list[dict], n: int) -> list[dict]:
    """Round-robin over types so that every kind of reasoning is represented; one question per (type, key)."""
    order = ["citation_accuracy", "claim_supported", "claim_reported", "tested", "across_conditions", "across_papers",
             "breakdown", "finding_check", "ablation", "synthesis"]
    by = {t: [c for c in cands if c["type"] == t] for t in order}
    out: list[dict] = []
    while len(out) < n and any(by.values()):
        for t in order:
            if by[t] and len(out) < n:
                out.append(by[t].pop(0))
    return out


def grounded(t: dict, ledger: list[dict]) -> list[str]:
    """Every gold point must rest on published ledger rows, and every value must be readable from them."""
    rows = {r["id"]: r for r in ledger}
    bad = []
    for i, p in enumerate(t["points"]):
        rs = [rows.get(x) for x in p["ledger"]]
        if not rs or any(r is None for r in rs):
            bad.append(f"point {i} cites a ledger id that does not exist")
            continue
        if "value" in p:
            vals = [float(x) for r in rs if r["type"] == "cell" and r["text"] for x in NUM.findall(r["text"])]
            texts = " ".join(r.get("text") or "" for r in rs if r["type"] == "statement")
            ok = any(abs(v - abs(p["value"])) < 5e-4 for v in vals) \
                or any(abs((a - b) - p["value"]) < 5e-4 for a in vals for b in vals) \
                or f"{abs(p['value']):.3f}" in texts
            if not ok:
                bad.append(f"point {i}: value {p['value']} cannot be read from its published evidence")
    return bad


# ---------- wording and blind answer ----------

QUESTION_V1 = """Task: write one benchmark question for a system that answers from a small set of research papers.

What the question asks about: {about}
Mode: {mode}
Names to replace (never write these names; use the description instead):
{names}

Rules:
- One sentence that ends with "?", in plain words a researcher would use.
- Describe a system by its general kind (for example "dense retrieval" or "lexical matching"); add a distinguishing
  detail only when two systems are of the same kind. Describe a collection by its content (for example "short
  statute sections").
- No paper titles, no author names, no digits, no table numbers.
- Do not hint at the answer.

Output one JSON object, nothing else: {{"question": "..."}}

Examples (other topics):
{{"question": "Does the published evidence support the claim that dense retrieval finds better answers than lexical matching for patient questions in general?"}}
{{"question": "What does the study introducing the clinical dense retriever claim in its abstract about its advantage over BM25?"}}
{{"question": "Does the later study report the size of the earlier study's gain on trial records accurately?"}}
"""
MODES = {"reported": "ask what a paper claims or reports (use the word \"claim\" or \"report\")",
         "supported": "ask whether the published results support it (use \"support\", \"evidence\" or \"results\")",
         "fact": "ask about the published results directly"}


def describe(world: dict, t: dict) -> str:
    fam: dict[str, list[str]] = {}
    for s in world["systems"]:
        fam.setdefault(s["family"], []).append(s["name"])
    out = []
    for s in world["systems"]:
        if s["name"] in t["systems"] and s["name"] != "BM25":
            d = FAMILY.get(s["family"], s["family"])
            out.append(f"- {s['name']}: {d}" + (f" ({s['desc']})" if len(fam[s["family"]]) > 1 else ""))
    for c in world["collections"]:
        if c["name"] in t["collections"]:
            out.append(f"- {c['name']}: {c['desc']} ({c['doc_length']} documents)")
    return "\n".join(out) or "- none"


def check_question(world: dict, t: dict, q: str) -> list[str]:
    bad = []
    banned = [s["name"] for s in world["systems"] if s["name"] != "BM25"] + [c["name"] for c in world["collections"]]
    banned += [p["title"] for p in world["papers"]] + [a.split()[-1] for p in world["papers"] for a in p["authors"]]
    for b in banned:
        if re.search(rf"\b{re.escape(b)}\b", q, re.I):
            bad.append(f"the question names {b!r}; describe it instead")
    if has_digits(q, ["BM25"]):
        bad.append("no digits")
    if not q.strip().endswith("?"):
        bad.append("end with a question mark")
    if t["asks"] == "reported" and not re.search(r"\b(claim|report)", q, re.I):
        bad.append("ask what the paper claims or reports")
    if t["asks"] == "supported" and not re.search(r"\b(support|evidence|results?|tested)\b", q, re.I):
        bad.append("ask whether the published results support it")
    return bad


ANSWER_V1 = """Task: answer a question using only the excerpts of research papers below.

Question: {question}
Choose the answer from: {options}

Excerpts:
{excerpts}

Output one JSON object, nothing else: {{"answer": one of the choices, copied exactly, "reason": one sentence citing
the excerpt it rests on}}
"""


def excerpts(world: dict, t: dict, ledger: list[dict], mds: dict[str, str]) -> str:
    rows = {r["id"]: r for r in ledger}
    seen, out = set(), []
    for p in t["points"]:
        for x in p["ledger"]:
            r = rows[x]
            if r["type"] == "cell":
                k = (r["paper"], r["label"])
                if k not in seen:
                    seen.add(k)
                    out.append(f"[{r['paper']}]\n{display_block(mds[r['paper']], r['label'])}")
            elif x not in seen:
                seen.add(x)
                out.append(f"[{r['paper']}, section \"{r['section']}\"] {r['text']}")
    return "\n\n".join(out)


def make(ask, world: dict, ledger: list[dict], mds: dict[str, str], n: int, log: list) -> tuple[list[dict], list[dict]]:
    """Accepted questions with gold, and the rejected ones with the reason."""
    cands = targets(world, ledger)
    kept, rejected = [], []
    for t in cands:
        bad = grounded(t, ledger)
        (rejected if bad else kept).append({**t, "why": bad} if bad else t)
    chosen = pick(kept, n + 6)                       # a few spares replace questions the blind check rejects
    done: list[dict] = []
    for t in chosen:
        if len(done) >= n:
            break
        p = QUESTION_V1.format(about=t["about"], mode=MODES[t["asks"]], names=describe(world, t))
        try:
            q = ask_json(ask, p, lambda o, t=t: check_question(world, t, str(o.get("question", ""))), log,
                         f"question {t['type']} {t['key']}")["question"].strip()
        except ValueError as e:
            rejected.append({**t, "why": [str(e)]})
            continue
        ex = excerpts(world, t, ledger, mds)
        reply = ask(ANSWER_V1.format(question=q, options=" | ".join(t["options"]), excerpts=ex))
        try:
            got = json.loads(re.search(r"\{.*\}", reply, re.S).group(0))
        except (AttributeError, ValueError):
            got = {}
        rec = {"qid": f"Q{len(done) + 1:02d}", "question": q, "type": t["type"], "asks": t["asks"], "target": t["key"],
               "gold": {"verdict": t["verdict"], "options": t["options"], "points": t["points"],
                        "full_credit": t["full_credit"]},
               "support": sorted({x for p in t["points"] for x in p["ledger"]}),
               "blind": {"answer": got.get("answer"), "reason": got.get("reason")}}
        if got.get("answer") != t["verdict"]:
            rejected.append({**rec, "why": [f"blind answer {got.get('answer')!r} differs from gold {t['verdict']!r}"]})
            continue
        done.append(rec)
    return done, rejected
