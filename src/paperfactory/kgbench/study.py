"""World stage (CONTRACT sections 1-3): idea -> one compact world, one complete review, one focused repair.

Haiku writes the world (papers, links, entities, designs, propositions, measurements), the review and the repair
ops. Python owns ids, schemas, derived numbers, structural checks, what counts as resolved and the export.
The vocabulary is loaded from ontology/ontology.ttl. "study" is the stored name of the world (study.json).
"""
from __future__ import annotations

import copy
import json
import math
import re
from typing import Any

from rdflib import RDF, RDFS, XSD, Graph, Literal, Namespace
from rdflib.term import Node

from paperfactory.kgbench.llm import ONTOLOGY, Config, StageError, ask_json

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

# review kinds. Every kind is a material defect: a repair that leaves one open stops the run (see build_world).
KINDS = {
    "conflict_unexplained": "two propositions say incompatible things and no relation (contradicts, qualifies, "
                            "competesWith, failsToReplicate) or limitation marks it",
    "status_unsupported": "the status does not fit what the paper's own content supports (for example `established` "
                          "with no design, observation or argument behind it)",
    "measurement_mismatch": "a statement's number, direction or label disagrees with the measurements, derived values "
                            "or tables; or two numbers that describe the same thing (the same subject, data and "
                            "measure in two papers, a whole and its parts, the size of the same set) disagree and "
                            "nothing explains the difference",
    "attribution_mismatch": "the AttributedClaim's fidelity label does not describe how its statement relates to its "
                            "`about` proposition",
    "promise_undelivered": "a promised contribution of a paper (`promised`, free text) is not delivered by the items "
                           "listed in its `delivered_by`",
}


def _lines(group: dict[str, str]) -> str:
    return "\n".join(f"- `{k}`: {v}" for k, v in group.items())


def vocab_values() -> dict[str, str]:
    """Prompt placeholders {{types}}, {{statuses}}, ... filled from the ontology; {{kinds}} from KINDS."""
    out = {k: _lines(v) for k, v in DEFS.items()}
    out["kinds"] = _lines(KINDS)
    return out


TABLES = ("entities", "designs", "propositions", "measurements")
EXTRA = ("tables",)                 # optional item lists: descriptive tables. A study stored without them is valid
ITEMS = TABLES + EXTRA
PAPER_ID = r"[A-Za-z][A-Za-z0-9]*"
ID = {"entities": r"N\d+", "designs": r"X\d+", "propositions": r"K\d{2,}", "measurements": r"V\d+",
      "derived": r"D\d+", "tables": r"S\d+"}
MAX_PROPOSITIONS = 40               # technical cap per paper (prompt size), not a shape rule
MAX_TABLE = (8, 24)                 # technical cap of a descriptive table: columns, rows


def items(study: dict, table: str) -> list:
    """The item list `table` of a study; an absent optional list (older studies have no `tables`) is empty."""
    return study.get(table) or []


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _str(v: Any, empty: bool = True) -> bool:
    return isinstance(v, str) and (empty or bool(v.strip()))


# ---------------------------------------------------------------- links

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


# ---------------------------------------------------------------- finalize and derived

# Optional keys of each table and their empty value. A reply may leave them out; code fills them so no later step
# (review, dependents, to_ttl) meets a missing key.
_OPTIONAL = {"propositions": {"about": None, "design": None, "attributes_to": None, "fidelity": None, "relations": []},
             "designs": {"baseline": None}, "measurements": {"context": None, "n": None, "pools": []},
             "entities": {"unit": None}, "tables": {"design": None}}


def _fill(table: str, item: dict, old: dict | None = None) -> dict:
    """The item with its omitted optional keys set: from the item it replaces, else empty."""
    out = dict(item)
    for k, empty in _OPTIONAL.get(table, {}).items():
        if k not in out:
            out[k] = copy.deepcopy((old or {}).get(k, empty))
    return out


