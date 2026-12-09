"""Haiku writes the prose of one paper around code-made numbers and tables; code checks, repairs once, fills.

    paper = write_paper(world, pid, ask)        # {"text": final Markdown, "log": ..., places filled into the facts}

The writer never types a digit. It gets, per section, the heading, a short guide and the items the section must
hold: number tokens {F12}, statements with fixed names, table and figure placeholders [[T2]] / [[G1]], reference
tokens {T2} / {G1} ("Table 2" / "Figure 1"), citation tokens {C1} (a paper of the world) and {R1} (background).
A paper is written in a few chunks of sections (one call each, prompt `write-sections-v1`).

Code checks per section (`problems`): heading there; every token and placeholder exactly once; the sentence of a
number token keeps the names it must name; fixed names present; no digit typed outside tokens and listed names;
no unknown token; not too short. One repair call gets the failed checks (prompt `repair-sections-v1`). A section
that still fails is replaced by plain code sentences (`fallback`), so every paper is complete and every planted
number is stated once. `ask(prompt) -> str` is the model; `fake_ask` writes the fallback text without a model.
"""
from __future__ import annotations

import re
from typing import Any

from paperfactory.grow import render

VERSION = "write-sections-v2 / repair-sections-v1 / verify-claims-v1"
TOKEN = re.compile(r"\{([FTGCR]\d+)\}")
PLACE = re.compile(r"\[\[([TG]\d+)\]\]")

PROMPT = """You write some sections of a made-up research paper in information retrieval. Numbers, tables and \
figures are made by a program and put in later: you leave marked places for them and never type a digit yourself.

# What you get
- The paper: title, kind, and the names that exist in it.
- The sections to write, in order. Each has its heading line, a guide, a rough length in words, and items.

# Items
- number: a sentence idea that contains a token such as {F12}. Write one sentence that says the same thing in \
your own words and contains the token exactly once. The sentence must also contain every name listed under "keep".
- statement: something the section must say. Use your own words, but every name under "keep" must appear exactly \
as written.
- table / figure: put the placeholder (for example [[T2]]) alone on its own line where the table or figure \
should stand. When the text refers to it, write the token {T2} or {G1} (it becomes "Table 2" or "Figure 1").
- note: a true statement you may use. Tokens like {C1} and {R3} in it are citations: copy them where you cite.

# Rules
1. Start every section with its heading line, copied exactly with its # marks (## stays ##, ### stays ###). \
Write the sections in the given order.
2. Never type a digit. A number is always a token; names from the "names" list may be used as they are, digits \
included. Do not write section numbers ("Section 4"), years, counts or percentages of your own: say "the next \
section", "several", "most". Write each citation token on its own, {R1} and {R2}, never joined as {R1, R2}.
3. Use every number token, every placeholder and every statement exactly once, in the section it belongs to.
4. Do not say which system is better, worse, best, at which rank, or how large a difference is, except what an \
item says. You have not seen the numbers. In the same way, say nothing about how systems or runs were set up, \
configured, tuned or run (parameters, settings, candidates, seeds, hardware) unless an item says it: no sentence \
such as "all systems use their standard settings". A sentence with a number token may name only what its item names.
5. Use only names from the "names" list for systems, test collections and measures. Do not invent new ones.
6. Plain academic prose in paragraphs. No bullet lists, no bold, no tables, no headings other than the given ones.

# Example (another field, to show the form only)
Section given:
  heading: ### 3.2 Sensors
  guide: Which sensors the bridge carries and how often they report.
  items:
    - number: the deck carries {F4} strain gauges | keep: strain gauges
    - statement: readings are sent over the Harbin-Link radio | keep: Harbin-Link
    - table: [[T1]]
Good output:
### 3.2 Sensors

The monitoring system relies on strain gauges, of which {F4} are mounted along the deck. Their readings are sent \
over the Harbin-Link radio to the control room, where they are stored for later analysis. {T1} lists the sensor \
types and their positions.

[[T1]]

# The paper
title: <<title>>
kind: <<kind>>
names: <<names>>

# Sections to write
<<sections>>

Write the sections now. Output only the Markdown text of these sections."""

