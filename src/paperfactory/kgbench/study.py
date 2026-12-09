"""Study stage (CONTRACT sections 1-3): idea -> plan -> knowledge study -> checked, reviewed, locally repaired.

Haiku writes the plan, the knowledge, the review and the repair ops. Python owns ids, references, derived values,
issue keys, blocking, accept/reject and the final export. The vocabulary is loaded from ontology/ontology.ttl.
"""
from __future__ import annotations

import copy
import json
import math
import re
from typing import Any

from rdflib import RDF, RDFS, XSD, Graph, Literal, Namespace
from rdflib.term import Node

from paperfactory.kgbench.llm import ONTOLOGY, Config, StageError, ask_json, sha

SCI = Namespace("https://example.org/science/")

# ---------------------------------------------------------------- vocabulary (single source: the ontology)

_TEXT = ONTOLOGY.read_text(encoding="utf-8")
_G = Graph().parse(data=_TEXT, format="turtle")


def _name(u: Node) -> str:
    return str(u)[len(SCI):]


def _group(nodes, label=None) -> dict[str, str]:
    """{name: definition} in file order; name = local name, or rdfs:label when `label` is set."""
    pos = lambda n: _TEXT.index(f"sci:{_name(n)} ")  # noqa: E731
    return {str(_G.value(n, RDFS.label)) if label else _name(n): str(_G.value(n, RDFS.comment))
            for n in sorted(nodes, key=pos)}


DEFS = {
    "types": _group(_G.subjects(RDFS.subClassOf, SCI.Proposition)),
    "statuses": _group(_G.subjects(RDF.type, SCI.Status)),
    "relations": _group(_G.subjects(RDF.type, SCI.PropositionRelation)),
    "link_kinds": _group(_G.subjects(RDF.type, SCI.PaperLinkKind), label=True),
    "fidelities": _group(_G.subjects(RDF.type, SCI.Fidelity)),
}
TYPES, STATUS, RELS = list(DEFS["types"]), list(DEFS["statuses"]), list(DEFS["relations"])
LINK_KINDS, FIDELITY = list(DEFS["link_kinds"]), list(DEFS["fidelities"])
LINK_URI = {str(_G.value(n, RDFS.label)): n for n in _G.subjects(RDF.type, SCI.PaperLinkKind)}

# review kinds: kind -> (blocking, meaning). Python sets `blocking` from this table, never the reviewer.
KINDS = {
    "conflict_unexplained": (True, "two propositions say incompatible things and no relation (contradicts, qualifies, "
                                   "competesWith, failsToReplicate) or limitation marks it"),
    "status_unsupported": (True, "the status does not fit what the paper's own content supports (for example "
                                 "`established` with no design, observation or argument behind it)"),
    "measurement_mismatch": (True, "a statement's number, direction or label disagrees with the measurements or "
                                   "derived values"),
    "attribution_mismatch": (True, "the AttributedClaim's fidelity label does not describe how its statement relates "
                                   "to its `about` proposition"),
    "wrong_relation": (True, "a relation asserts something its two propositions do not bear out"),
    "plan_conflict": (True, "the knowledge contradicts the paper's planned contribution, method or a planned link"),
    "contribution_absent": (True, "a requirement of a paper (one of its promises, or its contribution) says it delivers "
                                  "something (results of a measurement, observations, a scheme, a synthesis, "
                                  "implications) that its knowledge does not contain; give the requirement id in "
                                  "`requirement`"),
    "unclear_statement": (False, "vague wording that does not change what follows from the knowledge"),
    "missing_detail": (False, "a design or definition could say more, but nothing that follows depends on it"),
}


def _lines(group: dict[str, str]) -> str:
    return "\n".join(f"- `{k}`: {v}" for k, v in group.items())


def vocab_values() -> dict[str, str]:
    """Prompt placeholders {{types}}, {{statuses}}, ... filled from the ontology; {{kinds}} from KINDS."""
    out = {k: _lines(v) for k, v in DEFS.items()}
    out["kinds"] = "\n".join(f"- `{k}` ({'blocking' if b else 'minor'}): {m}" for k, (b, m) in KINDS.items())
    return out


# Paper promises (CONTRACT section 2.1): what kind of scientific contribution a paper delivers. A paper has one or
# more; they are not exclusive (mixed methods are normal). Python derives the minimal contract from them.
PROMISES = {
    "measured": "reports results of its own measurement, experiment or annotation study (positive, negative or "
                "inconclusive)",
    "qualitative": "reports observations from its own qualitative material (cases, interviews, documents) and "
                   "interprets them",
    "conceptual": "puts forward definitions, distinctions, a category scheme, a framework or a theoretical argument",
    "synthesis": "compares, integrates or critiques the cited work and draws its own conclusion from it",
}
OUTCOME = ("established", "refuted", "inconclusive")      # statuses that count as an outcome of the paper's own work

TABLES = ("entities", "designs", "propositions", "measurements")
PAPER_ID = r"[A-Za-z][A-Za-z0-9]*"
ID = {"entities": r"N\d+", "designs": r"X\d+", "propositions": r"K\d{2,}", "measurements": r"V\d+",
      "derived": r"D\d+"}
SIZE = (4, 20)                      # propositions per paper: a size bound, not a shape rule
STRUCTURAL = {"schema"}             # Python issue kinds after which a review would only read broken data


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _str(v: Any, empty: bool = True) -> bool:
    return isinstance(v, str) and (empty or bool(v.strip()))


# ---------------------------------------------------------------- issues

def make_issue(source: str, kind: str, targets: list[str], detail: str, requirement: str | None = None) -> dict:
    """Issue per CONTRACT section 3. A requirement issue (contract, contribution_absent) is keyed by the Python
    requirement id (`kind:PaperC.conceptual`); its targets are diagnostic metadata only. Other issues: key =
    kind:sorted targets, or python:sha10(detail) without targets (see `align` for equivalent reports)."""
    t = sorted(set(map(str, targets)))
    blocking = True if source == "python" else KINDS[kind][0]
    if requirement:
        key = f"{kind}:{requirement}"
    else:
        key = f"{kind}:{','.join(t)}" if t else (f"python:{sha(detail)[:10]}" if source == "python" else f"{kind}:")
    out = {"key": key, "source": source, "kind": kind, "targets": t, "detail": detail, "blocking": blocking}
    if requirement:
        out["requirement"] = requirement
    return out


def _items(issue: dict, papers: set[str]) -> set[str]:
    return set(issue["targets"]) - papers


def align(issues: list[dict], known: dict[str, dict], papers: set[str]) -> list[dict]:
    """Give a new report the key of an equivalent known issue: same requirement id (already the same key), or,
    without a requirement, the same kind and at least one shared non-paper target. Deterministic; the first
    known issue in insertion order wins."""
    out = []
    for i in issues:
        if i["key"] not in known and not i.get("requirement") and _items(i, papers):
            hit = next((k for k, o in known.items() if o["kind"] == i["kind"] and not o.get("requirement")
                        and _items(o, papers) & _items(i, papers)), None)
            if hit:
                i = {**i, "key": hit, "aligned_from": i["key"]}
        out.append(i)
    return merge_issues(out)


def issue_key(issue: dict) -> str:
    return issue["key"]


