"""The made-up world of the grown corpus, code only: research lines, papers, every number, every table.

    w = build(seed=11, lines=16, first=21)      # 16 research lines x 5 papers = P21..P100
    w.papers, w.tables, w.figures, w.facts

A research line shares three test sets and three baselines. Its five papers: two method papers (the second compares
with the first), one reproducibility paper (re-runs both; some values differ on purpose), one shared-task notebook
(leaderboard with ranks beside scores and near-duplicate run names) and one resource paper or user study.

One value per (system, test set, measure, setting) across the world; a re-run in another paper is its own key
(`run_of`), which is how planned disagreements are made. A fact is one printed number (or one number a figure only
shows, `printed: false`). A table is a truth grid: header paths for every column, every cell's raw text and which
fact its number is; render.py turns it into Markdown or HTML and may damage it on purpose (`damage`).
"""
from __future__ import annotations

import hashlib
import math
import random
from typing import Any

STEMS = ["Var", "Sar", "Hal", "Ost", "Brin", "Tev", "Lum", "Cor", "Nyx", "Ferr", "Dal", "Kes", "Ori", "Pell", "Rav",
         "Sten", "Tor", "Ulm", "Wex", "Yar", "Zen", "Alb", "Bex", "Cal", "Dor", "Elm", "Fen", "Gal", "Hux", "Ivo",
         "Jor", "Kip", "Lod", "Mir", "Nor", "Oda", "Pax", "Rud", "Sil", "Tam", "Ves", "Wim", "Zor", "Arl", "Bram"]
SYS_END = ["net", "dex", "lume", "rix", "ora", "tor", "ence", "ium", "ada", "vex", "mine", "scope", "sift", "rank"]
SET_END = ["QA", "Web", "News", "Sci", "Forum", "Legal", "Bio", "Code", "Health", "Args"]
FIRST = ["Lena", "Konrad", "Tobias", "Clara", "Jonas", "Mira", "Henrik", "Paula", "Stefan", "Ines", "Ruben", "Greta",
         "Anton", "Marit", "Oskar", "Selma", "Viktor", "Nele", "Emil", "Frieda", "Malte", "Ronja", "Theo", "Ylva"]
LAST = ["Pohlmeyer", "Ebersold", "Quast", "Thielke", "Brandner", "Seidler", "Vogelsang", "Achterberg", "Lindqvist",
        "Rademacher", "Oltmanns", "Haverkamp", "Dreesen", "Wittkopf", "Zeller", "Falkenrath", "Mertens", "Kolbe",
        "Sandvik", "Uhlig", "Petzold", "Garbers", "Hinrichsen", "Jessen"]
FAMILY = {"lexical": "Lexical", "dense": "Dense retrievers", "cross": "Cross-encoders", "ours": "Proposed"}
ENCODERS = ["a BERT-base encoder", "a T5-base encoder", "an ELECTRA-base encoder", "a MiniLM encoder",
            "a DeBERTa-base encoder"]
HARDWARE = ["a single NVIDIA A100 GPU", "four NVIDIA A40 GPUs", "two NVIDIA V100 GPUs", "one NVIDIA RTX A6000 GPU"]
TESTS = ["a paired t-test", "a Wilcoxon signed-rank test", "a randomisation test"]
COMPONENTS = ["hard negatives", "query expansion", "the distillation loss", "late interaction", "passage titles",
              "the warm-up stage", "score interpolation", "in-batch negatives"]
SCALES = ["a four-point scale", "a three-point scale", "a binary scale"]
PAIRS = [("nDCG@10", "MRR@10"), ("nDCG@10", "Recall@100"), ("MAP", "P@10"), ("nDCG@20", "MRR@10")]
OTHER_CUT = {"nDCG@10": "nDCG@20", "nDCG@20": "nDCG@10", "MAP": "nDCG@10"}
MARK = {"tuned": "‡", "deep": "†", "sig": "*", "reported": "§"}


def h(*parts: Any) -> float:
    """A stable number in [0, 1) from the parts (so a value does not depend on the order things are built in)."""
    d = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(d[:8], "big") / 2 ** 64


def domain(s: str) -> str:
    """The field word of a test collection name ("Hal-News" -> "News")."""
    return s.split("-", 1)[1] if "-" in s else s


def text(s: str) -> dict:
    return {"text": s, "fact": None, "at": -1}