REPAIR = """You wrote sections of a made-up research paper, and a program found problems. Fix exactly these \
problems and change nothing else.

# Rules that were checked
- Every section starts with its heading line, copied exactly.
- Every token ({F12}, {T2}, {C1} ...) and placeholder ([[T2]]) of a section appears exactly once in that section.
- The sentence that holds a number token also holds the names listed as "keep" for it.
- Names listed as "keep" for a statement appear exactly as written.
- No digit is typed, except inside tokens, placeholders and names from the "names" list.

# The sections you were asked to write
<<sections>>

names: <<names>>

# Your text
<<text>>

# Problems found
<<problems>>

Output the complete corrected Markdown text of these sections and nothing else."""


def kind_words(p: dict) -> str:
    return {"method": "a paper that proposes a re-ranking method", "comparison": "a reproducibility study",
            "notebook": "a shared-task notebook paper of one team", "resource": "a paper that introduces test collections",
            "user_study": "a user study of a search interface"}[p["type"]]


def local(tok: str) -> str:
    return tok.split("/")[-1]


def names(world: Any, p: dict) -> list[str]:
    """Every name with which the writer may use digits and capitals as they are."""
    out: list[str] = []
    for s in p["sections"]:
        for it in s["items"]:
            out += it.get("need", [])
        for src in [s["guide"], *[it.get("say", "") for it in s["items"]]]:
            out += [x.strip(".,;:()") for x in TOKEN.sub(" ", src).split() if re.search(r"\d", x)]
    out += [x for x in re.split(r"[\s:]+", p["title"]) if re.search(r"\d", x)]
    out += ["BM25", "BM25+RM3"]
    seen: list[str] = []
    for x in out:
        if x and x not in seen:
            seen.append(x)
    return seen


def entities(world: Any, p: dict) -> list[str]:
    """The systems, runs, interfaces and test sets this paper talks about (names a stray sentence could misuse)."""
    out: list[str] = []
    for f in world.facts:
        if f["paper"] == p["id"]:
            for x in (f["about"], f["on"]):
                if x and x not in out and x in world.entities and len(x) > 2:
                    out.append(x)
    return out


def show_sections(secs: list[dict]) -> str:
    out = []
    for s in secs:
        lines = [f"heading: {s['h']}", f"  guide: {s['guide']}", f"  length: about {s['words']} words", "  items:" if s["items"] else "  items: none"]
        for it in s["items"]:
            keep = f" | keep: {', '.join(it['need'])}" if it.get("need") else ""
            if it["kind"] == "fact":
                lines.append(f"    - number: {it['say']}{keep}")
            elif it["kind"] == "literal":
                lines.append(f"    - statement: {it['say']}{keep}")
            elif it["kind"] == "claim":
                lines.append(f"    - note: {it['say']}")
            else:
                lines.append(f"    - {it['kind']}: [[{local(it['id'])}]] (refer to it once with {{{local(it['id'])}}})")
        out.append("\n".join(lines))
    return "\n\n".join(out)


def chunks(p: dict, size: int = 900) -> list[list[dict]]:
    """Sections grouped into chunks of roughly `size` words, never splitting a top-level section from its parts."""
    groups: list[list[dict]] = []
    for s in p["sections"]:
        if s["h"].startswith("## ") or not groups:
            groups.append([s])
        else:
            groups[-1].append(s)
    out: list[list[dict]] = [[]]
    for g in groups:
        if out[-1] and sum(s["words"] for s in out[-1]) + sum(s["words"] for s in g) > size:
            out.append([])
        out[-1] += g
    return out


def split_sections(text: str, secs: list[dict]) -> dict[str, str]:
    """The body written under each expected heading ("" when the heading is missing)."""
    out: dict[str, str] = {}
    heads = [s["h"] for s in secs]
    pos = []
    for hd in heads:
        m = re.search(r"^[#\s]*" + re.escape(hd.lstrip("# ")) + r"\s*$", text, re.M)      # the writer often gets the level wrong
        pos.append((m.start(), m.end()) if m else None)
    if len(secs) == 1 and pos[0] is None:           # one section asked: the whole reply is its body
        body = re.sub(r"^```\w*\s*|\s*```$", "", text.strip())
        return {heads[0]: re.sub(r"^#{1,6}[^\n]*\n+", "", body).strip()}
    for i, hd in enumerate(heads):
        if pos[i] is None:
            out[hd] = ""
            continue
        later = [x[0] for x in pos[i + 1:] if x and x[0] > pos[i][0]]
        out[hd] = text[pos[i][1]:min(later) if later else len(text)].strip()
    return out


