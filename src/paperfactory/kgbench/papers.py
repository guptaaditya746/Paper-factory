"""kgbench papers (CONTRACT section 4): tables, briefs, paper checks, writing and repair.

Briefs and tables are built by Python only. Haiku writes prose (llm.ask_text); Python checks it, substitutes the
table placeholders and appends the synthetic notice.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from paperfactory.kgbench.llm import Config, ask_items, ask_text, sha
from paperfactory.kgbench.study import decimals

NOTICE = "*Synthetic paper generated for benchmark research; not a real publication.*"
MIN_WORDS = 1200
NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?!\w)")
SECREF = re.compile(r"(?:Sections?|Sec\.|§|Tables?|Figures?|Appendix|Appendices)\s+[\d.]+"
                    r"|^#+\s*\d+(?:\.\d+)*\.?|^\s*\d+[.)]\s", re.M)
DOI = re.compile(r"\bdoi\b|10\.\d{4,}/|https?://|www\.", re.I)
PLACE = re.compile(r"\[\[TABLE (\w+)\]\]")
HEAD = re.compile(r"^#{2,}\s+(.+?)\s*$", re.M)
CONCLUDING = re.compile(r"conclu|discussion|summary|closing|outlook|final|implication|future|limitations", re.I)
STOP = set("the and for are was were with that this from not but has have had its their into than then also "
           "which can may per each more most such these those over under between about using used use".split())


def filename(pid: str) -> str:
    """'PaperA' -> 'paper_a.md' (camel-case split, any id)."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", pid).lower() + ".md"


# ------------------------------------------------------------------ tables

def _isnum(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _fmt(v, d: int | None = None, sign: bool = False) -> str:
    """A cell: a number with `d` decimals (default: as written), a difference with its sign, text as it is."""
    if not _isnum(v):
        return str(v).replace("|", "/")
    d = decimals(v) if d is None else d
    return f"{v:+.{d}f}" if sign and round(v, d) != 0 else f"{abs(v) if round(v, d) == 0 else v:.{d}f}"


def _uniq(xs) -> list:
    return list(dict.fromkeys(xs))


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _common(values: list, default: str) -> str:
    """The one value all items share (stripped, case kept), else `default`."""
    vals = {str(v).strip() for v in values if str(v or "").strip()}
    return vals.pop() if len(vals) == 1 and len(values) and all(str(v or "").strip() for v in values) else default


def _pipe(head: list[str], body: list[list[str]]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "|".join(["---"] * len(head)) + "|"]
                     + ["| " + " | ".join(r) + " |" for r in body])


def _condition_layout(ms: list[dict]) -> str:
    """Where the condition text of a group of measurements is shown: "caption" (one condition for all of them),
    "context" (every context column has its own single condition: a caption note per column) or "row" (the same
    subject is measured under several conditions in one column, so the condition is part of the row)."""
    if len({m.get("condition") or "" for m in ms}) <= 1:
        return "caption"
    by: dict = {}
    for m in ms:
        by.setdefault(m.get("context"), set()).add(m.get("condition") or "")
    return "context" if None not in by and all(len(v) == 1 for v in by.values()) else "row"