def merge_issues(issues: list[dict]) -> list[dict]:
    """One issue per key (details joined), in first-seen order."""
    out: dict[str, dict] = {}
    for i in issues:
        if i["key"] in out:
            if i["detail"] not in out[i["key"]]["detail"]:
                out[i["key"]]["detail"] += "; " + i["detail"]
        else:
            out[i["key"]] = dict(i)
    return list(out.values())


# ---------------------------------------------------------------- plan

def check_plan(plan: Any, n_papers: int) -> list[str]:
    """Plan rules of CONTRACT section 2 and nothing else."""
    if not isinstance(plan, dict):
        return ["plan must be a JSON object"]
    f: list[str] = []
    for k in ("problem", "approach"):
        if not _str(plan.get(k), False):
            f.append(f"{k} must be a non-empty string")
    for k in ("concepts", "question_opportunities"):
        if not isinstance(plan.get(k), list) or not all(_str(x) for x in plan[k]):
            f.append(f"{k} must be a list of strings")
    papers, links = plan.get("papers"), plan.get("links")
    if not isinstance(papers, list) or not all(isinstance(p, dict) for p in papers):
        return f + ["papers must be a list of objects"]
    if not isinstance(links, list) or not all(isinstance(x, dict) for x in links):
        return f + ["links must be a list of objects"]
    if len(papers) != n_papers:
        f.append(f"need exactly {n_papers} papers, got {len(papers)}")
    ids = [p.get("id") for p in papers]
    if not all(isinstance(i, str) and re.fullmatch(PAPER_ID, i) for i in ids):
        f.append("paper ids must look like PaperA (letters and digits, starting with a letter)")
    if any(isinstance(i, str) and re.fullmatch(r"[NXKVD]\d+", i) for i in ids):
        f.append("paper ids must not look like entity/design/proposition/measurement ids (N1, X1, K01, V1, D1)")
    if len(set(map(str, ids))) != len(ids):
        f.append("paper ids must be unique")
    for p in papers:
        if not isinstance(p.get("year"), int) or isinstance(p.get("year"), bool):
            f.append(f"{p.get('id')}: year must be an integer")
        for k in ("title", "role", "contribution", "method"):
            if not _str(p.get(k), False):
                f.append(f"{p.get('id')}: {k} must be a non-empty string")
        if _str(p.get("title")) and re.match(r"\s*(working|draft|tentative)\s+title", p["title"], re.I):
            f.append(f"{p.get('id')}: give the final title, without a 'Working title' prefix")
        f += check_promises(p)
    years = [p.get("year") for p in papers]
    if all(isinstance(y, int) for y in years) and years != sorted(years):
        f.append("papers must be listed oldest first")
    contribs = [str(p.get("contribution", "")).strip().lower() for p in papers]
    if "" in contribs or len(set(contribs)) != len(contribs):
        f.append("each paper needs a distinct non-empty contribution")
    f += _check_links(links, papers)
    return f


def check_promises(p: dict) -> list[str]:
    pr = p.get("promises")
    if not isinstance(pr, list) or not pr:
        return [f"{p.get('id')}: promises must be a non-empty list of {{kind, what}}"]
    f = []
    for x in pr:
        if not (isinstance(x, dict) and x.get("kind") in PROMISES and _str(x.get("what"), False)):
            f.append(f"{p.get('id')}: each promise needs kind (one of {list(PROMISES)}) and what (non-empty text)")
    if len({x.get("kind") for x in pr if isinstance(x, dict)}) != len(pr):
        f.append(f"{p.get('id')}: one promise per kind")
    return f


def _check_links(links: list[dict], papers: list[dict]) -> list[str]:
    f: list[str] = []
    pos = {p.get("id"): i for i, p in enumerate(papers)}
    seen: set = set()
    for x in links:
        a, b = x.get("from"), x.get("to")
        if a not in pos or b not in pos or a == b:
            f.append(f"link {a}->{b}: from and to must be two different existing papers")
            continue
        if pos[b] >= pos[a] or not (isinstance(papers[pos[b]].get("year"), int)
                                    and isinstance(papers[pos[a]].get("year"), int)
                                    and papers[pos[b]]["year"] <= papers[pos[a]]["year"]):
            f.append(f"link {a}->{b}: the cited paper must come earlier in the list and not be newer")
        if x.get("kind") not in LINK_KINDS:
            f.append(f"link {a}->{b}: kind must be one of {LINK_KINDS}")
        if (a, b) in seen or (b, a) in seen:
            f.append(f"link {a}->{b}: duplicate pair")
        seen.add((a, b))
        if not _str(x.get("note")):
            f.append(f"link {a}->{b}: note must be a string")
    if len(papers) > 1 and not f and not _connected(list(pos), links):
        f.append("the links must connect all papers (ignoring direction)")
    return f


def _connected(ids: list, links: list[dict]) -> bool:
    adj: dict = {i: set() for i in ids}
    for x in links:
        adj[x["from"]].add(x["to"])
        adj[x["to"]].add(x["from"])
    todo, seen = [ids[0]], {ids[0]}
    while todo:
        for n in adj[todo.pop()] - seen:
            seen.add(n)
            todo.append(n)
    return len(seen) == len(ids)


def plan_study(idea: dict, cfg: Config) -> dict:
    """One Haiku call: the idea (+ options) as a plan of cfg.n_papers related papers."""
    return ask_json(cfg, "plan_study", "plan_study", lambda o: check_plan(o, cfg.n_papers),
                    idea=idea["text"], options=idea.get("options") or {}, n_papers=str(cfg.n_papers),
                    promise_kinds=_lines(PROMISES), **vocab_values())


def migrate_plan(plan: dict, cfg: Config) -> tuple[dict, list[str]]:
    """Explicit migration of a plan written before promises existed (CONTRACT 8.2). Deterministic part: strip a
    'Working title:' prefix. Model part (one Haiku call, only when promises are missing): add_promises returns
    the promises of each paper; nothing else in the plan changes. Returns (plan, notes); the caller checks it."""
    new, notes = copy.deepcopy(plan), []
    for p in new["papers"]:
        t = re.sub(r"^\s*(working|draft|tentative)\s+title\s*:\s*", "", p["title"], flags=re.I)
        if t != p["title"]:
            notes.append(f"{p['id']}: title prefix removed")
            p["title"] = t
    if all(not check_promises(p) for p in new["papers"]):
        return new, notes
    ids = [p["id"] for p in new["papers"]]
    out = ask_json(cfg, "plan_study.promises", "add_promises",
                   lambda o: [] if isinstance(o, dict) and isinstance(o.get("papers"), list)
                   and sorted(str(x.get("id")) for x in o["papers"] if isinstance(x, dict)) == sorted(ids)
                   and not [e for x in o["papers"] for e in check_promises(x)]
                   else [f"give papers [{{id, promises}}] for exactly {ids}; "
                         + "; ".join(e for x in o.get("papers", []) if isinstance(x, dict) for e in check_promises(x))
                         if isinstance(o, dict) and isinstance(o.get("papers"), list) else
                         f'expected {{"papers": [{{"id", "promises"}}]}} for {ids}'],
                   plan={k: v for k, v in new.items() if k != "question_opportunities"},
                   promise_kinds=_lines(PROMISES))
    got = {x["id"]: x["promises"] for x in out["papers"]}
    for p in new["papers"]:
        p["promises"] = [{"kind": x["kind"], "what": x["what"].strip()} for x in got[p["id"]]]
    notes.append("promises added by add_promises")
    return new, notes


