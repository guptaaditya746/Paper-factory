"""Realism distribution check (data-quality metric 3): do synthetic papers read like real review papers?

Code only, no model calls. Per body paragraph it measures four properties, on text prepared the same way on both
sides:

    sent_len   mean words per sentence
    hedges     hedging words per 100 words (fixed list HEDGES)
    cites      citations per 100 words (CITATION patterns: [12], ^(4-5)^, (Smith et al., 2019), Smith (2019),
               "the Braliram 2023 study", "A v. B (Court, 2017)")
    numbers    numbers per 100 words (paperfactory.text.numbers_in, after names and citations are masked)

The fifth property, the share of each fact kind, comes from the blind reader (Part C); `chi2_cramers_v` takes two
count tables. `compare` runs the two-sample Kolmogorov-Smirnov test per property and the chi-square test, applies
the Holm correction over the 5 tests, and lists effect sizes (D, Cramer's V) first.

Preparation (same on both sides):
  1. Body paragraphs only: Markdown paragraphs (no headings, list items, table cells, captions), outside the
     sections in SKIP_SECTION (abstract, references, acknowledgements, ...), with >= MIN_WORDS words. At most
     MAX_PARAS paragraphs per paper, spread evenly over the body, so long papers do not dominate.
  2. Sentences: text.split_rules of the field pack with an empty world (no world names), so both sides split alike.
  3. "Invented world" sentences (`invented_world`) are dropped before measuring.
  4. Citations -> [CIT], then names -> [NAME] (synthetic: world names via text.alias_table / find_mentions;
     real: `generic_names`), then numbers -> [NUM]. Each placeholder counts as one word.

Measuring whole corpora (the 100 Webis papers against the made-up ones) is phase 6 and reads the Webis pack's
realism counts; the old field-pack runners (synth/real/kinds over bench_<field> folders, the Haiku fact-kind
reader) were removed with the field packs (7 Dec 2026). Sentences use text.split_rules(None, ...) (IR rules).
"""
from __future__ import annotations

import math
import random
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from paperfactory.text import (numbers_in, _split_unit, find_mentions, norm_text, normalize_paper)

PROPS = ("sent_len", "hedges", "cites", "numbers")
MIN_WORDS = 30
MAX_PARAS = 40
RESAMPLES, SEED = 2000, 0
METHOD = (f"body paragraphs only (>= {MIN_WORDS} words, <= {MAX_PARAS} per paper, evenly spaced); headings, lists, "
          "tables, captions and front/back matter removed; invented-world sentences dropped; citations, names and "
          "numbers masked as one-word placeholders. Mean intervals: percentile bootstrap over papers "
          f"({RESAMPLES} resamples, seed {SEED}, 95%).")

# ------------------------------------------------------------------ sections and paragraphs
SKIP_SECTION = re.compile(
    r"^\W*(?:\d+(?:\.\d+)*\.?\s+)?(?:abstract|keywords?|references?|bibliography|works cited|literature cited|"
    r"acknowledge?ments?|funding|financial support|conflicts? of interest|competing interests?|declarations?|"
    r"disclosures?|author(?:s'?|'s)? contributions?|data availability|code availability|ethics|ethical approval|"
    r"supplementary|supporting information|appendix|appendices|abbreviations|notes|endnotes|footnotes|"
    r"highlights|graphical abstract|consent|citation|copyright|licen[cs]e)\b", re.I)
SUMMARY = re.compile(r"^\W*(?:\d+(?:\.\d+)*\.?\s+)?summary\b", re.I)   # skipped only before the body (an abstract)
CAPTION = re.compile(r"^\W*(?:table|figure|fig\.|chart|box|panel)\s*[A-Z]?\d", re.I)


def _words(s: str) -> list[str]:
    return WORD.findall(s)