class World:
    def __init__(self, seed: int = 11, avoid: tuple[str, ...] = (), first: int = 21) -> None:
        self.seed, self.rng = seed, random.Random(seed)
        self.avoid = {a.lower() for a in avoid}
        self.facts: list[dict] = []
        self.tables: dict[str, dict] = {}
        self.figures: dict[str, dict] = {}
        self.papers: dict[str, dict] = {}
        self.lines: list[dict] = []
        self.entities: dict[str, dict] = {"BM25": {"kind": "system", "family": "lexical"},
                                          "BM25+RM3": {"kind": "system", "family": "lexical"}}
        self.memo: dict[tuple, float] = {}
        self.used: set[str] = set()
        self.next_paper = first

    # ------------------------------------------------------------------ names
    def name(self, ends: list[str], sep: str = "") -> str:
        for _ in range(500):
            n = self.rng.choice(STEMS) + sep + self.rng.choice(ends)
            if n.lower() not in self.used and n.lower() not in self.avoid:
                self.used.add(n.lower())
                return n
        raise RuntimeError("out of names")

    def people(self, n: int) -> list[str]:
        return [f"{self.rng.choice(FIRST)} {self.rng.choice(LAST)}" for _ in range(n)]

    # ------------------------------------------------------------------ numbers
    def score(self, system: str, on: str, measure: str, setting: dict | None = None, run_of: str = "") -> float:
        st = dict(setting or {})
        key = (system, on, measure, tuple(sorted(st.items())), run_of)
        if key in self.memo:
            return self.memo[key]
        e = self.entities[system]
        q = e["skill"] + self.entities[on]["shift"]
        if st.get("params") == "tuned":
            q += 0.012 + 0.02 * h(self.seed, system, "tuned")
        base_depth = self.entities[on].get("base_depth")
        if st.get("depth") and base_depth and st["depth"] != base_depth:        # the curve over re-ranked candidates
            # relative to the value at the paper's standard number of candidates, so that the curve has a shape:
            # most systems gain with more candidates, some lose, some peak at the standard number
            at_base = self.score(system, on, measure, {**st, "depth": base_depth}, run_of)
            step = math.log10(st["depth"] / base_depth) * (0.010 + 0.018 * h(self.seed, system, "slope"))
            shape = h(self.seed, system, "curve")
            fixed = e.get("curve")                   # a curve a user asked for (request.py): exact shape, no noise
            if fixed:
                shape = {"rising": 0.0, "falling": 0.7, "peak": 0.9}[fixed]
            move = step if shape < 0.6 else -step if shape < 0.8 else -abs(step)
            v = round(min(max(at_base + move + (0 if fixed else (h(self.seed, *key) - 0.5) * 0.004), 0.05), 0.97), 3)
            self.memo[key] = v
            return v
        if st.get("without"):
            q -= 0.008 + 0.045 * h(self.seed, system, st["without"])
        if st.get("stage") == "validation":
            q += 0.02 * (h(self.seed, system, "val") - 0.3)
        if run_of:                                   # a re-run elsewhere: a little lower, sometimes clearly lower
            q -= 0.003 + 0.04 * h(self.seed, system, on, run_of) ** 2
        base = {"nDCG@10": q, "nDCG@20": q - 0.017, "MRR@10": q + 0.11, "MAP": q - 0.13, "P@10": q - 0.04,
                "Recall@100": 0.50 + 0.75 * (q - 0.3), "Recall@1000": 0.68 + 0.6 * (q - 0.3),
                "Judged@10": 100 * (0.72 + 0.5 * (q - 0.3))}[measure]
        v = base + (h(self.seed, *key) - 0.5) * (2.4 if measure == "Judged@10" else 0.024)
        v = round(min(max(v, 0.05), 99.4 if measure == "Judged@10" else 0.97), 1 if measure == "Judged@10" else 3)
        self.memo[key] = v
        return v

    def spread(self, *key: Any) -> float:
        return round(0.004 + 0.012 * h(self.seed, "sd", *key), 3)

    def latency(self, system: str, depth: int = 100) -> float:
        fam = self.entities[system]["family"]
        lo, hi = {"lexical": (8, 40), "dense": (30, 120), "cross": (240, 880), "ours": (90, 520)}[fam]
        v = lo + (hi - lo) * h(self.seed, self.entities[system].get("of", system), "lat") * (0.6 if system.endswith("-base") else 1)
        return round(v * (depth / 100 if fam in ("cross", "ours") else 1), 1)

    def index_gb(self, system: str, on: str) -> float:
        fam = self.entities[system]["family"]
        lo, hi = {"lexical": (0.6, 4), "dense": (12, 60), "cross": (0.6, 4), "ours": (4, 40)}[fam]
        return round(lo + (hi - lo) * h(self.seed, system, on, "gb"), 1)

    # ------------------------------------------------------------------ facts, cells, tables
    def fact(self, paper: str, kind: str, about: str, measure: str, value: float | int | str, *, on: str = "",
             setting: dict | None = None, shown: str | None = None, unit: str = "", extra: dict | None = None,
             printed: bool = True, run_of: str = "") -> dict:
        dec = 0 if isinstance(value, int) else (3 if kind in ("result", "delta") and not unit else 1)
        if isinstance(value, str):
            canon = value
        else:
            canon = f"{value:.{dec}f}"
        f = {"id": f"F{len(self.facts) + 1}", "paper": paper, "kind": kind, "about": about, "measure": measure,
             "on": on, "setting": dict(setting or {}), "value": canon, "shown": shown or canon, "unit": unit,
             "extra": dict(extra or {}), "printed": printed, "run_of": run_of, "where": {}, "spans": []}
        self.facts.append(f)
        return f

    def num(self, f: dict, *, tail: str = "") -> dict:
        """A table cell that shows the fact's number, optionally followed by a spread, interval or mark."""
        return {"text": f["shown"] + tail, "fact": f["id"], "at": 0}

    def res(self, paper: str, system: str, on: str, measure: str, setting: dict | None = None, *, run_of: str = "",
            style: str = "plain", sig: bool = False) -> dict:
        v = self.score(system, on, measure, setting, run_of)
        extra: dict[str, Any] = {}
        tail = ""
        if style == "sd":
            extra["sd"] = self.spread(system, on, measure, run_of)
            tail = f" ± {extra['sd']:.3f}"
        elif style == "ci":
            half = round(0.012 + 0.02 * h(self.seed, "ci", system, on, measure), 3)
            extra["ci"] = [round(v - half, 3), round(v + half, 3)]
            tail = f" [{extra['ci'][0]:.3f}, {extra['ci'][1]:.3f}]"
        if sig:
            extra["sig"] = True
            tail = MARK["sig"] + tail
        f = self.fact(paper, "result", system, measure, v, on=on, setting=setting, extra=extra, run_of=run_of,
                      unit="%" if measure == "Judged@10" else "")
        return self.num(f, tail=tail)

    def stat(self, paper: str, about: str, measure: str, value: float | int, *, unit: str = "", on: str = "",
             setting: dict | None = None, sep: bool = False, tail: str = "", kind: str = "stat") -> dict:
        shown = f"{value:,}" if sep and isinstance(value, int) else None
        f = self.fact(paper, kind, about, measure, value, on=on, setting=setting, unit=unit, shown=shown)
        return self.num(f, tail=tail)

    def table(self, paper: str, caption: str, cols: list[list[str]], rows: list[dict], *, label_col: int = 0,
              layout: str = "pipe", notes: list[list[str]] | None = None, bold: dict[int, str] | None = None,
              cont: int = 0, damage: dict | None = None, kind: str = "results", grouping: str = "") -> str:
        p = self.papers[paper]
        tid = f"{paper}/T{len(p['tables']) + 1}"
        by = {f["id"]: f for f in self.facts}
        for ci, how in (bold or {}).items():                      # mark the best value of a column in bold
            vals = [(float(by[r["cells"][ci]["fact"]]["value"]), ri) for ri, r in enumerate(rows)
                    if r["cells"][ci] and r["cells"][ci]["fact"]]
            if vals:
                best = (max if how == "max" else min)(vals)[1]
                c = rows[best]["cells"][ci]
                c["text"], c["at"], c["bold"] = f"**{c['text']}**", c["at"] + 2, True
        for ri, r in enumerate(rows):
            r.setdefault("group", "")
            r.setdefault("marks", [])
            for ci, c in enumerate(r["cells"]):
                if c and c["fact"]:
                    f = by[c["fact"]]
                    f["where"] = {"table": tid, "row": ri, "col": ci}
                    f["label"] = r["cells"][label_col]["text"]
                    f["group"], f["marks"], f["header"] = r["group"], list(r["marks"]), cols[ci]
        self.tables[tid] = {"id": tid, "paper": paper, "n": len(p["tables"]) + 1, "caption": caption, "cols": cols,
                            "rows": rows, "label_col": label_col, "layout": layout, "notes": notes or [],
                            "cont": cont, "damage": damage, "kind": kind, "grouping": grouping}
        p["tables"].append(tid)
        return tid

    def figure(self, paper: str, caption: str, hidden: list[dict], shows: str) -> str:
        p = self.papers[paper]
        gid = f"{paper}/G{len(p['figures']) + 1}"
        for f in hidden:
            f["where"] = {"figure": gid}
        self.figures[gid] = {"id": gid, "paper": paper, "n": len(p["figures"]) + 1, "caption": caption,
                             "hidden": [f["id"] for f in hidden], "shows": shows}
        p["figures"].append(gid)
        return gid

    def paper(self, kind: str, line: dict, title: str, venue: str, year: int) -> dict:
        pid = f"P{self.next_paper}"
        self.next_paper += 1
        p = {"id": pid, "type": kind, "line": line["n"], "title": title, "authors": self.people(self.rng.randint(2, 4)),
             "year": year, "venue": venue, "tables": [], "figures": [], "sections": [], "cites": [], "flags": {}}
        self.papers[pid] = p
        done = sum(1 for x in line["papers"] if x.startswith("method"))
        line["papers"][f"method{done + 1}" if kind == "method" else kind] = pid
        return p

    def slot(self, f: dict, say: str, need: list[str]) -> dict:
        """A number the writer must state in prose: `say` holds the token {G12}; `need` = names its sentence keeps."""
        f["where"] = {"slot": True}
        return {"kind": "fact", "id": f["id"], "say": say.replace("{}", "{" + f["id"] + "}"), "need": need}


def lit(say: str, need: list[str]) -> dict:
    """A statement the writer must make with these exact words in it (a setup fact that is not a number)."""
    return {"kind": "literal", "say": say, "need": need}