# ---------------------------------------------------------------- finalize and derived

# Optional keys of each table and their empty value. A reply may leave them out; code fills them so no later step
# (review, dependents, to_ttl) meets a missing key.
_OPTIONAL = {"propositions": {"about": None, "design": None, "attributes_to": None, "fidelity": None, "relations": []},
             "designs": {"baseline": None}, "measurements": {"context": None}}


def _fill(table: str, item: dict, old: dict | None = None) -> dict:
    """The item with its omitted optional keys set: from the item it replaces, else empty."""
    out = dict(item)
    for k, empty in _OPTIONAL.get(table, {}).items():
        if k not in out:
            out[k] = copy.deepcopy((old or {}).get(k, empty))
    return out


def finalize(raw: Any, plan: dict, study_id: str) -> dict:
    """Raw Haiku knowledge + plan -> study dict. Papers and links come from the plan (cites = link targets);
    any model-written derived is dropped and recomputed."""
    raw = raw if isinstance(raw, dict) else {}
    links = copy.deepcopy(plan["links"])
    papers = [{**{k: p[k] for k in ("id", "title", "year", "role", "contribution", "method")},
               "promises": copy.deepcopy(p.get("promises") or []),
               "cites": [x["to"] for x in links if x["from"] == p["id"]]} for p in plan["papers"]]
    s = {"id": study_id, "papers": papers, "links": links,
         **{t: copy.deepcopy(raw.get(t)) if raw.get(t) is not None else [] for t in TABLES}, "derived": []}
    for t in TABLES:
        s[t] = [_fill(t, x) if isinstance(x, dict) else x for x in s[t]] if isinstance(s[t], list) else s[t]
    try:
        s["derived"] = compute_derived(s)
    except (KeyError, TypeError):
        pass                              # malformed measurements: validate_study reports the cause
    return s


def _groups(study: dict) -> dict:
    """(design, measure, context) -> rows, for designs that declare a baseline."""
    designs = {d["id"]: d for d in study.get("designs", [])}
    groups: dict = {}
    for m in study.get("measurements", []):
        if (designs.get(m["design"]) or {}).get("baseline"):
            groups.setdefault((m["design"], m["measure"], m.get("context")), []).append(m)
    return groups


def _base_row(rows: list[dict], baseline: dict) -> dict | None:
    return next((r for r in rows if r["subject"] == baseline["subject"] and r["condition"] == baseline["condition"]
                 and _num(r["value"])), None)


def compute_derived(study: dict) -> list[dict]:
    """Baseline differences only: per (design, measure, context) group, numeric row minus the baseline row."""
    designs = {d["id"]: d for d in study.get("designs", [])}
    out: list[dict] = []
    for (did, measure, ctx), rows in _groups(study).items():
        base = _base_row(rows, designs[did]["baseline"])
        for r in rows if base else []:
            if r is not base and _num(r["value"]):
                out.append({"id": f"D{len(out) + 1}", "kind": "difference", "design": did, "measure": measure,
                            "context": ctx, "inputs": [r["id"], base["id"]], "baseline": base["id"],
                            "value": round(r["value"] - base["value"], 10)})
    return out


def _baseline_gaps(study: dict) -> list[str]:
    """Designs with a baseline that have numeric rows in some group but no baseline row there."""
    gaps = set()
    for (did, _m, _c), rows in _groups(study).items():
        d = next(x for x in study["designs"] if x["id"] == did)
        if any(_num(r["value"]) for r in rows) and _base_row(rows, d["baseline"]) is None:
            gaps.add(did)
    return sorted(gaps)


# ---------------------------------------------------------------- validation (CONTRACT section 2, rules 1-8)

def validate_study(study: Any, plan: dict | None = None) -> list[dict]:
    """Python issues only (all blocking). `plan` enables rule 8."""
    out: list[dict] = []

    def bad(kind: str, targets: list, detail: str, requirement: str | None = None) -> None:
        out.append(make_issue("python", kind, targets, detail, requirement))

    if not isinstance(study, dict) or not isinstance(study.get("id"), str):
        return [make_issue("python", "schema", [], "study must be an object with a string id")]
    for k in ("papers", "links", "derived", *TABLES):
        if not isinstance(study.get(k), list) or not all(isinstance(x, dict) for x in study[k]):
            bad("schema", [], f"{k} must be a list of objects")
    if out:
        return out
    ids = _check_ids(study, bad)
    if not out:
        _check_papers_links(study, ids, bad)
        _check_items(study, ids, bad)
        _check_propositions(study, ids, bad)
        _check_collection(study, bad)
        _check_derived(study, bad)
        _check_contracts(study, bad)
        _check_leaks(study, bad)
        if plan is not None:
            _check_plan_unchanged(study, plan, bad)
    return merge_issues(out)


def _check_ids(study: dict, bad) -> dict[str, set]:
    ids: dict[str, set] = {}
    for table, pat in {"papers": PAPER_ID, **ID}.items():
        seen: set = set()
        for x in study[table]:
            i = x.get("id")
            if not (isinstance(i, str) and re.fullmatch(pat, i)):
                bad("schema", [], f"{table}: id {i!r} does not match {pat}")
            elif i in seen:
                bad("schema", [i], f"{table}: duplicate id {i}")
            seen.add(i)
        ids[table] = seen
    return ids


def _check_papers_links(study: dict, ids: dict, bad) -> None:
    for p in study["papers"]:
        i = p["id"]
        if not (isinstance(p.get("year"), int) and not isinstance(p.get("year"), bool)):
            bad("schema", [i], f"paper {i}: year must be an integer")
        for k in ("title", "role", "contribution", "method"):
            if not _str(p.get(k), False):
                bad("schema", [i], f"paper {i}: {k} must be a non-empty string")
        want = sorted(x.get("to") for x in study["links"] if x.get("from") == i)
        if not isinstance(p.get("cites"), list) or sorted(map(str, p["cites"])) != [str(w) for w in want]:
            bad("link", [i], f"paper {i}: cites must equal the targets of its links")
    for msg in _check_links(study["links"], study["papers"]):
        bad("link", [], msg)


def _check_items(study: dict, ids: dict, bad) -> None:
    for e in study["entities"]:
        for k in ("kind", "name"):
            if not _str(e.get(k), False):
                bad("schema", [e["id"]], f"entity {e['id']}: {k} must be a non-empty string")
        if not _str(e.get("description")):
            bad("schema", [e["id"]], f"entity {e['id']}: description must be a string")
    for d in study["designs"]:
        i, b = d["id"], d.get("baseline")
        if d.get("paper") not in ids["papers"]:
            bad("schema", [i], f"design {i}: unknown paper {d.get('paper')!r}")
        for k in ("kind", "description"):
            if not _str(d.get(k), False):
                bad("schema", [i], f"design {i}: {k} must be a non-empty string")
        ents = d.get("entities")
        if not isinstance(ents, list) or any(n not in ids["entities"] for n in ents):
            bad("schema", [i], f"design {i}: entities must be a list of entity ids")
        if b is not None and not (isinstance(b, dict) and b.get("subject") in ids["entities"]
                                  and _str(b.get("condition"))):
            bad("schema", [i], f"design {i}: baseline must be null or {{subject: entity id, condition: text}}")
    for m in study["measurements"]:
        i = m["id"]
        if m.get("design") not in ids["designs"]:
            bad("schema", [i], f"measurement {i}: unknown design {m.get('design')!r}")
        for k in ("subject", "measure"):
            if m.get(k) not in ids["entities"]:
                bad("schema", [i], f"measurement {i}: {k} must be an entity id, got {m.get(k)!r}")
        if m.get("context") is not None and m["context"] not in ids["entities"]:
            bad("schema", [i], f"measurement {i}: context must be null or an entity id")
        if not _str(m.get("condition")):
            bad("schema", [i], f"measurement {i}: condition must be a string")
        if not (_num(m.get("value")) or _str(m.get("value"), False)):
            bad("schema", [i], f"measurement {i}: value must be a finite number or a non-empty string")