def sentence_of(body: str, token: str) -> str:
    i = body.find(token)
    a = max(body.rfind(". ", 0, i), body.rfind("\n", 0, i)) + 1
    ends = [x for x in (body.find(". ", i), body.find("\n", i)) if x >= 0]
    return body[a:min(ends) + 1 if ends else len(body)]


def problems(sec: dict, body: str, allowed: list[str], ents: list[str] | None = None, own_only: str = "") -> list[str]:
    if not body:
        return [f"the section '{sec['h']}' is missing (its heading line must be copied exactly)"]
    out = []
    ents = ents or []
    for sent in stray(sec, body, ents, own_only)[:4]:
        out.append(f"remove this sentence from '{sec['h']}': no item asks for it (it says how runs were set up, or which "
                   f"named thing is better): \"{sent[:140]}\"")
    for sent in sentences(body):
        toks = [t for t in TOKEN.findall(sent) if t[0] == "F"]
        mine = [it for it in sec["items"] if it["kind"] == "fact" and it["id"] in toks]
        if not mine and not toks:
            mine = [it for it in sec["items"] if it["kind"] == "literal" and CONDITION.search(it["say"]) and it.get("need")
                    and all(n in sent for n in it["need"])]
            toks = ["a setup statement"] if mine else []
        if mine:
            may = " ".join(it["say"] + " " + " ".join(it["need"]) for it in mine)
            extra = [e for e in ents if e in sent and e not in may and not any(e in o and o in may for o in ents if o != e)]
            if extra:
                out.append(f"the sentence with {toks[0] if ' ' in toks[0] else '{' + toks[0] + '}'} names {', '.join(extra[:3])}, "
                           f"which its item does not name; remove that name")
    want_tok, want_place = [], []
    for it in sec["items"]:
        if it["kind"] == "fact":
            tok = "{" + it["id"] + "}"
            want_tok.append(it["id"])
            if body.count(tok) == 1:
                sent = sentence_of(body, tok)
                miss = [n for n in it["need"] if n not in sent]
                if miss:
                    out.append(f"the sentence with {tok} must also contain: {', '.join(miss)}")
        elif it["kind"] == "literal":
            miss = [n for n in it["need"] if n not in body]
            if miss:
                out.append(f"missing exact name(s): {', '.join(miss)} (statement: {it['say']})")
        elif it["kind"] in ("table", "figure"):
            want_place.append(local(it["id"]))
    for tok in want_tok:
        n = body.count("{" + tok + "}")
        if n != 1:
            out.append(f"the token {{{tok}}} must appear exactly once in '{sec['h']}' (found {n} times)")
    for pl in want_place:
        n = body.count(f"[[{pl}]]")
        if n != 1:
            out.append(f"the placeholder [[{pl}]] must stand exactly once, alone on a line, in '{sec['h']}' (found {n} times)")
    for m in set(PLACE.findall(body)) - set(want_place):
        out.append(f"the placeholder [[{m}]] does not belong in '{sec['h']}'")
    for m in set(x for x in TOKEN.findall(body) if x[0] == "F") - set(want_tok):
        out.append(f"the token {{{m}}} does not belong in '{sec['h']}'")
    for m in set(x for x in TOKEN.findall(body) if x[0] in "TG") - set(want_place):
        out.append(f"the reference token {{{m}}} names a table or figure of another section; remove it from '{sec['h']}'")
    bare = PLACE.sub(" ", TOKEN.sub(" ", body))
    for n in sorted(allowed, key=len, reverse=True):
        bare = bare.replace(n, " ")
    digits = sorted(set(re.findall(r"\S*\d\S*", bare)))
    if digits:
        out.append(f"typed digits are not allowed in '{sec['h']}': {', '.join(digits[:8])}")
    if re.search(r"^\s*([-*] |\|)", body, re.M):
        out.append(f"'{sec['h']}' must be plain paragraphs (no lists, no tables)")
    if sec["words"] >= 100 and len(body.split()) < 0.35 * sec["words"]:
        out.append(f"'{sec['h']}' is too short: about {sec['words']} words are expected")
    return out


CONDITION = re.compile(r"\b(default|untuned|tuned|tuning|out-of-the-box|hyperparameters?|standard (?:settings?|configuration)|"
                       r"same (?:settings?|configuration|parameters))\b", re.I)
COMPARE = re.compile(r"\b(best|better|worse|worst|highest|lowest|outperform\w*|superior|inferior|strongest|weakest|top-ranked|"
                     r"placed|ranked|wins?|beats?|surpass\w*|exceeds?|higher than|lower than|ahead of|behind)\b", re.I)


