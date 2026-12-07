"""Code fills the paper: tables, numbers and citations go in, markers come out, and every planted fact's exact
character positions in the final Markdown are recorded (Python string indices, end exclusive).

`fill(...)` walks each section's marked text once, in reading order, and writes the final text while it records:
- a sentence span per fact marker (the filled text between ⟦R3⟧ and ⟦/R3⟧),
- a table span per table row that holds facts (the whole Markdown row, from the first | to the last |),
- a number entry per filled slot ({R3} -> its printed value), in prose and in table cells,
- each section's own text range, each table's range, and the references cited, numbered by first appearance.

`positions(paper, marked)` re-derives every sentence span's text with a separate, simple replacement and checks
text[start:end] against it, and every number entry against the fact's printed value."""
from __future__ import annotations

import re
from typing import Any

from paperfactory import ir, tables as tables_
from paperfactory.checks import CITE, CLOSE, OPEN, SLOT, TABTOK, problem

TOKEN = re.compile("|".join(f"(?P<{n}>{rx.pattern})" for n, rx in
                            (("open", OPEN), ("close", CLOSE), ("slot", SLOT), ("cite", CITE), ("tab", TABTOK))))


def ref_line(rid: str, world: dict[str, Any], pool: dict[str, dict[str, Any]]) -> str:
    if rid in world["papers"]:
        p = world["papers"][rid]
        return f"{', '.join(p['authors']).rstrip('.')}. {p['title']}. {p['venue']}, {p['year']}."
    r = pool[rid]
    au = r["authors"] if isinstance(r["authors"], str) else ", ".join(r["authors"])
    venue = re.sub(r"\s+([,.;:])", r"\1", str(r["venue"])).strip().rstrip(",")
    return f"{au.rstrip('.')}. {r['title'].rstrip('.')}. {venue}, {r['year']}."


def heading(i: int, title: str, kind: str) -> str:
    if kind == "abstract" or re.match(r"\d", title):
        return title
    return f"{i} {title}"


FIELD = {None: "value", ".sd": "spread", ".diff": "difference", ".p": "p"}


def fill(plan: dict[str, Any], world: dict[str, Any], specs: dict[str, dict[str, Any]],
         bodies: dict[str, str], pool: dict[str, dict[str, Any]], extra_slots: dict[str, str] | None = None
         ) -> dict[str, Any]:
    """extra_slots: slots code adds beside the world's (a relative fact's difference, `R5.diff`)."""
    paper = world["papers"][plan["paper"]]
    slot_text = {**ir.slots(world), **(extra_slots or {})}
    tnum = {}
    for s in plan["sections"]:
        for t in s.get("tables", []):
            tnum.setdefault(t, len(tnum) + 1)
    out: list[str] = []
    pos = 0

    def emit(s: str) -> None:
        nonlocal pos
        out.append(s)
        pos += len(s)

    spans, numbers, paragraphs, tpos = [], [], [], []
    cite_no: dict[str, int] = {}
    emit(f"# {paper['title']}\n\n{', '.join(paper['authors'])} · {paper['venue']} {paper['year']}\n\n")
    i = 0
    for s in plan["sections"]:
        if s["kind"] != "abstract":
            i += 1
        emit(f"## {heading(i, s['title'], s['kind'])}\n\n")
        body = bodies[s["name"]].strip()
        start = pos
        open_at: dict[str, int] = {}
        k = 0
        for m in TOKEN.finditer(body):
            emit(body[k:m.start()])
            k = m.end()
            if m.group("open"):
                open_at[OPEN.fullmatch(m.group()).group(1)] = pos
            elif m.group("close"):
                fid = CLOSE.fullmatch(m.group()).group(1)
                spans.append({"kind": "fact", "id": fid, "part": None, "form": "sentence", "section": s["name"],
                              "paragraph": s["name"], "level": "explicit", "questions": [],
                              "start": open_at.pop(fid), "end": pos})
            elif m.group("slot"):
                sm = SLOT.fullmatch(m.group())
                key = sm.group(1) + (sm.group(2) or "")
                txt = slot_text[key]
                numbers.append({"placeholder": key, "fact": sm.group(1), "field": FIELD[sm.group(2)],
                                "section": s["name"], "paragraph": s["name"], "start": pos, "end": pos + len(txt)})
                emit(txt)
            elif m.group("cite"):
                ids = [x.strip() for x in CITE.fullmatch(m.group()).group(1).split(",")]
                for rid in ids:
                    cite_no.setdefault(rid, len(cite_no) + 1)
                emit("[" + ", ".join(str(cite_no[r]) for r in ids) + "]")
            elif m.group("tab"):
                tid = TABTOK.fullmatch(m.group()).group(1)
                spec = specs[tid]
                block = tables_.render(spec, world, tnum[tid])
                t0 = pos
                lines = block.split("\n")
                body_rows = tables_.rows(spec, world)
                first_body = len(lines) - len(body_rows)
                facts = ir.facts_by_id(world)
                for li, line in enumerate(lines):
                    if li >= first_body:
                        row_txt, row_facts, cells = body_rows[li - first_body]
                        assert row_txt == line
                        for fid in dict.fromkeys(row_facts):
                            spans.append({"kind": "fact", "id": fid, "part": None, "form": "table", "table": tid,
                                          "section": s["name"], "paragraph": s["name"], "level": "explicit",
                                          "questions": [], "start": pos, "end": pos + len(line)})
                        off = 2
                        for cell, c in zip(cells, spec["rows"][li - first_body]):
                            if "fact" in c:
                                keys = ([c["fact"]] if c["field"] != "spread" else []) + \
                                    ([c["fact"] + ".sd"] if c["field"] in ("spread", "value_sd") and
                                     facts[c["fact"]].get("spread") else [])
                                at = 0
                                for key in keys:
                                    txt = slot_text[key]
                                    at = cell.find(txt, at)
                                    numbers.append({"placeholder": key, "fact": c["fact"],
                                                    "field": "spread" if key.endswith(".sd") else "value",
                                                    "section": s["name"], "paragraph": s["name"], "table": tid,
                                                    "start": pos + off + at, "end": pos + off + at + len(txt)})
                                    at += len(txt)
                            off += len(cell) + 3
                    emit(line + ("\n" if li < len(lines) - 1 else ""))
                tpos.append({"id": tid, "number": tnum[tid], "start": t0, "end": pos})
        emit(body[k:])
        paragraphs.append({"id": s["name"], "section": s["name"], "attempt": 1, "start": start, "end": pos})
        emit("\n\n")
    refs = []
    if cite_no:
        emit("## References\n\n")
        for rid, n in sorted(cite_no.items(), key=lambda x: x[1]):
            line = f"[{n}] {ref_line(rid, world, pool)}"
            entry = {"number": n, "ref": rid, "text": line}
            if rid in world["papers"]:
                entry["paper"] = rid
            refs.append(entry)
            emit(line + "\n\n")
    text = "".join(out).rstrip() + "\n"
    return {"text": text, "spans": spans, "numbers": numbers, "paragraphs": paragraphs, "tables": tpos,
            "references": refs, "table_numbers": tnum}


