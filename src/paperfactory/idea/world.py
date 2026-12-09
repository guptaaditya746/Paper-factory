"""Stage 1: request → private world.json.

Haiku drafts the claim plan and each paper's artifacts (source values included); code checks them, rounds the
values, computes every derived quantity, plants the intended discrepancies and decides where each item goes
(paper, section, role)."""
from __future__ import annotations

import json
import random
import re

from paperfactory.idea import plan as P, write as W

BANDS = {"large": (0.04, 0.12), "small": (0.01, 0.035), "none": (-0.008, 0.008)}
GROUPS = {"short": "queries of 1 to 3 words", "long": "queries of 4 or more words"}
VENUES = {"method": "SIGIR", "comparison": "ECIR", "reproduction": "ECIR (reproducibility track)",
          "resource": "SIGIR (resource track)", "user_study": "CHIIR"}


# ---------- one typed model call with code checks and bounded repair ----------

REPAIR_V1 = """Your JSON failed these checks. Return the whole corrected JSON object, nothing else.

Failed checks:
{fails}

Your JSON:
{prev}
"""


def obj(reply: str) -> dict:
    m = re.search(r"\{.*\}", reply, re.S)
    if not m:
        raise ValueError("no JSON object in the reply")
    o = json.loads(m.group(0))
    if not isinstance(o, dict):
        raise ValueError("the reply is not a JSON object")
    return o


def ask_json(ask, prompt: str, check, log: list, name: str, tries: int = 3) -> dict:
    """Ask, parse, check; give a repair call only the failed checks and the rejected output; keep every attempt."""
    reply = ask(prompt)
    bad: list[str] = []
    for attempt in range(tries + 1):
        try:
            o = obj(reply)
        except ValueError as e:                         # includes json.JSONDecodeError
            o, bad = {}, [f"not valid JSON: {e}"]
        else:
            bad = check(o)
        log.append({"call": name, "attempt": attempt, "bad": bad})
        if not bad:
            return o
        if attempt < tries:
            reply = ask(REPAIR_V1.format(fails="\n".join(f"- {b}" for b in bad),
                                         prev=json.dumps(o, ensure_ascii=False) if o else reply[:6000]))
    raise ValueError(f"{name}: still failing after {tries} repairs: {bad}")


def has_digits(text: str, names: list[str]) -> bool:
    """Digits outside system names (BM25 is a name, not a number)."""
    for n in sorted(names, key=len, reverse=True):
        text = text.replace(n, "")
    return bool(re.search(r"\d", text))