def sentences(body: str) -> list[str]:
    out = []
    for block in body.split("\n"):
        out += [x.strip() for x in re.split(r"(?<=[.!?])\s+(?=[A-Z{\[\"(])", block) if x.strip()]
    return out


def planned(sent: str, sec: dict) -> bool:
    """The sentence carries something the section was asked to say: a number token, a placeholder, every fixed name
    of one statement, or a name that a note of the section talks about."""
    if TOKEN.search(sent) and any(t[0] == "F" for t in TOKEN.findall(sent)) or PLACE.search(sent):
        return True
    for it in sec["items"]:
        if it["kind"] == "literal" and it.get("need") and all(n in sent for n in it["need"]):
            return True
        if it["kind"] == "claim" and COMPARE.search(it["say"]) and any(w in sent for w in re.findall(r"[A-Z][\w+-]{3,}", it["say"])):
            return True
    return False


def stray(sec: dict, body: str, ents: list[str], own_only: str = "") -> list[str]:
    """Sentences that state something nobody planned: how runs were set up, or which named thing is better.
    `own_only`: in this paper only the runs of this system may be said to use some setting (the paper must stay
    silent about the others), so a setup sentence that does not name it is unplanned even inside a planned one."""
    out = []
    for sent in sentences(body):
        if own_only and re.search(r"\b(default|tuned|tuning|untuned)\b", sent, re.I) and own_only not in sent \
                and not sent.lstrip().startswith("**"):
            out.append(sent)
            continue
        if planned(sent, sec):
            continue
        if CONDITION.search(sent) or (COMPARE.search(sent) and any(e in sent for e in ents)):
            out.append(sent)
    return out


def drop(body: str, bad: list[str]) -> str:
    for sent in bad:
        body = body.replace(sent, "")
    return re.sub(r"[ \t]{2,}", " ", re.sub(r"\n{3,}", "\n\n", body)).strip()


def fallback(sec: dict) -> str:
    """Plain code sentences that satisfy every check (used when the writer fails twice, and by the fake writer)."""
    parts = []
    for it in sec["items"]:
        if it["kind"] in ("fact", "literal"):
            s = it["say"]
            parts.append(s[0].upper() + s[1:] + ".")
        elif it["kind"] in ("table", "figure"):
            word = "lists the details" if it["kind"] == "table" else "shows this"
            parts.append(f"{{{local(it['id'])}}} {word}.\n\n[[{local(it['id'])}]]\n\n")
    return " ".join(parts).replace("\n\n ", "\n\n").strip() or "This section is intentionally brief."


def join_fix(text: str) -> str:
    """{R1, R2} -> {R1} {R2}: joined citation tokens are split by code, not sent back for repair."""
    return re.sub(r"\{([CR]\d+(?:\s*[,;]\s*[CR]\d+)+)\}",
                  lambda m: " ".join("{" + x.strip() + "}" for x in re.split(r"[,;]", m.group(1))), text)


def fake_ask(prompt: str) -> str:
    raise RuntimeError("the fake writer does not call a model")


def tell(progress, step: str, **data: Any) -> None:
    """Report a stage boundary to an optional observer: progress(step, data). Steps: write, check, repair, repaired,
    cut, alone, fallback, verify, verified, assembled. Nothing else depends on it."""
    if progress is not None:
        progress(step, data)