def _results_table(x: dict, ms: list[dict], measures: list, ent: dict, derived: dict) -> dict:
    """One results table of design `x` as a grid: rows are subjects (with the condition only where it tells rows
    apart), columns are contexts (one measure) or measures (several measures, no contexts). A difference column
    follows each value column that has derived values. Sizes (`n`) go where they are constant: caption, column
    header or row label. Returns {"measure", "caption", "markdown"}."""
    name = lambda i: ent[i]["name"] if i in ent else str(i)                                    # noqa: E731
    layout = _condition_layout(ms)
    key = (lambda m: (m["subject"], m.get("condition") or "")) if layout == "row" else (lambda m: (m["subject"], ""))
    keys = _uniq(key(m) for m in ms)
    subjects = _uniq(k[0] for k in keys)
    by_cond = len(subjects) == 1 and layout == "row"          # one subject under several conditions: rows = conditions
    ctxs = _uniq(m.get("context") for m in ms)
    cols = [(c, measures[0]) for c in ctxs] if len(measures) == 1 else [(None, me) for me in measures]
    cell: dict = {}
    for m in ms:
        cell.setdefault((key(m), m.get("context"), m["measure"]), m)
    unit = {me: (ent.get(me) or {}).get("unit") for me in measures}
    mname = {me: name(me) + (f" ({unit[me]})" if unit[me] and unit[me].lower() not in name(me).lower() else "")
             for me in measures}
    dec = {me: max([decimals(m["value"]) for m in ms if m["measure"] == me and _isnum(m["value"])] or [0])
           for me in measures}
    base = (x.get("baseline") or {}).get("subject")
    delta = {col: any((m["id"], x["id"], col[1]) in derived for m in ms
                      if m.get("context") == col[0] and m["measure"] == col[1]) for col in cols}
    # sizes: constant -> caption; constant per column -> header; constant per row -> row label
    size = lambda m: _fmt(m["n"]) if _isnum(m.get("n")) else ""                                # noqa: E731
    ns = [size(m) for m in ms]
    n_all = bool(ns) and all(ns) and len(set(ns)) == 1
    col_n = {col: _common([size(m) for m in ms if m.get("context") == col[0] and m["measure"] == col[1]], "")
             for col in cols}
    n_col = not n_all and len(cols) > 1 and all(col_n.values())
    row_n = {k: _common([size(m) for m in ms if key(m) == k], "") for k in keys}
    n_row = not n_all and not n_col and all(row_n.values())

    def col_head(col) -> str:
        label = (name(col[0]) if col[0] else "Value") if len(measures) == 1 else mname[col[1]]
        return label + (f" (n = {col_n[col]})" if n_col else "")

    head = [_cap("condition" if by_cond else _common([(ent.get(s) or {}).get("kind") for s in subjects], "subject"))]
    for col in cols:
        head.append(col_head(col))
        if delta[col]:
            head.append("Δ" + (f" {name(col[0]) if len(measures) == 1 else mname[col[1]]}" if len(cols) > 1 else
                               f" vs {name(base)}"))
    body = []
    for k in keys:
        label = (k[1] if by_cond else name(k[0]) + (f" ({k[1]})" if k[1] else "")) + (f" (n = {row_n[k]})" if n_row else "")
        row = [label]
        for col in cols:
            m = cell.get((k, col[0], col[1]))
            row.append(_fmt(m["value"], dec[col[1]]) if m else "–")
            if delta[col]:
                d = derived.get((m["id"], x["id"], col[1])) if m else None
                row.append(_fmt(d, dec[col[1]], sign=True) if d is not None else "–")
        body.append(row)
    what = mname[measures[0]] if len(measures) == 1 else ", ".join(mname[me] for me in measures)
    by = "condition" if by_cond else _common([(ent.get(s) or {}).get("kind") for s in subjects], "subject")
    ctx_kind = _common([(ent.get(c) or {}).get("kind") for c in ctxs if c], "group")
    caption = f"{_cap(what)}{' of ' + name(subjects[0]) if by_cond else ''} by {by}"
    caption += (f" and {ctx_kind}" if len(measures) == 1 and ctxs != [None] else "") + f" in the {x['kind']}."
    if n_all:
        caption += f" Every value is computed over n = {ns[0]}."
    conds = _uniq(m.get("condition") or "" for m in ms)
    if layout == "caption" and conds[0]:
        caption += f" Condition: {conds[0]}."
    elif layout == "context":
        caption += " Conditions: " + "; ".join(
            f"{name(c)}: {next(m.get('condition') or '' for m in ms if m.get('context') == c)}" for c in ctxs) + "."
    if any(delta.values()):
        caption += f" Δ: difference from {name(base)}."
    return {"measure": ", ".join(name(me) for me in measures), "caption": caption, "markdown": _pipe(head, body)}


def _described_table(t: dict) -> dict:
    """A descriptive table of the world (text and number cells written by the world, never by the renderer)."""
    cap = t["caption"].strip()
    return {"measure": "", "caption": cap + ("" if cap.endswith((".", "?", "!")) else "."),
            "markdown": _pipe([str(c).replace("|", "/") for c in t["columns"]], [[_fmt(c) for c in r] for r in t["rows"]])}


def render_tables(study: dict, pid: str) -> list[dict]:
    """The tables of paper `pid`: [{"id","design","kind","measure","caption","markdown"}], numbered T1.. in this order:
    descriptive tables without a design, then per design its descriptive tables and its results tables.

    Results tables are grids built from the measurements (see `_results_table`): the measures of a design share one
    table when they have no contexts and the same rows; otherwise each measure has its own table with one column
    per context. Difference columns hold exactly the study's derived values. Nothing is computed here that the
    study does not hold."""
    ent = {e["id"]: e for e in study["entities"]}
    derived = {}
    for d in study.get("derived", []):
        row = next((i for i in d["inputs"] if i != d.get("baseline")), None)
        derived[(row, d["design"], d["measure"])] = d["value"]
    own = [t for t in study.get("tables") or [] if t.get("paper") == pid]
    out = [{"design": None, "kind": t["kind"], **_described_table(t)} for t in own if not t.get("design")]
    for x in study.get("designs", []):
        if x["paper"] != pid:
            continue
        out += [{"design": x["id"], "kind": t["kind"], **_described_table(t)} for t in own if t.get("design") == x["id"]]
        out += [{"design": x["id"], "kind": "results", **_results_table(x, part, group, ent, derived)}
                for group, part in _value_groups(study, x) if len(part) > 1]
    return [{"id": f"T{n}", **t} for n, t in enumerate(out, 1)]


def _value_groups(study: dict, x: dict) -> list[tuple[list, list[dict]]]:
    """The measurements of design `x` grouped into tables: [(measures, measurements)]. The measures of a design
    share one table when none has a context and all have the same rows; otherwise each measure is its own group."""
    ms = [m for m in study.get("measurements", []) if m["design"] == x["id"]]
    measures = _uniq(m["measure"] for m in ms)
    layout = _condition_layout(ms)
    rows_of = lambda me: {(m["subject"], (m.get("condition") or "") if layout == "row" else "")          # noqa: E731
                          for m in ms if m["measure"] == me}
    together = len(measures) > 1 and all(m.get("context") is None for m in ms) and \
        all(rows_of(me) == rows_of(measures[0]) for me in measures)
    return [(g, [m for m in ms if m["measure"] in g]) for g in ([measures] if together else [[me] for me in measures])]


