"""kgbench ledger (CONTRACT section 5): corpus integrity of each paper, then its evidence annotation.

Two operations share the same Haiku calls but have different consequences:
- Material integrity (blocks the paper): a required occurrence (the paper's contract, CONTRACT 2.1) not verified or
  changed, a new material commitment, a contradiction, or a description of a cited paper that the cited paper's own
  text does not bear out (content policy, prompts/_policy.md). These are repaired locally (papers.repair_blocks;
  valid paragraph edits are kept even when another edit of the same round fails), then by removing the offending
  passages, else the paper fails.
- Optional occurrences are not checked here: a missing optional annotation is not a scientific defect. Benchmark
  evidence is annotated per question (benchmark.generate_gold_qf).

Haiku selects passage ids (papers.passages); Python builds quotes, offsets, hashes, evidence ids, `sufficient_sets`,
`verified` and the state of every occurrence. An occurrence is "<paper>:<proposition>".
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from paperfactory.kgbench import papers as P
from paperfactory.kgbench.llm import Config, StageError, ask_items, sha
from paperfactory.kgbench.study import contract

STATUSES = ("full", "partial", "missing", "changed", "contradicted")
ESTABLISHES = ("yes", "partly", "no")
VERDICTS = ("accurate", "overstated", "inaccurate")
LABELS = ("new_commitment", "contradiction", "citation")
CITE_PASSAGES = 4            # cited-paper sentences shown when an unplanned citation is checked
STATES = ("verified", "unsupported", "unverified")
REMOVABLE = ("new_commitment", "contradiction", "changed", "misattribution")     # problem kinds the removal fallback may delete


# ------------------------------------------------------------------ text helpers

def section_of(doc: str, offset: int) -> str:
    """Text of the nearest heading (level 2 or deeper) at or before offset ('' when none)."""
    found = ""
    for m in re.finditer(r"^##+ +(.+?)\s*$", doc, re.M):
        if m.start() > offset:
            break
        found = m.group(1)
    return found


def _block_at(doc: str, span: tuple[int, int]) -> dict | None:
    return next((b for b in P.blocks(doc) if b["start"] <= span[0] and span[1] <= b["end"]), None)


def _context(doc: str, span: tuple[int, int]) -> str:
    b = _block_at(doc, span)
    return doc[b["start"]:b["end"]] if b else doc[span[0]:span[1]]


def _best_block(doc: str, text: str) -> dict | None:
    """The text block with the highest word overlap with `text` (where a missing statement belongs)."""
    want = P._toks(text)
    cands = [b for b in P.blocks(doc) if b["kind"] == "text"]
    if not want or not cands:
        return cands[0] if cands else None
    return max(cands, key=lambda b: (len(want & P._toks(doc[b["start"]:b["end"]])), -b["start"]))


# ------------------------------------------------------------------ planned occurrences

def planned_occurrences(study: dict, pid: str) -> list[dict]:
    """Every proposition of paper `pid` as a planned occurrence (originals and attributions), with `required`
    from the paper's contract."""
    by = {p["id"]: p for p in study["propositions"]}
    title = {p["id"]: p["title"] for p in study["papers"]}
    req = set(contract(study, pid)["required"])
    # a cited statement that a required attribution is about must be verifiable, so it is required too
    req |= {p["about"] for p in study["propositions"] if p["type"] == "AttributedClaim" and p.get("attributes_to") == pid}
    out = []
    for p in study["propositions"]:
        if p["paper"] != pid:
            continue
        attr = p["type"] == "AttributedClaim"
        out.append({"occurrence": f"{pid}:{p['id']}", "knowledge_id": p["id"], "paper_id": pid,
                    "role": "attribution" if attr else "original", "intended": p["statement"],
                    "type": p["type"], "status_planned": p["status"], "scope": p.get("scope") or "",
                    "required": p["id"] in req,
                    "about": p.get("about") if attr else None, "attributes_to": p.get("attributes_to") if attr else None,
                    "planned_fidelity": p.get("fidelity") if attr else None,
                    "about_statement": by[p["about"]]["statement"] if attr and p.get("about") in by else None,
                    "cited_title": title.get(p.get("attributes_to")) if attr else None})
    return out


def _verified(status: str, sufficient: list, role: str, planned_fid, verdict) -> bool:
    """Python rule: status full, at least one sufficient set, and for an attribution the published fidelity
    equals the planned one."""
    return status == "full" and bool(sufficient) and (role == "original" or (verdict is not None and verdict == planned_fid))


def _state(o: dict, r: dict) -> str:
    """verified / unsupported (a valid judgement says it is not established) / unverified (no valid judgement)."""
    if not r.get("judged"):
        return "unverified"
    if r["verified"]:
        return "verified"
    if r["status"] == "full" and r["sets"] and (r["support"] is None or (
            o["role"] == "attribution" and r["sufficient"] and r["fidelity"] is None)):
        return "unverified"
    return "unsupported"


# ------------------------------------------------------------------ Haiku checks (per item)

def _ids(doc: str) -> dict[str, tuple[int, int]]:
    return {x["id"]: (x["start"], x["end"]) for x in P.passages(doc)}


