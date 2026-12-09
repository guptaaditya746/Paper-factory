"""Stage 2: Haiku writes each section around the items world.json places there; code renders the displays from
world.json and assembles the papers, keeping the character span of every marked statement."""
from __future__ import annotations

import re

from paperfactory.idea.world import cells

MARK = re.compile(r"⟦([CGRU]\d+)⟧(.*?)⟦/\1⟧", re.S)
NUM = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")
CITE = re.compile(r"\([A-Z][\w-]+(?: and [A-Z][\w-]+| et al\.), \d{4}\)")
SUMMARY = ("abstract", "conclusion")


def item_text(world: dict, iid: str) -> dict:
    for k in ("claims", "restatements", "admissions"):
        for x in world.get(k, []):
            if x["id"] == iid:
                return x
    raise KeyError(iid)


def render(world: dict, a: dict) -> str:
    head, rows = cells(a, world["metric"])
    out = f"**{a['label']}.** {a['caption']}\n\n"
    if a["kind"] == "example":
        out += f"> Query: “{a['query']}”\n>\n> Relevant document: “{a['document']}”\n>\n> Why it is relevant: {a['why']}\n\n"
    out += "| " + " | ".join(head) + " |\n|" + "---|" * len(head) + "\n"
    out += "".join("| " + " | ".join([r] + v) + " |\n" for r, v in rows)
    return out.rstrip()


def numbers_of(world: dict, pid: str) -> set[str]:
    """Every number printed in the paper's displays: the numbers its prose may repeat."""
    out: set[str] = set()
    for a in world["artifacts"]:
        if a["paper"] == pid:
            out |= set(NUM.findall(render(world, a)))
    return out


def plain(world: dict, body: str) -> str:
    """Prose without marks, citations, display labels and the metric name: what number checks look at."""
    t = MARK.sub(lambda m: m.group(2), body)
    t = CITE.sub("", t)
    t = re.sub(r"\b(?:Table|Example|Section) \d+", "", t)
    return t.replace(world["metric"], "")


WRITE_V2 = """Task: write one section of a made-up research paper, as plain prose.

Paper: "{title}" ({ptype} paper, {field}). {proposes}
Systems: {systems}
Test collections: {collections}
Section: "{heading}" (kind: {kind}). Length: about {words} words.

Statements this section must make, each exactly once, inside its marks, in your own words. Keep each statement's
meaning and scope: add no condition it lacks and drop none it has.
{own}
Statements about earlier papers to make with their citation, inside their marks. Keep any number exactly:
{cited}
Displays printed right after this section (refer to each by its label at least once):
{displays}
Numbers you may use: {numbers}
Works you may cite (use the citation exactly as written, only these):
{cites}

Rules:
- Wrap the sentence that makes each statement in its marks: ⟦C4⟧Medex retrieves better answers than BM25.⟦/C4⟧
- Write for a reader of the field: concrete, specific, no filler. No heading, no lists, no tables, no section numbers.
- Do not report any result that is not in the statements or the displays.
- Write only the section text: no notes or comments about these instructions.

Example of marked sentences with a number and a citation:
⟦C2⟧On Askmed, Medex reaches 0.512 against 0.431 for BM25, a clear gain for short questions.⟦/C2⟧ Earlier work
reported a similar pattern: ⟦R1⟧dense models outperformed term matching on short queries (Okafor et al., 2020)⟦/R1⟧.
"""

REPAIR_V2 = """The section you wrote failed these checks:
{fails}

Rewrite the whole section so that every check passes. Keep everything else. Return only the section text.

Your section:
{body}
"""


def cites_for(world: dict, p: dict) -> list[tuple[str, str]]:
    out = [(q["cite"], q["title"]) for q in world["papers"] if q["year"] < p["year"]]
    return out + [(b["cite"], b["topic"]) for b in world["background"]]


def jobs(world: dict) -> list[dict]:
    """One job per section: the items to state, the displays that follow, the numbers allowed."""
    out = []
    for p in world["papers"]:
        nums = numbers_of(world, p["id"])
        for i, s in enumerate(p["sections"]):
            here = [x for x in world["placements"] if x["paper"] == p["id"] and x["section"] == s["h"]]
            items = [x["item"] for x in here if x["role"] != "display"]
            disp = [a for a in world["artifacts"] if a["id"] in {x["item"] for x in here if x["role"] == "display"}]
            extra = {f"{r['number']['stated']:.3f}" for r in world["restatements"] if r["id"] in items and r["number"]}
            allowed = extra if s["kind"] in SUMMARY or s["kind"] == "intro" else nums | extra
            out.append({"paper": p["id"], "index": i, "section": s, "items": items, "displays": [a["id"] for a in disp],
                        "allowed": sorted(allowed)})
    return out


def prompt(world: dict, job: dict) -> str:
    p = next(q for q in world["papers"] if q["id"] == job["paper"])
    sysd = {s["name"]: s for s in world["systems"]}
    cold = {c["name"]: c for c in world["collections"]}
    arts = {a["id"]: a for a in world["artifacts"]}
    pcite = {q["id"]: q["cite"] for q in world["papers"]}
    own, cited = [], []
    for iid in job["items"]:
        x = item_text(world, iid)
        if iid.startswith("R"):
            src = item_text(world, x["source"])
            cited.append(f"- {iid}: {x['text']} — cite {pcite[src['paper']]}")
        else:
            hint = ""
            if x.get("evidence") and iid.startswith("C") and job["section"]["kind"] not in SUMMARY:
                lab = {arts[e["artifact"]]["label"] for e in x["evidence"] if e["artifact"] in job["displays"]}
                hint = f" (shown in {', '.join(sorted(lab))})" if lab else ""
            if iid == "G1":
                hint = " (state it as generally as written)"
            own.append(f"- {iid}: {x['text']}{hint}")
    s = job["section"]
    return WRITE_V2.format(
        title=p["title"], ptype=p["type"], field=world["field"],
        proposes=f"It introduces {p['proposes']}." if p.get("proposes") else "It compares existing systems.",
        systems="; ".join(f"{n} ({sysd[n]['family']}: {sysd[n]['desc']})" for n in p["evaluates"]),
        collections="; ".join(f"{c} ({cold[c]['desc']})" for c in p["on"]),
        heading=s["h"], kind=s["kind"], words=s["words"], own="\n".join(own) or "- none (write context only)",
        cited="\n".join(cited) or "- none",
        displays="\n\n".join(render(world, arts[a]) for a in job["displays"]) or "none: do not refer to tables",
        numbers=", ".join(job["allowed"]) if job["allowed"] else "none: write this section without any digits",
        cites="\n".join(f"- {c} — {t}" for c, t in cites_for(world, p)))