def body_paragraphs(md: str, max_paras: int = MAX_PARAS) -> list[tuple[str, str]]:
    """(section heading, paragraph text) of the paper's body paragraphs, in normalized text (text.normalize_paper).
    A heading at the top level (the title, "#") does not open a skipped section; any other heading sets the
    section, and paragraphs under a SKIP_SECTION heading are left out. A "Summary" section is left out only when it
    comes before the body (an abstract under another name); a closing "Summary" is body text. At most max_paras, evenly spaced."""
    p = normalize_paper(md)
    out: list[tuple[str, str]] = []
    section, skip, body, headings = "", False, False, 0
    for u in p.units:
        t = p.text[u.start:u.end]
        if u.kind == "heading":
            headings += 1
            if headings == 1 and not out:
                section, skip = t, bool(SKIP_SECTION.match(t))    # the title
                continue
            section = t
            skip = bool(SKIP_SECTION.match(t)) or (not body and bool(SUMMARY.match(t)))
            body = body or not skip
            continue
        if u.kind != "paragraph" or skip or CAPTION.match(t) or t.lstrip().startswith(("$$", "\\[", "<")):
            continue
        if len(_words(t)) >= MIN_WORDS:
            out.append((section, t))
    if len(out) > max_paras:
        idx = sorted({round(i * (len(out) - 1) / (max_paras - 1)) for i in range(max_paras)})
        out = [out[i] for i in idx]
    return out


# ------------------------------------------------------------------ invented-world sentences
_WORLD_NOUN = (r"(?:countr(?:y|ies)|jurisdictions?|(?:legal\s+)?systems?|settings?|worlds?|names?|trials?|"
               r"stud(?:y|ies)|drugs?|datasets?|benchmarks?|scenarios?|case\s+stud(?:y|ies)|labs?|laboratories|"
               r"entities|constructs?|contexts?|framework|exercise|analysis|materials?|alloys?|"
               r"models?|methods?|data)")
INVENTED_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("invented_noun", re.compile(r"\b(?:invented|fictional|fictitious|imaginary|made-up)(?!\s+(?:by|in|at|during)\b)"
                                 rf"\s+(?:\w+[\s-]+){{0,3}}?{_WORLD_NOUN}\b", re.I)),
    ("is_invented", re.compile(r"\b(?:is|are|were|was|been)\s+(?:all\s+|entirely\s+|wholly\s+)?"
                               r"(?:invented|fictional|fictitious|imaginary|made\s+up)\b(?!\s+(?:by|in\s+\d|at|during))", re.I)),
    ("hypothetical_world", re.compile(r"\bhypothetical\s+(?:\w+\s+)?(?:jurisdictions?|countr(?:y|ies)|legal\s+system|"
                                      r"framework|case\s+stud(?:y|ies)|trials|evaluation\s+studies|constructs?|"
                                      r"doctrinal\s+analysis|world)\b", re.I)),
    ("synthetic_world", re.compile(r"\b(?:this|a|the)\s+synthetic\s+(?:analysis|context|world|setting|dataset)\b|"
                                   r"\bin\s+a\s+synthetic\s+context\b", re.I)),
    ("no_real", re.compile(r"\bno\s+real\s+(?:legal\s+)?(?:system|country|jurisdiction|world|trial|stud)", re.I)),
    ("not_real", re.compile(r"\b(?:do|does|did)\s+not\s+(?:correspond|refer|relate)\s+to\s+any\s+real\b|"
                            r"\bnot\s+(?:derived\s+from|based\s+on|drawn\s+from)\s+real(?:-world)?\s+"
                            r"(?:clinical\s+)?(?:trials|data|cases|studies)\b|"
                            r"\b(?:carry|carries|extend|extends)\s+(?:over\s+)?to\s+(?:any\s+)?real\s+(?:legal\s+)?"
                            r"systems?\b|\bnon-standard\s+or\s+fictitious\b", re.I)),
]