def claim(say: str) -> dict:
    return {"kind": "claim", "say": say}


def sec(h_: str, guide: str, items: list[dict] | None = None, words: int = 160) -> dict:
    return {"h": h_, "guide": guide, "items": items or [], "words": words}


# ====================================================================== research lines

def sweep_here(line: dict, k: int) -> bool:
    """Is the depth curve of method paper k a table (else a figure without values)? Half of the papers in the first
    corpus; two in three with variety; always when a user asked a trend question."""
    if line.get("force_sweep"):
        return True
    return (line["n"] + k) % 3 != 0 if line.get("variety") else (line["n"] + k) % 2 == 1


def make_line(w: World, n: int, given: dict | None = None) -> dict:
    """One research line. `given` (request.py) fixes names: sets [A, B, Z], baselines [3], X [2], measures, depth."""
    rng = w.rng
    given = given or {}
    for nm in [*given.get("sets", []), *given.get("baselines", []), *given.get("X", [])]:
        w.used.add(nm.lower())
    sets = []
    for i in range(3):
        s = given["sets"][i] if given.get("sets") else w.name(SET_END, "-")
        w.entities[s] = {"kind": "testset", "shift": round(rng.uniform(-0.06, 0.06), 3),
                         "docs": rng.randrange(180_000, 9_400_000), "queries": rng.randrange(40, 260)}
        sets.append(s)
    fams = ["dense", "cross", "dense"]
    rng.shuffle(fams)
    base = []
    for i, fam in enumerate(fams):
        b = given["baselines"][i] if given.get("baselines") else w.name(SYS_END)
        w.entities[b] = {"kind": "system", "family": fam, "skill": round(rng.uniform(0.40, 0.52), 3),
                         "abbr": "".join(ch for ch in b if ch.isupper()) + b[-1].upper() + b[1].upper()}
        base.append(b)
    for s in ("BM25", "BM25+RM3"):
        w.entities[s].setdefault("skill", 0.355 if s == "BM25" else 0.378)
    xs = []
    for k in range(2):
        x = given["X"][k] if given.get("X") else w.name(SYS_END)
        for v, add in (("base", 0.0), ("large", 0.025)):
            w.entities[f"{x}-{v}"] = {"kind": "system", "family": "ours", "of": x,
                                      "skill": round(rng.uniform(0.47, 0.55) + add + 0.012 * k, 3)}
        xs.append(x)
    line = {"n": n, "sets": sets, "baselines": base, "X": xs, "measures": tuple(given.get("measures") or PAIRS[n % len(PAIRS)]),
            "depth": given.get("depth") or [100, 100, 50, 200][n % 4], "year": given.get("year") or 2019 + n % 6, "papers": {},
            "comps": rng.sample(COMPONENTS, 6), "team": w.name(["lab", "ir", "nlp", "search"], "-").lower(),
            "task": w.name(["Track", "Lab", "Challenge"], " ")}
    for s_ in sets:
        w.entities[s_]["base_depth"] = line["depth"]
    w.lines.append(line)
    return line


def refs(w: World, p: dict, line: dict, n: int = 9) -> None:
    pool = ["Probabilistic relevance models revisited", "Dense passage encoders for open-domain search",
            "Pooling bias in test collections", "Late interaction over contextual token vectors",
            "Reproducibility of neural ranking results", "Query expansion with pseudo-relevance feedback",
            "Significance testing in retrieval experiments", "Distilling cross-encoders into bi-encoders",
            "Evaluation measures for ranked lists", "Hard negative mining for retrievers",
            "Efficiency of multi-stage ranking pipelines", "Shallow versus deep judgment pools"]
    w.rng.shuffle(pool)
    out = [{"paper": c, "text": f"{', '.join(w.papers[c]['authors'])}. {w.papers[c]['title']}. "
                                f"{w.papers[c]['venue']}, {w.papers[c]['year']}."} for c in p["cites"]]
    for t in pool[:max(0, n - len(out))]:
        out.append({"paper": "", "text": f"{', '.join(w.people(2))}. {t}. {w.rng.choice(['SIGIR', 'ECIR', 'CIKM', 'TOIS', 'ICTIR'])}, "
                                         f"{w.rng.randint(2009, p['year'])}."})
    p["refs"] = out


def cite(p: dict, pid: str) -> str:
    """The citation token of another paper of the world, e.g. {C2} (filled as [2])."""
    if pid not in p["cites"]:
        p["cites"].append(pid)
    return "{C" + str(p["cites"].index(pid) + 1) + "}"


def cite_n(p: dict, pid: str) -> str:
    """The same citation as printed, e.g. [2], for tables and notes (code-made text takes no tokens)."""
    return "[" + cite(p, pid)[2:-1] + "]"


# ====================================================================== method papers