def write_sections(world: Any, p: dict, secs: list[dict], ask, log: list[dict], progress=None) -> dict[str, str]:
    """One chunk: write, check, repair once, then each failing section alone (write + repair), then fallback."""
    allowed, ents, own = names(world, p), entities(world, p), p.get("flags", {}).get("own_only", "")
    fill = {"<<title>>": p["title"], "<<kind>>": kind_words(p), "<<names>>": "; ".join(allowed),
            "<<sections>>": show_sections(secs)}
    tell(progress, "write", sections=[s["h"] for s in secs], model=ask is not fake_ask)
    if ask is fake_ask:
        return {s["h"]: fallback(s) for s in secs}
    prompt = PROMPT
    for k, v in fill.items():
        prompt = prompt.replace(k, v)
    text = join_fix(ask(prompt))
    bodies = split_sections(text, secs)
    probs = {s["h"]: problems(s, bodies[s["h"]], allowed, ents, own) for s in secs}
    entry = {"sections": [s["h"] for s in secs], "calls": 1, "first_problems": sum(probs.values(), []), "fallback": []}
    tell(progress, "check", sections=[s["h"] for s in secs], problems=entry["first_problems"])
    if any(probs.values()):
        rp = REPAIR
        for k, v in {**fill, "<<text>>": text, "<<problems>>": "\n".join(f"- {x}" for x in sum(probs.values(), []))}.items():
            rp = rp.replace(k, v)
        tell(progress, "repair", sections=[s["h"] for s in secs if probs[s["h"]]], problems=entry["first_problems"])
        text2 = join_fix(ask(rp))
        entry["calls"] = 2
        b2 = split_sections(text2, secs)
        for s in secs:                              # per section: keep the repaired text only where it passes
            if not problems(s, b2[s["h"]], allowed, ents, own):
                bodies[s["h"]], probs[s["h"]] = b2[s["h"]], []
        tell(progress, "repaired", failing=[s["h"] for s in secs if probs[s["h"]]])
    for s in secs:                                      # unplanned sentences that survived the repair are cut by code
        if probs[s["h"]] and bodies[s["h"]]:
            cut = drop(bodies[s["h"]], stray(s, bodies[s["h"]], ents, own))
            if not problems(s, cut, allowed, ents, own):
                entry.setdefault("cut_sentences", []).append(s["h"])
                bodies[s["h"]], probs[s["h"]] = cut, []
                tell(progress, "cut", section=s["h"])
    for s in secs:
        if probs[s["h"]] and len(secs) > 1:             # a section that still fails is written once more, alone
            tell(progress, "alone", section=s["h"], problems=probs[s["h"]])
            alone = write_sections(world, p, [s], ask, log, progress)
            bodies[s["h"]] = alone[s["h"]]
            entry.setdefault("rewritten_alone", []).append(s["h"])
        elif probs[s["h"]]:
            entry["fallback"].append(s["h"])
            bodies[s["h"]] = fallback(s)
            tell(progress, "fallback", section=s["h"], problems=probs[s["h"]])
    log.append(entry)
    return bodies


def assemble(world: Any, p: dict, bodies: dict[str, str]) -> str:
    """Final Markdown; fills tokens, tables, figures and references and records the place of every number."""
    by = {f["id"]: f for f in world.facts}
    pid = p["id"]
    below = int(pid[1:]) % 4 == 2
    ncite = len(p["cites"])
    out = f"# {p['title']}\n\n{', '.join(p['authors'])} · {p['venue']} {p['year']}\n\n"
    marks = {"tables": {}, "figures": {}, "sections": []}

    def fill_tokens(s: str, base: int) -> str:
        res, last = "", 0
        for m in TOKEN.finditer(s):
            res += s[last:m.start()]
            kind, n = m.group(1)[0], int(m.group(1)[1:])
            if kind == "F":
                f = by[m.group(1)]
                f["spans"].append([base + len(res), base + len(res) + len(f["shown"])])
                res += f["shown"]
            elif kind in "TG":                      # "Table {T3}" written by the writer must not become "Table Table 3"
                word = "Table" if kind == "T" else "Figure"
                res += str(n) if res.rstrip().lower().endswith((word.lower(), word.lower() + "s")) else f"{word} {n}"
            elif kind == "C":
                res += f"[{min(n, max(ncite, 1))}]"
            else:
                res += f"[{ncite + 1 + (n - 1) % max(1, len(p['refs']) - ncite)}]"
            last = m.end()
        return res + s[last:]

    for s in p["sections"]:
        start = len(out)
        out += s["h"] + "\n\n"
        body = bodies[s["h"]]
        last = 0
        for m in PLACE.finditer(body):
            out += fill_tokens(body[last:m.start()].lstrip("\n"), len(out))
            if not out.endswith("\n\n"):
                out = out.rstrip("\n") + "\n\n"
            key = f"{pid}/{m.group(1)}"
            if m.group(1)[0] == "T":
                block, places = render.table(world.tables[key], by, caption_below=below)
                for fid, a, b in places:
                    by[fid]["spans"].append([len(out) + a, len(out) + b])
                marks["tables"][key] = [len(out), len(out) + len(block)]
            else:
                block = render.figure(world.figures[key], pid)
                marks["figures"][key] = [len(out), len(out) + len(block)]
            out += block + "\n"
            last = m.end()
        out += fill_tokens(body[last:].strip("\n"), len(out))
        out = out.rstrip("\n") + "\n\n"
        marks["sections"].append([s["h"], start, len(out)])
    out += "## References\n\n" + "\n".join(f"[{i}] {r['text']}" for i, r in enumerate(p["refs"], 1)) + "\n"
    p["marks"] = marks
    return out