def invented_world(sentence: str) -> str | None:
    """Name of the first rule a sentence matches when it says the world, its names or its studies are invented
    (a giveaway for synthetic papers), else None. Plain uses such as "real-world settings" or "synthetic data
    for training" do not match."""
    for name, pat in INVENTED_RULES:
        if pat.search(sentence):
            return name
    return None


# ------------------------------------------------------------------ citations
_YEAR = r"(?:1[6-9]|20)\d{2}[a-z]?"
_NOT_AUTHOR = (r"(?!(?:In|Since|By|Until|From|Before|After|During|Between|January|February|March|April|May|June|July|"
               r"August|September|October|November|December|Table|Figure|Section|Version|Phase|Spring|Summer|Autumn|"
               r"Fall|Winter|The|This|That|These|Those|Of|At|To|And|Or)\b)")
CITATION = re.compile("|".join([
    r"\[\s*\d+(?:\s*[-\u2013,;]\s*\d+)*\s*\]",                                  # [12], [3-5], [16, 17]
    r"\[\s*\d+(?:\s*[-\u2013,;]\s*\d+)*\s*,\s*(?:[A-Z][a-z]*\.?|[a-z]+\.?)\s*[\w.\u2013-]{1,12}\]",  # [12, Thm. 3]
    r"\[\s*[A-Z][A-Za-z+]{0,6}\s?\d{2}[a-z]?(?:\s*[,;]\s*[A-Z][A-Za-z+]{0,6}\s?\d{2}[a-z]?)*\s*\]",  # [CLRS09, AKS04]
    rf"\[\s*[A-Z][^\[\]]{{0,80}}\b{_YEAR}\s*\]|\[\s*{_YEAR}\s*\]",                   # [Bodwin et al., SODA 2018], [2009a]
    r"\[\^[\w-]+\]",                                                            # footnote [^12]
    r"\^\(?[\d,\s-]+\)?\^",                                                     # ^12^, ^(4-5,9)^
    r"<sup>[\d,\s-]+</sup>",
    rf"\(\s*(?:see\s+(?:also\s+)?|e\.g\.,?\s+|cf\.\s+|i\.e\.,?\s+)?[A-Z][^()]{{0,150}}?\b{_YEAR}\s*\)",   # (Smith et al., 2019; ...)
    # case name, optional reporter citation: Laper v. Dravun Media, Smith v. Jones, 123 F.3d 456
    r"\b[A-Z][\w'.&-]*(?:\s+(?:[A-Z][\w'.&-]*|of|the|and|for))*\s+v\.?\s+[A-Z][\w'.&-]*"
    r"(?:\s+(?:[A-Z&][\w'.&-]*|of|the|and|for))*(?:,\s+\d+\s+[A-Z][\w.\s]{0,12}?\s\d+)?",
    # Smith et al. (2019) / Smith and Lee (2019) / Smith (2019)
    rf"\b{_NOT_AUTHOR}[A-Z][\w'-]+(?:\s+(?:et\s+al\.?|(?:and|&)\s+[A-Z][\w'-]+))?\s*\(\s*{_YEAR}\s*\)",
    # Smith et al. 2019 / the Braliram 2023 study / the Brudes Lab 2024 study
    rf"\b{_NOT_AUTHOR}[A-Z][a-z][\w'-]*(?:\s+(?:et\s+al\.?|Lab|Group|and\s+[A-Z][\w'-]+))?,?\s+{_YEAR}\b(?!\s*[-/]\s*\d)",
]))


def _merge(spans: list[tuple[int, int]], text: str, glue: str = r"[\s,;]*") -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in sorted(spans):
        if out and (a <= out[-1][1] or re.fullmatch(glue, text[out[-1][1]:a])):
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def find_citations(text: str) -> list[tuple[int, int]]:
    """Citation spans; neighbouring citations joined only by spaces, commas or semicolons count as one (a case name
    and its "(Court, 2017)" tail, "[3], [4]")."""
    return _merge([m.span() for m in CITATION.finditer(text)], text)