def num(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


# ---------- artifacts of one paper ----------

ART_V1 = """Task: invent the experimental results of one made-up research paper, as one JSON object.

Paper: "{title}", a {ptype} paper in {field}. {proposes}
Metric: {metric}. Every score is between 0.05 and 0.95, with three decimals.
Systems it reports: {systems}
Test collections it uses: {collections}
Findings of the paper (the scores must show each one):
{findings}
A difference (better minus worse) is "large" from 0.04 to 0.12, "small" from 0.01 to 0.035, and "none" within
0.008 either way.

Output fields:
- "main": {{"caption": one sentence, "scores": {{system: {{collection: score}}}}, "ci": {{system: {{collection:
  half-width of the 95% confidence interval, 0.005 to 0.03}}}}}}, for every system and collection above.
{extra}
- "example": {{"caption": one sentence, "query": a realistic search query of the field without digits, "document":
  a two-sentence excerpt of a document relevant to it, without digits, "why": one sentence on why it is relevant,
  "ranks": {{system: the rank at which the system returns that document, an integer from 1 to 50}}}}.

Example of "main" for a different paper (shape only):
{{"caption": "Effectiveness on both collections.", "scores": {{"BM25": {{"Askmed": 0.431, "Trialset": 0.502}},
"Medex": {{"Askmed": 0.512, "Trialset": 0.498}}}}, "ci": {{"BM25": {{"Askmed": 0.018, "Trialset": 0.021}},
"Medex": {{"Askmed": 0.017, "Trialset": 0.024}}}}}}
"""

EXTRA_ABLATION = ('- "ablation": {{"caption": one sentence, "variants": [2 or 3 objects {{"removes": the component of '
                  '{proposes} that is removed, in a few words, "scores": {{collection: score}}}}]}}. Each variant scores '
                  'below the full {proposes} on every collection, and the variants differ from each other.')
EXTRA_BREAKDOWN = ('- "breakdown": {{"caption": one sentence, "scores": {{system: {{collection: {{"short": score on '
                   'queries of 1 to 3 words, "long": score on queries of 4 or more words}}}}}}}}. The main score of a '
                   'system on a collection lies between its two group scores. Use the breakdown to show where the '
                   'conditions in the findings come from.')


def art_prompt(world: dict, p: dict, claims: list[dict]) -> str:
    sysd = {s["name"]: s for s in world["systems"]}
    cold = {c["name"]: c for c in world["collections"]}
    finds = [f"- {c['id']}: {c['text']}" + (f" [{c['compare']['better']} vs {c['compare']['worse']} on "
                                              f"{c['compare']['on']}: {c['compare']['size']}]" if c.get("compare") else "")
             for c in claims if c["kind"] in ("finding", "condition")]
    extra = (EXTRA_ABLATION.format(proposes=p["proposes"]) if p.get("proposes") else EXTRA_BREAKDOWN.format())
    return ART_V1.format(title=p["title"], ptype=p["type"], field=world["field"],
                         proposes=f"It introduces {p['proposes']}." if p.get("proposes") else "It compares existing systems.",
                         metric=world["metric"],
                         systems="; ".join(f"{s} ({sysd[s]['family']}: {sysd[s]['desc']})" for s in p["evaluates"]),
                         collections="; ".join(f"{c} ({cold[c]['desc']})" for c in p["on"]),
                         findings="\n".join(finds) or "- none", extra=extra)


def r3(x: float) -> float:
    return round(float(x) + 0.0, 3)


def check_art(o: dict, p: dict, claims: list[dict]) -> list[str]:
    bad: list[str] = []
    S, C = p["evaluates"], p["on"]
    m = o.get("main") if isinstance(o.get("main"), dict) else {}
    sc, ci = m.get("scores") or {}, m.get("ci") or {}
    for s in S:
        for c in C:
            v, h = num((sc.get(s) or {}).get(c)), num((ci.get(s) or {}).get(c))
            if v is None or not 0.05 <= v <= 0.95:
                bad.append(f"main.scores[{s}][{c}] must be a number between 0.05 and 0.95")
            if h is None or not 0.003 <= h <= 0.04:
                bad.append(f"main.ci[{s}][{c}] must be a number between 0.005 and 0.03")
    if bad:
        return bad
    for cl in claims:
        cmp = cl.get("compare")
        if not cmp:
            continue
        d = r3(sc[cmp["better"]][cmp["on"]]) - r3(sc[cmp["worse"]][cmp["on"]])
        lo, hi = BANDS[cmp["size"]]
        if not lo - 1e-9 <= d <= hi + 1e-9:
            bad.append(f"{cl['id']} says {cmp['better']} vs {cmp['worse']} on {cmp['on']} is \"{cmp['size']}\", but "
                       f"the main scores differ by {d:+.3f} (it must be {lo:+.3f} to {hi:+.3f})")
    if p.get("proposes"):
        ab = o.get("ablation") if isinstance(o.get("ablation"), dict) else {}
        vs = ab.get("variants") if isinstance(ab.get("variants"), list) else []
        if not 2 <= len(vs) <= 3:
            bad.append("ablation.variants must have 2 or 3 entries")
        seen = set()
        for i, v in enumerate(vs):
            if not isinstance(v, dict) or not str(v.get("removes", "")).strip():
                bad.append(f"ablation.variants[{i}] needs a 'removes' text")
                continue
            for c in C:
                x = num((v.get("scores") or {}).get(c))
                if x is None or not r3(x) < r3(sc[p["proposes"]][c]):
                    bad.append(f"ablation.variants[{i}] on {c} must score below the full {p['proposes']} "
                               f"({sc[p['proposes']][c]})")
            seen.add(json.dumps(v.get("scores"), sort_keys=True))
        if vs and len(seen) < len(vs):
            bad.append("ablation variants must differ from each other")
    else:
        bd = (o.get("breakdown") or {}).get("scores") if isinstance(o.get("breakdown"), dict) else None
        for s in S:
            for c in C:
                g = ((bd or {}).get(s) or {}).get(c) or {}
                a, b = num(g.get("short")), num(g.get("long"))
                if a is None or b is None:
                    bad.append(f"breakdown.scores[{s}][{c}] needs numbers 'short' and 'long'")
                elif not min(a, b) - 0.002 <= sc[s][c] <= max(a, b) + 0.002:
                    bad.append(f"breakdown.scores[{s}][{c}]: the main score {sc[s][c]} must lie between short "
                               f"{a} and long {b}")
    ex = o.get("example") if isinstance(o.get("example"), dict) else {}
    for k in ("caption", "query", "document", "why"):
        if not str(ex.get(k, "")).strip():
            bad.append(f"example.{k} is missing")
        elif k in ("query", "document") and re.search(r"\d", ex[k]):
            bad.append(f"example.{k} must not contain digits")
    for s in S:
        r = (ex.get("ranks") or {}).get(s)
        if not (isinstance(r, int) and not isinstance(r, bool) and 1 <= r <= 50):
            bad.append(f"example.ranks[{s}] must be an integer from 1 to 50")
    return bad


def build_artifacts(o: dict, p: dict, n0: int) -> list[dict]:
    """Rounded source values plus code-derived quantities, one artifact per display."""
    S, C = p["evaluates"], p["on"]
    base = "BM25" if "BM25" in S else S[0]
    sc = {s: {c: r3(o["main"]["scores"][s][c]) for c in C} for s in S}
    hw = {s: {c: r3(o["main"]["ci"][s][c]) for c in C} for s in S}
    arts = [{"id": f"A{n0}", "paper": p["id"], "kind": "main", "caption": o["main"]["caption"], "systems": S,
             "collections": C, "baseline": base, "scores": sc, "ci_half": hw,
             "derived": {"from": "scores and ci_half",
                         "ci_low": {s: {c: r3(sc[s][c] - hw[s][c]) for c in C} for s in S},
                         "ci_high": {s: {c: r3(sc[s][c] + hw[s][c]) for c in C} for s in S},
                         "delta_vs_baseline": {s: {c: r3(sc[s][c] - sc[base][c]) for c in C} for s in S if s != base}}}]
    if p.get("proposes"):
        full = p["proposes"]
        vs = [{"removes": v["removes"].strip(), "scores": {c: r3(v["scores"][c]) for c in C}} for v in o["ablation"]["variants"]]
        arts.append({"id": f"A{n0 + 1}", "paper": p["id"], "kind": "ablation", "caption": o["ablation"]["caption"],
                     "system": full, "collections": C, "full": {c: sc[full][c] for c in C}, "variants": vs,
                     "derived": {"from": "full and variants",
                                 "drop": [{c: r3(sc[full][c] - v["scores"][c]) for c in C} for v in vs]}})
    else:
        bd = {s: {c: {g: r3(o["breakdown"]["scores"][s][c][g]) for g in GROUPS} for c in C} for s in S}
        arts.append({"id": f"A{n0 + 1}", "paper": p["id"], "kind": "breakdown", "caption": o["breakdown"]["caption"],
                     "systems": S, "collections": C, "groups": GROUPS, "scores": bd,
                     "derived": {"from": "scores", "gap_vs_baseline": {s: {c: {g: r3(bd[s][c][g] - bd[base][c][g])
                                                                              for g in GROUPS} for c in C}
                                                                       for s in S if s != base}}})
    ex = o["example"]
    arts.append({"id": f"A{n0 + 2}", "paper": p["id"], "kind": "example", "caption": ex["caption"], "query": ex["query"],
                 "document": ex["document"], "why": ex["why"], "ranks": {s: ex["ranks"][s] for s in S}})
    return arts


def cells(a: dict, metric: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """The table of a display: header and rows of exact cell texts. Used to render and to check the final paper."""
    f = "{:.3f}".format
    if a["kind"] == "main":
        head = ["System"]
        for c in a["collections"]:
            head += [c, f"{c} 95% CI", f"{c} Δ vs {a['baseline']}"]
        rows = []
        for s in a["systems"]:
            r = []
            for c in a["collections"]:
                d = a["derived"]
                r += [f(a["scores"][s][c]), f"[{f(d['ci_low'][s][c])}, {f(d['ci_high'][s][c])}]",
                      "—" if s == a["baseline"] else f"{d['delta_vs_baseline'][s][c]:+.3f}"]
            rows.append((s, r))
        return head, rows
    if a["kind"] == "ablation":
        head = ["Variant"] + list(a["collections"])
        rows = [(f"{a['system']} (full)", [f(a["full"][c]) for c in a["collections"]])]
        rows += [(f"{a['system']} without {v['removes']}", [f(v["scores"][c]) for c in a["collections"]]) for v in a["variants"]]
        return head, rows
    if a["kind"] == "breakdown":
        head = ["System"] + [f"{c}, {lab}" for c in a["collections"] for lab in a["groups"].values()]
        return head, [(s, [f(a["scores"][s][c][g]) for c in a["collections"] for g in a["groups"]]) for s in a["systems"]]
    head = ["System", "Rank of the relevant document"]
    return head, [(s, [str(r)]) for s, r in a["ranks"].items()]


# ---------- planted discrepancies and the untested explanation ----------

GENERAL_V1 = """Task: rewrite one research claim so that it states its result in general, without saying on which
test collection, for which documents or under which condition it holds. Keep both systems and the direction.

Input claim: {text}
Collection named in it (leave it out): {on}

Output one JSON object, nothing else: {{"text": the rewritten claim, one sentence, no digits}}

Example:
Input claim: On short patient questions, Medex retrieves better answers than BM25.
Output: {{"text": "Medex retrieves better answers than BM25."}}
"""

ADMIT_V1 = """Task: write the sentence in which the authors of a research paper admit that they did not test the
cause they give for a result.

Explanation the paper gives: {text}

Output one JSON object, nothing else: {{"cause": the proposed cause in a few words, "admission": one sentence in the
authors' voice saying they did not run an experiment that varies this cause, so it remains untested; no digits}}

Example:
Explanation: Medex fails on trial records because their long texts are cut off before encoding.
Output: {{"cause": "cutting off long texts before encoding", "admission": "We did not run Medex with longer input
windows, so whether truncation causes the drop remains untested."}}
"""


def score_of(world: dict, pid: str, s: str, c: str) -> float | None:
    a = next(x for x in world["artifacts"] if x["paper"] == pid and x["kind"] == "main")
    return a["scores"].get(s, {}).get(c)


def plant(ask, world: dict, rng: random.Random, log: list) -> None:
    claims, papers = world["claims"], world["papers"]
    by = {c["id"]: c for c in claims}
    order = {p["id"]: i for i, p in enumerate(papers)}
    main = {a["paper"]: a for a in world["artifacts"] if a["kind"] == "main"}

    # truth and evidence of every claim, from the paper's own main table
    for c in claims:
        cmp, a = c.get("compare"), main[c["paper"]]
        if c["kind"] == "method":
            c["truth"], c["evidence"] = "description", []
        elif cmp:
            c["truth"] = "supported"
            c["evidence"] = [{"artifact": a["id"], "row": s, "col": cmp["on"]} for s in (cmp["better"], cmp["worse"])]
        elif c["kind"] == "explanation":
            c["truth"], c["evidence"] = "untested", []
        else:
            c["truth"], c["evidence"] = "no direct evidence", []

    disc: list[dict] = []
    # 1. an abstract that overstates: a gain on one collection that is absent on another collection of the same paper
    cand = []
    for c in claims:
        cmp = c.get("compare")
        if not cmp or cmp["size"] == "none":
            continue
        a = main[c["paper"]]
        for other in a["collections"]:
            if other != cmp["on"]:
                d = a["scores"][cmp["better"]][other] - a["scores"][cmp["worse"]][other]
                if d < 0.01:
                    cand.append((order[c["paper"]], c, other, r3(d)))
    if cand:
        _, src, other, d_other = sorted(cand, key=lambda x: (x[0], x[1]["id"]))[0]
        cmp = src["compare"]

        def ok(o: dict) -> list[str]:
            t = str(o.get("text", ""))
            bad = [f"leave out the collection name {x}" for x in main[src["paper"]]["collections"] if x in t]
            bad += [f"keep the system name {x}" for x in (cmp["better"], cmp["worse"]) if x in src["text"] and x not in t]
            return bad + (["no digits"] if has_digits(t, [s["name"] for s in world["systems"]]) else [])
        g = ask_json(ask, GENERAL_V1.format(text=src["text"], on=cmp["on"]), ok, log, "general")
        a = main[src["paper"]]
        claims.append({"id": "G1", "paper": src["paper"], "kind": "summary", "of": src["id"], "text": g["text"].strip(),
                       "compare": None, "cites": [], "relation": None, "truth": "overstated",
                       "evidence": [{"artifact": a["id"], "row": s, "col": c} for c in a["collections"]
                                    for s in (cmp["better"], cmp["worse"])]})
        disc.append({"id": "D1", "kind": "overstated_summary", "item": "G1", "source": src["id"],
                     "holds_on": cmp["on"], "fails_on": other, "difference_on_fails": d_other,
                     "note": "The abstract and conclusion state the gain in general; the paper's own table shows it "
                             f"on {cmp['on']} only."})

    # 2. restatements of cited claims; one misquote and one accurate quote with a number
    rs: list[dict] = []
    for c in claims:
        for x in c.get("cites") or []:
            if x in by and not any(r["paper"] == c["paper"] and r["source"] == x for r in rs):
                rs.append({"id": f"R{len(rs) + 1}", "paper": c["paper"], "source": x, "by": c["id"],
                           "relation": c.get("relation"), "text": by[x]["text"], "faithful": True, "number": None})
    numeric = [r for r in rs if (by[r["source"]].get("compare") or {}).get("size") in ("large", "small")]
    late = [r for r in numeric if order[r["paper"]] == len(papers) - 1] or numeric
    if late:
        mis = rng.choice(late)
        rest = [r for r in numeric if r is not mis and r["source"] != mis["source"]]
        for r, wrong in [(mis, True)] + ([(rng.choice(rest), False)] if rest else []):
            s = by[r["source"]]
            cmp = s["compare"]
            true = r3(score_of(world, s["paper"], cmp["better"], cmp["on"]) - score_of(world, s["paper"], cmp["worse"], cmp["on"]))
            stated = r3(true + max(0.04, true)) if wrong else true
            r.update(faithful=not wrong, number={"true": true, "stated": stated},
                     text=f"{cmp['better']} improved {world['metric']} over {cmp['worse']} on {cmp['on']} by "
                          f"{stated:.3f}")
            if wrong:
                disc.append({"id": "D2", "kind": "misquote", "item": r["id"], "source": s["id"],
                             "true": true, "stated": stated,
                             "note": "The later paper reports the earlier gain at about twice its published size."})
    world["restatements"] = rs

    # 3. an explanation the paper admits it never tested
    ex = next((c for c in claims if c["kind"] == "explanation"), None)
    world["admissions"] = []
    if ex:
        def ok2(o: dict) -> list[str]:
            bad = [f"{k} is missing" for k in ("cause", "admission") if not str(o.get(k, "")).strip()]
            return bad + (["no digits"] if has_digits(str(o.get("admission", "")), [s["name"] for s in world["systems"]]) else [])
        u = ask_json(ask, ADMIT_V1.format(text=ex["text"]), ok2, log, "admission")
        world["admissions"].append({"id": "U1", "paper": ex["paper"], "of": ex["id"], "cause": u["cause"].strip(),
                                    "text": u["admission"].strip()})
    world["discrepancies"] = disc


# ---------- placements ----------

def place(world: dict) -> None:
    """Every item gets a paper, a section and a role. Displays get labels in reading order."""
    pl: list[dict] = []
    for p in world["papers"]:
        secs, pid = p["sections"], p["id"]
        kinds = [s["kind"] for s in secs]

        def sec(*prefs: str) -> str | None:
            for k in prefs:
                if k in kinds:
                    return secs[kinds.index(k)]["h"]
            return None
        res_all = [s["h"] for s in secs if s["kind"] == "results"]
        res = sec("results", "analysis", "other")
        res2 = res_all[1] if len(res_all) > 1 else sec("analysis", "discussion", "other") or res
        mine = [c for c in world["claims"] if c["paper"] == pid and c["kind"] != "summary"]
        g = next((c for c in world["claims"] if c["paper"] == pid and c["kind"] == "summary"), None)
        for c in mine:
            h = {"method": sec("method", "setup", "intro"), "explanation": sec("discussion", "analysis", "limitations",
                                                                                 "other", "results")}.get(c["kind"], res)
            pl.append({"item": c["id"], "paper": pid, "section": h, "role": "primary"})
        finds = [c["id"] for c in mine if c["kind"] == "finding"]
        if g:
            finds = ["G1"] + [f for f in finds if f != g["of"]]
        method = [c["id"] for c in mine if c["kind"] == "method"][:1]
        conds = [c["id"] for c in mine if c["kind"] in ("condition", "explanation")][:1]
        for i in method + finds[:2] + conds:
            pl.append({"item": i, "paper": pid, "section": "Abstract",
                       "role": "summary_overstated" if i == "G1" else "summary"})
        if sec("intro"):
            pl.append({"item": (method or finds)[0], "paper": pid, "section": sec("intro"), "role": "summary"})
        if sec("conclusion"):
            for i in finds[:2] + conds:
                pl.append({"item": i, "paper": pid, "section": sec("conclusion"),
                           "role": "summary_overstated" if i == "G1" else "summary"})
        for r in world["restatements"]:
            if r["paper"] == pid:
                pl.append({"item": r["id"], "paper": pid, "section": sec("related", "intro"), "role": "restate"})
        for u in world["admissions"]:
            if u["paper"] == pid:
                pl.append({"item": u["id"], "paper": pid, "section": sec("limitations", "discussion", "conclusion"),
                           "role": "admission"})
        homes = {"main": res, "ablation": res2, "breakdown": sec("analysis") or res2,
                 "example": sec("method", "setup", "collection") or res}
        arts = [a for a in world["artifacts"] if a["paper"] == pid]
        for a in arts:
            pl.append({"item": a["id"], "paper": pid, "section": homes[a["kind"]], "role": "display"})
        where = {x["item"]: x["section"] for x in pl if x["paper"] == pid and x["role"] == "display"}
        hs = [s["h"] for s in secs]
        t = e = 0
        for a in sorted(arts, key=lambda a: (hs.index(where[a["id"]]), ["main", "breakdown", "ablation", "example"].index(a["kind"]))):
            if a["kind"] == "example":
                e += 1
                a["label"] = f"Example {e}"
            else:
                t += 1
                a["label"] = f"Table {t}"
    world["placements"] = pl


# ---------- the whole stage ----------

def make(ask, req: dict, words: int, log: list) -> dict:
    seed = int(req.get("seed", 1))
    rng = random.Random(seed)
    plan = ask_json(ask, P.prompt(req), lambda o: P.check(o, req), log, "plan")
    keymap = {p["key"]: f"P{i + 1}" for i, p in enumerate(plan["papers"])}
    year0 = int(req.get("year", 2021))
    world = {"id": req.get("id", "idea"), "request": req, "seed": seed, "field": plan["field"], "metric": plan["metric"],
             "systems": plan["systems"], "collections": plan["collections"], "papers": [], "claims": [], "artifacts": []}
    for i, p in enumerate(plan["papers"]):
        au = W.people(rng, rng.randint(2, 4))
        q = {"id": keymap[p["key"]], "type": p["type"], "title": p["title"], "proposes": p.get("proposes"),
             "evaluates": p["evaluates"], "on": p["on"], "year": year0 + i, "authors": au,
             "cite": f"({au[0].split()[1]} et al., {year0 + i})", "venue": VENUES.get(p["type"], "ECIR")}
        q["sections"] = [{k: s[k] for k in ("h", "kind", "words")} for s in W.layout(q, rng, words)]
        world["papers"].append(q)
    for c in plan["claims"]:
        world["claims"].append({**c, "paper": keymap[c["paper"]]})
    world["background"] = []
    for t in rng.sample(W.BACKGROUND, 5):
        au = W.people(rng, 2)
        y = year0 - rng.randint(2, 9)
        world["background"].append({"topic": t, "authors": au, "year": y,
                                    "cite": f"({au[0].split()[1]} and {au[1].split()[1]}, {y})"})
    n = 1
    for p in world["papers"]:
        mine = [c for c in world["claims"] if c["paper"] == p["id"]]
        o = ask_json(ask, art_prompt(world, p, mine), lambda o, p=p, mine=mine: check_art(o, p, mine), log, f"artifacts {p['id']}")
        world["artifacts"] += build_artifacts(o, p, n)
        n += 3
    plant(ask, world, rng, log)
    place(world)
    return world