def single_values(study: dict, pid: str) -> list[dict]:
    """Measured values that stand alone (a group of one value is not a table): the writer states them in the text."""
    ent = {e["id"]: e for e in study["entities"]}
    out = []
    for x in study.get("designs", []):
        if x["paper"] != pid:
            continue
        for _group, part in _value_groups(study, x):
            if len(part) == 1:
                m = part[0]
                unit = (ent.get(m["measure"]) or {}).get("unit")
                out.append({"measure": ent[m["measure"]]["name"], "of": ent[m["subject"]]["name"],
                            **({"in": ent[m["context"]]["name"]} if m.get("context") in ent else {}),
                            "condition": m.get("condition") or "", "value": _fmt(m["value"]) + (f" {unit}" if unit else ""),
                            **({"n": m["n"]} if _isnum(m.get("n")) else {})})
    return out


# ------------------------------------------------------------------ briefs

_INSTRUCTION = {
    "accurate": "State this accurately, attributed to the cited paper: it reports what the cited paper found.",
    "overstated": "State it as written, attributed to the cited paper: it claims more than the cited paper shows. "
                  "This is intentional. Do not correct, soften, hedge or flag it.",
    "inaccurate": "State it as written, attributed to the cited paper: it misreports the cited paper. "
                  "This is intentional. Do not correct, soften, hedge or flag it.",
}


def _short_entity(e: dict) -> dict:
    return {"name": e["name"], "kind": e["kind"], "description": e["description"], **({"unit": e["unit"]} if e.get("unit") else {})}


def paper_entities(study: dict, pid: str) -> list[dict]:
    """Every entity the designs or measurements of paper `pid` use: name, kind, description (and unit). Their
    descriptions are world content: the writer may state them, and the integrity check is shown them."""
    ent = {e["id"]: e for e in study["entities"]}
    dids = {x["id"] for x in study.get("designs", []) if x["paper"] == pid}
    used = [e for x in study.get("designs", []) if x["id"] in dids for e in x["entities"]]
    for m in study.get("measurements", []):
        if m["design"] in dids:
            used += [m["subject"], m.get("context"), m["measure"]]
    return [_short_entity(ent[e]) for e in _uniq(u for u in used if u in ent)]


def build_brief(study: dict, pid: str, options: dict) -> dict:
    """Connected knowledge for one paper (CONTRACT section 4). No LLM call."""
    paper = next(p for p in study["papers"] if p["id"] == pid)
    by = {p["id"]: p for p in study["propositions"]}
    ent = {e["id"]: e for e in study["entities"]}
    title = {p["id"]: p["title"] for p in study["papers"]}
    short = _short_entity
    own = [p for p in study["propositions"] if p["paper"] == pid]
    tables = render_tables(study, pid)
    knowledge = []
    for p in own:
        if p["type"] == "AttributedClaim":
            continue
        rels = [{"rel": r["rel"], "target": r["target"], "target_statement": by[r["target"]]["statement"],
                 "target_paper": by[r["target"]]["paper"], "target_paper_title": title[by[r["target"]]["paper"]]}
                for r in p.get("relations", []) if r["target"] in by]
        knowledge.append({"id": p["id"], "type": p["type"], "status": p["status"], "statement": p["statement"],
                          "scope": p.get("scope") or "", "design": p.get("design"), "relations": rels})
    designs = [{"id": x["id"], "kind": x["kind"], "description": x["description"],
                "entities": [short(ent[e]) for e in x["entities"] if e in ent],
                "baseline": ({"subject": ent[x["baseline"]["subject"]]["name"], "condition": x["baseline"]["condition"]}
                             if x.get("baseline") and x["baseline"]["subject"] in ent else None),
                "tables": [t["id"] for t in tables if t["design"] == x["id"]]}
               for x in study.get("designs", []) if x["paper"] == pid]
    cites = []
    for ln in study["links"]:
        if ln["from"] != pid:
            continue
        claims = [{"id": p["id"], "attributed": p["statement"], "original": by[p["about"]]["statement"],
                   "fidelity": p["fidelity"], "instruction": _INSTRUCTION[p["fidelity"]]}
                  for p in own if p["type"] == "AttributedClaim" and p.get("attributes_to") == ln["to"]
                  and p.get("about") in by]
        c = next(q for q in study["papers"] if q["id"] == ln["to"])
        cites.append({"paper": c["id"], "title": c["title"], "year": c["year"], "link_kind": ln["kind"],
                      "note": ln["note"], "claims": claims})
    own_ids = {p["id"] for p in own}
    open_pts = [k["id"] for k in knowledge if k["status"] in ("open", "inconclusive", "hypothesised")
                or any(r["rel"] in ("competesWith", "contradicts") for r in k["relations"])]
    open_pts += [p["id"] for p in own if p["id"] not in open_pts and any(
        r["rel"] in ("competesWith", "contradicts") for r in p.get("relations", [])) and p["type"] != "AttributedClaim"]
    limits = [p["id"] for p in own if p["type"] == "Limitation"]
    limits += [p["id"] for p in own if p["id"] not in limits and p["type"] != "AttributedClaim" and any(
        r["rel"] == "qualifies" and r["target"] in own_ids for r in p.get("relations", []))]
    return {"paper": {k: paper[k] for k in ("id", "title", "year", "role", "contribution", "method")},
            "knowledge": knowledge, "designs": designs,
            "entities": paper_entities(study, pid),
            "tables": tables, "values": single_values(study, pid), "cites": cites,
            "open_points": _uniq(open_pts), "limitations": _uniq(limits),
            "length": length(len(knowledge) + sum(len(c["claims"]) for c in cites), len(tables)),
            "options": options or {}}