# ------------------------------------------------------------------ names
_CAP = r"[A-Z][\w'&.-]*[A-Za-z0-9]"
_CONNECT = r"(?:of|the|for|de|van|von|der|du|la)"   # not "and": "A and B" is two names
PROVISION = re.compile(rf"\b(?:[Ss]ections?|[Aa]rticles?|[Aa]rt\.|[Rr]ules?|[Rr]egulations?|[Cc]lauses?|s\.|ss\.|§§?)"
                       rf"\s*\d+[\w()]*(?:\(\w+\))*\s+of\s+(?:the\s+)?{_CAP}(?:\s+(?:{_CONNECT}\s+)*{_CAP})*")
CAP_SEQ = re.compile(rf"{_CAP}(?:\s+(?:{_CONNECT}\s+)*{_CAP})*|[A-Z]\b")
ACRONYM_OK = {"CI", "HR", "OR", "RR", "SD", "SE", "SEM", "SMD", "MD", "IQR", "RCT", "RCTs", "I", "II", "III", "IV",
              "V", "VI", "AND", "NOT"}
COMMON_CAP = {
    "The", "A", "An", "This", "That", "These", "Those", "It", "Its", "In", "On", "At", "By", "For", "From", "To", "Of",
    "With", "Without", "As", "And", "But", "Or", "Nor", "If", "When", "While", "Where", "Whether", "Because", "Although",
    "Though", "However", "Thus", "Therefore", "Hence", "Moreover", "Furthermore", "Also", "First", "Second", "Third",
    "Finally", "Second", "Both", "Each", "Every", "All", "No", "Not", "Neither", "Either", "One", "Two", "Three",
    "Such", "Some", "Many", "Most", "Other", "Another", "We", "Our", "They", "Their", "He", "She", "His", "Her", "There",
    "Here", "What", "Which", "Who", "Whose", "How", "Why", "Table", "Tables", "Figure", "Figures", "Fig", "Section",
    "Sections", "Appendix", "Part", "Chapter", "Step", "Phase", "Type", "Group", "Model", "Study", "Studies",
    "Overall", "Taken", "Together", "Across", "Among", "After", "Before", "Under", "Over", "Between", "Within",
    "Despite", "Given", "Instead", "Only", "Yet", "Still", "Even", "Similarly", "Likewise", "Conversely", "Notably",
    "Importantly", "In addition", "Accordingly", "Consequently", "Nevertheless", "Nonetheless", "Rather", "Since",
    "Until", "Unlike", "Like", "Once", "Then", "So", "Do", "Does", "Is", "Are", "Was", "Were", "Can", "Could", "May",
    "Might", "Should", "Would", "Will", "Must", "Note", "See", "Let", "Consider", "Using", "Based", "Following",
}


def generic_names(text: str, starts: Sequence[int] = ()) -> list[tuple[int, int]]:
    """Name spans found without a world: provisions ("section 1 of the Data Privacy Act", "Article 17 of the
    GDPR"), runs of capitalised words (joined by "of", "the", ...), acronyms and name-number tokens (BRUMON-6,
    Thipom-7B, GPT-4). A run's leading common word (The, In, However, ...) is not
    part of the name. A single capitalised word at a sentence start (`starts`: offsets in text) is not a name;
    neither are common words (COMMON_CAP) and statistics acronyms (ACRONYM_OK)."""
    out = [m.span() for m in PROVISION.finditer(text)]
    taken = list(out)
    at_start = set(starts) | {0}
    for m in CAP_SEQ.finditer(text):
        a, b = m.span()
        if any(a < y and x < b for x, y in taken):
            continue
        toks = list(re.finditer(r"\S+", text[a:b]))
        while toks and toks[0].group() in COMMON_CAP:          # "The BRUMON-6", "However Smith"
            toks.pop(0)
        while toks and re.fullmatch(_CONNECT, toks[-1].group()):
            toks.pop()
        if not toks:
            continue
        a2, b2 = a + toks[0].start(), a + toks[-1].end()
        word = text[a2:b2]
        if len(toks) == 1:
            first_of_sentence = a2 in at_start or re.search(r"(?:^|[.!?:]\s|\n)[\"'(\[]?$", text[max(0, a2 - 3):a2])
            if word in ACRONYM_OK or word in COMMON_CAP or len(word) == 1:
                continue
            if first_of_sentence and not re.search(r"[A-Z].*[A-Z]|\d", word):   # "Laper relies" vs "BRUMON-6 shows"
                continue
        out.append((a2, b2))
    return out