def _paper(p: Any, links: list) -> Any:
    """One raw paper -> the stored paper: the fields Python keeps, `promised` with ids PaperX.C1.., `cites` from links."""
    if not isinstance(p, dict):
        return p
    pid = p.get("id")
    promised = p.get("promised") if isinstance(p.get("promised"), list) else []
    return {**{k: p.get(k) for k in ("id", "title", "year", "role", "contribution", "method")},
            "promised": [{"id": f"{pid}.C{n}", "what": x.get("what"), "delivered_by": copy.deepcopy(x.get("delivered_by"))}
                         if isinstance(x, dict) else x for n, x in enumerate(promised, 1)],
            "cites": [x["to"] for x in links if isinstance(x, dict) and x.get("from") == pid]}


def finalize(raw: Any, study_id: str) -> dict:
    """Raw Haiku world -> study dict. Python adds the promised ids and `cites`, fills omitted optional keys and
    computes `derived` (any model-written derived is dropped). Malformed parts are kept as they are: validate_study
    reports them."""
    raw = raw if isinstance(raw, dict) else {}
    links = copy.deepcopy(raw["links"]) if isinstance(raw.get("links"), list) else []
    papers = [_paper(p, links) for p in raw["papers"]] if isinstance(raw.get("papers"), list) else []
    s = {"id": study_id, "papers": papers, "links": links,
         **{t: copy.deepcopy(raw.get(t)) if raw.get(t) is not None else [] for t in ITEMS}, "derived": []}
    for t in ITEMS:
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


def _base_row(rows: list[dict], baseline: dict, condition: str | None) -> dict | None:
    """The numeric row of the baseline subject with the given condition (None when there is none)."""
    return next((r for r in rows if r["subject"] == baseline["subject"] and r["condition"] == condition
                 and _num(r["value"])), None)


def compute_derived(study: dict) -> list[dict]:
    """Baseline differences: per (design, measure, context) group, each numeric row minus the row of the baseline
    subject with the same condition. A row with no such baseline row gets no difference."""
    designs = {d["id"]: d for d in study.get("designs", [])}
    out: list[dict] = []
    for (did, measure, ctx), rows in _groups(study).items():
        baseline = designs[did]["baseline"]
        for r in rows:
            base = _base_row(rows, baseline, r["condition"])
            if base and r is not base and _num(r["value"]):
                out.append({"id": f"D{len(out) + 1}", "kind": "difference", "design": did, "measure": measure,
                            "context": ctx, "inputs": [r["id"], base["id"]], "baseline": base["id"],
                            "value": round(r["value"] - base["value"], 10)})
    return out


def _baseline_gaps(study: dict) -> list[str]:
    """Designs with a baseline that have numeric rows in some group but no baseline row there."""
    gaps = set()
    for (did, _m, _c), rows in _groups(study).items():
        d = next(x for x in study["designs"] if x["id"] == did)
        if any(_num(r["value"]) for r in rows) and not any(
                r["subject"] == d["baseline"]["subject"] and _num(r["value"]) for r in rows):
            gaps.add(did)
    return sorted(gaps)


def decimals(v: Any) -> int:
    """Decimal places a number was written with (at most 4): 0.42 -> 2, 4.0 -> 0, 74 -> 0."""
    return len(f"{float(v):.4f}".rstrip("0").split(".")[1]) if _num(v) else 0


def pooled(parts: list[dict]) -> float | None:
    """The n-weighted mean of numeric measurements (one part: its value). None when a weight is missing."""
    if len(parts) == 1:
        return float(parts[0]["value"])
    if not all(_num(p.get("n")) and p["n"] > 0 for p in parts):
        return None
    return sum(p["n"] * p["value"] for p in parts) / sum(p["n"] for p in parts)


# ---------------------------------------------------------------- validation (Python issues only)

def make_issue(source: str, kind: str, targets: list[str], detail: str) -> dict:
    """An issue: source "python" or "review"; targets are item ids (sorted, unique)."""
    return {"source": source, "kind": kind, "targets": sorted(set(map(str, targets))), "detail": detail}