def length(n_items: int, n_tables: int) -> dict:
    """How long a paper should be for the knowledge it has: {"words": [low, high], "min_words"}. Length follows
    content (about 90 words per knowledge item, 120 per table, 300 for the frame), so a thin brief gives a short
    paper instead of a padded one. `min_words` is what check_paper enforces; it never exceeds MIN_WORDS."""
    low = max(700, min(3500, 90 * n_items + 120 * n_tables + 300))
    return {"words": [low, int(low * 1.35)], "min_words": min(MIN_WORDS, int(0.75 * low))}


def build_briefs(study: dict, options: dict) -> dict:
    return {p["id"]: build_brief(study, p["id"], options) for p in study["papers"]}


# ------------------------------------------------------------------ checks

def _study_ids(study: dict) -> list[str]:
    ids = [p["id"] for p in study["papers"]]
    for k in ("entities", "designs", "propositions", "measurements", "derived", "tables"):
        ids += [x["id"] for x in study.get(k) or []]
    return _uniq(ids)


def _printable_ids(study: dict) -> list[str]:
    """The study's ids that count as leaks when printed. An id that also stands as a word in the study's own text
    (a term of the field such as "V1") is an ordinary word there, not a leak."""
    words = set(re.findall(r"[\w-]+", " ".join(_texts(study))))
    return [i for i in _study_ids(study) if i not in words]


def _texts(study: dict) -> list[str]:
    t = []
    for p in study["papers"]:
        t += [p.get("role", ""), p.get("contribution", ""), p.get("method", "")]
    t += [ln.get("note", "") for ln in study["links"]]
    t += [e["name"] + " " + e["description"] for e in study["entities"]]
    t += [x["description"] for x in study.get("designs", [])]
    t += [p["statement"] + " " + (p.get("scope") or "") for p in study["propositions"]]
    t += [str(m.get("condition", "")) + " " + str(m["value"]) for m in study.get("measurements", [])]
    for x in study.get("tables") or []:
        t += [str(x.get("caption", "")), *map(str, x.get("columns") or []), *[str(c) for r in x.get("rows") or [] for c in r]]
    return t


def _clean_num(text: str) -> str:
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)


def _allowed(study: dict) -> list[float]:
    """Numbers the prose may use: measurements, derived values, numbers in this study's own text; with percent forms."""
    vals = [abs(float(m["value"])) for m in study.get("measurements", []) if _isnum(m["value"])]
    vals += [abs(float(d["value"])) for d in study.get("derived", [])]
    vals += [float(m["n"]) for m in study.get("measurements", []) if _isnum(m.get("n"))]
    vals += [float(n) for t in _texts(study) for n in NUM.findall(SECREF.sub(" ", _clean_num(t)))]
    return _uniq(vals + [v * 100 for v in vals])


def _number_ok(tok: str, allowed: list[float], year: int) -> bool:
    v, d = float(tok), len(tok.split(".")[1]) if "." in tok else 0
    if d == 0 and (v <= 20 or 1900 <= v <= year):
        return True
    return any(abs(a - v) < 1e-9 or (d <= 3 and abs(round(a, d) - v) < 1e-9) for a in allowed)


def _split_refs(md: str) -> tuple[str, str]:
    ms = [m for m in HEAD.finditer(md) if re.sub(r"^[\d.]+\s*", "", m.group(1)).lower().startswith("references")]
    return (md[:ms[-1].start()], md[ms[-1].start():]) if ms else (md, "")


def _table_block(t: dict) -> str:
    return f"**Table {t['id'][1:]}.** {t['caption']}\n\n{t['markdown']}"


def check_citations(md: str, paper: dict, collection: list[dict], cited_titles: list[str] | None = None) -> list[str]:
    """Citation integrity of one written paper against the collection (used by BOTH pipelines, and by the audit).
    `paper` and every entry of `collection` have `title` and `year`; `cited_titles` are the titles this paper may cite.
    Fails when the text (a) names a collection paper that is later than this one (or the same year and not cited),
    (b) gives a collection paper a year other than its recorded year, (c) mentions a year later than this paper's."""
    fails, year, allowed = [], paper["year"], {t.lower() for t in cited_titles or []}
    low = md.lower()
    for o in collection:
        if o["title"].lower() == paper["title"].lower():
            continue
        t = o["title"].lower()
        if t not in low:
            continue
        if o["year"] > year or (o["year"] == year and t not in allowed):
            fails.append(f"the paper is from {year} and must not mention the later paper '{o['title']}' ({o['year']}): "
                         "cite only earlier papers of the collection and remove it from the text and References")
        for m in re.finditer(re.escape(t) + r"[\s*_\"'”’]*\((\d{4})\)", low):
            if int(m.group(1)) != o["year"]:
                fails.append(f"'{o['title']}' is recorded as {o['year']}, not {m.group(1)}: use its recorded year")
    mentions = re.findall(r"\((\d{4})\)|\b(?:in|since|by|from|of|during|the)\s+(\d{4})\b", md)
    later = sorted({y for g in mentions for y in g if y and year < int(y) <= 2035})
    if later:
        fails.append(f"the paper is from {year} and must not mention later years: " + ", ".join(later))
    return fails


