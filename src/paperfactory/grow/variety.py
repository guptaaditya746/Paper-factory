"""Variety for the grown papers (build(..., variety=True)): facts outside the body sections, and real layouts.

1. Mentions. Real papers repeat their key numbers in the abstract, introduction, related work and conclusion, often
   rounded, as a relative gain, as a ratio or in words. `mentions` adds such items: each is a fact of its own
   (kind "mention" = the same value shown another way, "derived" = computed from other facts), made by code, with
   `extra.of` = the facts it comes from and `extra.form` = how it is shown (round2, relative, ratio, abs, mean,
   word, ordinal, million, sum, attributed). The writer places a token; code prints the value and records the span.
   A mention drops conditions on purpose (an abstract does not say "default parameters, top 100"); the fact keeps
   its setting.
2. Layouts. Each paper takes one of the 100 section layouts of real Webis papers (packs/webis/forms.jsonl) of a
   matching type: its section names (only names that occur in at least two real papers), its share of words per
   section, whether related work is a section of its own, and where limitations stand. Items and tables never
   move to a section of another kind, so every fact keeps its meaning.
"""
from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

from paperfactory.grow import world as W

PACK = Path(__file__).resolve().parents[1] / "packs" / "webis"
WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"]
ORDINAL = ["", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
           "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth", "eighteenth",
           "nineteenth", "twentieth"]
ROLE = {"Introduction": "intro", "Related Work": "related", "Background": "related", "Approach": "method",
        "Runs": "method", "Study Design": "method", "Building the Collections": "collection", "Task and Data": "setup",
        "Experimental Setup": "setup", "Results": "results", "Baselines": "results", "Discussion": "discussion",
        "Limitations": "limitations", "Conclusion": "conclusion"}
RENAME = {"related", "results", "conclusion", "method"}          # roles whose name may change to a real one
FORM_TYPE = {"method": "method", "resource": "collection"}       # everything else: "other"
NO_NUMBERS = "Use only the number tokens given as items; type no other number."


# ====================================================================== mentions

def num_word(n: int) -> str:
    return WORDS[n] if 0 <= n < len(WORDS) else str(n)


def facts_of(w: W.World, pid: str, **want: Any) -> list[dict]:
    return [f for f in w.facts if f["paper"] == pid and all(f.get(k) == v for k, v in want.items())]


def in_tables(w: W.World, pid: str, kinds: tuple[str, ...], main_only: bool = False) -> set[str]:
    return {t["id"] for t in w.tables.values() if t["paper"] == pid and t["kind"] in kinds
            and (not main_only or t["caption"].startswith(("Main results", "Results on")))}


def section(p: dict, word: str) -> dict:
    return next(s for s in p["sections"] if word in s["h"])


def put(w: W.World, p: dict, where: str, f: dict, say: str, need: list[str]) -> None:
    s = section(p, where)
    s["items"].append(w.slot(f, say, need))
    s["guide"] = s["guide"].replace("No numbers.", NO_NUMBERS)
    if NO_NUMBERS not in s["guide"]:
        s["guide"] += " " + NO_NUMBERS


def mention(w: W.World, p: dict, kind: str, about: str, measure: str, value: str, of: list[dict], form: str, *,
            shown: str | None = None, on: str = "", setting: dict | None = None, unit: str = "", **extra: Any) -> dict:
    return w.fact(p["id"], kind, about, measure, value, on=on, setting=setting, shown=shown or value, unit=unit,
                  extra={"of": [f["id"] for f in of], "form": form, **extra})


def line_of(w: W.World, p: dict) -> dict:
    return next(x for x in w.lines if x["n"] == p["line"])