def validate_study(study: Any, n_papers: int | None = None) -> list[dict]:
    """Python issues of a study (all material). `n_papers` also checks the collection size."""
    out: list[dict] = []

    def bad(kind: str, targets: list, detail: str) -> None:
        out.append(make_issue("python", kind, targets, detail))

    if not isinstance(study, dict) or not isinstance(study.get("id"), str):
        return [make_issue("python", "schema", [], "study must be an object with a string id")]
    for k in ("papers", "links", "derived", *TABLES):
        if not isinstance(study.get(k), list) or not all(isinstance(x, dict) for x in study[k]):
            bad("schema", [], f"{k} must be a list of objects")
    for k in EXTRA:
        if k in study and not (isinstance(study[k], list) and all(isinstance(x, dict) for x in study[k])):
            bad("schema", [], f"{k} must be a list of objects")
    if out:
        return out
    ids = _check_ids(study, bad)
    if not out:
        _check_papers_links(study, ids, bad, n_papers)
        _check_items(study, ids, bad)
        _check_tables(study, ids, bad)
        _check_propositions(study, ids, bad)
        _check_collection(study, bad)
        _check_derived(study, bad)
        _check_pools(study, bad)
        _check_promised(study, bad)
        _check_leaks(study, bad)
    return out


def _check_tables(study: dict, ids: dict, bad) -> None:
    """Descriptive tables: a rectangle of text or number cells with a caption, tied to a paper (and one of its designs)."""
    design_paper = {d["id"]: d.get("paper") for d in study["designs"]}
    for t in items(study, "tables"):
        i = t["id"]
        if t.get("paper") not in ids["papers"]:
            bad("schema", [i], f"table {i}: unknown paper {t.get('paper')!r}")
        if t.get("design") is not None and design_paper.get(t["design"]) != t.get("paper"):
            bad("schema", [i], f"table {i}: design must be null or a design of the same paper")
        for k in ("kind", "caption"):
            if not _str(t.get(k), False):
                bad("schema", [i], f"table {i}: {k} must be a non-empty string")
        cols, rows = t.get("columns"), t.get("rows")
        cell = lambda c: _num(c) or _str(c, False)                                              # noqa: E731
        if not (isinstance(cols, list) and 2 <= len(cols) <= MAX_TABLE[0] and all(_str(c, False) for c in cols)):
            bad("schema", [i], f"table {i}: columns must be 2 to {MAX_TABLE[0]} non-empty header strings")
        elif not (isinstance(rows, list) and 2 <= len(rows) <= MAX_TABLE[1] and all(
                isinstance(r, list) and len(r) == len(cols) and all(cell(c) for c in r) for r in rows)):
            bad("schema", [i], f"table {i}: rows must be 2 to {MAX_TABLE[1]} lists with one non-empty cell (text or "
                               f"number) per column ({len(cols)} columns)")


def _check_pools(study: dict, bad) -> None:
    """Arithmetic consistency that code can check: a measurement that lists `pools` equals the n-weighted mean of
    those measurements, within rounding (one id: the same value re-reported, for example by a later paper)."""
    row = {m["id"]: m for m in study["measurements"]}
    for m in study["measurements"]:
        i, ids = m["id"], m.get("pools") or []
        if not ids:
            continue
        if not (isinstance(ids, list) and all(isinstance(x, str) and x in row and x != i for x in ids)):
            bad("pooled", [i], f"measurement {i}: pools must list ids of other measurements")
            continue
        parts = [row[x] for x in ids]
        if not _num(m.get("value")) or not all(_num(p.get("value")) for p in parts):
            bad("pooled", [i, *ids], f"measurement {i}: pools needs numeric values on both sides")
            continue
        mean = pooled(parts)
        if mean is None:
            bad("pooled", [i, *ids], f"measurement {i}: every measurement in pools needs `n` (the number of units "
                                     "behind its value)")
            continue
        if len(parts) > 1 and _num(m.get("n")) and abs(sum(p["n"] for p in parts) - m["n"]) > 1e-9:
            bad("pooled", [i, *ids], f"measurement {i}: n = {m['n']} but its parts have n = "
                                     f"{' + '.join(str(p['n']) for p in parts)} = {sum(p['n'] for p in parts)}")
        tol = 0.5 * 10 ** -decimals(m["value"]) + 0.5 * 10 ** -max(decimals(p["value"]) for p in parts) + 1e-9
        if abs(m["value"] - mean) > (tol if len(parts) > 1 else 1e-9):
            how = " + ".join(f"{p['n']} x {p['value']}" for p in parts) if len(parts) > 1 else str(parts[0]["value"])
            bad("pooled", [i, *ids], f"measurement {i} = {m['value']} but the values it pools ({', '.join(ids)}: {how}) "
                                     f"give {round(mean, 4)}; change the values so that they agree")