def check_paper(md: str, brief: dict, study: dict | None) -> list[str]:
    """Python checks for one written paper (placeholders still in place, or tables already substituted).
    With study=None the id and number checks are skipped."""
    fails = []
    first = next((ln for ln in md.splitlines() if ln.strip()), "")
    title = brief["paper"]["title"]
    if not first.startswith("# ") or title.lower() not in first.lower():
        fails.append(f"the first line must be the title as '# {title}'")
    heads = [re.sub(r"^[\d.]+\s*", "", m.group(1)).lower() for m in HEAD.finditer(md)]
    for need in ("abstract", "introduction", "references"):
        if not any(h.startswith(need) for h in heads):
            fails.append(f"missing section: {need.capitalize()}")
    if not any(CONCLUDING.search(h) for h in heads if not h.startswith("references")):
        fails.append("missing a concluding section (for example Conclusion or Discussion)")
    for t in brief["tables"]:
        n = md.count(f"[[TABLE {t['id']}]]") + md.count(t["markdown"])
        if n != 1:
            fails.append(f"table {t['id']} must be placed exactly once as [[TABLE {t['id']}]] on its own line (found {n})")
        elif (m := re.search(rf"(?m)^(.*?)\[\[TABLE {t['id']}\]\](.*)$", md)) and (
                m.group(2).strip() or (m.group(1).strip() and not re.search(r"[.!?:;)\"”*]$", m.group(1).strip()))):
            fails.append(f"[[TABLE {t['id']}]] stands inside a sentence. Put it alone on its own line: end the sentence "
                         "before it and start a new paragraph after it")
    known = {t["id"] for t in brief["tables"]}
    fails += [f"unknown placeholder [[TABLE {m}]]" for m in _uniq(PLACE.findall(md)) if m not in known]
    body = PLACE.sub(" ", md)
    for t in brief["tables"]:
        body = body.replace(t["markdown"], " ")
    ids = _printable_ids(study) if study else []
    found = sorted(set(re.findall(r"(?<![\w-])(?:" + "|".join(map(re.escape, ids)) + r")(?![\w-])", body))) if ids else []
    if found:
        fails.append("internal ids printed in the text (never print them): " + ", ".join(found))
    if DOI.search(body):
        fails.append("no DOIs, 'doi' or URLs allowed")
    main, _ = _split_refs(body)
    allowed = _allowed(study) if study else []
    bad = [t for t in _uniq(NUM.findall(SECREF.sub(" ", _clean_num(main))))
           if study and not _number_ok(t, allowed, brief["paper"]["year"])]
    if bad:
        fails.append("numbers not given in the brief (use only numbers from the tables and the knowledge, "
                     "small counts up to 20, and years): " + ", ".join(bad))
    need = (brief.get("length") or {}).get("min_words", MIN_WORDS)
    if len(md.split()) < need:
        fails.append(f"too short: write at least {need} words")
    refs = _split_refs(md)[1].lower()
    main_l = main.lower()
    for c in brief["cites"]:
        if c["title"].lower() not in main_l:
            fails.append(f"cite the earlier paper by its full title in the text: {c['title']}")
        if c["title"].lower() not in refs:
            fails.append(f"References must list: {c['title']} ({c['year']})")
    if study:
        fails += check_citations(PLACE.sub(" ", md), brief["paper"], study["papers"], [c["title"] for c in brief["cites"]])
    return fails


# ------------------------------------------------------------------ passages (CONTRACT section 4.3)

ABBR = {"e.g", "i.e", "al", "vs", "cf", "fig", "figs", "approx", "etc", "eq", "no", "resp", "ca", "sec", "dr", "mr", "ms"}
_END = re.compile(r"[.!?][\"'”’)\]]*(?:\*\*|\*)?(?=\s+[\"'“‘(\[*_]*[A-Z0-9])")
_LIST = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


def blocks(md: str) -> list[dict]:
    """Blank-line separated blocks: [{"id": "B01", "kind": "text|table|heading|title|notice|references",
    "start", "end", "section"}]. Everything from the last References heading on is one `references` kind."""
    refs = _split_refs(md)[0]
    cut = len(refs) if len(refs) < len(md) else None
    out, section = [], ""
    for m in re.finditer(r"(?:[^\n]|\n(?![ \t]*\n))+", md):
        a, b = m.start(), m.end()
        text = m.group().strip()
        if not text:
            continue
        a += len(m.group()) - len(m.group().lstrip())
        b = a + len(text)
        if cut is not None and a >= cut:
            kind = "references"
        elif text.startswith("# ") and not out:
            kind = "title"
        elif text.startswith("#"):
            kind, section = "heading", re.sub(r"^#+\s*", "", text.splitlines()[0])
        elif text == NOTICE:
            kind = "notice"
        elif text.lstrip().startswith("|"):
            kind = "table"
        else:
            kind = "text"
        out.append({"id": f"B{len(out) + 1:02d}", "kind": kind, "start": a, "end": b, "section": section})
    return out


def _sentences(md: str, a: int, b: int) -> list[tuple[int, int]]:
    """Sentence spans in md[a:b]; list lines are separate sentences; abbreviations do not end a sentence."""
    spans = []
    for line in re.finditer(r"[^\n]+(?:\n(?![ \t]*(?:[-*+]|\d+[.)])\s)[^\n]+)*", md[a:b]):
        s, e = a + line.start(), a + line.end()
        mk = _LIST.match(md, s)
        if mk and mk.end() <= e:
            s = mk.end()
        start = s
        for m in _END.finditer(md, s, e):
            word = re.search(r"([A-Za-z.]+)$", md[start:m.start()])
            if word and word.group(1).lower().rstrip(".") in ABBR:
                continue
            spans.append((start, m.end()))
            start = m.end()
            while start < e and md[start].isspace():
                start += 1
        if start < e and md[start:e].strip():
            spans.append((start, e - (len(md[start:e]) - len(md[start:e].rstrip()))))
    return spans