def world_names(table) -> Callable[[str, Sequence[int]], list[tuple[int, int]]]:
    def names(text: str, starts: Sequence[int] = ()) -> list[tuple[int, int]]:
        return [(m.start, m.end) for m in find_mentions(text, table)]
    return names


# ------------------------------------------------------------------ masking and measuring
WORD = re.compile(r"\[(?:NAME|CIT|NUM|REF|MATH)\]|[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*")
HEDGES = ("may", "might", "could", "perhaps", "possibly", "possible", "probably", "probable", "likely", "unlikely",
          "suggest", "suggests", "suggested", "suggesting", "appear", "appears", "appeared", "seem", "seems", "seemed",
          "apparently", "presumably", "plausibly", "plausible", "potentially", "indicate", "indicates", "indicated",
          "tend", "tends", "tended", "approximately", "roughly", "largely", "generally", "somewhat", "relatively",
          "arguably", "uncertain", "unclear", "to some extent", "in part")
HEDGE = re.compile(r"\b(?:" + "|".join(re.escape(h).replace(r"\ ", r"\s+") for h in HEDGES) + r")\b", re.I)


def _replace(text: str, spans: list[tuple[int, int]], token: str) -> str:
    out, cur = [], 0
    for a, b in spans:
        if a < cur:
            continue
        out += [text[cur:a], token]
        cur = b
    return "".join(out + [text[cur:]])


def _in_placeholder(t: str, a: int, b: int) -> bool:
    return "[CIT]" in t[a:b] or "[REF]" in t[a:b] or (a > 0 and t[a - 1] == "[" and t[b:b + 1] == "]")


@dataclass
class Masked:
    text: str
    words: int
    hedges: int
    cites: int
    numbers: int


# Cross-references and URLs (CS preparation, xref=True): "Figure 3", "Sec. 4.2", "Table 1 and 2", "Theorem 5",
# "Line 7", "RQ2", "https://..." -> [REF], so pointers inside the paper do not count as numbers.
XREF = re.compile(
    r"https?://\S+[\w/]|\bwww\.\S+[\w/]|"
    r"\b(?i:Fig(?:ure)?s?|Tab(?:le)?s?|Sec(?:t(?:ion)?)?s?|Eqs?|Equations?|Alg(?:orithm)?s?|Appendi(?:x|ces)|App|"
    r"Thms?|Theorems?|Lem(?:ma)?s?|Def(?:inition)?s?|Cor(?:ollary|ollaries)?|Claims?|Prop(?:osition)?s?|"
    r"Listings?|Lines?|Chapters?|Ch|Observations?|Obs|Remarks?|Examples?|Assumptions?|Conjectures?|Facts?|"
    r"Steps?|Phases?|Stages?|Rules?|Properties|Property|Invariants?|Cases?)\.?\s?~?\(?[A-Z]?\d+(?:\.\d+)*[a-z]?\)?"
    r"(?:\s*(?:,|and|or|-|\u2013|to)\s*\(?[A-Z]?\d+(?:\.\d+)*[a-z]?\)?)*(?:\([a-z]\))?|"
    r"\bRQ\s?\d+|\u00a7\s?\d+(?:\.\d+)*")


