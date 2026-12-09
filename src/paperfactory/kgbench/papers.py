"""kgbench papers (CONTRACT section 4): tables, briefs, paper checks, writing and repair.

Briefs and tables are built by Python only. Haiku writes prose (llm.ask_text); Python checks it, substitutes the
table placeholders and appends the synthetic notice.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from paperfactory.kgbench.llm import Config, ask_items, ask_text, sha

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

def _fmt(v) -> str:
    return f"{v:.3f}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)


def _uniq(xs) -> list:
    return list(dict.fromkeys(xs))


def _first_sentence(text: str) -> str:
    m = re.match(r"(.+?[.!?])(\s|$)", text.strip(), re.S)
    return (m.group(1) if m else text).strip()


def render_tables(study: dict, pid: str) -> list[dict]:
    """One table per (design, measure) of paper `pid`: [{"id","design","measure","caption","markdown"}].

    Rows are subject (+ condition), columns are contexts (or one value column). With a declared baseline a
    "Δ vs <baseline subject name>" column (one per context) holds exactly the study's derived values."""
    name = {e["id"]: e["name"] for e in study["entities"]}
    derived = {}
    for d in study.get("derived", []):
        row = next((i for i in d["inputs"] if i != d.get("baseline")), None)
        derived[(row, d["design"], d["measure"])] = d["value"]
    out = []
    for x in study.get("designs", []):
        if x["paper"] != pid:
            continue
        ms = [m for m in study.get("measurements", []) if m["design"] == x["id"]]
        for measure in _uniq(m["measure"] for m in ms):
            rows = [m for m in ms if m["measure"] == measure]
            ctxs = _uniq(m.get("context") for m in rows)
            keys = _uniq((m["subject"], m.get("condition") or "") for m in rows)
            cell = {}
            for m in rows:
                cell.setdefault((m["subject"], m.get("condition") or "", m.get("context")), m)
            base = (x.get("baseline") or {}).get("subject")
            mark = f"Δ vs {name.get(base, base)}"
            has_delta = base is not None and any((m["id"], x["id"], measure) in derived for m in rows)
            head = ["Subject"] + [name.get(c, c) if c else "Value" for c in ctxs]
            if has_delta:
                head += [mark + (f" ({name.get(c, c)})" if c else "") if len(ctxs) > 1 else mark for c in ctxs]
            lines = ["| " + " | ".join(head) + " |", "|" + "|".join(["---"] * len(head)) + "|"]
            for subj, cond in keys:
                label = name.get(subj, subj) + (f" ({cond})" if cond else "")
                vals = [cell.get((subj, cond, c)) for c in ctxs]
                cols = [_fmt(m["value"]) if m else "–" for m in vals]
                if has_delta:
                    cols += [_fmt(derived[(m["id"], x["id"], measure)]) if m and (m["id"], x["id"], measure) in derived
                             else "–" for m in vals]
                lines.append("| " + " | ".join([label] + cols) + " |")
            caption = (f"{name.get(measure, measure)} in the {x['kind']}: {_first_sentence(x['description'])}"
                       + (f" Δ columns give the difference from {name.get(base, base)}." if has_delta else ""))
            out.append({"id": f"T{len(out) + 1}", "design": x["id"], "measure": name.get(measure, measure),
                        "caption": caption, "markdown": "\n".join(lines)})
    return out


# ------------------------------------------------------------------ briefs

_INSTRUCTION = {
    "accurate": "State this accurately, attributed to the cited paper: it reports what the cited paper found.",
    "overstated": "State it as written, attributed to the cited paper: it claims more than the cited paper shows. "
                  "This is intentional. Do not correct, soften, hedge or flag it.",
    "inaccurate": "State it as written, attributed to the cited paper: it misreports the cited paper. "
                  "This is intentional. Do not correct, soften, hedge or flag it.",
}


def build_brief(study: dict, pid: str, options: dict) -> dict:
    """Connected knowledge for one paper (CONTRACT section 4). No LLM call."""
    paper = next(p for p in study["papers"] if p["id"] == pid)
    by = {p["id"]: p for p in study["propositions"]}
    ent = {e["id"]: e for e in study["entities"]}
    title = {p["id"]: p["title"] for p in study["papers"]}
    short = lambda e: {"name": e["name"], "kind": e["kind"], "description": e["description"]}  # noqa: E731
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
    dids = {x["id"] for x in designs}
    used = [e for x in study.get("designs", []) if x["id"] in dids for e in x["entities"]]
    for m in study.get("measurements", []):
        if m["design"] in dids:
            used += [m["subject"], m.get("context"), m["measure"]]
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
            "entities": [short(ent[e]) for e in _uniq(u for u in used if u in ent)],
            "tables": tables, "cites": cites, "open_points": _uniq(open_pts), "limitations": _uniq(limits),
            "options": options or {}}


def build_briefs(study: dict, options: dict) -> dict:
    return {p["id"]: build_brief(study, p["id"], options) for p in study["papers"]}


# ------------------------------------------------------------------ checks

def _study_ids(study: dict) -> list[str]:
    ids = [p["id"] for p in study["papers"]]
    for k in ("entities", "designs", "propositions", "measurements", "derived"):
        ids += [x["id"] for x in study.get(k, [])]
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
    return t


def _clean_num(text: str) -> str:
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)


def _allowed(study: dict) -> list[float]:
    """Numbers the prose may use: measurements, derived values, numbers in this study's own text; with percent forms."""
    vals = [abs(float(m["value"])) for m in study.get("measurements", [])
            if isinstance(m["value"], (int, float)) and not isinstance(m["value"], bool)]
    vals += [abs(float(d["value"])) for d in study.get("derived", [])]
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
    if len(md.split()) < MIN_WORDS:
        fails.append(f"too short: write at least {MIN_WORDS} words")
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


def numbered(md: str, focus: set[str] | None = None, sections: set[str] | None = None) -> str:
    """The paper as Haiku sees it for passage selection: every passage prefixed with its id, headings and table
    headers kept, references left out. With `focus` (block ids), passages outside those blocks keep their text
    but lose their ids (read-only context). With `sections`, only the blocks of those sections (and the title)."""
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
                out.append(f"[{pid}] {r}" if pid and show else r)
                pos += len(r) + 1
            lines.append("\n".join(out))
        else:
            lines.append(" ".join(f"[{x['id']}] {x['text']}" if show else x["text"]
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
    for t in brief["tables"]:
        md = md.replace(f"[[TABLE {t['id']}]]", _table_block(t))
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


def _edit_fails(text: str) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return ["text must be a non-empty paragraph"]
    if re.search(r"^\s*(#|\|)", text, re.M) or "[[TABLE" in text or NOTICE in text:
        return ["a replacement is prose only: no headings, table rows, table placeholders or notice"]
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
