"""Stage 3: a private ledger built from the final Markdown, its code checks, and two blind verification calls.

Rows: `statement` (a marked item's span), `cell` (one table cell read back from the paper), `citation` (one
in-text citation and the paper it resolves to). Links: statements to the cells they rest on, restatements to their
source statements and cells, admissions to the explanation they concern."""
from __future__ import annotations

import json
import re

from paperfactory.idea.draft import CITE, NUM, item_text, plain
from paperfactory.idea.world import cells


def read_display(md: str, label: str) -> tuple[list[str], list[list[str]], int] | None:
    i = md.find(f"**{label}.**")
    if i < 0:
        return None
    lines, pos, table = md[i:].split("\n"), i, []
    for ln in lines:
        if ln.startswith("|"):
            table.append((pos, ln))
        elif table:
            break
        pos += len(ln) + 1
    if len(table) < 3:
        return None
    split = [[c.strip() for c in ln.strip().strip("|").split("|")] for _, ln in table]
    return split[0], split[2:], table[2][0]


def display_block(md: str, label: str) -> str:
    i = md.find(f"**{label}.**")
    if i < 0:
        return ""
    j = md.find("\n\n|", i)
    k = md.find("\n\n", j + 3) if j >= 0 else -1
    return md[i:k if k >= 0 else len(md)].strip()


def build(world: dict, mds: dict[str, str], spans: list[dict], secs: list[dict], jobs: list[dict]) -> tuple[list[dict], list[dict]]:
    rows: list[dict] = []
    flags: list[dict] = []

    def add(r: dict) -> dict:
        r["id"] = f"L{len(rows) + 1:03d}"
        rows.append(r)
        return r
    role = {(x["item"], x["paper"], x["section"]): x["role"] for x in world["placements"]}

    # cells, read back from the final paper and compared with world.json
    cell_id: dict[tuple, str] = {}
    for a in world["artifacts"]:
        md = mds[a["paper"]]
        head, want = cells(a, world["metric"])
        got = read_display(md, a["label"])
        sec = next(x["section"] for x in world["placements"] if x["item"] == a["id"])
        if got is None:
            flags.append({"kind": "display_missing", "paper": a["paper"], "section": sec, "item": a["id"],
                          "detail": f"{a['label']} not found"})
            continue
        ghead, grows, pos = got
        if ghead != head:
            flags.append({"kind": "display_header", "paper": a["paper"], "section": sec, "item": a["id"],
                          "detail": f"{a['label']} header differs"})
        gmap = {r[0]: r[1:] for r in grows}
        for rlab, vals in want:
            for col, text in zip(head[1:], vals):
                g, k = gmap.get(rlab) or [], head[1:].index(col)
                pub = g[k] if k < len(g) else None
                if pub != text:
                    flags.append({"kind": "value_mismatch", "paper": a["paper"], "section": sec, "item": a["id"],
                                  "detail": f"{a['label']} [{rlab}][{col}]: published {pub!r}, world {text!r}"})
                r = add({"type": "cell", "item": a["id"], "paper": a["paper"], "label": a["label"], "row": rlab,
                         "col": col, "text": pub, "world": text, "offset": pos})
                cell_id[(a["id"], rlab, col)] = r["id"]

    # statements
    first: dict[str, list[str]] = {}
    for s in spans:
        md = mds[s["paper"]]
        r = add({"type": "statement", "item": s["item"], "paper": s["paper"], "section": s["section"],
                 "role": role.get((s["item"], s["paper"], s["section"]), "unplanned"),
                 "span": [s["start"], s["end"]], "text": md[s["start"]:s["end"]]})
        if r["role"] == "unplanned":
            flags.append({"kind": "unplanned_statement", "paper": s["paper"], "section": s["section"],
                          "item": s["item"], "detail": "marked outside its planned sections"})
        if r["role"] in ("primary", "restate", "admission"):
            first.setdefault(s["item"], []).append(r["id"])
    for x in world["placements"]:
        if x["role"] == "display":
            continue
        if not any(r["type"] == "statement" and r["item"] == x["item"] and r["paper"] == x["paper"]
                   and r["section"] == x["section"] for r in rows):
            flags.append({"kind": "missing_placement", "paper": x["paper"], "section": x["section"], "item": x["item"],
                          "detail": f"{x['role']} placement not found"})

    # links
    def ev_cells(item: dict) -> list[str]:
        out = []
        for e in item.get("evidence") or []:
            a = next(a for a in world["artifacts"] if a["id"] == e["artifact"])
            out += [cell_id[k] for k in [(a["id"], e["row"], e["col"])] if k in cell_id]
        return out
    for r in rows:
        if r["type"] != "statement":
            continue
        x = item_text(world, r["item"])
        if r["item"].startswith(("C", "G")):
            r["rests_on"] = ev_cells(x)
            if r["item"] == "G1":
                r["summary_of"] = first.get(x["of"], [])
        elif r["item"].startswith("R"):
            src = item_text(world, x["source"])
            r["source"] = first.get(src["id"], [])
            r["source_cells"] = ev_cells(src)
        elif r["item"].startswith("U"):
            r["about"] = first.get(x["of"], [])

    # citations
    for p in world["papers"]:
        md = mds[p["id"]]
        refs = {q["cite"]: q["id"] for q in world["papers"] if q["year"] < p["year"]}
        refs |= {b["cite"]: f"background:{i}" for i, b in enumerate(world["background"])}
        reflist = md[md.find("## References"):]
        for m in CITE.finditer(md[:md.find("## References")]):
            sec = next((s["section"] for s in secs if s["paper"] == p["id"] and s["start"] <= m.start() < s["end"]), None)
            to = refs.get(m.group(0))
            surname, year = re.match(r"\(([A-Z][\w-]+).*?(\d{4})\)", m.group(0)).groups()
            listed = bool(re.search(rf"^- [^\n]*{re.escape(surname)}[^\n]*\. {year}\.", reflist, re.M))
            add({"type": "citation", "paper": p["id"], "section": sec, "text": m.group(0), "span": [m.start(), m.end()],
                 "resolves_to": to if listed else None})
            if not (to and listed):
                flags.append({"kind": "citation_unresolved", "paper": p["id"], "section": sec, "item": None,
                              "detail": f"{m.group(0)} does not resolve to an entry of the reference list"})

    # numbers in prose
    allowed = {(j["paper"], j["section"]["h"]): set(j["allowed"]) for j in jobs}
    for s in secs:
        prose = plain(world, mds[s["paper"]][s["start"]:s["end"]])
        prose = re.sub(r"^## .*$", "", prose, flags=re.M)
        for x in NUM.findall(prose):
            if x not in allowed.get((s["paper"], s["section"]), set()):
                flags.append({"kind": "unexpected_number", "paper": s["paper"], "section": s["section"], "item": None,
                              "detail": f"number {x} is not a published value of this paper"})
    return rows, flags