def mask_sentence(s: str, namer: Callable[[str, Sequence[int]], list[tuple[int, int]]], xref: bool = False) -> Masked:
    """Citations -> [CIT], then cross-references and URLs -> [REF] (only with xref, the CS preparation), names ->
    [NAME] (namer), numbers -> [NUM]; counts on the masked text."""
    cits = find_citations(s)
    t = _replace(s, cits, " [CIT] ")
    if xref:
        t = _replace(t, [m.span() for m in XREF.finditer(t)], " [REF] ")
    t = norm_text(t)                                      # find_mentions offsets are in norm_text
    names = [(a, b) for a, b in _merge(namer(t, ()), t, glue=r"") if not _in_placeholder(t, a, b)]
    t = _replace(t, names, "[NAME]")
    nums = [(a, b) for a, b, _ in numbers_in(t)]
    t = _replace(t, nums, "[NUM]")
    t = re.sub(r"\s+", " ", t).strip()
    return Masked(t, len(WORD.findall(t)), len(HEDGE.findall(t)), len(cits), len(nums))


def measure_paragraph(text: str, rules, namer, xref: bool = False
                      ) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    """(property row or None, dropped invented-world sentences as (rule, sentence))."""
    dropped: list[tuple[str, str]] = []
    kept: list[Masked] = []
    for a, b in _split_unit(text, rules):
        s = text[a:b]
        if (rule := invented_world(s)):
            dropped.append((rule, s))
            continue
        m = mask_sentence(s, namer, xref)
        if m.words:
            kept.append(m)
    w = sum(m.words for m in kept)
    if not kept or w < 10:
        return None, dropped
    row = {"sent_len": w / len(kept),
           "hedges": 100 * sum(m.hedges for m in kept) / w,
           "cites": 100 * sum(m.cites for m in kept) / w,
           "numbers": 100 * sum(m.numbers for m in kept) / w,
           "words": w, "sentences": len(kept)}
    return row, dropped


def measure_paper(md: str, rules, namer, paper: str = "", max_paras: int = MAX_PARAS, xref: bool = False
                  ) -> list[dict[str, Any]]:
    rows = []
    for i, (sec, t) in enumerate(body_paragraphs(md, max_paras)):
        row, _ = measure_paragraph(t, rules, namer, xref)
        if row:
            rows.append(row | {"paper": paper, "para": i, "section": sec})
    return rows


def invented_sentences(md: str, rules, paper: str = "") -> list[dict[str, Any]]:
    """Every invented-world sentence of the paper (all sections, paragraphs and list items, also the abstract)."""
    p = normalize_paper(md)
    out, section = [], ""
    for u in p.units:
        t = p.text[u.start:u.end]
        if u.kind == "heading":
            section = t
            continue
        if u.kind == "cell":
            continue
        for a, b in _split_unit(t, rules):
            if (rule := invented_world(t[a:b])):
                out.append({"paper": paper, "section": section, "rule": rule, "sentence": t[a:b]})
    return out


# ------------------------------------------------------------------ statistics (pure Python; scipy is not installed)
def _kolmogorov_sf(lam: float) -> float:
    """P(K > lam) for the Kolmogorov distribution: 2 sum (-1)^(j-1) exp(-2 j^2 lam^2)."""
    if lam < 0.2:
        return 1.0
    s = sum((-1) ** (j - 1) * math.exp(-2 * j * j * lam * lam) for j in range(1, 101))
    return min(1.0, max(0.0, 2 * s))


def _ks_exact_p(n: int, m: int, d: float) -> float:
    """Exact two-sided P(D >= d) for two samples of sizes n, m without ties: share of the C(n+m, n) lattice paths
    from (0,0) to (n,m) that leave the band |i/n - j/m| < d (path counting, as in Hodges 1957)."""
    eps = 1e-9
    total = math.comb(n + m, n)
    inside = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        for j in range(m + 1):
            if abs(i / n - j / m) >= d - eps:
                continue
            if i == 0 and j == 0:
                inside[i][j] = 1
            else:
                inside[i][j] = (inside[i - 1][j] if i else 0) + (inside[i][j - 1] if j else 0)
    return min(1.0, max(0.0, 1 - inside[n][m] / total))