def method_mentions(w: W.World, p: dict) -> None:
    line, pid = line_of(w, p), p["id"]
    X, A, m1, depth = p["flags"]["system"], line["sets"][0], line["measures"][0], line["depth"]
    large, d = f"{X}-large", {"params": "default", "depth": depth}
    mains = in_tables(w, pid, ("results",), main_only=True)
    cells = [f for f in facts_of(w, pid, kind="result", on=A, measure=m1) if f["where"].get("table") in mains]
    own = next(f for f in cells if f["about"] == large and f["setting"] == d)
    rivals = [f for f in cells if w.entities[f["about"]]["family"] != "ours" and f["setting"].get("params") != "tuned"
              and f["setting"].get("depth", depth) == depth]
    best = max(rivals, key=lambda f: float(f["value"]))
    rel = (float(own["value"]) - float(best["value"])) / float(best["value"]) * 100
    f = mention(w, p, "derived", large, f"relative change in {m1} over the strongest baseline", f"{rel:.1f}", [own, best],
                "relative", shown=f"{abs(rel):.1f}%", on=A, setting=d, unit="%", baseline=best["about"])
    if rel >= 0:
        put(w, p, "Abstract", f, f"on {A}, {large} improves {m1} by {{}} over the strongest baseline, {best['about']}",
            [large, A, best["about"]])
    else:
        put(w, p, "Abstract", f, f"on {A}, {large} stays {{}} below the strongest baseline, {best['about']}, in {m1}",
            [large, A, best["about"]])
    section(p, "Abstract")["guide"] = section(p, "Abstract")["guide"].replace("and that it does well", "and how it compares")
    f = mention(w, p, "mention", large, m1, f"{float(own['value']):.2f}", [own], "round2", on=A, setting=d)
    put(w, p, "Introduction", f, f"{large} reaches a {m1} of about {{}} on {A}", [large, m1, A])
    lat = {f_["about"]: f_ for f_ in facts_of(w, pid, measure="latency per query")}
    if large in lat and "BM25" in lat:
        r = float(lat[large]["value"]) / float(lat["BM25"]["value"])
        f = mention(w, p, "derived", large, "query latency relative to BM25", f"{r:.1f}", [lat[large], lat["BM25"]], "ratio",
                    on=A, unit="x")
        put(w, p, "Conclusion", f, f"{large} needs about {{}} times the query latency of BM25", [large, "BM25"])
    prev = line["papers"].get("method1")
    if prev and prev != pid:
        x1 = f"{line['X'][0]}-large"
        src = [f_ for f_ in facts_of(w, prev, kind="result", about=x1, on=A, measure=m1, setting=d)
               if f_["where"].get("table") in in_tables(w, prev, ("results",), main_only=True)]
        if src:
            f = mention(w, p, "mention", x1, m1, src[0]["value"], src, "attributed", on=A, setting=d, source=prev)
            put(w, p, "Related Work", f, f"{W.cite(p, prev)} reported a {m1} of {{}} for {x1} on {A}", [x1, A])


def comparison_mentions(w: W.World, p: dict) -> None:
    line, pid = line_of(w, p), p["id"]
    A, m1, depth = line["sets"][0], line["measures"][0], line["depth"]
    d = {"params": "default", "depth": depth}
    rep = in_tables(w, pid, ("reproduction",))
    deltas = [f for f in facts_of(w, pid, kind="delta") if f["where"].get("table") in rep]
    big = max(deltas, key=lambda f: abs(float(f["value"])))
    f = mention(w, p, "derived", big["about"], f"largest gap between reported and reproduced {m1}", f"{abs(float(big['value'])):.3f}",
                [big], "abs", on=A, setting=d)
    put(w, p, "Abstract", f, f"the largest gap between a published and a reproduced {m1} is {{}}, for {big['about']}",
        [m1, big["about"]])
    within = facts_of(w, pid, measure="systems reproduced within 0.010")
    if within:
        n = int(within[0]["value"])
        f = mention(w, p, "mention", "study", within[0]["measure"], str(n), within, "word", shown=num_word(n))
        put(w, p, "Introduction", f, f"{{}} of the three re-run systems land within 0.010 of their published {m1}", [m1])
    mean = sum(float(x["value"]) for x in deltas) / len(deltas)
    f = mention(w, p, "derived", "study", f"mean change from reported to reproduced {m1}", f"{mean:.3f}", deltas, "mean",
                shown=f"{mean:+.3f}".replace("-", "−"), on=A, setting=d)
    put(w, p, "Conclusion", f, f"on average, a reproduced {m1} differs from the published one by {{}}", [m1])