def _check_propositions(study: dict, ids: dict, bad) -> None:
    papers = {p["id"]: p for p in study["papers"]}
    props = {p["id"]: p for p in study["propositions"]}
    for p in study["propositions"]:
        k = p["id"]
        if p.get("type") not in TYPES:
            bad("vocab", [k], f"{k}: type {p.get('type')!r} is not in the vocabulary")
        if p.get("status") not in STATUS:
            bad("vocab", [k], f"{k}: status {p.get('status')!r} is not in the vocabulary")
        if not _str(p.get("statement"), False) or not _str(p.get("scope")):
            bad("schema", [k], f"{k}: statement must be non-empty text and scope a string")
        if p.get("paper") not in papers:
            bad("schema", [k], f"{k}: unknown paper {p.get('paper')!r}")
        if p.get("design") is not None and p["design"] not in ids["designs"]:
            bad("schema", [k], f"{k}: unknown design {p['design']!r}")
        rels = p.get("relations")
        if not isinstance(rels, list) or not all(isinstance(r, dict) for r in rels):
            bad("schema", [k], f"{k}: relations must be a list of objects")
            continue
        for r in rels:
            if r.get("rel") not in RELS:
                bad("vocab", [k], f"{k}: relation {r.get('rel')!r} is not in the vocabulary")
            if not isinstance(r.get("target"), str) or r["target"] not in props:
                bad("schema", [k], f"{k}: relation targets unknown proposition {r.get('target')!r}")
            elif r["target"] == k:
                bad("schema", [k], f"{k}: relation to itself")
        _check_attribution(p, papers, props, bad)


def _check_attribution(p: dict, papers: dict, props: dict, bad) -> None:
    k, at, ab, fid = p["id"], p.get("attributes_to"), p.get("about"), p.get("fidelity")
    if p.get("type") != "AttributedClaim":
        if at is not None or ab is not None or fid is not None:
            bad("attribution", [k], f"{k}: attributes_to, about and fidelity must be null for {p.get('type')}")
        return
    me = papers.get(p.get("paper"))
    if at not in papers or (me and at not in me.get("cites", [])):
        bad("attribution", [k], f"{k}: attributes_to must be a paper that {p.get('paper')} cites")
    if ab not in props or props[ab].get("type") == "AttributedClaim" or props[ab].get("paper") != at:
        bad("attribution", [k], f"{k}: about must be a non-attributed proposition of {at}")
    if fid not in FIDELITY:
        bad("vocab", [k], f"{k}: fidelity {fid!r} is not in the vocabulary")


def _check_collection(study: dict, bad) -> None:
    for p in study["papers"]:
        n = sum(q.get("paper") == p["id"] for q in study["propositions"])
        if not SIZE[0] <= n <= SIZE[1]:
            bad("size", [p["id"]], f"paper {p['id']} has {n} propositions, want {SIZE[0]}-{SIZE[1]}")
    claims = {(q.get("paper"), q.get("attributes_to")) for q in study["propositions"]
              if q.get("type") == "AttributedClaim"}
    for x in study["links"]:
        if (x["from"], x["to"]) not in claims:
            bad("attribution", [x["from"], x["to"]],
                f"{x['from']} cites {x['to']} but has no AttributedClaim about it")


def _check_derived(study: dict, bad) -> None:
    try:
        want = compute_derived(study)
    except (KeyError, TypeError):
        return bad("schema", [], "derived values could not be recomputed")
    if study["derived"] != want:
        bad("derived", [], "derived does not equal the recomputed baseline differences")
    for d in _baseline_gaps(study):
        bad("derived", [d], f"design {d} declares a baseline but a (measure, context) group has no baseline row")


def contract(study: dict, pid: str) -> dict:
    """The minimal scientific contract of one paper, derived from its promises and the study (CONTRACT 2.1).
    {"promises": [{"kind","what","met","witnesses","needs"}], "required": [proposition ids]}.
    Witnesses are the propositions that fulfil a promise. Required = witnesses + the paper's Contribution and
    ResearchQuestion propositions + its AttributedClaims (the intended cross-paper relationships)."""
    paper = next(p for p in study["papers"] if p["id"] == pid)
    own = [p for p in study["propositions"] if p.get("paper") == pid]
    designs = {d["id"] for d in study["designs"] if d.get("paper") == pid}
    measured = {m.get("design") for m in study["measurements"]} & designs
    others = {p["id"] for p in study["propositions"] if p.get("paper") != pid}
    rows = []
    for pr in paper.get("promises") or []:
        k = pr.get("kind")
        if k == "measured":
            w = [p["id"] for p in own if p.get("type") in ("Result", "Observation") and p.get("design") in measured
                 and p.get("status") in OUTCOME]
            needs = ("a design of this paper with measurements, and a Result or Observation tied to that design "
                     f"with status {' / '.join(OUTCOME)}")
        elif k == "qualitative":
            obs = [p["id"] for p in own if p.get("type") in ("Observation", "Result") and p.get("design") in designs]
            interp = [p["id"] for p in own if p.get("type") == "Interpretation"]
            w = obs + interp if obs and interp else []
            needs = "a design of this paper, an Observation tied to it, and an Interpretation (no measurements needed)"
        elif k == "conceptual":
            w = [p["id"] for p in own if p.get("type") in ("Definition", "Distinction")
                 or (p.get("type") in ("Hypothesis", "Interpretation") and p.get("status") in ("proposed", "hypothesised"))]
            needs = "a Definition or Distinction, or a proposed Hypothesis or Interpretation (no design needed)"
        elif k == "synthesis":
            att = [p["id"] for p in own if p.get("type") == "AttributedClaim"]
            concl = [p["id"] for p in own if p.get("type") in ("Interpretation", "Result", "Contribution")
                     and any(r.get("target") in others or r.get("target") in att for r in p.get("relations") or [])]
            w = att + concl if att and concl else []
            needs = ("AttributedClaims about the cited papers and an own Interpretation or Result related to them "
                     "(relations to the cited or attributed statements)")
        else:
            w, needs = [], f"unknown promise kind {k!r}"
        rows.append({"id": f"{pid}.{k}", "kind": k, "what": pr.get("what", ""), "met": bool(w), "witnesses": w,
                     "needs": needs})
    req = [i for r in rows for i in r["witnesses"]]
    req += [p["id"] for p in own if p.get("type") in ("Contribution", "ResearchQuestion", "AttributedClaim")]
    return {"promises": rows, "required": list(dict.fromkeys(req))}