def _check_papers_links(study: dict, ids: dict, bad, n_papers: int | None) -> None:
    papers = study["papers"]
    if n_papers is not None and len(papers) != n_papers:
        bad("schema", [], f"need exactly {n_papers} papers, got {len(papers)}")
    for i in ids["papers"]:
        if re.fullmatch(r"[NXKVDS]\d+", i):
            bad("schema", [i], f"paper id {i} looks like an entity/design/proposition/measurement/table id (N1, X1, K01, V1, D1, S1)")
    years = [p.get("year") for p in papers]
    if all(isinstance(y, int) for y in years) and years != sorted(years):
        bad("schema", [], "papers must be listed oldest first")
    for p in papers:
        i = p["id"]
        if not (isinstance(p.get("year"), int) and not isinstance(p.get("year"), bool)):
            bad("schema", [i], f"paper {i}: year must be an integer")
        for k in ("title", "role", "contribution", "method"):
            if not _str(p.get(k), False):
                bad("schema", [i], f"paper {i}: {k} must be a non-empty string")
        if _str(p.get("title")) and re.match(r"\s*(working|draft|tentative)\s+title", p["title"], re.I):
            bad("schema", [i], f"paper {i}: give the final title, without a 'Working title' prefix")
        want = sorted(x.get("to") for x in study["links"] if x.get("from") == i)
        if not isinstance(p.get("cites"), list) or sorted(map(str, p["cites"])) != [str(w) for w in want]:
            bad("link", [i], f"paper {i}: cites must equal the targets of its links")
    contribs = [str(p.get("contribution", "")).strip().lower() for p in papers]
    if "" in contribs or len(set(contribs)) != len(contribs):
        bad("schema", [], "each paper needs a distinct non-empty contribution")
    for msg in _check_links(study["links"], papers):
        bad("link", [], msg)


def _check_collection(study: dict, bad) -> None:
    for p in study["papers"]:
        n = sum(q.get("paper") == p["id"] for q in study["propositions"])
        if not 1 <= n <= MAX_PROPOSITIONS:
            bad("size", [p["id"]], f"paper {p['id']} has {n} propositions, want 1-{MAX_PROPOSITIONS}")
    claims = {(q.get("paper"), q.get("attributes_to")) for q in study["propositions"]
              if q.get("type") == "AttributedClaim"}
    for x in study["links"]:
        if (x["from"], x["to"]) not in claims:
            bad("attribution", [x["from"], x["to"]],
                f"{x['from']} cites {x['to']} but has no AttributedClaim about it")


def _check_promised(study: dict, bad) -> None:
    """Free-text contributions a paper promises (from the idea): each is delivered by at least one item of the paper.
    A study without the key (written before `promised` existed) is not checked."""
    mine = {}
    for t in ("propositions", "designs"):
        for x in study[t]:
            mine.setdefault(x.get("paper"), set()).add(x["id"])
    for p in study["papers"]:
        pr = p.get("promised")
        if pr is None:
            continue
        if not isinstance(pr, list) or not pr:
            bad("promised", [p["id"]], f"paper {p['id']}: promised must be a non-empty list of {{what, delivered_by}}")
            continue
        for n, x in enumerate(pr, 1):
            i = f"{p['id']}.C{n}"
            if not (isinstance(x, dict) and x.get("id") == i and _str(x.get("what"), False)):
                bad("promised", [p["id"]], f"{i}: needs id {i} and non-empty text `what`")
            elif not (isinstance(x.get("delivered_by"), list) and x["delivered_by"]
                      and all(isinstance(d, str) and d in mine.get(p["id"], set()) for d in x["delivered_by"])):
                bad("promised", [p["id"], i], f"{i}: delivered_by must be a non-empty list of ids of this paper's "
                                              "propositions or designs")