def notebook_mentions(w: W.World, p: dict) -> None:
    pid, campaign, own = p["id"], p["flags"]["campaign"], p["flags"]["own"]
    best = facts_of(w, pid, measure="best rank of own runs")[0]
    n = int(best["value"])
    f = mention(w, p, "mention", best["about"], best["measure"], str(n), [best], "ordinal",
                shown=ORDINAL[n] if n < len(ORDINAL) else f"{n}th", on=campaign, setting=best["setting"])
    put(w, p, "Abstract", f, "our best run finished {} in the official ranking", ["official"])
    teams = facts_of(w, pid, measure="participating teams")[0]
    f = mention(w, p, "mention", campaign, teams["measure"], teams["value"], [teams], "word",
                shown=num_word(int(teams["value"])), on=campaign)
    put(w, p, "Introduction", f, "the campaign drew {} participating teams", ["participating teams"])
    lead = in_tables(w, pid, ("leaderboard",))
    top = max((f_ for f_ in facts_of(w, pid, kind="result", measure="nDCG@10") if f_["about"] in own
               and f_["where"].get("table") in lead), key=lambda f_: float(f_["value"]))
    f = mention(w, p, "mention", top["about"], "nDCG@10", f"{float(top['value']):.2f}", [top], "round2",
                on=campaign, setting=top["setting"])
    put(w, p, "Conclusion", f, "our strongest submission reached an nDCG@10 of about {}", ["nDCG@10"])


def resource_mentions(w: W.World, p: dict) -> None:
    line = line_of(w, p)
    qs = [facts_of(w, p["id"], measure="queries", about=s)[0] for s in line["sets"]]
    total = sum(int(f["value"]) for f in qs)
    f = mention(w, p, "derived", "collections", "queries in total", str(total), qs, "sum", shown=f"{total:,}")
    put(w, p, "Abstract", f, "the three collections hold {} queries in total", ["queries"])
    docs = [facts_of(w, p["id"], measure="documents", about=s)[0] for s in line["sets"]]
    big = max(docs, key=lambda f: int(f["value"]))
    f = mention(w, p, "mention", big["about"], "documents (millions)", f"{int(big['value']) / 1e6:.1f}", [big], "million",
                on=big["about"])
    put(w, p, "Introduction", f, f"the largest collection, {big['about']}, contains about {{}} million documents",
        [big["about"], "million"])
    ka = facts_of(w, p["id"], measure="Fleiss' kappa")[0]
    f = mention(w, p, "mention", ka["about"], ka["measure"], ka["value"], [ka], "copy")
    put(w, p, "Conclusion", f, "assessors agreed with a kappa of {}", ["kappa"])


def user_mentions(w: W.World, p: dict) -> None:
    pid, ui, basis = p["id"], p["flags"]["ui"], p["flags"]["basis"]
    allp = {"group": "all participants"}
    tt = {f["about"]: f for f in facts_of(w, pid, measure="task time", setting=allp)}
    rel = (float(tt[basis]["value"]) - float(tt[ui]["value"])) / float(tt[basis]["value"]) * 100
    f = mention(w, p, "derived", ui, f"relative change in task time against {basis}", f"{-rel:.1f}",
                [tt[ui], tt[basis]], "relative", shown=f"{abs(rel):.1f}%", setting=allp, unit="%")
    word = "reduced" if rel >= 0 else "increased"
    put(w, p, "Abstract", f, f"{ui} {word} mean task time by {{}} compared with {basis}", [ui, basis])
    an = facts_of(w, pid, about="participants", measure="analysed")[0]
    f = mention(w, p, "mention", "participants", "analysed", an["value"], [an], "copy")
    put(w, p, "Introduction", f, "the analysis covers {} participants", ["participants"])
    sus = {f["about"]: f for f in facts_of(w, pid, measure="SUS", setting=allp)}
    dv = float(sus[ui]["value"]) - float(sus[basis]["value"])
    f = mention(w, p, "derived", ui, f"SUS difference against {basis}", f"{dv:.1f}", [sus[ui], sus[basis]], "difference",
                shown=f"{abs(dv):.1f}", setting=allp, unit="points")
    put(w, p, "Conclusion", f, f"{ui} scored {{}} SUS points {'higher' if dv >= 0 else 'lower'} than {basis}", [ui, basis, "SUS"])


MENTIONS = {"method": method_mentions, "comparison": comparison_mentions, "notebook": notebook_mentions,
            "resource": resource_mentions, "user_study": user_mentions}


# ====================================================================== layouts