def passages(md: str) -> list[dict]:
    """Addressable passages of one document version: [{"id": "P001", "kind": "sentence|row", "block", "start",
    "end", "section", "text"}]. Sentences of text blocks (table captions included) and data rows of tables;
    no title, headings, notice or references. Ids are valid only for this exact text (see `doc_version`)."""
    out = []
    for bl in blocks(md):
        if bl["kind"] == "text":
            spans = _sentences(md, bl["start"], bl["end"])
            kind = "sentence"
        elif bl["kind"] == "table":
            rows = [m for m in re.finditer(r"[^\n]+", md[bl["start"]:bl["end"]])]
            spans = [(bl["start"] + r.start(), bl["start"] + r.end()) for i, r in enumerate(rows)
                     if i > 0 and not re.fullmatch(r"[\s|:-]+", r.group())]
            kind = "row"
        else:
            continue
        for a, b in spans:
            out.append({"id": f"P{len(out) + 1:03d}", "kind": kind, "block": bl["id"], "start": a, "end": b,
                        "section": bl["section"], "text": md[a:b]})
    return out


def doc_version(md: str) -> str:
    return sha(md)[:16]


def numbered(md: str, focus: set[str] | None = None, sections: set[str] | None = None,
             only: set[str] | None = None) -> str:
    """The paper as Haiku sees it for passage selection: every passage prefixed with its id, headings and table
    headers kept, references left out. With `focus` (block ids), passages outside those blocks keep their text
    but lose their ids (read-only context); with `only` (passage ids), every other passage loses its id. With
    `sections`, only the blocks of those sections (and the title)."""
    ps = passages(md)
    by_block: dict[str, list[dict]] = {}
    for x in ps:
        by_block.setdefault(x["block"], []).append(x)
    lines = []
    for bl in blocks(md):
        if bl["kind"] in ("references", "notice"):
            continue
        if sections is not None and bl["kind"] != "title" and bl["section"] not in sections:
            continue
        if bl["kind"] in ("title", "heading"):
            lines.append(md[bl["start"]:bl["end"]])
            continue
        show = focus is None or bl["id"] in focus
        if bl["kind"] == "table":
            rows = md[bl["start"]:bl["end"]].splitlines()
            ids = {x["start"]: x["id"] for x in by_block.get(bl["id"], [])}
            pos, out = bl["start"], []
            for r in rows:
                pid = ids.get(pos)
                out.append(f"[{pid}] {r}" if pid and show and (only is None or pid in only) else r)
                pos += len(r) + 1
            lines.append("\n".join(out))
        else:
            lines.append(" ".join(f"[{x['id']}] {x['text']}" if show and (only is None or x["id"] in only) else x["text"]
                                  for x in by_block.get(bl["id"], [])))
    return "\n\n".join(lines)


def block_text(md: str, bl: dict) -> str:
    return md[bl["start"]:bl["end"]]


def splice(md: str, edits: dict[str, str]) -> tuple[str, set[str], callable]:
    """Replace whole blocks. Returns (new doc, ids of the new doc's blocks that changed, remap) where
    remap((start, end)) gives the span in the new doc for a span inside an unchanged block, else None."""
    bls = blocks(md)
    edits = {k: v for k, v in edits.items()
             if not any(b["id"] == k and md[b["start"]:b["end"]] == v.strip() for b in bls)}   # no-op edits
    pieces, pos, shift, moved = [], 0, 0, []
    for bl in bls:
        if bl["id"] not in edits:
            moved.append((bl["start"], bl["end"], shift))
            continue
        new = edits[bl["id"]].strip()
        pieces.append(md[pos:bl["start"]])
        pieces.append(new)
        pos = bl["end"]
        shift += len(new) - (bl["end"] - bl["start"])
    pieces.append(md[pos:])
    out = "".join(pieces)

    def remap(span):
        a, b = span
        for s, e, d in moved:
            if s <= a and b <= e:
                return a + d, b + d
        return None
    unchanged = {(s + d, e + d) for s, e, d in moved}
    changed = {bl["id"] for bl in blocks(out) if (bl["start"], bl["end"]) not in unchanged}
    return out, changed, remap


# ------------------------------------------------------------------ writing

def _paragraphs(md: str) -> list[str]:
    body = _split_refs(md)[0]
    return [p.strip() for p in re.split(r"\n\s*\n", body)
            if p.strip() and not p.lstrip().startswith(("#", "|", "[[", "**Table", "*Synthetic"))]


def _toks(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9.@-]*[a-z0-9]|[a-z0-9]", text.lower()) if w not in STOP and len(w) > 2}


def _sections(md: str) -> list[tuple[str, str]]:
    ms = list(HEAD.finditer(md))
    return [(m.group(1), md[m.start():ms[i + 1].start() if i + 1 < len(ms) else len(md)]) for i, m in enumerate(ms)]


def published_passages(cited_md: str, statements: list[str]) -> list[str]:
    """Complete paragraphs of an already-written paper that state the given propositions (word-overlap heuristic).
    If none matches well, the abstract and the concluding section (complete)."""
    paras = _paragraphs(cited_md)
    keep = set()
    for s in statements:
        st = _toks(s)
        if not st:
            continue
        scores = [len(st & _toks(p)) / len(st) for p in paras]
        best = max(scores, default=0)
        if best >= 0.4:
            keep |= {i for i, sc in enumerate(scores) if sc >= max(0.4, 0.8 * best)}
    if keep:
        return [paras[i] for i in sorted(keep)]
    secs = _sections(_split_refs(cited_md)[0])
    pick = [t for h, t in secs if h.lower().lstrip("0123456789. ").startswith("abstract")]
    pick += [t for h, t in secs if CONCLUDING.search(h)][-1:]
    return [t.strip() for t in pick]