# ---------- blind verification ----------

VERIFY_V2 = """Task: check which statements a research paper makes.

For each statement below, find the sentence of the paper that makes it (the same meaning, perhaps in other words).
Output one JSON list, nothing else; one object per statement, in the given order:
{{"id": statement id, "stated": "yes" | "partly" | "no", "quote": the exact sentence copied from the paper, or null}}
"partly" means the paper makes the statement but adds, drops or changes its condition. Copy the quote character
by character.

Statements:
{items}

Paper:
{paper}
"""

FIDELITY_V1 = """Task: decide whether a later paper reports an earlier paper's result accurately.

Later paper's sentence: {later}

Earlier paper's own statement: {stmt}

Earlier paper's table:
{table}

Output one JSON object, nothing else: {{"agrees": "yes" | "no" | "unclear", "reason": one sentence, "quote": the
words or table cell of the earlier paper your decision rests on}}
"yes" means the later sentence matches what the earlier paper shows, including any number.
"""


def blind(ask, world: dict, mds: dict[str, str], rows: list[dict]) -> tuple[dict, list[dict]]:
    out: dict = {"verify": {}, "fidelity": {}}
    flags: list[dict] = []
    for p in world["papers"]:
        ids = list(dict.fromkeys(r["item"] for r in rows if r["type"] == "statement" and r["paper"] == p["id"]))
        if not ids:
            continue
        reply = ask(VERIFY_V2.format(items="\n".join(f"- {i}: {item_text(world, i)['text']}" for i in ids),
                                     paper=mds[p["id"]]))
        m = re.search(r"\[.*\]", reply, re.S)
        try:
            got = json.loads(m.group(0)) if m else []
        except ValueError:
            got = []
        norm = re.sub(r"\s+", " ", mds[p["id"]])
        for g in got:
            q = re.sub(r"\s+", " ", g.get("quote") or "").strip()
            g["quote_found"] = bool(q) and q in norm
            spans = [r for r in rows if r["type"] == "statement" and r["item"] == g.get("id") and r["paper"] == p["id"]]
            g["in_span"] = any(re.sub(r"\s+", " ", r["text"]).strip() in q or q in re.sub(r"\s+", " ", r["text"])
                               for r in spans) if q else False
            if g.get("stated") != "yes":
                sec = next((r["section"] for r in spans if r["role"] in ("primary", "restate", "admission")),
                           spans[0]["section"] if spans else None)
                flags.append({"kind": "blind_not_stated", "paper": p["id"], "section": sec, "item": g.get("id"),
                              "detail": f"verifier says {g.get('stated')}"})
        out["verify"][p["id"]] = got
    for r in world["restatements"]:
        later = next((x for x in rows if x["type"] == "statement" and x["item"] == r["id"]), None)
        src = item_text(world, r["source"])
        srow = next((x for x in rows if x["type"] == "statement" and x["item"] == src["id"]
                     and x["role"] == "primary"), None)
        main = next(a for a in world["artifacts"] if a["paper"] == src["paper"] and a["kind"] == "main")
        if not later or not srow:
            continue
        o = ask(FIDELITY_V1.format(later=later["text"], stmt=srow["text"], table=display_block(mds[src["paper"]], main["label"])))
        m = re.search(r"\{.*\}", o, re.S)
        try:
            g = json.loads(m.group(0)) if m else {}
        except ValueError:
            g = {}
        want = "yes" if r["faithful"] else "no"
        g["expected"] = want
        out["fidelity"][r["id"]] = g
        if g.get("agrees") != want:
            flags.append({"kind": "fidelity_unexpected" if r["faithful"] else "misquote_not_detected",
                          "paper": r["paper"], "section": later["section"], "item": r["id"],
                          "detail": f"verifier says agrees={g.get('agrees')}, intended {want}"})
    return out, flags