def _verify(pid: str, doc: str, planned: list[dict], cfg: Config, tag: str = "") -> tuple[dict, dict]:
    """verify_paper -> ({occurrence: {"status","meaning","sets"}}, {occurrence: failures of its invalid item})."""
    if not planned:
        return {}, {}
    ids = _ids(doc)
    labels = [o["occurrence"] for o in planned]
    show = [{k: o[k] for k in ("occurrence", "role", "intended")}
            | ({"cited_paper_title": o["cited_title"], "about": o["about_statement"]} if o["role"] == "attribution" else {})
            for o in planned]

    def check(o) -> list[str]:
        sets = o.get("evidence_sets")
        if o.get("status") not in STATUSES:
            return [f"status must be one of {list(STATUSES)}"]
        if not isinstance(o.get("published_meaning"), str) or not o["published_meaning"].strip():
            return ["published_meaning must be a non-empty string"]
        if not isinstance(sets, list) or not all(isinstance(s, list) and all(isinstance(i, str) for i in s) for s in sets):
            return ["evidence_sets must be a list of lists of passage ids"]
        bad = sorted({i for s in sets for i in s if i not in ids})
        if bad:
            return [f"evidence_sets use passage ids that are not in the paper: {bad}"]
        if o["status"] != "missing" and not any(sets):
            return [f"status {o['status']} needs at least one set of passage ids"]
        return []

    good, bad = ask_items(cfg, f"annotations.verify.{pid}{tag}", "verify_paper", "occurrences", check,
                          ident=lambda o: o.get("occurrence"), expected=labels, effort="low",
                          occurrences=show, paper=P.numbered(doc))
    out = {}
    for o in good:
        sets = []
        for s in o["evidence_sets"]:
            spans = sorted(dict.fromkeys(ids[i] for i in s))
            if spans and spans not in sets:
                sets.append(spans)
        out[o["occurrence"]] = {"status": o["status"], "meaning": o["published_meaning"].strip(), "sets": sets}
    return out, {b["id"]: b["fails"] for b in bad if b["id"] in labels}


def _shown(doc: str, sets: list) -> list[dict]:
    return [{"set": n, "passages": [{"quote": doc[a:b], "paragraph": _context(doc, (a, b)), "section": section_of(doc, a)}
                                    for a, b in s]} for n, s in enumerate(sets)]


def _original_sets(o: dict, finals: dict) -> tuple[str, list]:
    """(cited doc, the cited occurrence's sufficient sets; all its sets when none is sufficient)."""
    cited = finals.get(o["attributes_to"])
    rec = cited["occ"].get(f"{o['attributes_to']}:{o['about']}") if cited else None
    if not rec:
        return "", []
    return cited["doc"], rec["sufficient"] or rec["sets"]


def _support(pid: str, doc: str, planned: list[dict], ver: dict, finals: dict, cfg: Config, tag: str = "") -> dict:
    """check_support -> {occurrence: {"support": [...], "fidelity": {...}|None}}; invalid items are absent."""
    items, orig = [], {}
    for o in planned:
        v = ver.get(o["occurrence"])
        if not v or not v["sets"]:
            continue
        item = {"occurrence": o["occurrence"], "published_meaning": v["meaning"], "sets": _shown(doc, v["sets"])}
        if o["role"] == "attribution":
            cdoc, osets = _original_sets(o, finals)
            if osets:
                orig[o["occurrence"]] = osets
                item["original"] = {"cited_title": o["cited_title"], "sets": _shown(cdoc, osets)}
        items.append(item)
    if not items:
        return {}
    want = {i["occurrence"]: len(i["sets"]) for i in items}

    def check(r) -> list[str]:
        lab, sets = r.get("occurrence"), r.get("sets")
        f = []
        if not isinstance(sets, list) or sorted(s.get("set") for s in sets) != list(range(want.get(lab, 0))) \
                or any(s.get("establishes") not in ESTABLISHES for s in sets):
            f.append(f"give one entry for each of the {want.get(lab)} sets (numbered from 0), establishes one of "
                     f"{list(ESTABLISHES)}")
        if lab in orig:
            fd = r.get("published_fidelity")
            if not (isinstance(fd, dict) and fd.get("verdict") in VERDICTS and isinstance(fd.get("reason"), str)
                    and isinstance(fd.get("original_sets"), list)
                    and all(isinstance(i, int) and 0 <= i < len(orig[lab]) for i in fd["original_sets"])):
                f.append(f"published_fidelity needs verdict {list(VERDICTS)}, reason, and original_sets (numbers below "
                         f"{len(orig[lab])})")
        return f

    good, _ = ask_items(cfg, f"annotations.support.{pid}{tag}", "check_support", "items", check,
                        ident=lambda r: r.get("occurrence"), expected=list(want), effort="low", items=items)
    out = {}
    for r in good:
        lab = r["occurrence"]
        sup = [{"establishes": s["establishes"], "missing": s.get("missing") or None}
               for s in sorted(r["sets"], key=lambda s: s["set"])]
        fd = r.get("published_fidelity") if lab in orig else None
        if fd:
            fd = {"verdict": fd["verdict"], "reason": fd["reason"].strip(),
                  "original_sets": [orig[lab][i] for i in dict.fromkeys(fd["original_sets"])]}
        out[lab] = {"support": sup, "fidelity": fd}
    return out