def requirements(study: dict, pids=None) -> list[dict]:
    """Stable, Python-controlled requirement ids: one per promise (`PaperC.conceptual`) and one for each paper's
    contribution (`PaperC.contribution`). The reviewer reports missing contributions against these ids."""
    out = []
    for p in study["papers"]:
        if pids is not None and p["id"] not in pids:
            continue
        out += [{"id": r["id"], "paper": p["id"], "kind": r["kind"], "what": r["what"]}
                for r in contract(study, p["id"])["promises"]]
        out.append({"id": f"{p['id']}.contribution", "paper": p["id"], "kind": "contribution",
                    "what": f"{p.get('role', '')}; {p.get('contribution', '')}"})
    return out


def _check_contracts(study: dict, bad) -> None:
    for p in study["papers"]:
        for r in contract(study, p["id"])["promises"]:
            if not r["met"]:
                bad("contract", [p["id"]], f"paper {p['id']} promises '{r['kind']}' ({r['what']}) but its knowledge "
                                           f"lacks it: needs {r['needs']}", r["id"])


def _check_leaks(study: dict, bad) -> None:
    """Text that is printed verbatim (entity names, measurement conditions and text values, table captions come
    from design descriptions) must not contain the study's own ids."""
    ids = sorted({p["id"] for p in study["papers"]} | all_ids(study), key=len, reverse=True)
    pat = re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, ids)) + r")(?![\w-])") if ids else None
    shown = [(e["id"], e.get("name", "")) for e in study["entities"]]
    shown += [(m["id"], f"{m.get('condition', '')} {m['value'] if isinstance(m.get('value'), str) else ''}")
              for m in study["measurements"]]
    shown += [(d["id"], d.get("description", "")) for d in study["designs"]]
    for i, text in shown:
        hit = pat.findall(str(text)) if pat else []
        if hit:
            bad("leak", [i], f"{i}: printed text contains internal ids {sorted(set(hit))}; use descriptive words")


def _check_plan_unchanged(study: dict, plan: dict, bad) -> None:
    keep = ("id", "title", "year", "role", "method", "promises")
    got = [{k: p.get(k) for k in keep} for p in study["papers"]]
    if got != [{k: p.get(k) for k in keep} for p in plan["papers"]]:
        bad("plan", [], "the study's papers differ from the plan's (only contributions may change)")
    if study["links"] != plan["links"]:
        bad("plan", [], "the study's links differ from the plan's")


# ---------------------------------------------------------------- dependents and ops

def all_ids(study: dict) -> set[str]:
    return {x["id"] for t in ("papers", *TABLES, "derived") for x in study[t]}


def dependents(study: dict, ids) -> list[str]:
    """Direct dependents of `ids`, excluding `ids`: relations in and out, `about` in and out, same design,
    designs that use an entity, measurements of a design, derived values of a measurement."""
    ids = set(ids)
    dep: set[str] = set()
    for p in study["propositions"]:
        rel = {r["target"] for r in p["relations"]}
        if p["id"] in ids:
            dep |= rel | {p["about"], p["design"]} - {None}
            dep |= {q["id"] for q in study["propositions"] if p["design"] and q["design"] == p["design"]}
        if rel & ids or p["about"] in ids or (p["design"] and p["design"] in ids):
            dep.add(p["id"])
    for d in study["designs"]:
        if d["id"] in ids:
            dep |= set(d["entities"])
        if ids & set(d["entities"]) or (d["baseline"] and d["baseline"]["subject"] in ids):
            dep.add(d["id"])
    for m in study["measurements"]:
        refs = {m["design"], m["subject"], m["measure"], m["context"]} - {None}
        if m["id"] in ids:
            dep |= refs
        if refs & ids:
            dep.add(m["id"])
    for d in study["derived"]:
        if set(d["inputs"]) & ids or d["design"] in ids:
            dep.add(d["id"])
        if d["id"] in ids:
            dep |= set(d["inputs"])
    return sorted(dep - ids)


def apply_ops(study: dict, ops: Any) -> dict:
    """Pure: a new study with the ops applied. Items the ops do not name stay equal to the old ones; derived is
    recomputed. Raises ValueError for a malformed op."""
    if not isinstance(ops, list):
        raise ValueError("ops must be a list")
    s = copy.deepcopy(study)
    for op in ops:
        kind = op.get("op") if isinstance(op, dict) else None
        if kind == "upsert":
            _upsert(s, op)
        elif kind == "remove":
            _remove(s, op)
        elif kind == "set_contribution":
            hit = [p for p in s["papers"] if p["id"] == op.get("paper")]
            if not hit or not _str(op.get("text"), False):
                raise ValueError(f"set_contribution needs an existing paper and non-empty text: {op}")
            hit[0]["contribution"] = op["text"]
        else:
            raise ValueError(f"unknown op {op!r}: use upsert, remove or set_contribution")
    try:
        s["derived"] = compute_derived(s)
    except (KeyError, TypeError):
        pass
    return s


def _table(s: dict, op: dict) -> list:
    if op.get("table") not in TABLES:
        raise ValueError(f"table must be one of {list(TABLES)}: {op}")
    return s[op["table"]]


def _upsert(s: dict, op: dict) -> None:
    rows, item = _table(s, op), op.get("item")
    if not isinstance(item, dict) or not isinstance(item.get("id"), str):
        raise ValueError(f"upsert needs an item object with a string id: {op}")
    rels = item.get("relations")
    if op["table"] == "propositions" and "relations" in item and not (isinstance(rels, list) and all(
            isinstance(r, dict) and isinstance(r.get("rel"), str) and isinstance(r.get("target"), str) for r in rels)):
        raise ValueError(f'{item["id"]}: relations must be a list of {{"rel": <relation>, "target": <proposition id>}} '
                         f"objects, got {rels}")
    for i, r in enumerate(rows):
        if r["id"] == item["id"]:
            rows[i] = copy.deepcopy(_fill(op["table"], item, r))      # omitted optional keys keep their old value
            return
    rows.append(copy.deepcopy(_fill(op["table"], item)))


def _remove(s: dict, op: dict) -> None:
    rows = _table(s, op)
    if op.get("id") not in {r["id"] for r in rows}:
        raise ValueError(f"remove: no {op['table']} item with id {op.get('id')!r}")
    gone = {op["id"]}
    s[op["table"]] = [r for r in rows if r["id"] != op["id"]]
    if op["table"] == "propositions":
        while True:                       # claims about a removed proposition go too, and so do their relations
            more = {p["id"] for p in s["propositions"] if p["about"] in gone} - gone
            if not more:
                break
            gone |= more
        s["propositions"] = [p for p in s["propositions"] if p["id"] not in gone]
        for p in s["propositions"]:
            p["relations"] = [r for r in p["relations"] if r["target"] not in gone]


def touched_ids(old: dict, ops: list[dict]) -> set[str]:
    """Ids that ops change (upserted, removed) and the papers whose contribution was set."""
    out = {o["item"]["id"] for o in ops if o["op"] == "upsert"}
    out |= {o["id"] for o in ops if o["op"] == "remove"} | {o["paper"] for o in ops if o["op"] == "set_contribution"}
    return out