def problems(world: dict, job: dict, body: str) -> list[str]:
    bad = []
    marks = [m.group(1) for m in MARK.finditer(body)]
    for iid in job["items"]:
        n = marks.count(iid)
        if n != 1:
            x = item_text(world, iid)
            bad.append(f"statement {iid} must be marked exactly once (found {n})"
                       + (f". State it as: ⟦{iid}⟧{x['text']}⟦/{iid}⟧ (your own words are fine)" if n == 0 else ""))
    for iid in set(marks) - set(job["items"]):
        bad.append(f"marks {iid} are not one of this section's statements; remove them")
    if body.count("⟦") != 2 * len(marks):
        bad.append("some marks are broken: each statement needs ⟦Cn⟧ before and ⟦/Cn⟧ after its sentence")
    for x in NUM.findall(plain(world, body)):
        if x not in job["allowed"]:
            bad.append(f"number {x} is not one of the numbers you may use")
    p = next(q for q in world["papers"] if q["id"] == job["paper"])
    ok = {c for c, _ in cites_for(world, p)}
    for c in CITE.findall(body):
        if c not in ok:
            bad.append(f"citation {c} is not one of the works you may cite")
    arts = {a["id"]: a for a in world["artifacts"]}
    for a in job["displays"]:
        if arts[a]["label"] not in body:
            bad.append(f"refer to {arts[a]['label']} at least once")
    for r in job["items"]:
        if r.startswith("R"):
            x = item_text(world, r)
            m = next((m for m in MARK.finditer(body) if m.group(1) == r), None)
            if x["number"] and m and f"{x['number']['stated']:.3f}" not in m.group(2):
                bad.append(f"statement {r} must keep the number {x['number']['stated']:.3f} inside its marks")
    if re.search(r"\bNote:|\bthe brief\b|\bthe instructions\b|\bas instructed\b", body, re.I):
        bad.append("remove every note or comment about the task or the instructions; write only the paper")
    if re.search(r"^\s*(#|\||[-*] )", body, re.M):
        bad.append("no headings, tables or lists")
    if len(plain(world, body).split()) < 0.6 * job["section"]["words"]:
        bad.append(f"too short: {len(plain(world, body).split())} words, about {job['section']['words']} needed")
    return bad


def write(ask, world: dict, job: dict, log: list, extra_fails: list[str] | None = None, body: str | None = None) -> str:
    """Write a section (or, with `extra_fails` and `body`, repair one) with up to 2 code-checked repairs."""
    if body is None:
        body = ask(prompt(world, job)).strip()
        bad = problems(world, job, body)
    else:
        bad = list(extra_fails or []) + problems(world, job, body)
    tries = [{"bad": bad}]
    for _ in range(2):
        if not bad:
            break
        body = ask(REPAIR_V2.format(fails="\n".join(f"- {b}" for b in bad), body=body)).strip()
        bad = problems(world, job, body)
        tries.append({"bad": bad})
    log.append({"paper": job["paper"], "section": job["section"]["h"], "tries": tries, "ok": not bad})
    return body


def assemble(world: dict, pid: str, bodies: list[str]) -> tuple[str, list[dict], list[dict]]:
    """Markdown of one paper, the span of every marked statement, and the span of every section."""
    p = next(q for q in world["papers"] if q["id"] == pid)
    arts = [a for a in world["artifacts"] if a["paper"] == pid]
    where = {x["item"]: x["section"] for x in world["placements"] if x["role"] == "display" and x["paper"] == pid}
    out = f"# {p['title']}\n\n{', '.join(p['authors'])} · {p['venue']} {p['year']}\n\n"
    spans, secs = [], []
    n = 0
    for s, body in zip(p["sections"], bodies):
        if s["kind"] == "abstract":
            out += "## Abstract\n\n"
        else:
            n += 1
            out += f"## {n} {s['h']}\n\n"
        start, pos = len(out), 0
        for m in MARK.finditer(body):
            out += body[pos:m.start()]
            a = len(out)
            out += m.group(2)
            spans.append({"item": m.group(1), "paper": pid, "section": s["h"], "start": a, "end": len(out)})
            pos = m.end()
        out += body[pos:].rstrip() + "\n\n"
        secs.append({"paper": pid, "section": s["h"], "kind": s["kind"], "start": start, "end": len(out)})
        for a in arts:
            if where[a["id"]] == s["h"]:
                out += render(world, a) + "\n\n"
    out += "## References\n\n"
    items = [(", ".join(q["authors"]), q["year"], q["title"]) for q in world["papers"] if q["year"] < p["year"]]
    items += [(", ".join(b["authors"]), b["year"], b["topic"].capitalize()) for b in world["background"]]
    for au, y, t in sorted(items):
        out += f"- {au}. {y}. {t}.\n"
    return out, spans, secs