VERIFY = """You check the prose of a made-up research paper for statements nobody planned. You get the sections of \
the paper (number tokens like {F12} stand for numbers) and the list of statements the paper was asked to make.

Find every sentence of the paper that does one of these two things and is NOT covered by a planned statement:
A. it says how systems or runs were set up or run: which parameters or settings they use, whether they were tuned, \
how many candidates, seeds or runs, which hardware;
B. it says which system, run or interface is better, worse, best, at which rank, or how big a difference is.
General remarks about the field ("re-rankers are costly") are fine. A sentence that only repeats a planned statement \
in other words is fine.

# Example (another field)
Planned: "the deck carries {F4} strain gauges"; "readings are sent over the Harbin-Link radio".
Text: "The deck carries {F4} strain gauges. All gauges were calibrated with the factory settings. Readings are sent \
over the Harbin-Link radio. The fibre sensors proved more reliable than the gauges."
Output: {"sentences": ["All gauges were calibrated with the factory settings.", "The fibre sensors proved more reliable than the gauges."]}

# Planned statements
<<planned>>

# The paper
<<text>>

Output one JSON object {"sentences": [...]} with each such sentence copied exactly, character for character. \
An empty list is a good answer when there is none."""


def verify_claims(world: Any, p: dict, bodies: dict[str, str], ask, log: list[dict], progress=None) -> dict[str, str]:
    """A separate reader (one call per paper) lists sentences that state a setup or a comparison nobody planned; code
    cuts those that are not protected (a sentence with a number token, a placeholder or a statement's fixed names
    stays). The writer's own model is used, but it sees only the text and the plan, not its earlier replies."""
    plan = [it["say"] for s in p["sections"] for it in s["items"] if it["kind"] in ("fact", "literal", "claim")]
    text = "\n\n".join(f"{s['h']}\n{bodies[s['h']]}" for s in p["sections"])
    prompt = VERIFY.replace("<<planned>>", "\n".join(f"- {x}" for x in plan)).replace("<<text>>", text)
    tell(progress, "verify", planned=len(plan))
    raw = ask(prompt)
    try:
        import json
        found = json.loads(raw[raw.find("{"):raw.rfind("}") + 1]).get("sentences", [])
    except (ValueError, AttributeError):
        found = []
    cut = []
    for s in p["sections"]:
        body = bodies[s["h"]]
        mine = [x for x in found if isinstance(x, str) and len(x) > 20 and x in body and not planned(x, s)]
        if mine:
            new = drop(body, mine)
            if new and not [x for x in problems(s, new, names(world, p), entities(world, p), p.get("flags", {}).get("own_only", ""))
                            if "too short" not in x]:
                bodies[s["h"]] = new
                cut += mine
    log.append({"sections": ["(verify)"], "calls": 1, "first_problems": [], "fallback": [], "flagged": len(found), "cut": cut})
    tell(progress, "verified", flagged=len(found), cut=cut)
    return bodies


def write_paper(world: Any, pid: str, ask, progress=None) -> dict:
    """`progress(step, data)`, optional, is told each stage boundary (see `tell`); it changes nothing else."""
    p = world.papers[pid]
    log: list[dict] = []
    bodies: dict[str, str] = {}
    for group in chunks(p):
        bodies.update(write_sections(world, p, group, ask, log, progress))
    if ask is not fake_ask:
        bodies = verify_claims(world, p, bodies, ask, log, progress)
    text = assemble(world, p, bodies)
    by = {f["id"]: f for f in world.facts}
    bad = [f["id"] for f in world.facts if f["paper"] == pid and f["printed"]
           and (not f["spans"] or any(text[a:b] != f["shown"] for a, b in f["spans"]))]
    tell(progress, "assembled", numbers=sum(1 for f in world.facts if f["paper"] == pid and f["printed"]),
         tables=len(p["tables"]), figures=len(p["figures"]), unplaced=bad)
    return {"paper": pid, "text": text, "log": log, "calls": sum(e["calls"] for e in log),
            "fallback": sum((e["fallback"] for e in log), []), "unplaced": bad, "words": len(text.split()),
            "marks": p["marks"], "n_facts": sum(1 for f in by.values() if f["paper"] == pid)}