def reduce_ops(old: dict, ops: list[dict], caused: list[dict]) -> tuple[list[dict], dict] | None:
    """Per-operation acceptance. The ops that remain after reverting those that introduced the issues `caused`
    (Python decides, no model call): the ops creating the new items the issues name (else, when the issues name only
    items that already existed, the ops changing those), then their dependants: an op whose item is about, or in the
    design of, a reverted new item is reverted too, and a relation to a reverted new item is dropped from a kept
    item (as `remove` does). Every other op stays. None when nothing can be reverted or nothing is left."""
    def named(o):
        return o["item"]["id"] if o["op"] == "upsert" else o["id"] if o["op"] == "remove" else o["paper"]
    existing, touched = all_ids(old), touched_ids(old, ops)
    papers = {i["requirement"].split(".")[0] for i in caused if i.get("requirement")}   # a requirement: the paper's items
    owned = {o["item"]["id"] for o in ops if o["op"] == "upsert" and o["item"].get("paper") in papers}
    targets = ({t for i in caused for t in i["targets"]} | owned) & touched
    blamed = {t for t in targets if t not in existing} or targets
    if not blamed:
        return None
    drop = {n for n, o in enumerate(ops) if named(o) in blamed}
    while True:
        gone = {named(ops[n]) for n in drop} - existing                   # new items that will not exist
        more = {n for n, o in enumerate(ops) if n not in drop and o["op"] == "upsert"
                and ({o["item"].get("about"), o["item"].get("design")} & gone
                     or set(o["item"].get("entities") or []) & gone)}
        if not more:
            break
        drop |= more
    kept, pruned = [], []
    for n, o in enumerate(ops):
        if n in drop:
            continue
        if o["op"] == "upsert" and any(r.get("target") in gone for r in o["item"].get("relations") or []):
            o = copy.deepcopy(o)
            pruned += [f"{o['item']['id']} -> {r['target']}" for r in o["item"]["relations"] if r.get("target") in gone]
            o["item"]["relations"] = [r for r in o["item"]["relations"] if r.get("target") not in gone]
        kept.append(o)
    if not drop or not kept:
        return None
    return kept, {"reverted": sorted(named(ops[n]) for n in drop), "dropped_relations": pruned}


# ---------------------------------------------------------------- review

def review_items(study: dict, scope: set[str] | None) -> dict:
    """What the reviewer reads: the items under review plus read-only context they refer to."""
    ids = all_ids(study)
    under = ids if scope is None else set(scope) & ids
    owner = {x["id"]: x.get("paper") for t in ("propositions", "designs") for x in study[t]}
    req_papers = None if scope is None else {owner.get(i) for i in under} | (under & {p["id"] for p in study["papers"]})
    # The requirements of a paper (its contribution, its promises) are judged against ALL of that paper's items, so
    # the reviewer must see them all: those outside `under` are read-only context.
    shown = under | ({i for i, p in owner.items() if p in req_papers} if req_papers else set())
    props = [p for p in study["propositions"] if p["id"] in under]
    ref = {r["target"] for p in props for r in p["relations"]} | {p["about"] for p in props if p["about"]}
    ctx = [p for p in study["propositions"] if p["id"] in (ref | shown) - under]
    designs = {p["design"] for p in props + ctx if p["design"]} | (shown & {d["id"] for d in study["designs"]})
    meas = [m for m in study["measurements"] if m["id"] in under or m["design"] in designs]
    ents = {n for d in study["designs"] if d["id"] in designs for n in d["entities"]}
    ents |= {m[k] for m in meas for k in ("subject", "context", "measure") if m[k]}
    ents |= under & {e["id"] for e in study["entities"]}
    return {
        "under_review": sorted(under),
        "papers": [{k: p.get(k) for k in ("id", "title", "year", "role", "contribution", "method", "promises")}
                   for p in study["papers"]],
        "links": study["links"],
        "propositions": props,
        "context_propositions": ctx,
        "designs": [d for d in study["designs"] if d["id"] in designs],
        "entities": [e for e in study["entities"] if e["id"] in ents],
        "measurements": meas,
        "derived": [d for d in study["derived"] if d["design"] in designs],
        "requirements": requirements(study),
        "requirements_under_review": [r["id"] for r in requirements(study, req_papers)],
    }


REQ_KINDS = ("contract", "contribution_absent")


def _check_review(o: Any, valid: set[str], reqs: set[str] = frozenset()) -> list[str]:
    if not isinstance(o, dict) or not isinstance(o.get("issues"), list):
        return ['output must be {"issues": [...]}']
    f = []
    for n, i in enumerate(o["issues"]):
        if not isinstance(i, dict) or i.get("kind") not in KINDS:
            f.append(f"issue {n}: kind must be one of {list(KINDS)}")
        elif i["kind"] == "contribution_absent" and i.get("requirement") not in reqs:
            f.append(f"issue {n}: contribution_absent needs `requirement`, one of {sorted(reqs)}")
        elif not _str(i.get("detail"), False):
            f.append(f"issue {n}: detail must be non-empty text")
        elif not isinstance(i.get("targets"), list) or not i["targets"] or not set(i["targets"]) <= valid:
            f.append(f"issue {n}: targets must be a non-empty list of ids that exist in the study")
    return f


def review_study(cfg: Config, study: dict, plan: dict, scope_ids=None, stage: str = "study.review") -> list[dict]:
    """Haiku review (effort low) of all items, or of `scope_ids` with read-only context. Issues get their
    blocking flag from KINDS."""
    items = review_items(study, None if scope_ids is None else set(scope_ids))
    reqs = {r["id"] for r in items["requirements"]}
    out = ask_json(cfg, stage, "review_study", lambda o: _check_review(o, all_ids(study), reqs), effort="low",
                   plan=plan, items=items, **vocab_values())
    return merge_issues([make_issue("review", i["kind"], i["targets"], i["detail"],
                                    i.get("requirement") if i["kind"] == "contribution_absent" else None)
                         for i in out["issues"]])


# ---------------------------------------------------------------- generate, repair, loop

def _check_raw(o: Any) -> list[str]:
    if not isinstance(o, dict):
        return ["output must be a JSON object"]
    return [f"{t} must be a list of objects" for t in TABLES
            if o.get(t) is not None and not (isinstance(o[t], list) and all(isinstance(x, dict) for x in o[t]))]