def method_paper(w: World, line: dict, k: int) -> None:
    X, (A, B, Z), (m1, m2) = line["X"][k], line["sets"], line["measures"]
    year = line["year"] + 1 + k
    base, large = f"{X}-base", f"{X}-large"
    style = ["html2", "flat2", "split", "joined"][(line["n"] + k) % 4]
    cond = ["footnote", "label", "footnote", "column"][(line["n"] * 2 + k) % 4]
    stated = line.get("user") or not (line["n"] % 4 == 1 and k == 0)   # one method paper in eight does not say what baselines use
    abbr = line["n"] % 3 == 2 and k == 1               # tables use abbreviations defined in the text
    p = w.paper("method", line, w.rng.choice([
        f"{X}: {w.rng.choice(['Robust', 'Data-Efficient', 'Fast', 'Calibrated'])} Re-Ranking for {domain(A)} Search",
        f"{w.rng.choice(['Improving', 'Rethinking', 'Scaling'])} Passage Re-Ranking with {X}",
        f"{X}: A {w.rng.choice(['Distilled', 'Late-Interaction', 'Hybrid'])} Ranker for {A} and {B}"]),
        w.rng.choice(["SIGIR", "ECIR", "CIKM", "ICTIR"]), year)
    pid, depth, deep = p["id"], line["depth"], 1000
    p["flags"] = {"layout": style, "cond": cond, "params_stated": stated, "abbr": abbr, "system": X}
    p["flags"]["sweep"] = sweep_here(line, k)
    d, t = {"params": "default", "depth": depth}, {"params": "tuned", "depth": depth}
    dd = {"params": "default", "depth": deep}
    lex = {"params": "default"}
    shown = (lambda s: w.entities[s]["abbr"]) if abbr else (lambda s: s)
    b = line["baselines"]
    arms: list[tuple[str, str, dict, list[str], str]] = [      # system, label, setting, marks, how params are known
        ("BM25", "BM25", lex, [], "setup"), ("BM25+RM3", "BM25+RM3", lex, [], "setup")]
    for s in b[:2 + (k == 0)]:
        arms.append((s, shown(s), dict(d) if stated else {"depth": depth}, [], "setup" if stated else "unstated"))
    prev = None
    if k == 1:
        prev = line["papers"]["method1"]
        arms.append((f"{line['X'][0]}-large", f"{line['X'][0]}-large", dict(d), [MARK["reported"]], "reported"))
    arms.append((base, base, dict(d), [], "setup"))
    arms.append((large, large, dict(d), [], "setup"))
    arms.append((large, large, dict(t), [MARK["tuned"]], cond))
    if (line["n"] + k) % 2 == 0:
        arms.append((large, large, dict(dd), [MARK["deep"]], cond))
    strong = max(w.score(s, A, m1, st) for s, _, st, _, _ in arms if w.entities[s]["family"] != "ours")

    def rows_for(cols_spec: list[tuple[str, str]]) -> list[dict]:
        out = []
        for s, label, st, marks, _how in arms:
            lab, mk = label, list(marks)
            extra_cells: list[dict] = []
            if cond == "label":
                if st.get("params") == "tuned":
                    lab, mk = f"{label} (tuned)", []
                elif st.get("depth") == deep:
                    lab, mk = f"{label} (top-{deep})", []
            elif cond == "column":
                mk = [m for m in mk if m == MARK["reported"]]
                extra_cells = [text(st.get("params", "–") if w.entities[s]["family"] != "lexical" or stated else "–"),
                               text(str(st["depth"]) if "depth" in st else "–")]
            cells = [text(lab + "".join(mk)), *extra_cells]
            for on, m in cols_spec:
                sig = w.entities[s]["family"] == "ours" and m == m1 and on == A and w.score(s, on, m, st) > strong + 0.01
                cells.append(w.res(pid, s, on, m, st, sig=sig))
            out.append({"cells": cells, "group": FAMILY[w.entities[s]["family"]], "marks": mk})
        return out

    notes = []
    if cond == "footnote":
        notes.append([MARK["tuned"], f"parameters tuned on the validation queries of {A}"])
        if any(MARK["deep"] in a[3] for a in arms):
            notes.append([MARK["deep"], f"re-ranks the top {deep:,} candidates instead of the top {depth}"])
    if prev:
        notes.append([MARK["reported"], f"values taken from {cite_n(p, prev)}"])
    notes.append([MARK["sig"], f"significantly better than the strongest baseline ({m1}, p < 0.05)"])
    lead = [["System"]] + ([["Params"], ["Depth"]] if cond == "column" else [])
    nlead = len(lead)
    main: list[str] = []
    if style == "split":
        for on in (A, B):
            rows = rows_for([(on, m1), (on, m2)])
            main.append(w.table(pid, f"Results on {on}. Best value per column in bold.", lead + [[m1], [m2]], rows,
                                notes=notes, bold={nlead: "max", nlead + 1: "max"}))
    else:
        spec = [(A, m1), (A, m2), (B, m1), (B, m2)]
        cols = lead + ([[on, m] for on, m in spec] if style != "joined" else [[f"{on} {m}"] for on, m in spec])
        main.append(w.table(pid, f"Main results on {A} and {B}. Best value per column in bold.", cols, rows_for(spec),
                            layout={"html2": "html", "flat2": "flat2", "joined": "pipe"}[style], notes=notes,
                            bold={nlead + i: "max" for i in range(4)},
                            grouping="rows" if style in ("html2", "joined") and line["n"] % 2 == 0 else ""))
    # setup table and facts
    enc, hw, test = w.rng.choice(ENCODERS), w.rng.choice(HARDWARE), w.rng.choice(TESTS)
    runs = w.rng.choice([3, 5, 5, 10])
    p["setup"] = {"encoder": enc, "hardware": hw, "test": test, "runs": runs, "depth": depth, "first_stage": "BM25"}
    f_depth = w.fact(pid, "setup", X, "candidates re-ranked per query", depth)
    f_runs = w.fact(pid, "setup", X, "runs per configuration", runs)
    setup_t = w.table(pid, "Experimental setup shared by all runs unless stated otherwise.",
                      [["Component"], ["Setting"]],
                      [{"cells": [text("First-stage retrieval"), text("BM25")]},
                       {"cells": [text("Encoder"), text(enc.split(" ", 1)[1])]},
                       {"cells": [text("Candidates re-ranked per query"), w.num(f_depth)]},
                       {"cells": [text("Runs per configuration"), w.num(f_runs)]},
                       {"cells": [text("Hardware"), text(hw)]},
                       {"cells": [text("Significance test"), text(test.split(" ", 1)[1])]}], kind="setup")
    # ablation
    comps = line["comps"][3 * k:3 * k + 3]
    with_delta = line["n"] % 2 == k
    arows = [{"cells": [text("Full model"), w.res(pid, large, A, m1, d), w.res(pid, large, A, m2, d)]}]
    full = w.score(large, A, m1, d)
    for c in comps:
        st = {**d, "without": c}
        cells = [text(f"w/o {c}"), w.res(pid, large, A, m1, st), w.res(pid, large, A, m2, st)]
        if with_delta:
            dv = round(w.score(large, A, m1, st) - full, 3)
            cells.append(w.num(w.fact(pid, "delta", large, f"change in {m1}", dv, on=A, setting=st,
                                      shown=f"{dv:+.3f}".replace("-", "−"))))
        arows.append({"cells": cells})
    if with_delta:
        arows[0]["cells"].append(text("–"))
    abl = w.table(pid, f"Ablation of {large} on {A} (default parameters, top {depth}).",
                  [["Variant"], [m1], [m2]] + ([[f"Δ {m1}"]] if with_delta else []), arows, kind="ablation")
    # efficiency
    unit_in_cell = line["n"] % 5 == 3
    erows = []
    for s in ("BM25", b[0], base, large):
        lat, gb = w.latency(s, depth), w.index_gb(s, A)
        fl = w.fact(pid, "stat", s, "latency per query", lat, unit="ms", on=A, setting={"depth": depth} if s not in ("BM25",) else {})
        fg = w.fact(pid, "stat", s, "index size", gb, unit="GB", on=A)
        erows.append({"cells": [text(shown(s) if s in b else s), w.num(fl, tail=" ms" if unit_in_cell else ""),
                                w.num(fg, tail=" GB" if unit_in_cell else "")]})
    eff = w.table(pid, f"Efficiency on {A}: mean latency per query at the default re-ranking depth, and index size.",
                  [["System"], ["Latency" + ("" if unit_in_cell else " (ms)")], ["Index size" + ("" if unit_in_cell else " (GB)")]],
                  erows, bold={1: "min"}, kind="efficiency")
    # out-of-domain, prose only
    fz = [w.fact(pid, "result", s, m1, w.score(s, Z, m1, st), on=Z, setting=st) for s, st in ((large, d), ("BM25", lex), (b[0], d if stated else {"depth": depth}))]
    # the effect of the number of re-ranked candidates: a table in half of the papers, only a plot in the others
    depths = sorted({10, 50, 100, 500, 1000, depth})
    sweep = sweep_here(line, k)
    if sweep:
        srows = [{"cells": [w.stat(pid, large, "candidates re-ranked", x, kind="setup", on=A),
                            w.res(pid, large, A, m1, {"params": "default", "depth": x}),
                            w.res(pid, large, A, m2, {"params": "default", "depth": x})]} for x in depths]
        sweep_item = {"kind": "table", "id": w.table(
            pid, f"{m1} and {m2} of {large} on {A} for different numbers of re-ranked candidates (default parameters).",
            [["Candidates re-ranked"], [m1], [m2]], srows, kind="sweep")}
    else:
        hidden = [w.fact(pid, "result", large, m1, w.score(large, A, m1, {"params": "default", "depth": x}), on=A,
                         setting={"params": "default", "depth": x}, printed=False) for x in depths if x not in (depth, deep)]
        sweep_item = {"kind": "figure", "id": w.figure(
            pid, f"{m1} of {large} on {A} as a function of the number of re-ranked candidates "
                 f"({', '.join(str(x) for x in depths)}).", hidden, "line plot; no values are printed")}
    best_default = max(((w.score(s, A, m1, st), lab) for s, lab, st, mk, _ in arms if st.get("params") != "tuned" and st.get("depth", depth) == depth))
    names_needed = [shown(s) for s in b[:2 + (k == 0)]]
    alias_items = [lit(f"{s} is abbreviated as {w.entities[s]['abbr']} in the tables", [s, f"({w.entities[s]['abbr']})"])
                   for s in b[:2] if abbr]
    cond_say = ("Unless stated otherwise, every neural run re-ranks the top {} BM25 candidates"
                + (" and all systems use default parameters" if stated else ""))
    cond_need = ["stated otherwise", "BM25"] + (["default parameters"] if stated else [])
    own_only = [] if stated else [lit(f"the {X} runs use default parameters (say this about the {X} runs only, not about the other systems)",
                                      [X, "default parameters"])]
    if not stated:
        p["flags"]["own_only"] = X
    p["sections"] = [
        sec("## Abstract", f"What {X} is (a re-ranker on top of BM25), that it is evaluated on {A} and {B} against lexical and neural baselines, and that it does well. No numbers.", words=150),
        sec("## 1 Introduction", "Motivation for multi-stage ranking, the gap this work addresses, three contributions.", words=330),
        sec("## 2 Related Work", "Lexical retrieval, dense retrievers, cross-encoders, evaluation practice. Use the citation tokens.",
            [claim("cite background work with the tokens {R1} to {R6}")] + ([claim(f"{line['X'][0]} was proposed in {cite(p, prev)}")] if prev else []), words=260),
        sec("## 3 Approach", f"How {X} scores query-passage pairs with {enc}; the base and large variants; training with {', '.join(comps)}.",
            [lit(f"the model is built on {enc}", [enc.split(' ', 1)[1]])], words=330),
        sec("## 4 Experimental Setup", "One short lead-in sentence only.", words=40),
        sec("### 4.1 Test collections and measures", f"The test collections {A}, {B} (in-domain) and {Z} (out-of-domain); the measures {m1} and {m2}.",
            [lit(f"{A} and {B} are the in-domain test collections and {Z} is used out-of-domain", [A, B, Z]),
             lit(f"effectiveness is measured with {m1} and {m2}", [m1, m2])], words=150),
        sec("### 4.2 Compared systems", "The baselines and the variants of the proposed system.",
            [lit(f"the baselines are BM25, BM25+RM3 and {', '.join(b[:2 + (k == 0)])}", ["BM25+RM3", *b[:2 + (k == 0)]]), *alias_items], words=150),
        sec("### 4.3 Implementation", "Implementation details; then the setup table.",
            [w.slot(w.fact(pid, "setup", X, "candidates re-ranked per query", depth), cond_say, cond_need), *own_only,
             w.slot(w.fact(pid, "setup", X, "runs per configuration", runs), "each configuration is trained {} times with different seeds", ["seeds"]),
             lit(f"significance is tested with {test}", [test.split(' ', 1)[1]]),
             *([lit(f"runs listed as tuned use parameters tuned on the validation queries of {A}", ["validation queries", "tuned"])]
               if cond != "footnote" else []),
             lit(f"all experiments ran on {hw}", [hw.split(' ', 1)[1]]),
             {"kind": "table", "id": setup_t}], words=170),
        sec("## 5 Results", "One short lead-in sentence only.", words=30),
        sec("### 5.1 Main results", "Walk the reader through the main results table(s) without repeating numbers.",
            [{"kind": "table", "id": x} for x in main] + ([claim(f"among runs with default parameters and the default depth, {best_default[1]} has the highest {m1} on {A}")] if stated else []), words=190),
        sec("### 5.2 Ablation", "What the ablation removes and that every component helps.", [{"kind": "table", "id": abl}], words=110),
        sec("### 5.3 Efficiency", "The cost of the re-ranker relative to BM25.", [{"kind": "table", "id": eff}], words=100),
        sec("### 5.4 Out-of-domain results and re-ranking depth", f"Results on {Z} are given in the text only; the {'table' if sweep else 'figure'} shows how the number of re-ranked candidates matters (describe no direction).",
            [w.slot(fz[0], f"on {Z}, {large} reaches a {m1} of {{}}", [Z, large, m1]),
             w.slot(fz[1], f"BM25 obtains a {m1} of {{}} on {Z}", [Z, "BM25", m1]),
             w.slot(fz[2], f"{b[0]} obtains {{}} {m1} on {Z}", [Z, b[0], m1]),
             sweep_item], words=170),
        sec("## 6 Limitations", "Dependence on the first stage, limited test collections, compute cost.", words=120),
        sec("## 7 Conclusion", "Summary and future work. No numbers.", words=120)]
    refs(w, p, line)