def ks_2samp(x: Sequence[float], y: Sequence[float]) -> dict[str, Any]:
    """Two-sample two-sided Kolmogorov-Smirnov test. D = max |F_x - F_y|. p: exact path count when n*m <= 10,000
    (ties are ignored, as in scipy), else the Kolmogorov limit with Stephens' small-sample correction
    lam = (sqrt(ne) + 0.12 + 0.11 / sqrt(ne)) D, ne = n m / (n + m)."""
    xs, ys = sorted(x), sorted(y)
    n, m = len(xs), len(ys)
    if not n or not m:
        raise ValueError("both samples need at least one value")
    d, i, j = 0.0, 0, 0
    while i < n and j < m:
        v = min(xs[i], ys[j])
        while i < n and xs[i] == v:
            i += 1
        while j < m and ys[j] == v:
            j += 1
        d = max(d, abs(i / n - j / m))
    if n * m <= 10_000:
        return {"D": d, "p": _ks_exact_p(n, m, d), "method": "exact", "n": n, "m": m}
    ne = n * m / (n + m)
    lam = (math.sqrt(ne) + 0.12 + 0.11 / math.sqrt(ne)) * d
    return {"D": d, "p": _kolmogorov_sf(lam), "method": "asymptotic", "n": n, "m": m}