def _plain_fill(marked: str, slot_text: dict[str, str], cite_no: dict[str, int]) -> str:
    t = SLOT.sub(lambda m: slot_text[m.group(1) + (m.group(2) or "")], marked)
    t = CITE.sub(lambda m: "[" + ", ".join(str(cite_no[x.strip()]) for x in m.group(1).split(",")) + "]", t)
    return re.sub(r"⟦/?[A-Z][A-Za-z0-9-]*⟧", "", t)


def positions(filled: dict[str, Any], bodies: dict[str, str], world: dict[str, Any], where: str,
              extra_slots: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Every recorded position re-checked against a separate fill of the marked text."""
    text = filled["text"]
    slot_text = {**ir.slots(world), **(extra_slots or {})}
    cite_no = {r["ref"]: r["number"] for r in filled["references"]}
    out = []
    by_sec: dict[str, list[str]] = {}
    for sec, body in bodies.items():
        by_sec[sec] = [_plain_fill(m.group(2), slot_text, cite_no)
                       for m in re.finditer(r"⟦([A-Z][A-Za-z0-9-]*)⟧(.*?)⟦/\1⟧", body, re.S)]
    seen: dict[str, int] = {}
    for sp in filled["spans"]:
        got = text[sp["start"]:sp["end"]]
        if sp["form"] == "sentence":
            k = seen.get(sp["section"], 0)
            seen[sp["section"]] = k + 1
            want = by_sec[sp["section"]][k] if k < len(by_sec[sp["section"]]) else None
            if got != want:
                out.append(problem("positions", where, f"span {sp['id']} in {sp['section']} reads {got[:60]!r}, the "
                                   f"marked text gives {str(want)[:60]!r}"))
        elif not (got.startswith("|") and got.endswith("|") and "\n" not in got):
            out.append(problem("positions", where, f"table span {sp['id']} is not one Markdown row: {got[:60]!r}"))
    for n in filled["numbers"]:
        if text[n["start"]:n["end"]] != slot_text[n["placeholder"]]:
            out.append(problem("positions", where, f"number {n['placeholder']} at {n['start']} reads "
                               f"{text[n['start']:n['end']]!r}, not {slot_text[n['placeholder']]!r}"))
    return out