def _check_ids(study: dict, bad) -> dict[str, set]:
    ids: dict[str, set] = {}
    for table, pat in {"papers": PAPER_ID, **ID}.items():
        seen: set = set()
        for x in items(study, table):
            i = x.get("id")
            if not (isinstance(i, str) and re.fullmatch(pat, i)):
                bad("schema", [], f"{table}: id {i!r} does not match {pat}")
            elif i in seen:
                bad("schema", [i], f"{table}: duplicate id {i}")
            seen.add(i)
        ids[table] = seen
    return ids


def _check_items(study: dict, ids: dict, bad) -> None:
    for e in study["entities"]:
        for k in ("kind", "name"):
            if not _str(e.get(k), False):
                bad("schema", [e["id"]], f"entity {e['id']}: {k} must be a non-empty string")
        if not _str(e.get("description")):
            bad("schema", [e["id"]], f"entity {e['id']}: description must be a string")
        if e.get("unit") is not None and not _str(e["unit"]):
            bad("schema", [e["id"]], f"entity {e['id']}: unit must be null or a short string such as '%' or 'ms'")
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
        if m.get("n") is not None and not (_num(m["n"]) and m["n"] > 0):
            bad("schema", [i], f"measurement {i}: n must be null or a positive number")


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


def _check_derived(study: dict, bad) -> None:
    try:
        want = compute_derived(study)
    except (KeyError, TypeError):
        return bad("schema", [], "derived values could not be recomputed")
    if study["derived"] != want:
        bad("derived", [], "derived does not equal the recomputed baseline differences")
    for d in _baseline_gaps(study):
        bad("derived", [d], f"design {d} declares a baseline but a (measure, context) group has no baseline row")


def _check_leaks(study: dict, bad) -> None:
    """Text that is printed verbatim (entity names, measurement conditions and text values, table captions come
    from design descriptions) must not contain the study's own ids."""
    ids = sorted({p["id"] for p in study["papers"]} | all_ids(study), key=len, reverse=True)
    pat = re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, ids)) + r")(?![\w-])") if ids else None
    shown = [(e["id"], e.get("name", "")) for e in study["entities"]]
    shown += [(m["id"], f"{m.get('condition', '')} {m['value'] if isinstance(m.get('value'), str) else ''}")
              for m in study["measurements"]]
    shown += [(d["id"], d.get("description", "")) for d in study["designs"]]
    shown += [(t["id"], " ".join(map(str, [t.get("caption", ""), *(t.get("columns") or []),
                                           *[c for r in t.get("rows") or [] if isinstance(r, list) for c in r]])))
              for t in items(study, "tables")]
    for i, text in shown:
        hit = pat.findall(str(text)) if pat else []
        if hit:
            bad("leak", [i], f"{i}: printed text contains internal ids {sorted(set(hit))}; use descriptive words")


# ---------------------------------------------------------------- dependents and ops

def all_ids(study: dict) -> set[str]:
    """Every id an issue may name: papers, promised contributions (PaperA.C1), items, derived values."""
    return ({x["id"] for t in ("papers", *ITEMS, "derived") for x in items(study, t)}
            | {x["id"] for p in study["papers"] for x in p.get("promised") or []})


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
        elif kind == "set_promised":
            _set_promised(s, op)
        else:
            raise ValueError(f"unknown op {op!r}: use upsert, remove, set_contribution or set_promised")
    try:
        s["derived"] = compute_derived(s)
    except (KeyError, TypeError):
        pass
    return s


def _set_promised(s: dict, op: dict) -> None:
    hit = [p for p in s["papers"] if p["id"] == op.get("paper")]
    items = op.get("promised")
    if not hit or not (isinstance(items, list) and items and all(
            isinstance(x, dict) and _str(x.get("what"), False) and isinstance(x.get("delivered_by"), list) for x in items)):
        raise ValueError(f'set_promised needs an existing paper and promised: [{{"what": text, "delivered_by": [ids]}}]: {op}')
    hit[0]["promised"] = [{"id": f"{hit[0]['id']}.C{n}", "what": x["what"].strip(), "delivered_by": list(x["delivered_by"])}
                          for n, x in enumerate(items, 1)]