# ====================================================================== reproducibility papers

def comparison_paper(w: World, line: dict) -> None:
    (A, B, Z), (m1, m2), b = line["sets"], line["measures"], line["baselines"]
    m1p, m2p = line["papers"]["method1"], line["papers"]["method2"]
    year = line["year"] + 3
    p = w.paper("comparison", line, w.rng.choice([
        f"A Reproducibility Study of Neural Re-Rankers on {A} and {B}",
        f"Do Reported Gains Hold? Re-Evaluating {line['X'][0]} and {line['X'][1]}",
        f"Revisiting Re-Ranking Results on {A}: A Replication"]), "ECIR", year)
    pid, depth = p["id"], line["depth"]
    d, t, lex = {"params": "default", "depth": depth}, {"params": "tuned", "depth": depth}, {"params": "default"}
    runs = w.rng.choice([5, 10])
    x1, x2 = f"{line['X'][0]}-large", f"{line['X'][1]}-large"
    systems = ["BM25", "BM25+RM3", *b, x1, x2]
    over = w.table(pid, "Systems included in this study.", [["System"], ["Family"], ["First stage"], ["Source"]],
                   [{"cells": [text(s), text(FAMILY[w.entities[s]["family"]].replace("Proposed", "Cross-encoders")),
                               text("–" if w.entities[s]["family"] == "lexical" else "BM25"),
                               text("Anserini defaults" if s.startswith("BM25") else
                                    (cite_n(p, m1p) if s in (x1, *b) else cite_n(p, m2p)))]} for s in systems], kind="setup")
    rows = []
    for s in systems:
        own = pid if s in (x1, x2) else ""
        st = lex if w.entities[s]["family"] == "lexical" else d
        rows.append({"cells": [text(s)] + [w.res(pid, s, on, m, st, run_of=own, style="sd") for on in (A, B) for m in (m1, m2)],
                     "group": FAMILY[w.entities[s]["family"]].replace("Proposed", "Cross-encoders")})
    for s in (b[0], x1, x2):
        own = pid if s in (x1, x2) else ""
        rows.append({"cells": [text(f"{s} (tuned)")] + [w.res(pid, s, on, m, t, run_of=own, style="sd") for on in (A, B) for m in (m1, m2)],
                     "group": "Tuned on validation queries"})
    cont = len(rows) // 2 + 1 if line["n"] % 2 == 0 else 0
    main = w.table(pid, f"Effectiveness on {A} and {B}: mean ± standard deviation over {runs} runs.",
                   [["System"]] + [[on, m] for on in (A, B) for m in (m1, m2)], rows,
                   layout="html" if line["n"] % 4 < 2 else "flat2", cont=cont, grouping="rows" if line["n"] % 3 else "",
                   bold={i: "max" for i in range(1, 5)},
                   damage={"kind": ["shift", "fused"][line["n"] % 2], "row": 3} if line["n"] % 8 in (5, 6) else None)
    rrows = []
    for s, src in ((x1, m1p), (x2, m2p), (b[0], m1p)):
        rep = w.score(s, A, m1, d if w.papers[src]["flags"].get("params_stated", True) or s != b[0] else {"depth": depth})
        own = w.score(s, A, m1, d, pid if s in (x1, x2) else "")
        fr = w.fact(pid, "result", s, m1, rep, on=A, setting=d, extra={"reported_in": src})
        fo = w.fact(pid, "result", s, m1, own, on=A, setting=d, run_of=pid if s in (x1, x2) else "")
        dv = round(own - rep, 3)
        fd = w.fact(pid, "delta", s, f"change in {m1}", dv, on=A, setting=d, shown=f"{dv:+.3f}".replace("-", "−"))
        rrows.append({"cells": [text(s), w.num(fr), w.num(fo), w.num(fd)]})
    rep_t = w.table(pid, f"Reported versus reproduced {m1} on {A} (default parameters, top {depth}).",
                    [["System"], ["Reported"], ["Reproduced"], ["Δ"]], rrows, kind="reproduction")
    m3 = OTHER_CUT.get(m1, "nDCG@10")
    ci_t = w.table(pid, f"{m3} on {Z} with 95% confidence intervals (bootstrap over queries).",
                   [["System"], [m3]], [{"cells": [text(s), w.res(pid, s, Z, m3, lex if s.startswith("BM25") else d,
                                                                 run_of=pid if s in (x1, x2) else "", style="ci")]}
                                        for s in ("BM25", b[0], b[1], x1, x2)], bold={1: "max"})
    f_runs = w.fact(pid, "setup", "study", "runs per configuration", runs)
    f_depth = w.fact(pid, "setup", "study", "candidates re-ranked per query", depth)
    by = {f["id"]: f for f in w.facts}
    within = sum(1 for r in rrows if abs(float(by[r["cells"][3]["fact"]]["value"])) <= 0.01)
    f_within = w.fact(pid, "stat", "study", "systems reproduced within 0.010", within)
    p["flags"] = {"runs": runs, "conflicts": [x1, x2]}
    p["sections"] = [
        sec("## Abstract", f"A reproducibility study that re-runs {x1}, {x2} and common baselines on {A} and {B}. No numbers.", words=140),
        sec("## 1 Introduction", "Why reproducing reported gains matters; what is re-run.", words=300),
        sec("## 2 Background", "The original papers and their claims; use the citation tokens.",
            [claim(f"{line['X'][0]} was introduced in {cite(p, m1p)} and {line['X'][1]} in {cite(p, m2p)}"),
             claim("cite other background work with the tokens {R1} to {R5}")], words=230),
        sec("## 3 Experimental Setup", "One short lead-in sentence only.", words=30),
        sec("### 3.1 Systems", "The systems and where their implementations come from.", [{"kind": "table", "id": over}], words=110),
        sec("### 3.2 Protocol", "How every system is run.",
            [w.slot(f_runs, "every configuration is trained and evaluated {} times with different random seeds", ["random seeds"]),
             w.slot(f_depth, "all neural systems re-rank the top {} BM25 candidates", ["BM25"]),
             lit("rows labelled tuned use parameters tuned on the validation queries; all other rows use default parameters", ["default parameters", "validation queries"]),
             lit(f"{A} and {B} are the in-domain collections and {Z} is the out-of-domain collection", [A, B, Z])], words=170),
        sec("## 4 Results", "One short lead-in sentence only.", words=30),
        sec("### 4.1 Effectiveness", "Describe the effectiveness table without repeating numbers.", [{"kind": "table", "id": main}], words=170),
        sec("### 4.2 Reported versus reproduced", "Compare our runs with the published values.",
            [{"kind": "table", "id": rep_t},
             w.slot(f_within, f"{{}} of the three systems are reproduced within 0.010 {m1} of the reported value", [m1, "reported"])], words=150),
        sec("### 4.3 Out-of-domain", f"Results on {Z} with confidence intervals.", [{"kind": "table", "id": ci_t}], words=100),
        sec("## 5 Discussion", "Possible reasons for differences (seeds, preprocessing, checkpoints) and advice for reporting.", words=200),
        sec("## 6 Conclusion", "Summary. No numbers.", words=110)]
    refs(w, p, line)