def _finalize(md: str, brief: dict) -> str:
    """Tables in place of their placeholders, each as its own block (blank line before and after, so a table is
    never fused into a sentence); "Table T1" in the prose becomes "Table 1"; the notice is appended."""
    for t in brief["tables"]:
        md = re.sub(rf"[ \t]*\n*[ \t]*\[\[TABLE {t['id']}\]\][ \t]*\n*", lambda _m, t=t: "\n\n" + _table_block(t) + "\n\n", md)
    md = re.sub(r"\b(Tables?) T(\d+)\b", r"\1 \2", md)
    return md.rstrip() + "\n\n" + NOTICE + "\n"


def _to_template(md: str, brief: dict) -> str:
    """Inverse of _finalize: tables back to placeholders, notice removed."""
    for t in brief["tables"]:
        md = md.replace(_table_block(t), f"[[TABLE {t['id']}]]")
    return md.replace(NOTICE, "").rstrip() + "\n"


def _clean(reply: str) -> str:
    s = reply.strip()
    m = re.fullmatch(r"```(?:markdown|md)?\s*\n(.*?)\n```", s, re.S)
    return (m.group(1) if m else s).strip()


def _writer_inputs(brief: dict, written: dict) -> dict:
    cited = []
    for c in brief["cites"]:
        passages = published_passages(written[c["paper"]], [k["original"] for k in c["claims"]]) \
            if c["paper"] in written else []
        cited.append({**{k: c[k] for k in ("title", "year", "link_kind", "note", "claims")},
                      "published_passages": passages})
    view = {k: v for k, v in brief.items() if k != "cites"}
    return {"brief": view, "cited": cited}


def _cells(t: dict) -> list:
    return [ln.split("|")[2:] for ln in t["markdown"].splitlines()[2:]]


def presentation_only(old: dict, new: dict) -> bool:
    """True when two briefs differ only in how tables label things (entity names, captions, design wording):
    same knowledge, cites and paper, same table ids and identical cell values."""
    rest = ("tables", "entities", "designs")
    if {k: v for k, v in old.items() if k not in rest} != {k: v for k, v in new.items() if k not in rest}:
        return False
    if [(d["id"], d["kind"], d["tables"]) for d in old["designs"]] != [(d["id"], d["kind"], d["tables"]) for d in new["designs"]]:
        return False
    return [t["id"] for t in old["tables"]] == [t["id"] for t in new["tables"]] and \
        all(_cells(a) == _cells(b) for a, b in zip(old["tables"], new["tables"]))


def retable(md: str, old: dict, new: dict) -> str | None:
    """Replace each rendered table block of `old` by that of `new` (each must occur exactly once), else None."""
    for a, b in zip(old["tables"], new["tables"]):
        blk = _table_block(a)
        if md.count(blk) != 1:
            return None
        md = md.replace(blk, _table_block(b))
    return md


def generate_papers(briefs: dict, study: dict, cfg: Config, previous: dict | None = None) -> dict:
    """Write every paper, cited papers first; papers that do not depend on each other run in parallel.

    `previous` = {"briefs", "papers"} of an earlier run: a paper is reused (no call) when its brief is unchanged
    or changed only in table labels (`presentation_only`; Python re-renders the tables), every paper it cites was
    reused, and it still passes check_paper. Reuse is logged as an event."""
    done: dict[str, str] = {}
    todo = list(briefs)
    old_b, old_p = (previous or {}).get("briefs") or {}, (previous or {}).get("papers") or {}
    reused: set[str] = set()

    def write(pid: str) -> str:
        b = briefs[pid]
        ob = old_b.get(pid)
        if ob and pid in old_p and all(c["paper"] in reused for c in b["cites"] if c["paper"] in briefs):
            same = ob == b
            md = old_p[pid] if same else (retable(old_p[pid], ob, b) if presentation_only(ob, b) else None)
            if md is not None and not check_paper(md, b, study):
                reused.add(pid)
                cfg.event(f"papers.{pid}", "reused", reason="brief unchanged" if same else "table labels re-rendered")
                return md
        md = ask_text(cfg, f"papers.{pid}", "write_paper", lambda t: check_paper(t, b, study), clean=_clean,
                      options=b["options"], **_writer_inputs(b, done))
        return _finalize(md, b)

    while todo:
        ready = [p for p in todo if all(c["paper"] in done or c["paper"] not in briefs for c in briefs[p]["cites"])]
        ready = ready or todo[:1]
        with ThreadPoolExecutor(max(1, cfg.workers)) as ex:
            for pid, md in zip(ready, ex.map(write, ready)):
                done[pid] = md
        todo = [p for p in todo if p not in done]
    return {p: done[p] for p in briefs}


def _edit_fails(text: str, sentence: bool = False) -> list[str]:
    """Shape of one replacement. A paragraph must have text; a single sentence may come back empty (= remove it)."""
    if not isinstance(text, str) or not (text.strip() or sentence):
        return ["text must be a non-empty paragraph"]
    if re.search(r"^\s*(#|\|)", text, re.M) or "[[TABLE" in text or NOTICE in text:
        return ["a replacement is prose only: no headings, table rows, table placeholders or notice"]
    if sentence and "\n\n" in text.strip():
        return ["return one sentence (or two short ones), not several paragraphs"]
    return []