def _table(s: dict, op: dict) -> list:
    if op.get("table") not in ITEMS:
        raise ValueError(f"table must be one of {list(ITEMS)}: {op}")
    return s.setdefault(op["table"], [])


def _upsert(s: dict, op: dict) -> None:
    rows, item = _table(s, op), op.get("item")
    if not isinstance(item, dict) or not isinstance(item.get("id"), str):
        raise ValueError(f"upsert needs an item object with a string id: {op}")
    rels = item.get("relations")
    if isinstance(rels, list):          # tolerate {"kind", "to"} for {"rel", "target"} (a recorded reply used it)
        rels = item["relations"] = [{"rel": r["kind"], "target": r["to"]} if isinstance(r, dict) and "kind" in r
                                    and "to" in r and "rel" not in r and "target" not in r else r for r in rels]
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
    s[op["table"]] = [r for r in rows if r["id"] != op["id"]]      # (rows is s[table], see _table)
    if op["table"] == "propositions":
        while True:                       # claims about a removed proposition go too, and so do their relations
            more = {p["id"] for p in s["propositions"] if p["about"] in gone} - gone
            if not more:
                break
            gone |= more
        s["propositions"] = [p for p in s["propositions"] if p["id"] not in gone]
        for p in s["propositions"]:
            p["relations"] = [r for r in p["relations"] if r["target"] not in gone]


# ---------------------------------------------------------------- world: generate, review, repair

def _check_raw(o: Any) -> list[str]:
    if not isinstance(o, dict):
        return ["output must be a JSON object"]
    return [f"{t} must be a list of objects" for t in ("papers", "links", *ITEMS)
            if o.get(t) is not None and not (isinstance(o[t], list) and all(isinstance(x, dict) for x in o[t]))]


def _lines_of(issues: list[dict]) -> list[str]:
    return [f"{i['kind']}: {i['detail']}" + (f" (items: {', '.join(i['targets'])})" if i["targets"] else "")
            for i in issues]


def _check_world(o: Any, n_papers: int, study_id: str) -> list[str]:
    return _check_raw(o) or _lines_of(validate_study(finalize(o, study_id), n_papers))[:12]


def _check_review(o: Any, valid: set[str]) -> list[str]:
    if not isinstance(o, dict) or not isinstance(o.get("issues"), list):
        return ['output must be {"issues": [...]}']
    f = []
    for n, i in enumerate(o["issues"]):
        if not isinstance(i, dict) or i.get("kind") not in KINDS:
            f.append(f"issue {n}: kind must be one of {list(KINDS)}")
        elif not _str(i.get("detail"), False):
            f.append(f"issue {n}: detail must be non-empty text")
        elif not isinstance(i.get("targets"), list) or not i["targets"] or not set(i["targets"]) <= valid:
            f.append(f"issue {n}: targets must be a non-empty list of ids that exist in the world")
    return f


def review_world(cfg: Config, study: dict) -> list[dict]:
    """ONE Haiku review (effort low) of the complete world. Reviewer issues are recorded, never trusted blindly."""
    valid = all_ids(study)
    out = ask_json(cfg, "world.review", "review_world", lambda o: _check_review(o, valid), effort="low",
                   world=study, **vocab_values())
    return [make_issue("review", i["kind"], i["targets"], i["detail"]) for i in out["issues"]]


def repair_world(cfg: Config, study: dict, issues: list[dict], options: dict) -> tuple[dict, list[dict]]:
    """ONE focused repair: the whole world and ALL issues in, ops out. The repaired world must pass validate_study
    (checked inside the call, with the bounded retries); returns (new world, ops)."""
    deps = {t: dependents(study, [t]) for i in issues for t in i["targets"] if t in all_ids(study)}

    def check(o: Any) -> list[str]:
        if not isinstance(o, dict) or not isinstance(o.get("ops"), list) or not o["ops"]:
            return ['output must be {"ops": [...]} with at least one op']
        try:
            new = apply_ops(study, o["ops"])
        except ValueError as e:
            return [str(e)]
        return _lines_of(validate_study(new, len(study["papers"])))[:12]

    out = ask_json(cfg, "world.repair", "repair_world", check, world=study, issues=issues, dependents=deps,
                   options=options, **vocab_values())
    return apply_ops(study, out["ops"]), out["ops"]