# ====================================================================== shared-task notebooks

def notebook_paper(w: World, line: dict) -> None:
    (A, _B, _Z), b, team, task = line["sets"], line["baselines"], line["team"], line["task"]
    year = line["year"] + 2
    p = w.paper("notebook", line, f"{team.split('-')[0].capitalize()} at the {task} {year}: "
                                  f"{w.rng.choice(['Dense and Hybrid Runs', 'Re-Ranking with Distilled Models', 'Fusion of Lexical and Neural Runs'])}",
                w.rng.choice(["CLEF Working Notes", "TREC Notebook"]), year)
    pid = p["id"]
    campaign = f"{task} {year}"
    w.entities[campaign] = {"kind": "testset", "shift": round(w.rng.uniform(-0.05, 0.05), 3)}
    stem = team.split("-")[0]
    own = [f"{stem}-dense-1", f"{stem}-dense-1b", f"{stem}-hybrid", f"{stem}-bm25"]
    others = []
    teams = [w.name(["lab", "ir", "nlp", "group"], "-").lower() for _ in range(w.rng.randint(5, 7))]
    for tm in teams:
        for j in range(w.rng.randint(1, 3)):
            others.append((tm, f"{tm.split('-')[0]}-{w.rng.choice(['run', 'dense', 'rerank', 'fusion'])}{j + 1}"))
    others.append(("organisers", "BM25-baseline"))
    runs = [(team, r) for r in own] + others
    for i, (tm, r) in enumerate(runs):
        skill = (0.50 - 0.03 * i if tm == team and i < 3 else 0.37 if "bm25" in r.lower() else w.rng.uniform(0.36, 0.60))
        w.entities[r] = {"kind": "run", "family": "dense", "team": tm, "skill": round(skill, 3)}
    off = {"stage": "official"}
    ranked = sorted(runs, key=lambda x: -w.score(x[1], campaign, "nDCG@10", off))
    rows = []
    for i, (tm, r) in enumerate(ranked, 1):
        fr = w.fact(pid, "stat", r, "rank", i, on=campaign, setting=off)
        rows.append({"cells": [w.num(fr), text(tm), text(r), w.res(pid, r, campaign, "nDCG@10", off),
                               w.res(pid, r, campaign, "MRR@10", off), w.res(pid, r, campaign, "Judged@10", off)]})
    lead = w.table(pid, f"Official results of the {campaign}, ordered by nDCG@10.",
                   [["Rank"], ["Team"], ["Run"], ["nDCG@10"], ["MRR@10"], ["Judged@10 (%)"]], rows, label_col=2,
                   kind="leaderboard", cont=len(rows) // 2 if line["n"] % 4 == 3 else 0)
    val = {"stage": "validation"}
    stage = {own[0]: "BM25", own[1]: "BM25+RM3", own[2]: "BM25 + dense fusion", own[3]: "–"}
    vrows = [{"cells": [text(r), text(stage[r]), w.res(pid, r, campaign, "nDCG@10", val),
                        w.res(pid, r, campaign, "Recall@100", val)]} for r in own]
    val_t = w.table(pid, f"Our runs on the validation queries of the {campaign}.",
                    [["Run"], ["First stage"], ["nDCG@10"], ["Recall@100"]], vrows, bold={2: "max"})
    best = min(i for i, (tm, _r) in enumerate(ranked, 1) if tm == team)
    f_best = w.fact(pid, "stat", team, "best rank of own runs", best, on=campaign, setting=off)
    f_n = w.fact(pid, "stat", campaign, "submitted runs", len(runs), on=campaign)
    f_teams = w.fact(pid, "stat", campaign, "participating teams", len(teams) + 1, on=campaign)
    nq = w.rng.randrange(40, 90)
    f_q = w.fact(pid, "stat", campaign, "test queries", nq, on=campaign)
    p["flags"] = {"campaign": campaign, "own": own, "team": team}
    p["sections"] = [
        sec("## Abstract", f"Team {team} took part in the {campaign} with four runs. No numbers.", words=110),
        sec("## 1 Introduction", "The shared task, our goals, overview of the runs.", words=220),
        sec("## 2 Task and Data", "What participants had to do and how runs were judged.",
            [w.slot(f_q, "the organisers released {} test queries", ["test queries"]),
             w.slot(f_teams, "{} teams took part, the organisers' baseline included", ["teams"]),
             w.slot(f_n, "in total {} runs were submitted", ["runs"]),
             claim("cite task overview and background with the tokens {R1} to {R4}")], words=170),
        sec("## 3 Runs", f"The four runs {', '.join(own)}: what each does. {own[1]} is the same model as {own[0]} but on a BM25+RM3 first stage; {own[2]} fuses lexical and dense scores; {own[3]} is plain BM25.",
            [lit(f"{own[1]} differs from {own[0]} only in its first stage", [own[0], own[1]]),
             lit(f"{own[2]} is the hybrid run and {own[3]} the lexical run", [own[2], own[3]])], words=230),
        sec("## 4 Results", "One short lead-in sentence only.", words=30),
        sec("### 4.1 Validation", "Results on the validation queries, used to pick the submissions.", [{"kind": "table", "id": val_t}], words=110),
        sec("### 4.2 Official results", "The official leaderboard; validation and official scores are not comparable.",
            [{"kind": "table", "id": lead},
             w.slot(f_best, "our best run placed at rank {} of the official ranking", ["rank"]),
             lit("scores on the validation queries and official scores are computed on different query sets", ["validation queries"])], words=150),
        sec("## 5 Conclusion", "What worked, what did not. No numbers.", words=110)]
    refs(w, p, line, n=6)


# ====================================================================== resource papers and user studies

def resource_paper(w: World, line: dict) -> None:
    (A, B, Z), (m1, m2), b = line["sets"], line["measures"], line["baselines"]
    p = w.paper("resource", line, w.rng.choice([
        f"{A} and {B}: Two Test Collections for {domain(A)} and {domain(B)} Retrieval",
        f"Building {A}, {B} and {Z}: Reusable Test Collections with Deep Judgment Pools"]),
        "SIGIR (resource track)", line["year"])
    pid = p["id"]
    stats = {}
    for s in (A, B, Z):
        e = w.entities[s]
        pool = w.rng.choice([20, 50, 100])
        judg = e["queries"] * w.rng.randrange(60, 240)
        stats[s] = {"Documents": e["docs"], "Queries": e["queries"], "Relevance judgments": judg,
                    "Judgments per query": round(judg / e["queries"], 1), "Pool depth": pool}
    fields = list(stats[A])
    transposed = line["n"] % 4 != 0
    if transposed:
        cols = [["Statistic"], [A], [B], [Z]]
        rows = [{"cells": [text(fl)] + [w.stat(pid, s, fl.lower(), stats[s][fl], on=s, sep=True) for s in (A, B, Z)]} for fl in fields]
    else:
        cols = [["Collection"]] + [[fl] for fl in fields]
        rows = [{"cells": [text(s)] + [w.stat(pid, s, fl.lower(), stats[s][fl], on=s, sep=True) for fl in fields]} for s in (A, B, Z)]
    st_t = w.table(pid, "Statistics of the test collections.", cols, rows, kind="statistics")
    lex, d = {"params": "default"}, ({"params": "default", "depth": line["depth"]})
    m3 = "Recall@1000"
    brows = [{"cells": [text(s)] + [w.res(pid, s, on, m, lex if s.startswith("BM25") else d) for on in (A, B) for m in (m1, m3)]}
             for s in ("BM25", "BM25+RM3", b[0])]
    base_t = w.table(pid, f"Baseline effectiveness on {A} and {B}.",
                     [["System"]] + [[f"{on} {m}"] if line["n"] % 2 else [on, m] for on in (A, B) for m in (m1, m3)],
                     brows, layout="pipe" if line["n"] % 2 else "html")
    jrows = [{"cells": [text(s), w.res(pid, s, A, "Judged@10", lex if s.startswith("BM25") else d),
                        w.res(pid, s, B, "Judged@10", lex if s.startswith("BM25") else d)]} for s in ("BM25", "BM25+RM3", b[0], b[1])]
    j_t = w.table(pid, "Share of judged documents among the top 10 results.", [["System"], [f"{A} Judged@10 (%)"], [f"{B} Judged@10 (%)"]], jrows)
    assessors, pooled = w.rng.randrange(3, 14), w.rng.randrange(6, 19)
    kappa = round(w.rng.uniform(0.48, 0.83), 2)
    scale = w.rng.choice(SCALES)
    f_as = w.fact(pid, "setup", A, "assessors", assessors)
    f_po = w.fact(pid, "setup", A, "pooled systems", pooled)
    f_ka = w.fact(pid, "stat", A, "Fleiss' kappa", f"{kappa:.2f}")
    fig = w.figure(pid, f"Distribution of relevance labels in {A} and {B}.", [], "bar chart; no values are printed")
    p["flags"] = {"scale": scale, "transposed": transposed}
    p["setup"] = {"scale": scale}
    p["sections"] = [
        sec("## Abstract", f"Introduces the test collections {A}, {B} and {Z}. No numbers.", words=130),
        sec("## 1 Introduction", "Why new test collections are needed; what is released.", words=280),
        sec("## 2 Related Work", "Test collection construction and pooling; use the citation tokens.", [claim("cite background work with the tokens {R1} to {R6}")], words=220),
        sec("## 3 Building the Collections", "One short lead-in sentence only.", words=30),
        sec("### 3.1 Documents and queries", "Where documents and queries come from.", [{"kind": "table", "id": st_t}], words=160),
        sec("### 3.2 Relevance judgments", "How the judgments were made.",
            [w.slot(f_po, "the pools were built from the results of {} systems", ["pools"]),
             w.slot(f_as, "{} trained assessors judged the pooled documents", ["assessors"]),
             lit(f"relevance was judged on {scale}", [scale.split(' ', 1)[1]]),
             w.slot(f_ka, "agreement on a doubly judged sample reached a Fleiss' kappa of {}", ["kappa"]),
             {"kind": "figure", "id": fig}], words=190),
        sec("## 4 Baselines", "Baseline results and how complete the judgments are.",
            [{"kind": "table", "id": base_t}, {"kind": "table", "id": j_t}], words=170),
        sec("## 5 Limitations", "Pooling bias, domain coverage.", words=110),
        sec("## 6 Conclusion", "Summary and availability. No numbers.", words=100)]
    refs(w, p, line)


def user_paper(w: World, line: dict) -> None:
    A = line["sets"][0]
    ui = w.name(["Search", "Lens", "Desk", "View"])
    basis = "List UI"
    p = w.paper("user_study", line, w.rng.choice([
        f"Does {ui} Help Searchers? A User Study on {A}",
        f"{ui}: Evaluating an Answer-Panel Search Interface with Novice and Expert Users"]), "CHIIR", line["year"] + 2)
    pid = p["id"]
    rng = w.rng
    recruited = rng.randrange(36, 84)
    excluded = rng.randrange(2, 7)
    kept = recruited - excluded
    nov = kept // 2 + rng.randrange(-4, 5)
    counts = {"recruited": recruited, "excluded": excluded, "analysed": kept, "novice": nov, "expert": kept - nov}
    cf = {k: w.fact(pid, "stat", "participants", k, v) for k, v in counts.items()}
    c_t = w.table(pid, "Participants.", [["Group"], ["Participants"]],
                  [{"cells": [text(k.capitalize()), w.num(cf[k])]} for k in counts], kind="participants")
    rows = []
    vals: dict[tuple, float] = {}
    for g, gshift in (("All participants", 0.0), ("Novice", 9.0), ("Expert", -11.0)):
        for iface, ishift in ((ui, -7.5), (basis, 0.0)):
            tt = round(78 + gshift + ishift * (1.4 if g == "Novice" else 1.0) + rng.uniform(-4, 4), 1)
            sus = round(66 - gshift * 0.3 - ishift * 0.9 + rng.uniform(-3, 3), 1)
            ok = round(71 - gshift * 0.6 - ishift * 1.1 + rng.uniform(-3, 3), 1)
            st = {"group": g.lower()}
            vals[g, iface] = tt
            f1 = w.fact(pid, "result", iface, "task time", tt, unit="s", on=A, setting=st, extra={"sd": round(rng.uniform(9, 22), 1)})
            f2 = w.fact(pid, "result", iface, "SUS", sus, unit="points", on=A, setting=st, extra={"sd": round(rng.uniform(6, 14), 1)})
            f3 = w.fact(pid, "result", iface, "success rate", ok, unit="%", on=A, setting=st)
            rows.append({"cells": [text(iface), w.num(f1, tail=f" ± {f1['extra']['sd']}"), w.num(f2, tail=f" ± {f2['extra']['sd']}"),
                                   w.num(f3)], "group": g})
    main = w.table(pid, "Task time, usability and success per interface and participant group (mean ± standard deviation).",
                   [["Interface"], ["Task time (s)"], ["SUS"], ["Success rate (%)"]], rows,
                   layout="html" if line["n"] % 4 == 1 else "pipe", grouping="span" if line["n"] % 4 == 1 else "rows")
    trow = []
    for task_kind, tshift in (("Lookup tasks", -14.0), ("Exploratory tasks", 21.0)):
        cells = [text(task_kind)]
        for iface, ishift in ((ui, -6.0), (basis, 0.0)):
            f = w.fact(pid, "result", iface, "task time", round(80 + tshift + ishift + rng.uniform(-3, 3), 1), unit="s", on=A,
                       setting={"group": "all participants", "task": task_kind.lower()})
            cells.append(w.num(f))
        trow.append({"cells": cells})
    t_t = w.table(pid, "Mean task time in seconds by task type, all participants.", [["Task type"], [ui], [basis]], trow)
    test = rng.choice(TESTS)
    w.entities[ui] = {"kind": "interface"}
    p["flags"] = {"ui": ui, "basis": basis}
    p["setup"] = {"test": test}
    p["sections"] = [
        sec("## Abstract", f"A user study that compares the {ui} interface with a plain result list ({basis}) on {A}. No numbers.", words=130),
        sec("## 1 Introduction", "Why interface studies matter for search; research questions.", words=260),
        sec("## 2 Related Work", "Interactive IR studies; use the citation tokens.", [claim("cite background work with the tokens {R1} to {R6}")], words=200),
        sec("## 3 Study Design", "One short lead-in sentence only.", words=30),
        sec("### 3.1 Interfaces and tasks", f"{ui} shows an answer panel above the results; {basis} is a plain ranked list. Lookup and exploratory tasks over {A}.",
            [lit(f"{ui} is compared with {basis}", [ui, basis]), lit("participants solved lookup tasks and exploratory tasks", ["lookup tasks", "exploratory tasks"])], words=170),
        sec("### 3.2 Participants", "Recruitment and exclusion.",
            [w.slot(w.fact(pid, "stat", "participants", "recruited", recruited), "{} participants were recruited", ["recruited"]),
             w.slot(w.fact(pid, "stat", "participants", "excluded", excluded), "{} were excluded for failing attention checks", ["excluded"]),
             {"kind": "table", "id": c_t}], words=120),
        sec("### 3.3 Measures and analysis", "Task time, SUS, success rate; the statistical test.",
            [lit(f"differences are tested with {test}", [test.split(' ', 1)[1]]),
             lit("usability is measured with the System Usability Scale (SUS)", ["SUS"])], words=120),
        sec("## 4 Results", "Describe both tables without repeating numbers.", [{"kind": "table", "id": main}, {"kind": "table", "id": t_t}], words=220),
        sec("## 5 Limitations", "Sample, lab setting, task selection.", words=110),
        sec("## 6 Conclusion", "Summary. No numbers.", words=100)]
    refs(w, p, line)


def renumber(w: World) -> None:
    """Number each paper's tables in the order they appear in its sections (ids, facts and items follow)."""
    change: dict[str, str] = {}
    for p in w.papers.values():
        order = [it["id"] for s_ in p["sections"] for it in s_["items"] if it["kind"] == "table"]
        assert sorted(order) == sorted(p["tables"]), (p["id"], order, p["tables"])
        new = {old: f"{p['id']}/T{i}" for i, old in enumerate(order, 1)}
        change.update(new)
        moved = {new[old]: w.tables.pop(old) for old in order}
        for tid, t in moved.items():
            t["id"], t["n"] = tid, int(tid.rsplit("T", 1)[1])
            w.tables[tid] = t
        p["tables"] = [new[x] for x in order]
        for s_ in p["sections"]:
            for it in s_["items"]:
                if it["kind"] == "table":
                    it["id"] = new[it["id"]]
    for f in w.facts:
        if "table" in f["where"]:
            f["where"]["table"] = change[f["where"]["table"]]


def build(seed: int = 11, lines: int = 16, avoid: tuple[str, ...] = (), first: int = 21, variety: bool = False,
          requests: tuple[dict, ...] = ()) -> World:
    """`variety` (variety.py): section layouts from real papers and facts repeated in abstract, introduction, related
    work and conclusion. `requests` (request.py): user forms, each one line of three papers (method, follow-up
    method, reproduction) whose facts are fixed so that the user's answers hold. Without both the world is the same
    as before (same seed = same world)."""
    w = World(seed, avoid, first)
    for n in range(lines):
        line = make_line(w, n)
        line["variety"] = variety
        (resource_paper if n % 2 == 0 else user_paper)(w, line)
        method_paper(w, line, 0)
        method_paper(w, line, 1)
        comparison_paper(w, line)
        notebook_paper(w, line)
    if requests:
        from paperfactory.grow import request
        for i, r in enumerate(requests):
            line = request.line_for(w, lines + i, r)
            line["variety"] = variety
            method_paper(w, line, 0)
            method_paper(w, line, 1)
            comparison_paper(w, line)
            request.check(w, line, r)
    if variety:
        from paperfactory.grow import variety as variety_
        for p in w.papers.values():
            variety_.apply(w, p)
    renumber(w)
    return w