def _gammainc_upper(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x): series for x < a + 1, continued fraction otherwise
    (Numerical Recipes 6.2)."""
    if x <= 0:
        return 1.0
    lg = math.lgamma(a)
    if x < a + 1:
        term = total = 1.0 / a
        ap = a
        for _ in range(10_000):
            ap += 1
            term *= x / ap
            total += term
            if abs(term) < abs(total) * 1e-15:
                break
        return max(0.0, 1.0 - total * math.exp(-x + a * math.log(x) - lg))
    tiny = 1e-300
    b, c, dd = x + 1 - a, 1 / tiny, 1 / (x + 1 - a)
    h = dd
    for i in range(1, 10_000):
        an = -i * (i - a)
        b += 2
        dd = an * dd + b
        dd = tiny if abs(dd) < tiny else dd
        c = b + an / c
        c = tiny if abs(c) < tiny else c
        dd = 1 / dd
        h *= dd * c
        if abs(dd * c - 1) < 1e-15:
            break
    return min(1.0, math.exp(-x + a * math.log(x) - lg) * h)


def chi2_sf(x: float, df: int) -> float:
    """P(X > x) for a chi-square variable with df degrees of freedom."""
    return _gammainc_upper(df / 2, x / 2)


def chi2_cramers_v(a: Mapping[str, int], b: Mapping[str, int]) -> dict[str, Any]:
    """Chi-square test of independence on the 2 x k table (rows: the two count tables, e.g. real and synthetic fact
    kinds; columns: the union of kinds, kinds with zero in both are left out). Cramer's V = sqrt(chi2 / (N (min(r,
    c) - 1))) = sqrt(chi2 / N) for two rows. Also returns the smallest expected count (chi-square is rough when it
    is below 5)."""
    kinds = sorted(k for k in set(a) | set(b) if a.get(k, 0) + b.get(k, 0) > 0)
    if len(kinds) < 2:
        raise ValueError("need at least two kinds with counts")
    if any(v < 0 for v in list(a.values()) + list(b.values())):
        raise ValueError("counts must not be negative")
    rows = [[a.get(k, 0) for k in kinds], [b.get(k, 0) for k in kinds]]
    rs = [sum(r) for r in rows]
    if not all(rs):
        raise ValueError("each table needs a positive total")
    cs = [rows[0][i] + rows[1][i] for i in range(len(kinds))]
    n = sum(rs)
    chi2, min_exp = 0.0, math.inf
    for r in range(2):
        for i in range(len(kinds)):
            e = rs[r] * cs[i] / n
            min_exp = min(min_exp, e)
            chi2 += (rows[r][i] - e) ** 2 / e
    df = len(kinds) - 1
    return {"chi2": chi2, "df": df, "V": math.sqrt(chi2 / n), "p": chi2_sf(chi2, df), "n": n,
            "kinds": kinds, "min_expected": min_exp,
            "share_a": {k: rows[0][i] / rs[0] for i, k in enumerate(kinds)},
            "share_b": {k: rows[1][i] / rs[1] for i, k in enumerate(kinds)}}


def holm(ps: Sequence[float]) -> list[float]:
    """Holm step-down adjusted p-values, in the input order."""
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    out, run = [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - rank) * ps[i]))
        out[i] = run
    return out


def paper_bootstrap(rows: list[dict[str, Any]], key: str, resamples: int = RESAMPLES, seed: int = SEED) -> list[float]:
    """95% percentile interval of the paragraph mean, resampling whole papers (paragraphs of one paper are not
    independent)."""
    by: dict[str, list[float]] = {}
    for r in rows:
        by.setdefault(r["paper"], []).append(r[key])
    groups = list(by.values())
    rng = random.Random(seed)
    means = []
    for _ in range(resamples):
        pick = rng.choices(groups, k=len(groups))
        vals = [v for g in pick for v in g]
        means.append(sum(vals) / len(vals))
    means.sort()
    return [round(means[int(0.025 * resamples)], 4), round(means[min(resamples - 1, math.ceil(0.975 * resamples) - 1)], 4)]


def _q(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"paragraphs": len(rows), "papers": len({r["paper"] for r in rows})}
    for k in PROPS:
        xs = [r[k] for r in rows]
        mu = sum(xs) / len(xs)
        sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / max(1, len(xs) - 1))
        out[k] = {"mean": round(mu, 3), "mean_ci": paper_bootstrap(rows, k), "sd": round(sd, 3),
                  "median": round(_q(xs, 0.5), 3), "p10": round(_q(xs, 0.1), 3), "p90": round(_q(xs, 0.9), 3),
                  "share_zero": round(sum(x == 0 for x in xs) / len(xs), 3)}
    return out


def compare(real: list[dict[str, Any]], synth: list[dict[str, Any]], real_kinds: Mapping[str, int] | None = None,
            synth_kinds: Mapping[str, int] | None = None) -> list[dict[str, Any]]:
    """One row per test: property, effect size (D or Cramer's V) first, then real and synthetic means, raw p and
    Holm-corrected p. Holm runs over all tests present (5 with fact kinds, else 4; `holm_over` says which)."""
    res = []
    for k in PROPS:
        x, y = [r[k] for r in real], [r[k] for r in synth]
        t = ks_2samp(x, y)
        res.append({"property": k, "test": f"KS ({t['method']})", "effect": "D", "effect_size": round(t["D"], 4),
                    "real_mean": round(sum(x) / len(x), 3), "synth_mean": round(sum(y) / len(y), 3),
                    "p": t["p"], "n_real": len(x), "n_synth": len(y)})
    if real_kinds is not None and synth_kinds is not None:
        c = chi2_cramers_v(real_kinds, synth_kinds)
        res.append({"property": "fact_kind_share", "test": "chi-square", "effect": "Cramer's V",
                    "effect_size": round(c["V"], 4), "real_mean": c["share_a"], "synth_mean": c["share_b"],
                    "p": c["p"], "n_real": sum(real_kinds.values()), "n_synth": sum(synth_kinds.values()),
                    "min_expected": c["min_expected"]})
    for r, p in zip(res, holm([r["p"] for r in res]), strict=True):
        r["p_holm"] = p
        r["holm_over"] = len(res)
    return res


# ------------------------------------------------------------------ synthetic run