def _records(study: dict) -> dict[str, Any]:
    out = {x["id"]: x for t in ("papers", *ITEMS, "derived") for x in items(study, t)}
    out.update({x["id"]: x for p in study["papers"] for x in p.get("promised") or []})
    return out


def changed_ids(old: dict, new: dict) -> list[str]:
    """Ids whose record was added, removed or changed. Python decides what a repair touched, not the model."""
    a, b = _records(old), _records(new)
    return sorted(i for i in set(a) | set(b) if a.get(i) != b.get(i))


def build_world(idea: dict, cfg: Config) -> dict:
    """The world stage: one generate_world call, one review of the complete world, one repair when the review found
    issues. An issue is resolved when the repair changed an item it names (changed_ids). Every issue and its outcome
    is written to private/world_review.json. A material issue the one repair did not resolve stops the run
    (StageError); there is no second review. Python checks (validate_study) are authoritative and run on the draft
    and on the repaired world."""
    priv, opts = cfg.out / "private", idea.get("options") or {}
    raw = ask_json(cfg, "world.generate", "generate_world", lambda o: _check_world(o, cfg.n_papers, cfg.out.name),
                   idea=idea["text"], options=opts, n_papers=str(cfg.n_papers), **vocab_values())
    study = finalize(raw, cfg.out.name)
    rec: dict = {"issues": [], "ops": [], "unresolved": []}

    def save() -> None:
        (priv / "world_review.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
    (priv / "world_draft.json").write_text(json.dumps(study, indent=1, ensure_ascii=False), encoding="utf-8")
    found = review_world(cfg, study)
    rec["issues"] = [{"id": f"i{n}", **i} for n, i in enumerate(found, 1)]
    if found:
        try:
            new, ops = repair_world(cfg, study, rec["issues"], opts)
        except StageError as e:
            rec["repair_failed"] = str(e)
            save()
            raise
        changed = set(changed_ids(study, new))
        for i in rec["issues"]:
            i["changed"] = sorted(set(i["targets"]) & changed)
            i["resolved"] = bool(i["changed"])
        rec["ops"], study = ops, new
    rec["unresolved"] = [i["id"] for i in rec["issues"] if not i["resolved"]]
    save()
    if rec["unresolved"]:
        bad = [i for i in rec["issues"] if not i["resolved"]]
        raise StageError("world", f"{len(bad)} review issue(s) left open by the one repair: "
                         + "; ".join(f"{i['id']} {i['kind']} {i['targets']}" for i in bad), {"unresolved": bad})
    return study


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
        node(e, SCI.Entity, i, kind=e["kind"], name=e["name"], description=e["description"], unit=e.get("unit"))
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
        n = node(m, SCI.Measurement, i, inDesign=S[m["design"]], subject=S[m["subject"]],
                 context=S[m["context"]] if m["context"] else None, measure=S[m["measure"]], condition=m["condition"],
                 value=_dbl(m["value"]) if _num(m["value"]) else Literal(m["value"]),
                 n=_dbl(m["n"]) if _num(m.get("n")) else None)
        for v in m.get("pools") or []:
            g.add((n, SCI.pools, S[v]))
    for i, t in enumerate(items(study, "tables")):
        node(t, SCI.DescriptiveTable, i, tableOf=S[t["paper"]], inDesign=S[t["design"]] if t.get("design") else None,
             kind=t["kind"], caption=t["caption"],
             cells=json.dumps({"columns": t["columns"], "rows": t["rows"]}, ensure_ascii=False))
    for i, d in enumerate(study["derived"]):
        n = node(d, SCI.Derived, i, kind=d["kind"], inDesign=S[d["design"]], measure=S[d["measure"]],
                 context=S[d["context"]] if d["context"] else None, baseline=S[d["baseline"]], value=_dbl(d["value"]))
        for v in d["inputs"]:
            g.add((n, SCI.input, S[v]))
    return g.serialize(format="turtle")