def repair_blocks(pid: str, md: str, brief: dict, targets: dict[str, list[str]], context: list[dict],
                  cfg: Config, study: dict | None, feedback: list[str] | None = None, tag: str = "") -> tuple[str, set[str], callable, list[dict]]:
    """Local paper repair (CONTRACT 4.5): Haiku rewrites only the target blocks (block id -> problems).
    Returns (new doc, changed block ids, remap, rejected edits). An edit is kept only if it is valid prose and
    does not add a check_paper failure; rejected edits are returned with their reasons."""
    bls = {b["id"]: b for b in blocks(md)}
    order = [b["id"] for b in blocks(md)]
    show = []
    for bid, probs in targets.items():
        i = order.index(bid)
        near = [order[j] for j in (i - 1, i + 1) if 0 <= j < len(order) and bls[order[j]]["kind"] == "text"]
        show.append({"id": bid, "section": bls[bid]["section"], "text": block_text(md, bls[bid]), "problems": probs,
                     "before": block_text(md, bls[near[0]]) if near and order.index(near[0]) < i else None,
                     "after": block_text(md, bls[near[-1]]) if near and order.index(near[-1]) > i else None})
    good, bad = ask_items(cfg, f"papers.repair.{pid}{tag}", "repair_passages", "blocks",
                          lambda it: _edit_fails(it.get("text")), ident=lambda it: it.get("id"),
                          expected=list(targets), paper_title=brief["paper"]["title"], blocks=show,
                          knowledge=context, feedback=feedback or [], options=brief["options"])
    rejected = [{"id": b["id"], "fails": b["fails"]} for b in bad]
    base = set(check_paper(md, brief, study))
    edits = {}
    for it in good:
        trial = splice(md, {**edits, it["id"]: it["text"]})[0]
        new = set(check_paper(trial, brief, study)) - base
        if new:
            rejected.append({"id": it["id"], "fails": sorted(new)})
        else:
            edits[it["id"]] = it["text"]
    new_md, changed, remap = splice(md, edits)
    return new_md, changed, remap, rejected


def _apply_sentences(md: str, ps: dict[str, dict], edits: dict[str, str]) -> tuple[str, dict[str, tuple[int, int]]]:
    """Replace sentences by their new text ("" removes the sentence and the space after it). Returns the new document
    and {passage id: span of the new text in it} (an empty span for a removed sentence)."""
    out, pos, spans = "", 0, {}
    for k in sorted(edits, key=lambda k: ps[k]["start"]):
        out += md[pos:ps[k]["start"]]
        pos = ps[k]["end"]
        if not edits[k]:
            while pos < len(md) and md[pos] == " ":
                pos += 1
            if pos >= len(md) or md[pos] == "\n":
                out = out.rstrip(" ")
        spans[k] = (len(out), len(out) + len(edits[k]))
        out += edits[k]
    return out + md[pos:], spans


def repair_sentences(pid: str, md: str, brief: dict, targets: dict[str, list[str]], context: list[dict], cfg: Config,
                     study: dict | None, tag: str = "") -> tuple[str, dict[str, tuple[int, int]], list[dict]]:
    """Sentence-level correction (CONTRACT 5): Haiku rewrites only the target sentences (passage id -> problems),
    through the same prompt as the paragraph repair; each sentence is shown with the sentence before and after it.
    Everything else in the document stays byte for byte. Returns (new doc, {passage id: span of the corrected text},
    rejected edits). An edit is kept only if it is prose, changes the sentence and adds no check_paper failure."""
    ps = {x["id"]: x for x in passages(md)}
    order = list(ps)
    show = []
    for k, probs in targets.items():
        near = [ps[order[j]] for j in (order.index(k) - 1, order.index(k) + 1) if 0 <= j < len(order)
                and ps[order[j]]["block"] == ps[k]["block"]]
        show.append({"id": k, "section": ps[k]["section"], "text": ps[k]["text"], "problems": probs,
                     "before": next((x["text"] for x in near if x["start"] < ps[k]["start"]), None),
                     "after": next((x["text"] for x in near if x["start"] > ps[k]["start"]), None)})
    good, bad = ask_items(cfg, f"papers.correct.{pid}{tag}", "repair_passages", "blocks",
                          lambda it: _edit_fails(it.get("text"), sentence=True), ident=lambda it: it.get("id"),
                          expected=list(targets), paper_title=brief["paper"]["title"], blocks=show, knowledge=context,
                          feedback=["Every block here is ONE sentence. Return the corrected sentence only."],
                          options=brief["options"])
    rejected = [{"id": b["id"], "fails": b["fails"]} for b in bad]
    base = set(check_paper(md, brief, study))
    edits: dict[str, str] = {}
    for it in good:
        text = " ".join(it["text"].split())
        if text == " ".join(ps[it["id"]]["text"].split()):
            rejected.append({"id": it["id"], "fails": ["the sentence came back unchanged"]})
        elif new := set(check_paper(_apply_sentences(md, ps, {**edits, it["id"]: text})[0], brief, study)) - base:
            rejected.append({"id": it["id"], "fails": sorted(new)})
        else:
            edits[it["id"]] = text
    return (*_apply_sentences(md, ps, edits), rejected)