class _Build:
    """State of one build_study run: versions, issue ledger, resolved keys; writes private/study_repair/."""

    def __init__(self, plan: dict, options: dict, cfg: Config, previous: dict | None = None):
        self.plan, self.options, self.cfg, self.previous = plan, options, cfg, previous
        self.dir = cfg.out / "private" / "study_repair"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.versions: list[dict] = []
        self.ledger: dict[str, list] = {}
        self.resolved: set[str] = set()
        self.known: dict[str, dict] = {}       # every issue ever reported, by key (for `align`)
        self.discovered: list[dict] = []       # pre-existing issues found after a repair (not regressions)
        self.minor: list[dict] = []
        self.caused: list[dict] = []           # issues the last rejected candidate introduced (see accept)
        self.caused_keys: list[str] = []

    # -- files
    def _write(self, name: str, obj: Any) -> None:
        (self.dir / name).write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")

    def add_version(self, n: int, study: dict, issues: list[dict], accepted: bool, note: str = "") -> dict:
        rec = {"version": n, "accepted": accepted, "note": note, "study": study, "issues": issues}
        self.versions.append(rec)
        self._write(f"v{n}.json", rec)
        return rec

    def save(self) -> None:
        self._write("issues.json", self.ledger)
        self._write("minor.json", self.minor)
        ok = [v for v in self.versions if v["accepted"]]
        if ok:
            # the latest accepted version: each accepted round resolved issues and regressed none, while blocking counts
            # of different versions are not comparable (a later, wider review finds issues an earlier one missed)
            best = max(ok, key=lambda v: v["version"])
            self._write("best.json", {"version": best["version"], "study": best["study"],
                                      "blocking": [i["key"] for i in best["issues"] if i["blocking"]]})

    def note(self, key: str, rnd: int, state: str, accepted: bool = True) -> None:
        self.ledger.setdefault(key, []).append({"round": rnd, "state": state, "accepted": accepted})

    # -- checks
    def assess(self, study: dict, scope: set[str] | None = None, keep: list[dict] | None = None,
               stage: str = "study.review") -> list[dict]:
        """Python checks on the whole study; review of everything (scope None) or of the scope. Old review
        issues that touch nothing in the scope are kept."""
        issues = validate_study(study, self.plan)
        if not any(i["kind"] in STRUCTURAL for i in issues):
            issues += review_study(self.cfg, study, self.plan, scope, stage)
        if scope is not None:
            ids = all_ids(study)
            owner = {x["id"]: x.get("paper") for t in ("propositions", "designs") for x in study[t]}
            reviewed = {owner.get(i) for i in scope} | (scope & {p["id"] for p in study["papers"]})
            issues += [i for i in keep or [] if i["source"] == "review" and set(i["targets"]) <= ids
                       and not set(i["targets"]) & scope
                       and not (i.get("requirement") and i["requirement"].split(".")[0] in reviewed)]
        issues = align(issues, self.known, {p["id"] for p in study["papers"]})
        for i in issues:
            self.known.setdefault(i["key"], i)
        return issues

    def ask_ops(self, study: dict, blocking: list[dict], rnd: int, feedback: list[str]) -> list[dict]:
        deps = {t: dependents(study, [t]) for i in blocking for t in i["targets"] if t in all_ids(study)}
        out = ask_json(self.cfg, f"study.repair.{rnd}", "repair_study",
                       lambda o: self._check_ops(study, o), study=study, issues=blocking, dependents=deps,
                       resolved=sorted(self.resolved), feedback=feedback, plan=self.plan, options=self.options,
                       **vocab_values())
        self._write(f"ops_{rnd}.json", {"round": rnd, "ops": out["ops"]})
        return out["ops"]

    @staticmethod
    def _check_ops(study: dict, o: Any) -> list[str]:
        if not isinstance(o, dict) or not isinstance(o.get("ops"), list) or not o["ops"]:
            return ['output must be {"ops": [...]} with at least one op']
        try:
            apply_ops(study, o["ops"])
        except ValueError as e:
            return [str(e)]
        return []

    # -- the loop
    def run(self) -> dict:
        cfg = self.cfg
        cur, note = self.start()
        try:
            issues = self.assess(cur, stage="study.review.0")
        except (KeyError, TypeError, AttributeError) as e:          # a shape validate_study did not anticipate
            raise StageError("study", f"the generated study is malformed ({type(e).__name__}: {e})", {}) from e
        rec, full, rnd, feedback = self.add_version(0, cur, issues, True, note), True, 0, []
        for i in issues:
            self.note(i["key"], 0, "open")
        while True:
            self.minor = [i for i in issues if not i["blocking"]]
            blocking = [i for i in issues if i["blocking"]]
            if not blocking and not full:                     # final pass: one full review
                issues = rec["issues"] = self.assess(cur, stage=f"study.review.{rnd}.final")
                full = True
                self._write(f"v{rec['version']}.json", rec)
                continue
            if not blocking or rnd >= cfg.repair_rounds:
                break
            rnd += 1
            try:
                ops = self.ask_ops(cur, blocking, rnd, feedback)
            except StageError as e:
                feedback = [f"your last reply could not be used: {e}"]
                self.add_version(rnd, cur, issues, False, "repair reply unusable")
                continue
            try:
                new, cand = self.try_ops(cur, ops, issues, f"study.review.{rnd}")
            except (KeyError, TypeError, AttributeError) as e:      # ops of a shape apply_ops did not anticipate
                feedback = [f"your last ops could not be applied ({type(e).__name__}: {e}); use the item shapes shown"]
                self.add_version(rnd, cur, issues, False, "ops malformed")
                continue
            ok, why = self.accept(blocking, cand, rnd, cur, touched_ids(cur, ops))
            note, feedback = "", []
            if not ok and self.caused and (red := reduce_ops(cur, ops, self.caused)):
                # per-operation acceptance: revert only the ops that introduced the new issues, keep the rest
                sub, rep_ = red
                first_keys = list(self.caused_keys)
                new2, cand2 = self.try_ops(cur, sub, issues, f"study.review.{rnd}.part")
                ok2, why2 = self.accept(blocking, cand2, rnd, cur, touched_ids(cur, sub))
                self._write(f"ops_{rnd}.json", {"round": rnd, "ops": ops, "introduced": first_keys,
                                                "partial": {**rep_, "ops": sub, "accepted": ok2, "why": why2}})
                if ok2:
                    new, cand, ok, why = new2, cand2, True, ""
                    note = f"partial: reverted {rep_['reverted']} (they introduced {first_keys})"
                    feedback = [f"only part of your last ops was applied: {', '.join(rep_['reverted'])} were reverted "
                                f"because they introduced {first_keys}"]
                else:
                    why = f"{why}; reverting {rep_['reverted']} was not enough: {why2}"
            if ok:
                cur, issues, full = new, cand, False
                rec = self.add_version(rnd, new, cand, True, note)
            else:
                feedback = [f"your last ops were rejected: {why}"]
                self.add_version(rnd, new, cand, False, why)
        if blocking:
            cur, issues = self.fallback(cur, blocking, rnd)
        self.minor = [i for i in issues if not i["blocking"]]
        return cur

    def try_ops(self, cur: dict, ops: list[dict], issues: list[dict], stage: str) -> tuple[dict, list[dict]]:
        """The study with the ops applied and its issues; review is scoped to what the ops touch."""
        new, touched = apply_ops(cur, ops), touched_ids(cur, ops)
        scope = touched | set(dependents(new, touched)) | (set(dependents(cur, touched)) & all_ids(new))
        return new, self.assess(new, scope & all_ids(new), issues, stage)

    def start(self) -> tuple[dict, str]:
        """Version 0: an earlier study whose papers and links match the plan (resumed: its knowledge is kept and
        then checked and repaired like a new one), else freshly generated knowledge."""
        old = self.previous
        if isinstance(old, dict) and [p.get("id") for p in old.get("papers", [])] == [p["id"] for p in self.plan["papers"]] \
                and old.get("links") == self.plan["links"]:
            self.cfg.event("study", "resumed", reason="papers and links unchanged; knowledge re-checked")
            return finalize({t: old.get(t) for t in TABLES}, self.plan, self.cfg.out.name), "resumed from previous study"
        raw = ask_json(self.cfg, "study.generate", "generate_knowledge", _check_raw, plan=self.plan,
                       options=self.options, promise_kinds=_lines(PROMISES), **vocab_values())
        return finalize(raw, self.plan, self.cfg.out.name), ""

    def introduced(self, issue: dict, old: dict, touched: set[str], rnd: int) -> bool:
        """Was a blocking issue first seen after a repair caused by it? A Python issue is recomputed on every
        version, so a new one is caused by the repair. A review issue whose targets (and, for a requirement, the
        paper's items) the ops did not touch is pre-existing. Otherwise: a focused review of the OLD version on
        the same targets decides (equivalent report there = pre-existing)."""
        if issue["source"] == "python":
            return True
        owner = {x["id"]: x.get("paper") for t in ("propositions", "designs") for x in old[t]}
        papers = {p["id"] for p in old["papers"]}
        req_paper = issue["requirement"].split(".")[0] if issue.get("requirement") else None
        hit = set(issue["targets"]) & touched or (req_paper and any(owner.get(t, t) == req_paper for t in touched))
        if not hit:
            return False
        scope = (set(issue["targets"]) & all_ids(old)) | ({req_paper} if req_paper else set())
        before = align(review_study(self.cfg, old, self.plan, scope, f"study.compare.{rnd}"), {issue["key"]: issue},
                       papers)
        return not any(b["key"] == issue["key"] for b in before)

    def accept(self, blocking: list[dict], cand: list[dict], rnd: int, old: dict | None = None,
               touched: set[str] = frozenset()) -> tuple[bool, str]:
        """Accept a localized improvement: it resolves at least one targeted blocking issue, brings back no
        resolved issue (oscillation) and introduces no regression. Pre-existing issues discovered after the
        repair do not reject it; they stay open in the working study (CONTRACT 3)."""
        prev, new = {i["key"] for i in blocking}, {i["key"]: i for i in cand if i["blocking"]}
        solved, back = prev - set(new), set(new) & self.resolved
        fresh = [new[k] for k in sorted(set(new) - prev - self.resolved)]
        caused = [i for i in fresh if old is None or self.introduced(i, old, set(touched), rnd)]
        blamed = caused + [new[k] for k in sorted(back)]          # reintroduced issues are caused by the ops too
        self.caused, self.caused_keys = blamed, [i["key"] for i in blamed]
        caused = [i["key"] for i in caused]
        for k in back:
            self.note(k, rnd, "reintroduced", False)
        why = ("no targeted blocking issue was resolved" if not solved
               else f"it reintroduced already resolved issues {sorted(back)}" if back
               else f"it introduced new blocking issues {caused}" if caused else "")
        for k in solved:
            self.note(k, rnd, "resolved", not why)
        for k in prev & set(new):
            self.note(k, rnd, "open", not why)
        for i in fresh:
            self.note(i["key"], rnd, "introduced" if i["key"] in caused else "discovered", not why)
        if not why:
            self.resolved |= solved
            self.discovered += [i for i in fresh if i["key"] not in caused]
        return not why, why

    def fallback(self, cur: dict, blocking: list[dict], rnd: int) -> tuple[dict, list[dict]]:
        """Remove the optional propositions that blocking review issues target; else fail the stage. A missing
        requirement (contract, contribution_absent) is never fixed by deletion: it fails the stage."""
        props = {p["id"] for p in cur["propositions"]}
        gone = {t for i in blocking for t in i["targets"] if t in props}
        fail = lambda msg: StageError("study", msg, {"blocking": [i["key"] for i in blocking]})  # noqa: E731
        if any(i["source"] == "python" or i.get("requirement") or not set(i["targets"]) & props for i in blocking):
            raise fail(f"{len(blocking)} blocking issues remain after {rnd} rounds; not removable")
        new = apply_ops(cur, [{"op": "remove", "table": "propositions", "id": k} for k in sorted(gone)])
        if validate_study(new, self.plan):
            raise fail("removing the targeted propositions would break a Python rule")
        issues = self.assess(new, stage=f"study.review.{rnd}.fallback")
        self.add_version(rnd + 1, new, issues, True, f"fallback: removed {sorted(gone)}")
        if any(i["blocking"] for i in issues):
            raise fail("blocking issues remain after the removal fallback")
        return new, issues