@lru_cache(maxsize=1)
def forms() -> list[dict]:
    rows = [json.loads(x) for x in (PACK / "forms.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    return [f for f in rows if len(f["sections"]) >= 4 and {"intro", "conclusion"} <= {s["kind"] for s in f["sections"]}]


@lru_cache(maxsize=1)
def titles() -> dict[str, list[str]]:
    """Section names per kind that occur in at least two real papers (no all-caps duplicates, no names with digits)."""
    c: dict[str, Counter] = defaultdict(Counter)
    for f in forms():
        for s in f["sections"]:
            c[s["kind"]][s["title"]] += 1
    return {k: sorted(t for t, n in v.items() if n >= 2 and not t.isupper() and not any(ch.isdigit() for ch in t)
                      and t not in ("Automatic Evaluation", "Data", "Corpus Analysis"))
            for k, v in c.items()}


@lru_cache(maxsize=1)
def medians() -> dict[str, float]:
    d = json.loads((PACK / "lengths.json").read_text(encoding="utf-8"))
    return {k: v["median"] for k, v in d["shares"]["all"]["kinds"].items()}


def name_of(h: str) -> str:
    return h.lstrip("# ").split(" ", 1)[1] if h.lstrip("# ")[:1].isdigit() else h.lstrip("# ")


def groups(p: dict) -> list[list[dict]]:
    out: list[list[dict]] = []
    for s in p["sections"]:
        if s["h"].startswith("## ") or not out:
            out.append([s])
        else:
            out[-1].append(s)
    return out


def layout(w: W.World, p: dict) -> None:
    rng = random.Random(f"{w.seed}-{p['id']}-form")
    pool = [f for f in forms() if f["type"] == FORM_TYPE.get(p["type"], "other")]
    form = rng.choice(pool)
    kinds = [s["kind"] for s in form["sections"]]
    share: dict[str, float] = defaultdict(float)
    for s in form["sections"]:
        share[s["kind"]] += s["share"]
    gs = groups(p)
    head, body = gs[0], gs[1:]                         # the abstract stays first and as it is
    role = lambda g: ROLE.get(name_of(g[0]["h"]), "other")       # noqa: E731
    by_role = {role(g): g for g in body}
    # related work folded into the introduction when the real paper has none
    if "related" not in kinds and "related" in by_role and "intro" in by_role:
        rel, intro = by_role["related"], by_role["intro"][0]
        intro["items"] += [it for s in rel for it in s["items"]]
        intro["guide"] += " It also covers related work: " + " ".join(s["guide"] for s in rel)
        intro["words"] += sum(s["words"] for s in rel) // 2
        body.remove(rel)
    # limitations: dropped, renamed to discussion, or moved after the conclusion, as in the real paper
    lim = by_role.get("limitations")
    if lim and lim in body:
        if "limitations" not in kinds and "discussion" not in kinds and not lim[0]["items"]:
            body.remove(lim)
        elif "limitations" not in kinds and "discussion" in kinds and "discussion" not in by_role:
            lim[0]["h"] = "## 0 Discussion"
            lim[0]["guide"] = "What the results mean, open questions, and the limits of the study."
        elif "limitations" in kinds and "conclusion" in kinds and kinds.index("limitations") > kinds.index("conclusion"):
            body.remove(lim)
            body.append(lim)
    # section names from real papers
    has_setup = "setup" in by_role
    for g in body:
        r = role(g)
        if r in RENAME and titles().get(r) and (r != "method" or name_of(g[0]["h"]) == "Approach"):
            options = [t for t in titles()[r] if not (has_setup and t == "Experiments")]
            new = rng.choice(options)
            g[0]["h"] = "## 0 " + new
    # words per section from the real paper's shares (median share when it has no such section)
    total = sum(s["words"] for g in body for s in g)
    want = {id(g): share.get(role(g), 0) or medians().get(role(g), 0.05) for g in body}
    norm = sum(want.values())
    for g in body:
        target = total * want[id(g)] / norm
        lead = sum(s["words"] for s in g if s["words"] <= 40)
        rest = [s for s in g if s["words"] > 40]
        have = sum(s["words"] for s in rest)
        if have:
            k = max(target - lead, 40 * len(rest)) / have
            for s in rest:
                s["words"] = int(min(max(round(s["words"] * k / 10) * 10, 40), 700))
    # numbering
    for i, g in enumerate(body, 1):
        g[0]["h"] = f"## {i} {name_of(g[0]['h'])}"
        for j, s in enumerate(g[1:], 1):
            s["h"] = f"### {i}.{j} {name_of(s['h'])}"
    p["sections"] = [s for g in [head, *body] for s in g]
    p["flags"]["form"] = form["id"]


def apply(w: W.World, p: dict) -> None:
    MENTIONS[p["type"]](w, p)
    layout(w, p)
