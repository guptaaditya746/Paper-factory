"""Code checks of the section writer's output (no model). Every check returns problems in lint style:
`{"level", "where", "message", "fix", "paragraph", "check"}` (paper.schema.json `problems`); `paragraph` is the
section id a repair call can fix, or None.

The writer writes Markdown with these tokens (code fills them later):
  ⟦R12⟧ ... ⟦/R12⟧   a planted fact's sentence(s)          {R12} {R12.sd} {F3}   number slots
  {CITE:id} / {CITE:a,b}   citations                         [[T2]]                where table T2 goes

Section checks (`section(text, ctx)`):
  markers        the marker gate: every planned fact wrapped exactly once, no unknown or nested marker, no empty
                 span, the fact's own value slot inside its span; each placed table token exactly once, on its own
                 line; citations only from the paper's reference list; no typed [n] citation
  slots          fix 4b: every slot is known and allowed here (a planned fact, or a cell of a table the section saw)
  tables_seen    fix 1: "Table n" only for tables the section was shown; every placed or discussed table is referred to
  settings       fix 2: no significance test, correction, encoder/model or dataset other than the settings sheet's
                 and the paper's tables (outside introduction/related work, a model or dataset with a citation in the
                 same sentence is allowed there; a test never)
  ablations      fix 3: an ablated component or variant named in the text must be a sheet ablation or a table label
  free_numbers   fix 5: see `free_numbers`
  math           numbered equations and the algorithm box the plan asks for; no decimal inside maths or code
  banned         banned phrases and talk about markers or slots
Paper checks: `repeats` (fix 4a: a planted fact's wording is not repeated word for word in another section),
`xrefs` (Section / Table / Equation numbers exist), `final` (filled text: no token left, no blank where a token
was removed), `real_values` (no real published value from the range evidence is printed).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from paperfactory.text import canon, numbers_in

OPEN = re.compile(r"⟦([A-Z][A-Za-z0-9-]*)⟧")
CLOSE = re.compile(r"⟦/([A-Z][A-Za-z0-9-]*)⟧")
ANY_MARK = re.compile(r"⟦/?([^⟦⟧]*)⟧")
SLOT = re.compile(r"(?<![\\\w_^}])\{([A-Z][A-Za-z0-9-]*)(\.sd|\.diff|\.p)?\}")
SLOTLIKE = re.compile(r"(?<![\\\w_^}])\{([A-Z][A-Za-z0-9_.-]*)\}")
CITE = re.compile(r"\{CITE:([^{}]*)\}")
TABTOK = re.compile(r"\[\[(T\d+)\]\]")
TYPED_CITE = re.compile(r"(?<!\[)\[\s*\d+(?:\s*[,;–-]\s*\d+)*\s*\](?!\])")
TABLE_REF = re.compile(r"\bTables?\s+(\d+)((?:\s*(?:,|and|&|to|–|-)\s*\d+)*)")
MATH = re.compile(r"\$\$.*?\$\$|\$[^$\n]+\$", re.S)
CODE = re.compile(r"```.*?```", re.S)

MIN_SPAN_WORDS = 4          # a fact span is a sentence (subject, measure, data), not a bare number
BANNED = ("central claim of this paper", "in this paper we", "delve", "crucial", "notably", "it is worth noting",
          "pivotal", "landscape", "slot", "placeholder", "marker", "as given in the", "the provided")

TESTS = {
    "t-test": ["paired two-tailed t-test", "two-tailed paired t-test", "paired t-test", "paired t test",
               "two-tailed t-test", "student's t-test", "t-test", "t test"],
    "wilcoxon": ["wilcoxon signed-rank test", "wilcoxon signed rank test", "wilcoxon test", "wilcoxon"],
    "randomization": ["fisher's randomization test", "approximate randomization test", "randomization test",
                      "randomisation test", "permutation test"],
    "sign": ["sign test"],
    "bootstrap": ["bootstrap test", "paired bootstrap"],
    "tukey": ["tukey's hsd", "tukey hsd"],
    "anova": ["anova"],
}
CORRECTIONS = {"holm": ["holm-bonferroni", "holm–bonferroni", "holm correction", "holm-corrected", "holm"],
               "bonferroni": ["bonferroni"], "bh": ["benjamini-hochberg", "benjamini–hochberg"]}
MODELS = ["BERT", "monoBERT", "duoBERT", "RoBERTa", "ELECTRA", "DeBERTa", "T5", "monoT5", "duoT5", "Flan-T5", "MiniLM",
          "TinyBERT", "DistilBERT", "ColBERT", "ColBERTv2", "SPLADE", "TAS-B", "ANCE", "DPR", "Contriever", "E5",
          "GTR", "BGE", "LLaMA", "Llama", "Mistral", "GPT-3.5", "GPT-4", "RankGPT", "RankZephyr", "RankT5",
          "Sentence-BERT", "SBERT", "doc2query", "docT5query", "DeepCT", "uniCOIL"]
DATASETS = ["MS MARCO", "MS MARCO passage", "MS MARCO document", "TREC DL 2019", "TREC DL 2020",
            "TREC Deep Learning", "BEIR", "Robust04", "ClueWeb09", "ClueWeb12", "ClueWeb22", "Natural Questions",
            "TriviaQA", "HotpotQA", "FiQA", "NFCorpus", "SciFact", "ArguAna", "Touché", "TREC-COVID", "TREC COVID",
            "Quora", "MIRACL", "Mr. TyDi", "TREC CAsT", "Common Core", "GOV2", "CORD-19", "LoTTE", "Args.me",
            "TREC Washington Post", "Antique"]
ABLATION_TRIGGER = re.compile(r"\b(ablat\w*|variant\w*|w/o|removing|removed|remove|dropping|dropped|without the)\b",
                              re.I)
ABLATION_PHRASE = re.compile(r"\b(?:without(?: the| its)?|w/o|removing(?: the| its)?|removed(?: the| its)?|"
                             r"dropping(?: the| its)?|minus(?: the)?)\s+([A-Za-z][\w-]*(?:\s+[A-Za-z][\w-]*){0,2})", re.I)
STOP = {"the", "a", "an", "of", "and", "or", "to", "in", "on", "for", "with", "its", "their", "this", "that", "which",
        "is", "are", "was", "were", "be", "by", "any", "each", "all", "it", "loss", "model", "component", "module"}
REF_WORDS = r"(?:Sections?|Sec\.|Secs\.|§|Tables?|Tab\.|Figures?|Fig\.|Eqs?\.|Equations?|Algorithms?|Alg\.|Appendix|Steps?|Lines?)"
REF_CONTEXT = re.compile(REF_WORDS + r"\s*\(?\s*(?:\d+(?:\.\d+)?\)?\s*(?:,|and|&|to|–|-)?\s*\(?)*$")
SECTION_REF = re.compile(r"\b(?:Sections?|Sec\.|§)\s*(\d+)((?:\s*(?:,|and|&|to|–|-)\s*\d+)*)")
EQ_REF = re.compile(r"\b(?:Eqs?\.|Equations?)\s*\(?(\d+)\)?((?:\s*(?:,|and|&|to|–|-)\s*\(?\d+\)?)*)")


def problem(check: str, where: str, message: str, fix: str = "", section: str | None = None,
            level: str = "error") -> dict[str, Any]:
    return {"level": level, "where": where, "message": message, "fix": fix, "paragraph": section, "check": check}


@dataclass
class Ctx:
    """What the section checks need, built by writer.section_ctx from the plan, world, tables and sheet."""
    paper: str
    section: str                       # section id
    kind: str                          # section kind
    facts: list[str]                   # planned fact ids (markers) of this section
    value_slot: dict[str, str]         # fact id -> its value slot id (the fact id itself)
    allowed_slots: set[str]            # slot ids allowed here
    known_slots: set[str]              # every slot id of the world
    placed: dict[str, int]             # table id -> number, tables placed here
    seen: dict[str, int]               # table id -> number, every table the section was shown (placed + discussed)
    references: set[str]               # citable ids
    sheet: dict[str, Any]
    names: list[str]                   # every name to mask before looking for numbers (entities, sheet strings)
    datasets_ok: list[str]             # dataset names (and aliases) the paper may name
    models_ok: list[str]               # model / encoder / method names the paper may name
    labels_ok: list[str]               # ablation labels and table label cells
    sheet_numbers: set[str]            # canonical numbers the sheet allows in free text
    equations: int = 0                 # numbered equations this section must have
    algorithm: bool = False
    world_datasets: list[str] = field(default_factory=list)
    world_models: list[str] = field(default_factory=list)
    table_only: set[str] = field(default_factory=set)   # slots that may never be written in text (D2, D3, D4 value)
    span_names: dict[str, list[list[str]]] = field(default_factory=dict)  # fact -> name groups its span must hold


# ------------------------------------------------------------------ helpers
def strip_tokens(text: str, slot: str = " SLOT ", cite: str = " CITE ") -> str:
    """Text without markers, with slots and citations replaced (for reading the words)."""
    t = ANY_MARK.sub("", text)
    t = SLOT.sub(slot, t)
    t = CITE.sub(cite, t)
    return TABTOK.sub(" ", t)


def sentences(text: str) -> list[str]:
    """Rough sentences of marked or plain text (enough for per-sentence rules; never used for positions)."""
    t = CODE.sub(" ", text)
    t = MATH.sub(" MATH ", t)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z⟦{\[(])|\n\s*\n", t)
    return [p.strip() for p in parts if p.strip()]


def _find_names(text: str, names: list[str]) -> list[tuple[int, int, str]]:
    """Leftmost-longest, case-insensitive whole-word matches of names."""
    if not names:
        return []
    alts = "|".join(re.escape(n) for n in sorted(set(names), key=len, reverse=True))
    rx = re.compile(rf"(?<![\w-])(?:{alts})(?![\w])", re.I)
    return [(m.start(), m.end(), m.group()) for m in rx.finditer(text)]


def _covered(mention: str, allowed: list[str]) -> bool:
    m = mention.lower()
    for a in allowed:
        a = a.lower()
        if m == a or re.search(rf"(?<![\w]){re.escape(m)}(?![\w])", a) or re.search(rf"(?<![\w]){re.escape(a)}(?![\w])", m):
            return True
    return False


def _family(text: str, families: dict[str, list[str]]) -> set[str]:
    out = set()
    low = text.lower()
    for fam, names in families.items():
        for n in names:
            if re.search(rf"(?<![\w]){re.escape(n)}(?![\w])", low):
                out.add(fam)
                break
    return out


def _mentions(text: str, families: dict[str, list[str]]) -> list[tuple[str, str]]:
    """(family, surface) for each mention, leftmost-longest over all families."""
    pairs = [(n, fam) for fam, ns in families.items() for n in ns]
    alts = "|".join(re.escape(n) for n, _ in sorted(pairs, key=lambda x: len(x[0]), reverse=True))
    fam_of = {n: f for n, f in pairs}
    return [(fam_of[m.group().lower()], m.group()) for m in re.finditer(rf"(?<![\w-])(?:{alts})(?![\w])", text, re.I)
            if m.group().lower() in fam_of]


# ------------------------------------------------------------------ marker gate
def markers(text: str, ctx: Ctx) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    where = f"{ctx.paper} › {ctx.section}"
    err = lambda chk, msg, fix="": out.append(problem(chk, where, msg, fix, ctx.section))  # noqa: E731
    stack: list[tuple[str, int]] = []
    spans: dict[str, list[tuple[int, int]]] = {}
    for m in ANY_MARK.finditer(text):
        tok = m.group(0)
        o, c = OPEN.fullmatch(tok), CLOSE.fullmatch(tok)
        if o:
            if stack:
                err("nested-span", f"⟦{o.group(1)}⟧ opens inside ⟦{stack[-1][0]}⟧", "close one span before the next")
            stack.append((o.group(1), m.end()))
        elif c:
            if not stack or stack[-1][0] != c.group(1):
                err("unmatched-span", f"⟦/{c.group(1)}⟧ closes no open ⟦{c.group(1)}⟧", "pair every marker")
                continue
            fid, start = stack.pop()
            spans.setdefault(fid, []).append((start, m.start()))
        else:
            err("bad-marker", f"{tok!r} is not a marker of the form ⟦R12⟧ or ⟦/R12⟧", "use the fact ids given")
    for fid, _ in stack:
        err("unclosed-span", f"⟦{fid}⟧ is never closed", f"end the sentence with ⟦/{fid}⟧")
    stray = ANY_MARK.sub("", text)
    for ch in "⟦⟧":
        if ch in stray:
            i = stray.index(ch)
            err("bad-marker", f"a stray {ch} outside any marker: {stray[max(0, i - 30):i + 10]!r}",
                "write markers only as ⟦ID⟧ and ⟦/ID⟧")
    for fid, ss in spans.items():
        if fid not in ctx.facts:
            err("unknown-span", f"⟦{fid}⟧ is not a fact of this section", "wrap only the facts listed for this section")
            continue
        if len(ss) > 1:
            err("repeated-span", f"⟦{fid}⟧ appears {len(ss)} times", "state each fact once in this section")
        for a, b in ss:
            inner = text[a:b]
            words = strip_tokens(inner, slot=" ", cite=" ").split()
            if not words and not SLOT.search(inner):
                err("empty-span", f"⟦{fid}⟧ is empty", "put the sentence that states the fact between the markers")
            elif len(words) < MIN_SPAN_WORDS:
                err("thin-span", f"⟦{fid}⟧ wraps only {inner.strip()!r}", "wrap the whole sentence that states the "
                    "fact (what was measured, on which data), not just the number")
            vs = ctx.value_slot.get(fid)
            if vs and not any(m.group(1) + (m.group(2) or "") == vs for m in SLOT.finditer(inner)):
                err("slot-outside-span", f"the value slot {{{vs}}} is not inside ⟦{fid}⟧...⟦/{fid}⟧",
                    f"write {{{vs}}} inside the span of {fid}")
    for fid in ctx.facts:
        if fid not in spans:
            err("missing-span", f"fact {fid} is not stated (no ⟦{fid}⟧...⟦/{fid}⟧)",
                f"add one sentence that states {fid}, wrapped in its markers")
    toks = [m.group(1) for m in TABTOK.finditer(text)]
    for tid in ctx.placed:
        n = toks.count(tid)
        if n != 1:
            err("table-token", f"[[{tid}]] appears {n} times; it must appear once", f"put [[{tid}]] on its own line once")
    for tid in set(toks) - set(ctx.placed):
        err("table-token", f"[[{tid}]] is not a table placed in this section", f"remove [[{tid}]]")
    for m in TABTOK.finditer(text):
        line = text[text.rfind("\n", 0, m.start()) + 1:text.find("\n", m.end()) if "\n" in text[m.end():] else len(text)]
        if line.strip() != m.group(0):
            err("table-token", f"[[{m.group(1)}]] shares its line with text", f"put [[{m.group(1)}]] on its own line")
    for m in CITE.finditer(text):
        for rid in [x.strip() for x in m.group(1).split(",")]:
            if rid not in ctx.references:
                err("unknown-citation", f"{{CITE:{rid}}} is not in the paper's reference list",
                    "cite only the ids listed under references")
    body = MATH.sub(" ", CODE.sub(" ", text))
    for m in re.finditer(r"(?m)^#+\s.*$", body):
        err("heading-in-body", f"the body holds a heading line {m.group()[:50]!r}",
            "write no headings; code adds the section heading (bold run-in headings are fine)")
    for m in TYPED_CITE.finditer(body):
        err("typed-citation", f"{m.group()!r} is a typed citation number", "cite with {CITE:id}; code numbers them")
    return out


# ------------------------------------------------------------------ fix 4b: slots
def slots(text: str, ctx: Ctx) -> list[dict[str, Any]]:
    out = []
    where = f"{ctx.paper} › {ctx.section}"
    for m in SLOTLIKE.finditer(text):
        sid = m.group(1)
        if m.group(0).startswith("{CITE"):
            continue
        if sid in ctx.table_only:
            out.append(problem("table-only-slot", where, f"{{{sid}}} is written in the text, but this value may appear "
                               "only in its table (or, for a relative fact, only as a difference)",
                               f"remove {{{sid}}} from the text; you may name the system and say in words how it "
                               "does, without the number", ctx.section))
        elif sid not in ctx.known_slots:
            out.append(problem("unknown-slot", where, f"{{{sid}}} is not a known number slot",
                               "use only the slot tokens given; write no number yourself", ctx.section))
        elif sid not in ctx.allowed_slots:
            out.append(problem("slot-not-here", where, f"{{{sid}}} belongs to no fact or table of this section",
                               "use only this section's slots and the cells of the tables shown to you", ctx.section))
    return out


# ------------------------------------------------------------------ fix 1: tables seen
def _ref_numbers(m: re.Match[str]) -> list[int]:
    nums = [int(m.group(1))] + [int(x) for x in re.findall(r"\d+", m.group(2) or "")]
    if m.group(2) and re.search(r"to|–|-", m.group(2)) and len(nums) == 2:
        nums = list(range(nums[0], nums[1] + 1))
    return nums


def tables_seen(text: str, ctx: Ctx) -> list[dict[str, Any]]:
    out = []
    where = f"{ctx.paper} › {ctx.section}"
    seen_nums = set(ctx.seen.values())
    referred = set()
    for m in TABLE_REF.finditer(strip_tokens(text)):
        for n in _ref_numbers(m):
            referred.add(n)
            if n not in seen_nums:
                out.append(problem("table-not-seen", where, f"the text refers to Table {n}, which this section was "
                                   "not shown", "refer only to the tables given in this section's input", ctx.section))
    for tid, n in ctx.seen.items():
        if n not in referred:
            out.append(problem("table-not-discussed", where, f"Table {n} ({tid}) is given but never referred to",
                               f"discuss Table {n} and refer to it as \"Table {n}\"", ctx.section))
    return out


# ------------------------------------------------------------------ fix 2: settings sheet
def settings(text: str, ctx: Ctx) -> list[dict[str, Any]]:
    out = []
    where = f"{ctx.paper} › {ctx.section}"
    sheet = ctx.sheet
    test_fam = _family(sheet.get("significance_test") or "", TESTS)
    corr_fam = _family(sheet.get("correction") or "", CORRECTIONS)
    exempt_kinds = ("intro", "related")
    model_names = sorted(set(MODELS) | set(ctx.world_models))
    data_names = sorted(set(DATASETS) | set(ctx.world_datasets))
    for s in sentences(strip_tokens(text, slot=" SLOT ", cite=" CITE ")):
        cited = "CITE" in s and ctx.kind in exempt_kinds
        for fam, surface in _mentions(s, TESTS):
            if fam not in test_fam:
                out.append(problem("settings-test", where, f"names the test {surface!r}; the settings sheet says "
                                   f"{sheet.get('significance_test')!r}", "name only the sheet's significance test",
                                   ctx.section))
        for fam, surface in _mentions(s, CORRECTIONS):
            if fam not in corr_fam:
                out.append(problem("settings-correction", where, f"names the correction {surface!r}; the sheet says "
                                   f"{sheet.get('correction')!r}", "name only the sheet's correction", ctx.section))
        if cited:
            continue
        for _, _, surface in _find_names(s, model_names):
            if not _covered(surface, ctx.models_ok):
                out.append(problem("settings-model", where, f"names the model {surface!r}, which is not the sheet's "
                                   "encoder or first stage and not in the paper's tables",
                                   "name only the models of the settings sheet and the tables", ctx.section))
        for _, _, surface in _find_names(s, data_names):
            if not _covered(surface, ctx.datasets_ok):
                out.append(problem("settings-dataset", where, f"names the dataset {surface!r}, which is not in the "
                                   "settings sheet or the tables", "name only the sheet's datasets", ctx.section))
    return out


# ------------------------------------------------------------------ fix 3: ablations
def _content(words: str) -> set[str]:
    return {w.lower().rstrip("s") for w in re.findall(r"[A-Za-z][\w-]*", words) if w.lower() not in STOP and len(w) > 2}


def ablations(text: str, ctx: Ctx) -> list[dict[str, Any]]:
    out = []
    where = f"{ctx.paper} › {ctx.section}"
    label_words = set()
    for lab in ctx.labels_ok:
        label_words |= _content(lab)
    for s in sentences(strip_tokens(text)):
        if not ABLATION_TRIGGER.search(s):
            continue
        for m in ABLATION_PHRASE.finditer(s):
            words = _content(m.group(1))
            if words and not words & label_words:
                out.append(problem("ablation-unknown", where, f"names the ablation {m.group(0)!r}, which no table "
                                   "row or sheet ablation contains", "name only the ablations of the tables and the "
                                   "settings sheet", ctx.section))
    return out


# ------------------------------------------------------------------ fix 5: numbers in free text
def free_numbers(text: str, ctx: Ctx) -> list[dict[str, Any]]:
    """Free text holds no result numbers. After removing markers, slots and citations, and masking every entity,
    vocabulary and settings-sheet name (digits inside names such as "T5-base", "TREC DL 2019" or "nDCG@10" are not
    numbers), each remaining number must be one of:
      - a year (a whole number from 1950 to 2035);
      - a cross-reference number: right after Section/Sec./§, Table, Figure, Eq./Equation, Algorithm, Appendix,
        Step, Line (also lists such as "Sections 3 and 4", "Eq. (2)");
      - a list or enumeration number: "1." or "1)" at the start of a line, or "(1)" with one digit;
      - a settings-sheet value: a depth, the number of runs, or alpha (the sheet's only allowed decimal);
      - inside display or inline maths ($...$) or a code block: whole numbers only (indices, \\tag{n}, loop bounds).
    Everything else (any other decimal or whole number) is an error: numbers come only through slots."""
    out = []
    where = f"{ctx.paper} › {ctx.section}"
    t = ANY_MARK.sub("", text)
    t = SLOT.sub(" ", t)
    t = CITE.sub(" ", t)
    t = TABTOK.sub(" ", t)

    def blank(m: re.Match[str]) -> str:
        inner = m.group(0)
        for d in re.findall(r"(?<![\w.])\d+\.\d+", inner):
            out.append(problem("math-decimal", where, f"a decimal number {d} inside maths or code",
                               "use symbols, not decimal numbers, in equations and the algorithm", ctx.section))
        return " " * len(inner)
    t = CODE.sub(blank, t)
    t = MATH.sub(blank, t)
    for a, b, _ in sorted(_find_names(t, ctx.names), key=lambda x: -x[0]):
        t = t[:a] + " " * (b - a) + t[b:]
    t = re.sub(r"\b[\w-]*@\d+", lambda m: " " * len(m.group()), t)          # cutoffs: nDCG@10, R@1000
    for a, b, v in numbers_in(t):
        raw = t[a:b]
        before = t[max(0, a - 40):a]
        line_start = t.rfind("\n", 0, a) + 1
        if "." not in raw and "," not in raw and 1950 <= int(v.lstrip("-") or 0) <= 2035 and not v.startswith("-"):
            continue
        if REF_CONTEXT.search(before):
            continue
        if re.fullmatch(r"\s*(?:[-*]\s*)?", t[line_start:a]) and re.match(r"[.)]\s", t[b:b + 2]):
            continue
        if re.fullmatch(r"\d", raw) and t[a - 1:a] == "(" and t[b:b + 1] == ")":
            continue
        if v in ctx.sheet_numbers or canon(raw) in ctx.sheet_numbers:
            continue
        ctxt = t[max(0, a - 30):b + 10].replace("\n", " ").strip()
        out.append(problem("typed-number", where, f"the number {raw!r} is written directly (…{ctxt}…)",
                           "write numbers only as the slot tokens given; give no other figure", ctx.section))
    return out


# ------------------------------------------------------------------ equations, algorithm, banned phrases
def math(text: str, ctx: Ctx) -> list[dict[str, Any]]:
    out = []
    where = f"{ctx.paper} › {ctx.section}"
    tags = [int(x) for x in re.findall(r"\\tag\{(\d+)\}", text)]
    displays = re.findall(r"\$\$.*?\$\$", text, re.S)
    if ctx.equations:
        if sorted(tags) != list(range(1, ctx.equations + 1)) or len(displays) < ctx.equations:
            out.append(problem("equations", where, f"has equation tags {tags}; the plan asks for {ctx.equations} "
                               f"numbered display equations tagged 1..{ctx.equations}",
                               "write each equation as $$ ... \\tag{n} $$", ctx.section))
    elif tags:
        out.append(problem("equations", where, "numbered equations outside the planned section", "remove the \\tag",
                           ctx.section))
    if ctx.algorithm and not re.search(r"```text\s*\nAlgorithm 1:", text):
        out.append(problem("algorithm", where, "the algorithm box is missing", "add a ```text block starting with "
                           "'Algorithm 1: <name>'", ctx.section))
    return out


def banned(text: str, ctx: Ctx) -> list[dict[str, Any]]:
    low = strip_tokens(text, slot=" ", cite=" ").lower()
    return [problem("banned-phrase", f"{ctx.paper} › {ctx.section}", f"uses the banned phrase {b!r}",
                    "rephrase without it", ctx.section) for b in BANNED if b in low]


def length(text: str, words: int, ctx: Ctx) -> list[dict[str, Any]]:
    n = len(strip_tokens(CODE.sub(" ", text)).split())
    if words and n < 0.5 * words:
        return [problem("length", f"{ctx.paper} › {ctx.section}", f"{n} words for a target of {words}",
                        "write closer to the target length", ctx.section, level="warning")]
    return []


def span_names(text: str, ctx: Ctx) -> list[dict[str, Any]]:
    """A planted sentence names what its level needs (writer.name_groups): one name of each group inside the span,
    e.g. a D1 result's system, dataset and measure."""
    out = []
    for m in re.finditer(r"⟦([A-Z][A-Za-z0-9-]*)⟧(.*?)⟦/\1⟧", text, re.S):
        groups = ctx.span_names.get(m.group(1), [])
        inner = strip_tokens(m.group(2), slot=" ", cite=" ")
        miss = [g[0] for g in groups if g and not _has_name(inner, g)]
        if miss:
            out.append(problem("span-names", f"{ctx.paper} › {ctx.section}", f"the sentence of {m.group(1)} does "
                               f"not name {', '.join(repr(x) for x in miss)}", f"name {', '.join(miss)} inside "
                               f"⟦{m.group(1)}⟧...⟦/{m.group(1)}⟧ (one sentence)", ctx.section))
    return out


SECTION_CHECKS = ("markers", "slots", "tables_seen", "settings", "ablations", "free_numbers", "math", "banned",
                  "span_names")


def section(text: str, ctx: Ctx, words: int = 0) -> list[dict[str, Any]]:
    out = []
    for name in SECTION_CHECKS:
        out += globals()[name](text, ctx)
    return out + length(text, words, ctx)


# ------------------------------------------------------------------ paper checks
def _norm_words(text: str) -> list[str]:
    t = ANY_MARK.sub(" ", text)
    t = CITE.sub(" ", t)
    return re.findall(r"\{[A-Z][\w.-]*\}|[\w@-]+", t.lower())


def repeats(sections: list[tuple[str, str]], fact_spans: dict[str, list[tuple[str, str]]], n: int = 8
            ) -> list[dict[str, Any]]:
    """Fix 4a. sections: (section id, marked text) in order. fact_spans: fact id -> [(section id, span text)].
    A planted fact's span may not share n consecutive words (slots count as words) with another section."""
    out = []
    grams = {}
    for sid, text in sections:
        w = _norm_words(text)
        grams[sid] = {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}
    order = [sid for sid, _ in sections]
    for fid, spans in fact_spans.items():
        for sid, span in spans:
            w = _norm_words(span)
            mine = {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}
            for other in order:
                if other == sid or not mine & grams[other]:
                    continue
                later = sid if order.index(sid) > order.index(other) else other
                g = " ".join(sorted(mine & grams[other])[0])
                out.append(problem("repeated-fact", f"{later}", f"the wording of fact {fid} in '{sid}' is repeated "
                                   f"word for word in '{other}' (\"{g}\")", "state the fact in new words here",
                                   later))
    uniq = {(p["paragraph"], p["message"]): p for p in out}
    return list(uniq.values())


def xrefs(text: str, n_sections: int, n_tables: int, n_equations: int, where: str) -> list[dict[str, Any]]:
    """Section, Table and Equation numbers in the filled text exist."""
    out = []
    for rx, top, what in ((SECTION_REF, n_sections, "Section"), (TABLE_REF, n_tables, "Table"),
                          (EQ_REF, n_equations, "Equation")):
        for m in rx.finditer(text):
            for k in _ref_numbers(m):
                if not 1 <= k <= top:
                    out.append(problem("xref", where, f"refers to {what} {k}, but the paper has {top}",
                                       f"refer only to existing {what.lower()}s"))
    return out


LEFTOVER = re.compile(r"⟦|⟧|\{CITE|\[\[T\d|(?<![\\\w_^}])\{[A-Z][A-Za-z0-9-]*(?:\.sd|\.diff|\.p)?\}")


def final(text: str, where: str) -> list[dict[str, Any]]:
    """The filled Markdown: no marker, slot, citation or table token left; no blank where a token was removed."""
    out = []
    for m in LEFTOVER.finditer(text):
        out.append(problem("leftover-token", where, f"{text[m.start():m.start() + 12]!r} is left in the final text",
                           "every token must be filled"))
    prose = CODE.sub(" ", MATH.sub("MATH", text))   # maths reads as a word, so "rank $k$ ," is no gap
    for line in prose.split("\n"):
        if line.lstrip().startswith("|"):
            continue
        for m in re.finditer(r"\w( {2,})\w|\w \.|\( \)|\w ,", line):
            out.append(problem("blank-gap", where, f"a gap in the prose: {line[max(0, m.start() - 25):m.end() + 25]!r}",
                               "a token was removed or left empty here"))
    return out


def real_values(text: str, forbidden: list[float] | tuple[float, ...] | set[str], where: str
                ) -> list[dict[str, Any]]:
    """No real published value (range evidence: ranges.jsonl `sources` values) is printed in the paper. Compared
    as canonical numbers, so 0.5060 and .506 both match 0.506."""
    bad = {canon(str(v)) for v in forbidden}
    bad.discard(None)
    out = []
    for a, b, v in numbers_in(text):
        if v in bad and "." in text[a:b]:
            out.append(problem("real-value", where, f"prints {text[a:b]}, a real published value from the range "
                               "evidence", "draw the world value inside the range, never a real one"))
    return out


# ------------------------------------------------------------------ difficulty levels D1-D4 on the finished paper
LEVELS = ("D1", "D2", "D3", "D4")


def _value_rx(v: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\d.]){re.escape(v)}(?![\d])")