def _controlled(planned: list[dict]) -> list[str]:
    return [o["intended"] if o["role"] == "original" else f"About the cited paper '{o['cited_title']}': {o['intended']}"
            for o in planned]


def classify_claims(pid: str, doc: str, planned: list[dict], tables: list[str], cfg: Config, counter: list,
                    focus: set[str] | None = None, previous: list[dict] | None = None, tag: str = "",
                    cited: list[str] | None = None) -> tuple[list, dict]:
    """classify_claims -> (claims, {previous key: (still_present, spans where it still is)}). A claim: {"key","label","claim","conflicts_with",
    "spans"}. A malformed item that may report a problem is not dropped: it is located by word overlap
    (label "unclassified" when its label is unreadable); one that cannot be located keeps spans [] and blocks the
    paper. Malformed items that report nothing are discarded (recorded as an event by ask_items)."""
    ids = _ids(doc)
    shown = {i for i, sp in ids.items()} if focus is None else \
        {x["id"] for x in P.passages(doc) if x["block"] in focus}
    prev = previous or []
    nums = list(range(1, len(prev) + 1))

    def envelope(obj) -> list[str]:
        pv = obj.get("previous", [])
        if not isinstance(pv, list) or sorted(x.get("n") for x in pv if isinstance(x, dict)) != nums \
                or not all(isinstance(x, dict) and isinstance(x.get("still_present"), bool) for x in pv):
            return [f"previous must have one entry {{n, still_present: true|false}} for each n in {nums}"]
        return []

    def check(c) -> list[str]:
        if c.get("label") not in LABELS:
            return [f"label must be one of {list(LABELS)}"]
        if not isinstance(c.get("claim"), str) or not c["claim"].strip():
            return ["claim must be a non-empty string"]
        ps = c.get("passages")
        if not isinstance(ps, list) or not ps or not all(isinstance(i, str) for i in ps):
            return ["passages must be a non-empty list of passage ids"]
        bad = [i for i in ps if i not in shown]
        if bad:
            return [f"passage ids not shown with ids in the paper: {bad}"]
        if c["label"] == "citation" and c.get("cited_paper") not in (cited or []):
            return [f"cited_paper must be one of {cited or []}"]
        return []

    got: dict = {}
    good, bad = ask_items(cfg, f"annotations.claims.{pid}{tag}", "classify_claims", "claims", check, envelope=envelope,
                          effort="low", reply=got, controlled=_controlled(planned), tables=tables, cited=cited or [],
                          previous=[{"n": n, "claim": p["claim"], "label": p["label"]} for n, p in zip(nums, prev)],
                          focus=sorted(focus) if focus is not None else "all passages",
                          paper=P.numbered(doc, focus))
    out = []

    def add(label, claim, spans, conflicts=None, cited_paper=None):
        counter[0] += 1
        out.append({"key": f"claim:{pid}:{counter[0]}", "label": label, "claim": claim.strip(),
                    "conflicts_with": conflicts, "spans": spans, "cited_paper": cited_paper})

    for c in good:
        add(c["label"], c["claim"], sorted(dict.fromkeys(ids[i] for i in c["passages"])), c.get("conflicts_with"),
            c.get("cited_paper") if c["label"] == "citation" else None)
    for b in bad:
        it = b["item"] if isinstance(b["item"], dict) else {}
        label, claim = it.get("label"), it.get("claim")
        has_text = isinstance(claim, str) and bool(claim.strip())
        if label not in LABELS and (label == "elaboration" or not has_text):
            continue                                      # reports nothing that could be a problem
        claim = claim if has_text else "a passage flagged without a description"
        spans = [ids[i] for i in it.get("passages") or [] if isinstance(i, str) and i in ids]
        if not spans:
            bl = _best_block(doc, claim)
            spans = [(bl["start"], bl["end"])] if bl and len(P._toks(claim) & P._toks(doc[bl["start"]:bl["end"]])) \
                >= max(2, len(P._toks(claim)) // 3) else []
        add(label if label in LABELS else "unclassified", claim, spans, it.get("conflicts_with"))
    present = {}
    for x in got["obj"].get("previous", []):
        ps = x.get("passages") if isinstance(x.get("passages"), list) else []
        present[x["n"]] = (x["still_present"], sorted({ids[i] for i in ps if isinstance(i, str) and i in shown}))
    return out, {p["key"]: present[n] for p, n in zip(prev, nums)}


def _cited_sets(cdoc: str, claim: str) -> list[list[tuple[int, int]]]:
    """The CITE_PASSAGES sentences of the cited paper with the most word overlap with the claim, one set each."""
    want = P._toks(claim)
    scored = sorted(((len(want & P._toks(x["text"])), x["start"], x["end"]) for x in P.passages(cdoc)), reverse=True)
    return [[(a, b)] for sc, a, b in scored[:CITE_PASSAGES] if sc > 0]


def check_citations(pid: str, doc: str, claims: list[dict], docs: dict[str, str], cfg: Config,
                    tag: str = "") -> list[dict]:
    """Unplanned descriptions of cited papers (label "citation") checked against the cited paper's own text
    (check_support, fidelity part). Accurate ones are dropped: they are permitted citation context. Overstated or
    inaccurate ones become "misattribution" (a material defect). One whose check item stays invalid becomes
    "citation_unverified": recorded, not blocking. Other claims pass through unchanged."""
    todo = [c for c in claims if c["label"] == "citation"]
    rest = [c for c in claims if c["label"] != "citation"]
    items, orig = [], {}
    for c in todo:
        cdoc = docs.get(c.get("cited_paper") or "")
        osets = _cited_sets(cdoc, c["claim"]) if cdoc else []
        if not osets or not c["spans"]:
            rest.append({**c, "label": "citation_unverified", "conflicts_with": "cited paper text not available"})
            continue
        orig[c["key"]] = (cdoc, osets)
        items.append({"occurrence": c["key"], "published_meaning": c["claim"], "sets": _shown(doc, [c["spans"]]),
                      "original": {"cited_title": c["cited_paper"], "sets": _shown(cdoc, osets)}})
    if not items:
        return rest

    def check(r) -> list[str]:
        lab, fd = r.get("occurrence"), r.get("published_fidelity")
        if not isinstance(r.get("sets"), list) or len(r["sets"]) != 1 or r["sets"][0].get("establishes") not in ESTABLISHES:
            return [f"give one entry in sets (set 0) with establishes one of {list(ESTABLISHES)}"]
        if not (isinstance(fd, dict) and fd.get("verdict") in VERDICTS and isinstance(fd.get("reason"), str)):
            return [f"published_fidelity needs verdict {list(VERDICTS)} and reason"]
        n = len(orig.get(lab, (None, []))[1])
        if not (isinstance(fd.get("original_sets"), list) and all(isinstance(i, int) and 0 <= i < n for i in fd["original_sets"])):
            return [f"original_sets must be numbers below {n}"]
        return []

    good, _ = ask_items(cfg, f"annotations.citations.{pid}{tag}", "check_support", "items", check,
                        ident=lambda r: r.get("occurrence"), expected=[i["occurrence"] for i in items], effort="low",
                        items=items)
    got = {r["occurrence"]: r["published_fidelity"] for r in good}
    for c in todo:
        if c["key"] not in orig:
            continue
        fd = got.get(c["key"])
        if fd is None:
            rest.append({**c, "label": "citation_unverified", "conflicts_with": "the citation check gave no valid verdict"})
        elif fd["verdict"] != "accurate":
            rest.append({**c, "label": "misattribution",
                         "conflicts_with": f"the cited paper's text: {fd['verdict']} ({fd['reason'].strip()})"})
        else:
            cfg.event(f"annotations.citations.{pid}{tag}", "citation_context_accurate", claim=c["claim"][:200])
    return rest


# ------------------------------------------------------------------ one paper: state, problems

def _record(o: dict, v: dict | None, s: dict | None) -> dict:
    if v is None:
        r = {"status": None, "meaning": None, "sets": [], "support": None, "sufficient": [], "fidelity": None,
             "verified": False, "judged": False}
    else:
        sup = s["support"] if s else None
        sufficient = [st for st, c in zip(v["sets"], sup or []) if c["establishes"] == "yes"]
        fid = s["fidelity"] if s else None
        r = {**v, "support": sup, "sufficient": sufficient, "fidelity": fid, "judged": True,
             "verified": _verified(v["status"], sufficient, o["role"], o["planned_fidelity"],
                                   fid["verdict"] if fid else None)}
    r["state"] = _state(o, r)
    return r


def _problems(occ: dict, claims: list[dict], planned: list[dict]) -> dict[str, dict]:
    """Integrity problems by key. Repairable kinds: changed, required, fidelity, new_commitment, contradiction,
    unclassified. Not repairable: unverified (a required occurrence without a valid judgement) and unlocated
    (a flagged claim whose passages could not be found)."""
    out = {}
    for o in planned:
        if not o["required"] or o["occurrence"] not in occ:
            continue                      # optional statements: annotation only, never a defect here
        r, lab = occ[o["occurrence"]], o["occurrence"]
        spans = sorted({sp for st in r["sets"] for sp in st})
        what = f"{o['role']} of: {o['intended']}"
        if r["status"] in ("changed", "contradicted"):
            out[f"occ:{lab}"] = {"kind": "changed", "occurrence": lab, "spans": spans, "required": o["required"],
                                 "text": f"The paper states a different version of a planned statement ({what}). "
                                         f"It currently says: {r['meaning']}"}
        elif not o["required"] or r["verified"]:
            continue
        elif r["state"] == "unverified":
            out[f"unverified:{lab}"] = {"kind": "unverified", "occurrence": lab, "spans": spans, "required": True,
                                        "text": f"no valid verification for required {what}"}
        elif r["status"] == "full" and r["sufficient"] and o["role"] == "attribution":
            out[f"occ:{lab}"] = {"kind": "fidelity", "occurrence": lab, "spans": spans, "required": True,
                                 "text": f"A claim about the cited paper '{o['cited_title']}' reads as "
                                         f"{r['fidelity']['verdict']} but must be {o['planned_fidelity']} ({what}). "
                                         f"Reason: {r['fidelity']['reason']}"}
        else:
            miss = "; ".join(c["missing"] for c in r["support"] or [] if c.get("missing"))
            out[f"occ:{lab}"] = {"kind": "required", "occurrence": lab, "spans": spans, "required": True,
                                 "text": f"A required statement is {r['status']} or not fully established ({what})."
                                         + (f" Missing: {miss}" if miss else "")}
    for c in claims:
        if c["label"] == "citation_unverified":
            continue                      # recorded with the claims, not a defect
        kind = c["label"] if c["spans"] else "unlocated"
        out[c["key"]] = {"kind": kind, "spans": c["spans"], "required": False,
                         "text": f"{c['label']}: {c['claim']}" + (f" (conflicts with: {c['conflicts_with']})"
                                                                  if c.get("conflicts_with") else "")}
    return out


class _Paper:
    """Integrity check, local repair and removal fallback of one paper (CONTRACT 5.2)."""

    def __init__(self, pid, doc, planned, brief, finals, cfg, study, repair):
        self.pid, self.doc, self.planned, self.brief = pid, doc, planned, brief
        self.finals, self.cfg, self.study, self.repair = finals, cfg, study, repair
        self.tables = [t["markdown"] for t in brief.get("tables", [])]
        self.counter = [0]
        self.repairs: list[dict] = []
        self.by = {o["occurrence"]: o for o in planned}
        self.judged = [o for o in planned if o["required"]]     # optional occurrences are not checked here
        title = {x["id"]: x["title"] for x in study.get("papers", [])}
        me = next((x for x in study.get("papers", []) if x["id"] == pid), {})
        self.cited = [title[c] for c in me.get("cites", []) if c in title]
        self.cited_pid = {title[c]: c for c in me.get("cites", []) if c in title}
        self.last: tuple | None = None

    def claims(self, doc: str, tag: str, focus=None, previous=None) -> tuple[list, dict]:
        """classify_claims, then unplanned citations checked against the cited papers."""
        new, present = classify_claims(self.pid, doc, self.planned, self.tables, self.cfg, self.counter, focus=focus,
                                       previous=previous, tag=tag, cited=self.cited)
        docs = {t: self.finals[p]["doc"] for t, p in self.cited_pid.items() if p in self.finals}
        return check_citations(self.pid, doc, new, docs, self.cfg, tag), present

    # -- analysis
    def judge(self, doc: str, todo: list[dict], tag: str) -> dict:
        """Verify (one local retry for required items whose verification item was invalid) and check support."""
        ver, bad = _verify(self.pid, doc, todo, self.cfg, tag)
        again = [o for o in todo if o["occurrence"] in bad and o["required"]]
        if again:
            more, _ = _verify(self.pid, doc, again, self.cfg, tag + ".retry")
            ver.update(more)
        sup = _support(self.pid, doc, todo, ver, self.finals, self.cfg, tag)
        return {o["occurrence"]: _record(o, ver.get(o["occurrence"]), sup.get(o["occurrence"])) for o in todo}

    def first(self) -> dict:
        occ = self.judge(self.doc, self.judged, "")
        claims, _ = self.claims(self.doc, "")
        return {"doc": self.doc, "occ": occ, "claims": claims, "problems": _problems(occ, claims, self.planned)}

    def recheck(self, cur: dict, doc: str, changed: set[str], remap, targeted: set[str], tag: str) -> dict:
        """State of a locally changed doc: occurrences touching changed blocks or targeted are judged again,
        the rest keep their judgement with remapped spans; claims are re-checked in the changed blocks only."""
        occ, todo = {}, []
        for o in self.judged:
            lab, r = o["occurrence"], cur["occ"][o["occurrence"]]
            moved = [[remap(sp) for sp in st] for st in r["sets"]]
            stale = any(sp is None for st in moved for sp in st)
            if stale or f"occ:{lab}" in targeted or f"unverified:{lab}" in targeted:
                todo.append(o)
                continue
            occ[lab] = {**r, "sets": moved, "sufficient": [[remap(sp) for sp in st] for st in r["sufficient"]]}
        occ.update(self.judge(doc, todo, tag) if todo else {})
        keep, prev = [], []
        for c in cur["claims"]:
            moved = [remap(sp) for sp in c["spans"]]
            if c["key"] in targeted or any(sp is None for sp in moved) or not c["spans"]:
                prev.append(c)
            else:
                keep.append({**c, "spans": moved})
        new, present = self.claims(doc, tag, focus=changed, previous=prev)
        whole = [(b["start"], b["end"]) for b in P.blocks(doc) if b["id"] in changed]
        keep += [{**c, "spans": present[c["key"]][1] or whole} for c in prev if present[c["key"]][0]]
        claims = keep + new
        return {"doc": doc, "occ": occ, "claims": claims, "problems": _problems(occ, claims, self.planned)}

    # -- repair
    def targets(self, cur: dict, probs: dict) -> dict[str, list[str]]:
        """block id -> problem texts. A problem without passages goes to the block where its statement fits."""
        out: dict[str, list[str]] = {}
        for p in probs.values():
            bls = {b["id"] for sp in p["spans"] if (b := _block_at(cur["doc"], sp)) and b["kind"] == "text"}
            if not bls and p.get("occurrence"):
                b = _best_block(cur["doc"], self.by[p["occurrence"]]["intended"])
                bls = {b["id"]} if b else set()
            for b in bls:
                out.setdefault(b, []).append(p["text"])
        return out

    def knowledge(self, cur: dict, blocks: set[str]) -> list[dict]:
        """Controlled commitments involved: problem occurrences and occurrences published in the target blocks."""
        cites = {c["id"]: c for ct in self.brief.get("cites", []) for c in ct["claims"]}
        out = []
        for o in self.planned:
            r = cur["occ"].get(o["occurrence"], {"sets": []})
            inside = any((b := _block_at(cur["doc"], sp)) and b["id"] in blocks for st in r["sets"] for sp in st)
            if inside or any(p.get("occurrence") == o["occurrence"] for p in cur["problems"].values()):
                item = {"statement": o["intended"], "status": o["status_planned"], "scope": o["scope"]}
                if o["role"] == "attribution" and o["knowledge_id"] in cites:
                    item |= {"about_cited_paper": o["cited_title"], "instruction": cites[o["knowledge_id"]]["instruction"]}
                out.append(item)
        return out

    def step(self, cur: dict, rnd: int, feedback: list[str]) -> tuple[dict | None, str]:
        probs = {k: p for k, p in cur["problems"].items() if p["kind"] not in ("unverified", "unlocated")}
        tg = self.targets(cur, probs)
        if not tg:
            return None, "no repairable problem has a paragraph"
        doc, changed, remap, rejected = P.repair_blocks(self.pid, cur["doc"], self.brief, tg,
                                                        self.knowledge(cur, set(tg)), self.cfg, self.study,
                                                        feedback, tag=f".{rnd}")
        if not changed:
            return None, f"no usable edit (rejected: {rejected})"
        self.last = (doc, changed, set(probs))
        return self.recheck(cur, doc, changed, remap, set(probs), f".r{rnd}"), ""

    def partial(self, cur: dict, new: dict, rnd: int) -> tuple[dict | None, str]:
        """Keep the edited paragraphs that introduced no new problem; revert the others (and only them).
        Returns (state with the kept edits, "") or (None, reason)."""
        doc, changed, targeted = self.last
        if len(P.blocks(doc)) != len(P.blocks(cur["doc"])):
            return None, "an edit changed the paragraph structure; edits cannot be separated"
        fresh = [new["problems"][k] for k in set(new["problems"]) - set(cur["problems"])]
        bad = set()
        for p in fresh:
            bls = {b["id"] for sp in p["spans"] if (b := _block_at(doc, sp))}
            if not bls and p.get("occurrence"):
                old = cur["occ"].get(p["occurrence"], {"sets": []})
                bls = {b["id"] for st in old["sets"] for sp in st if (b := _block_at(cur["doc"], sp))}
            if not bls & changed and not bls:
                return None, "a new problem cannot be located in a paragraph"
            bad |= bls & changed or bls
        keep = changed - bad
        if not keep:
            return None, "every edited paragraph introduced a new problem"
        bls = {b["id"]: b for b in P.blocks(doc)}
        doc2, changed2, remap2 = P.splice(cur["doc"], {b: doc[bls[b]["start"]:bls[b]["end"]] for b in keep})
        if not changed2:
            return None, "no kept edit changes the paper"
        return self.recheck(cur, doc2, changed2, remap2, targeted, f".r{rnd}p"), ""

    def remove(self, cur: dict) -> tuple[dict | None, str]:
        """Fallback: delete the passages of the remaining non-required problems (new commitments, contradictions,
        changed optional statements). Required content is never removed."""
        probs = {k: p for k, p in cur["problems"].items() if p["kind"] in REMOVABLE and not p["required"]}
        if not probs or len(probs) < len(cur["problems"]):
            return None, "a remaining problem is not removable"
        doc = cur["doc"]
        cut: dict[str, list] = {}
        for p in probs.values():
            for sp in p["spans"]:
                b = _block_at(doc, sp)
                if b and b["kind"] == "text" and (sp[0], sp[1]) != (b["start"], b["end"]):
                    cut.setdefault(b["id"], []).append(sp)
                elif b:
                    return None, "a problem spans a whole paragraph or table; removal would be too coarse"
        edits = {}
        for bid, spans in cut.items():
            b = next(x for x in P.blocks(doc) if x["id"] == bid)
            text, a0 = doc[b["start"]:b["end"]], b["start"]
            for a, z in sorted(set(spans), reverse=True):
                text = text[:a - a0] + text[z - a0:]
            edits[bid] = re.sub(r"[ \t]{2,}", " ", text).strip()
            if not edits[bid]:
                return None, "removal would empty a paragraph"
        new, changed, remap = P.splice(doc, edits)
        if set(P.check_paper(new, self.brief, self.study)) - set(P.check_paper(doc, self.brief, self.study)):
            return None, "removal breaks a paper check"
        return self.recheck(cur, new, changed, remap, set(probs), ".remove"), ""

    def accept(self, cur: dict, new: dict) -> str:
        old, now = set(cur["problems"]), set(new["problems"])
        if not old - now:
            return "no targeted problem was resolved"
        if now - old:
            return f"it introduced new problems: {[new['problems'][k]['text'][:160] for k in sorted(now - old)]}"
        return ""

    def run(self) -> dict:
        cur = self.first()
        feedback: list[str] = []
        for rnd in range(1, self.cfg.paper_repair_rounds + 1):
            if not cur["problems"] or not self.repair:
                break
            try:
                new, why = self.step(cur, rnd, feedback)
            except StageError as e:
                new, why = None, f"repair call failed: {e}"
            if new is not None:
                why = self.accept(cur, new)
                if why.startswith("it introduced new problems"):
                    try:
                        part, pwhy = self.partial(cur, new, rnd)
                    except StageError as e:
                        part, pwhy = None, f"recheck failed: {e}"
                    pwhy = pwhy or self.accept(cur, part)
                    self.repairs.append({"paper_id": self.pid, "round": f"{rnd}-partial",
                                         "result": "accepted" if not pwhy else f"rejected: {pwhy}"})
                    if not pwhy:
                        new, why = part, ""
            self.repairs.append({"paper_id": self.pid, "round": rnd, "targets": sorted(cur["problems"]),
                                 "result": "accepted" if not why else f"rejected: {why}",
                                 "remaining": sorted(new["problems"]) if new is not None and not why else sorted(cur["problems"])})
            if why:
                feedback = [f"the previous rewrite was rejected: {why}"]
                if new is None:
                    break
            else:
                cur, feedback = new, []
        if cur["problems"] and self.repair:
            try:
                new, why = self.remove(cur)
            except StageError as e:
                new, why = None, f"recheck failed: {e}"
            why = why or self.accept(cur, new)
            self.repairs.append({"paper_id": self.pid, "round": "remove", "targets": sorted(cur["problems"]),
                                 "result": "accepted" if not why else f"rejected: {why}"})
            if not why:
                cur = new
        return cur


# ------------------------------------------------------------------ annotate

def annotate(papers: dict, study: dict, briefs: dict, cfg: Config, repair: bool = True) -> tuple[dict, dict]:
    """Check, repair and annotate every paper; build the ledger. Returns (papers, ledger).

    Papers run oldest first by citation (a cited paper is final before its citers are checked); independent papers
    run in parallel. Raises StageError when a paper keeps an integrity problem (details: problems, papers, ledger)."""
    plans = {pid: planned_occurrences(study, pid) for pid in papers}
    deps = {p["id"]: [c for c in p.get("cites", []) if c in papers] for p in study["papers"] if p["id"] in papers}
    finals: dict[str, dict] = {}
    repairs: list[dict] = []
    todo = list(papers)
    while todo:
        ready = [p for p in todo if all(c in finals for c in deps.get(p, []))] or todo[:1]

        def one(pid):
            w = _Paper(pid, papers[pid], plans[pid], briefs.get(pid, {}), finals, cfg, study, repair)
            return w.run(), w.repairs
        with ThreadPoolExecutor(max(1, cfg.workers)) as ex:
            for pid, (res, reps) in zip(ready, ex.map(one, ready)):
                finals[pid] = res
                repairs += reps
        todo = [p for p in todo if p not in finals]
    new_papers = {pid: finals[pid]["doc"] for pid in papers}
    ledger = build_ledger(new_papers, plans, finals, repairs)
    bad = [f"{pid}: {p['kind']}: {p['text']}" for pid in papers for p in finals[pid]["problems"].values()]
    if bad:
        raise StageError("ledger", "papers keep integrity problems after repair", {"problems": bad, "papers": new_papers,
                                                                                     "ledger": ledger})
    return new_papers, ledger


def build_ledger(papers: dict, plans: dict, finals: dict, repairs: list) -> dict:
    docs = {pid: {"file": f"public/papers/{P.filename(pid)}", "sha256": sha(t), "chars": len(t),
                  "version": P.doc_version(t)} for pid, t in papers.items()}
    pids = {pid: {(x["start"], x["end"]): x["id"] for x in P.passages(t)} for pid, t in papers.items()}
    evidence, ids = [], {}

    def ev(pid: str, span) -> str:
        span = tuple(span)
        if (pid, span) not in ids:
            ids[(pid, span)] = f"E{len(ids) + 1:03d}"
            doc = papers[pid]
            evidence.append({"id": ids[(pid, span)], "paper_id": pid, "passage": pids[pid].get(span),
                             "doc_version": docs[pid]["version"], "section": section_of(doc, span[0]),
                             "quote": doc[span[0]:span[1]], "start": span[0], "end": span[1],
                             "sha256": docs[pid]["sha256"]})
        return ids[(pid, span)]

    def eset(pid, s):
        return [ev(pid, sp) for sp in s]

    occs = []
    for pid in papers:
        for o in plans[pid]:
            if o["occurrence"] not in finals[pid]["occ"]:
                continue                  # optional occurrence: not checked at integrity time
            r = finals[pid]["occ"][o["occurrence"]]
            sets = [eset(pid, s) for s in r["sets"]]
            fid = r["fidelity"]
            if fid:
                fid = {"verdict": fid["verdict"], "reason": fid["reason"],
                       "original_sets": [eset(o["attributes_to"], s) for s in fid["original_sets"]]}
            occs.append({"occurrence": o["occurrence"], "knowledge_id": o["knowledge_id"], "paper_id": pid,
                         "role": o["role"], "required": o["required"], "state": r["state"],
                         "intended": o["intended"], "published_meaning": r["meaning"],
                         "status": r["status"], "evidence_sets": sets,
                         "support": [{"set": s, **c} for s, c in zip(sets, r["support"] or [])],
                         "sufficient_sets": [eset(pid, s) for s in r["sufficient"]], "verified": r["verified"],
                         "about": o["about"], "attributes_to": o["attributes_to"],
                         "planned_fidelity": o["planned_fidelity"], "published_fidelity": fid})
    return {"documents": docs, "evidence": evidence, "occurrences": occs,
            "problems": {pid: finals[pid]["problems"] for pid in papers if finals[pid]["problems"]},
            "repairs": list(repairs)}


# ------------------------------------------------------------------ ledger invariants

def check_ledger(ledger: dict, papers: dict) -> list[str]:
    """Offsets, hashes, passage ids, ids, set containment, the `verified` rule and states. Empty = consistent."""
    fails = []
    for pid, d in ledger["documents"].items():
        if pid not in papers:
            fails.append(f"{pid}: document missing")
        elif sha(papers[pid]) != d["sha256"] or len(papers[pid]) != d["chars"]:
            fails.append(f"{pid}: document changed since annotation (sha256 or length mismatch)")
    ev = {}
    spans = {pid: {x["id"]: (x["start"], x["end"]) for x in P.passages(t)} for pid, t in papers.items()}
    for e in ledger["evidence"]:
        if e["id"] in ev:
            fails.append(f"{e['id']}: duplicate evidence id")
        ev[e["id"]] = e
        doc = papers.get(e["paper_id"])
        if doc is None:
            fails.append(f"{e['id']}: paper {e['paper_id']} missing")
            continue
        if e["sha256"] != sha(doc):
            fails.append(f"{e['id']}: sha256 does not match the current {e['paper_id']}")
        if doc[e["start"]:e["end"]] != e["quote"]:
            fails.append(f"{e['id']}: doc[{e['start']}:{e['end']}] != quote")
        if spans[e["paper_id"]].get(e.get("passage")) != (e["start"], e["end"]):
            fails.append(f"{e['id']}: passage id {e.get('passage')} does not match its span in this document version")

    def known(label, sets, pid):
        for s in sets:
            for i in s:
                if i not in ev:
                    fails.append(f"{label}: unknown evidence id {i}")
                elif ev[i]["paper_id"] != pid:
                    fails.append(f"{label}: {i} belongs to {ev[i]['paper_id']}, expected {pid}")
    seen = set()
    for o in ledger["occurrences"]:
        lab = o["occurrence"]
        if lab != f"{o['paper_id']}:{o['knowledge_id']}" or lab in seen:
            fails.append(f"{lab}: occurrence id is wrong or repeated")
        seen.add(lab)
        known(lab, o["evidence_sets"], o["paper_id"])
        known(lab + " sufficient", o["sufficient_sets"], o["paper_id"])
        if any(s not in o["evidence_sets"] for s in o["sufficient_sets"]):
            fails.append(f"{lab}: sufficient_sets is not a subset of evidence_sets")
        yes = [c["set"] for c in o["support"] if c["establishes"] == "yes"]
        if yes != o["sufficient_sets"] or [c["set"] for c in o["support"]] != o["evidence_sets"][:len(o["support"])]:
            fails.append(f"{lab}: support and sufficient_sets disagree")
        f = o.get("published_fidelity")
        if f:
            known(lab + " original", f["original_sets"], o["attributes_to"])
        if o["status"] not in (*STATUSES, None):
            fails.append(f"{lab}: unknown status {o['status']}")
        want = o["status"] is not None and _verified(o["status"], o["sufficient_sets"], o["role"],
                                                     o.get("planned_fidelity"), f["verdict"] if f else None)
        if o["verified"] != want:
            fails.append(f"{lab}: verified is {o['verified']} but the rule gives {want}")
        if o.get("state") not in STATES or (o["state"] == "verified") != o["verified"]:
            fails.append(f"{lab}: state {o.get('state')} disagrees with verified={o['verified']}")
    return fails