def build_study(plan: dict, options: dict, cfg: Config, previous: dict | None = None) -> dict:
    """The study loop of CONTRACT section 3. Saves private/study_repair/ on success and on failure. `previous`:
    an earlier study to resume from (see _Build.start)."""
    b = _Build(plan, options, cfg, previous)
    try:
        return b.run()
    finally:
        b.save()


# ---------------------------------------------------------------- Turtle export

def _dbl(v: float) -> Literal:
    return Literal(repr(float(v)), datatype=SCI.float)      # exact repr; the writer shortens xsd:double


def to_ttl(study: dict) -> str:
    """Deterministic Turtle export (no blank nodes, sorted by the serializer). The JSON stays canonical."""
    S = Namespace(f"https://example.org/study/{study['id']}/")
    g = Graph()
    g.bind("sci", SCI)
    g.bind("st", S)
    g.add((S["_study"], RDF.type, SCI.Study))
    g.add((S["_study"], SCI.studyId, Literal(study["id"])))

    def node(x: dict, cls, i: int, **lit):
        n = S[x["id"]]
        g.add((n, RDF.type, cls))
        g.add((n, SCI.order, Literal(i, datatype=XSD.integer)))
        for k, v in lit.items():
            if v is not None:
                g.add((n, SCI[k], v if isinstance(v, (Literal, Node)) else Literal(v)))
        return n

    for i, p in enumerate(study["papers"]):
        n = node(p, SCI.Paper, i, title=p["title"], year=Literal(p["year"], datatype=XSD.integer), role=p["role"],
                 contribution=p["contribution"], method=p["method"])
        for c in p["cites"]:
            g.add((n, SCI.cites, S[c]))
    for i, x in enumerate(study["links"]):
        node({"id": f"L{i + 1}"}, SCI.PaperLink, i, linkFrom=S[x["from"]], linkTo=S[x["to"]],
             linkKind=LINK_URI[x["kind"]], note=x["note"])
    for i, e in enumerate(study["entities"]):
        node(e, SCI.Entity, i, kind=e["kind"], name=e["name"], description=e["description"])
    for i, d in enumerate(study["designs"]):
        b = d["baseline"] or {}
        n = node(d, SCI.Design, i, designOf=S[d["paper"]], kind=d["kind"], description=d["description"],
                 baselineSubject=S[b["subject"]] if b else None, baselineCondition=b.get("condition"))
        for e in d["entities"]:
            g.add((n, SCI.uses, S[e]))
    for i, p in enumerate(study["propositions"]):
        n = node(p, SCI[p["type"]], i, statement=p["statement"], scope=p["scope"], status=SCI[p["status"]],
                 fidelity=SCI[p["fidelity"]] if p["fidelity"] else None, reportedIn=S[p["paper"]],
                 inDesign=S[p["design"]] if p["design"] else None,
                 attributesTo=S[p["attributes_to"]] if p["attributes_to"] else None,
                 about=S[p["about"]] if p["about"] else None)
        for r in p["relations"]:
            g.add((n, SCI[r["rel"]], S[r["target"]]))
    for i, m in enumerate(study["measurements"]):
        node(m, SCI.Measurement, i, inDesign=S[m["design"]], subject=S[m["subject"]],
             context=S[m["context"]] if m["context"] else None, measure=S[m["measure"]], condition=m["condition"],
             value=_dbl(m["value"]) if _num(m["value"]) else Literal(m["value"]))
    for i, d in enumerate(study["derived"]):
        n = node(d, SCI.Derived, i, kind=d["kind"], inDesign=S[d["design"]], measure=S[d["measure"]],
                 context=S[d["context"]] if d["context"] else None, baseline=S[d["baseline"]], value=_dbl(d["value"]))
        for v in d["inputs"]:
            g.add((n, SCI.input, S[v]))
    return g.serialize(format="turtle")