def _has_name(text: str, names: list[str]) -> bool:
    return any(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w])", text, re.I) for n in names if n)


def text_units(text: str) -> tuple[list[str], list[str]]:
    """(prose sentences, table body rows) of the final Markdown; headings, table header and rule lines are dropped.
    A table caption line counts as prose."""
    rule = re.compile(r"\|[\s:|-]+\|")
    lines = text.split("\n")
    rows, prose = [], []
    for i, line in enumerate(lines):
        if line.lstrip().startswith("|"):
            header = i + 1 < len(lines) and rule.fullmatch(lines[i + 1].strip())
            if not header and not rule.fullmatch(line.strip()):
                rows.append(line)
        elif not line.startswith("#"):
            prose.append(line)
    return sentences("\n".join(prose)), rows


def difficulty(text: str, specs: list[dict[str, Any]], where: str) -> list[dict[str, Any]]:
    """Per question fact: does the finished paper keep to its planned level? Each spec (writer.difficulty_specs):
    {fact, level, value: printed value, need: [[names], ...] (D1: one name of each group in the same sentence),
     avoid: [names] (D3: dataset names and setting values), diff: printed difference, other: printed other value}.
      D1  one sentence holds the value and a name of every group (method, dataset, measure)
      D2  the value string appears, and only inside table rows
      D3  the value appears; no sentence or table row holds both the value and the dataset or a setting value
      D4  the value string appears nowhere; the difference and the other value do
    Returns [{fact, level, ok, detail, sentences, rows}]."""
    sents, rows = text_units(text)
    out = []
    for sp in specs:
        if sp.get("value") is None:        # a test without a p-value: D1 needs only its names and verdict
            in_s, in_r, rx = list(sents), [], re.compile(r"(?!x)x")
        else:
            rx = _value_rx(sp["value"])
            in_s = [s for s in sents if rx.search(s)]
            in_r = [r for r in rows if rx.search(r)]
        lvl, ok, detail = sp["level"], False, ""
        if lvl == "D1":
            hits = [s for s in in_s if all(_has_name(s, g) for g in sp.get("need", []) if g)]
            ok = bool(hits)
            detail = f"{len(hits)} sentence(s) hold the value with every name" if ok else (
                f"no sentence holds {sp.get('value') or 'the statement'} together with "
                + " / ".join(g[0] for g in sp.get("need", []) if g) + f" ({len(in_s)} sentence(s) hold the value)")
        elif lvl == "D2":
            ok = bool(in_r) and not in_s
            detail = (f"value in {len(in_r)} table row(s) only" if ok else
                      f"value in {len(in_r)} table row(s) and {len(in_s)} sentence(s)")
        elif lvl == "D3":
            both = [u for u in in_s + in_r if _has_name(u, sp.get("avoid", []))]
            ok = bool(in_s or in_r) and not both
            detail = (f"value in {len(in_r)} row(s), {len(in_s)} sentence(s); none names its dataset or setting" if ok
                      else ("value not found" if not (in_s or in_r) else
                            f"{len(both)} sentence(s)/row(s) hold the value with its dataset or setting: "
                            f"{both[0][:90]!r}"))
        elif lvl == "D4":
            anywhere = rx.search(text)
            has_diff = bool(sp.get("diff")) and _value_rx(sp["diff"]).search(text)
            has_other = bool(sp.get("other")) and _value_rx(sp["other"]).search(text)
            ok = not anywhere and bool(has_diff) and bool(has_other)
            detail = ", ".join([f"value {'present' if anywhere else 'absent'}",
                                f"difference {sp.get('diff')} {'present' if has_diff else 'MISSING'}",
                                f"other value {sp.get('other')} {'present' if has_other else 'MISSING'}"])
        else:
            detail = f"unknown level {lvl}"
        out.append({"fact": sp["fact"], "level": lvl, "ok": ok, "detail": detail, "where": where,
                    "sentences": len(in_s), "rows": len(in_r)})
    return out


def difficulty_problems(results: list[dict[str, Any]], where: str) -> list[dict[str, Any]]:
    return [problem("difficulty", where, f"{r['fact']} ({r['level']}): {r['detail']}",
                    "keep the fact at its planned level (see the plan's Difficulty table)") for r in results
            if not r["ok"]]


def placements(plan: dict[str, Any], spans: list[dict[str, Any]], where: str) -> list[dict[str, Any]]:
    """Every planned placement has its recorded span: a sentence span in its section, or a row of its table.
    Returns [{fact, form, section, table, found}]."""
    out = []
    for s in plan["sections"]:
        for para in s["paragraphs"]:
            for pl in para["placements"]:
                if pl["form"] == "sentence":
                    found = any(sp["id"] == pl["fact"] and sp["form"] == "sentence" and sp["section"] == s["name"]
                                for sp in spans)
                else:
                    found = any(sp["id"] == pl["fact"] and sp["form"] == "table" and sp.get("table") == pl["table"]
                                for sp in spans)
                out.append({"fact": pl["fact"], "form": pl["form"], "section": s["name"], "table": pl.get("table"),
                            "found": found})
    return out
