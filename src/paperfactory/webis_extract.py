"""Read a research paper PDF as plain text and find its parts, by code only (Webis pack, 7 Dec 2026).

Why: the Webis pack (packs/webis/) measures 100 real Webis papers: section order, length shares, table captions,
reference lists, equation counts. The same text extraction must be used later on the made-up papers for the
realism counts, so it lives here, in one place.

Steps:
  1. pdf_pages(path)       PDF -> one text string per page (pypdf, imported lazily; run with `--with pypdf`
                            until pypdf is a dependency of paper-factory).
  2. parse(pages)          text -> headings (numbered-heading reader), sections with word counts, table and figure
                            captions, the reference list, equation and algorithm counts.
  3. split_references(txt) a reference list -> entries with authors, year, title, venue (rough, by pattern).

PDF text is untrusted data: nothing here runs or follows it. Callers run with `python -I`.

Command line (writes one JSON per paper into a cache folder; extracted text never goes into the pack):

    python -I -m paperfactory.webis_extract <pdf_dir> <cache_dir>
"""
from __future__ import annotations

import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------------------------- 1. PDF to text


def pdf_pages(path: Path) -> list[str]:
    """One text string per page. pypdf's default layout-free extraction (same call on every side)."""
    from pypdf import PdfReader     # lazy: the rest of the module works on cached text without pypdf

    return [page.extract_text() or "" for page in PdfReader(str(path)).pages]


def cache_pdfs(pdf_dir: Path, cache_dir: Path) -> dict[str, str]:
    """Extract every <id>.pdf into cache_dir/<id>.json ({"id", "pages"}); existing files are kept.
    Returns {id: error} for PDFs that could not be read."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    failed: dict[str, str] = {}
    for pdf in sorted(pdf_dir.glob("*.pdf")):
        out = cache_dir / f"{pdf.stem}.json"
        if out.is_file():
            continue
        try:
            pages = pdf_pages(pdf)
        except Exception as err:  # noqa: BLE001 - a broken PDF is reported, not fatal
            failed[pdf.stem] = f"{type(err).__name__}: {err}"
            continue
        out.write_text(json.dumps({"id": pdf.stem, "pages": pages}, ensure_ascii=False), encoding="utf-8")
    return failed


def load_cached(cache_dir: Path) -> dict[str, list[str]]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8"))["pages"] for p in sorted(cache_dir.glob("*.json"))}


# ---------------------------------------------------------------------------------------------- 2. parts of a paper

LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "­": ""}
NUMBERED = re.compile(r"^\s*(\d{1,2})((?:\.\d{1,2}){0,2})\.?\s+(\S.*?)\s*$")
END_HEAD = re.compile(r"^\s*(?:\d{1,2}\.?\s+)?(references|bibliography|bibliographical references|literature cited)\s*$", re.I)
UNNUMBERED = re.compile(r"^\s*(limitations?|ethics? statement|ethical considerations?|ethics|"
                        r"broader impacts?|acknowledge?ments?)\s*$", re.I)
APPENDIX = re.compile(r"^\s*(?:[A-H](?:\.\d{1,2})?\.?\s+\S.{0,60}|appendix\b.*|appendices)\s*$", re.I)
CAPTION = re.compile(r"^\s*(Table|TABLE|Figure|FIGURE|Fig\.)\s+(\d{1,2})\s*[:.|]\s*(.*)$")
ALGORITHM = re.compile(r"^\s*Algorithm\s+\d+\b")
EQ_NUMBER = re.compile(r"\((\d{1,2})\)\s*$")
MATHISH = re.compile(r"[=∑∏∫≤≥∈∀∃√·×−+^_|/<>]|\b(?:log|exp|max|min|argmax|sim)\b|[α-ωΑ-Ω𝐴-𝑧]")
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*|\d+(?:[.,]\d+)?")


def clean(text: str) -> str:
    for a, b in LIGATURES.items():
        text = text.replace(a, b)
    return text


def lines_of(pages: Sequence[str]) -> list[tuple[int, str]]:
    """(page index, line) for every non-empty line."""
    return [(i, line.rstrip()) for i, page in enumerate(pages) for line in clean(page).splitlines() if line.strip()]


def _plausible_heading(title: str) -> bool:
    """A heading title, not a footnote, affiliation, list item or running header."""
    words = title.split()
    if not words or len(words) > 12 or len(title) > 90:
        return False
    software = re.match(r"[a-z]+[-_.][a-z]|[a-z]+[A-Z]", words[0])     # chatnoir-pyterrier, ir_axioms, iKAT
    if not (title[0].isupper() or title[0].isdigit() or software):
        return False
    if re.search(r"@|et al\.|\bhttps?:|www\.|\(\d|\d\)|[,;]\s*$|\b(?:University|Universität|Institute)\b", title):
        return False
    if title.endswith(".") and len(words) > 6:
        return False
    if sum(c.isdigit() for c in title) > 6:
        return False
    letters = [c for c in title if c.isalpha()]
    return len(letters) >= 3


KNOWN = re.compile(r"(?i)^(?:introduction|motivation|overview|background|related work|prior work|preliminaries|"
                   r"methods?|methodology|approach|data|datasets?|data records|technical validation|usage notes|"
                   r"code availability|experiments?|experimental (?:setup|design|evaluation)|evaluation|results|"
                   r"analysis|discussion|limitations|conclusions?|summary|future work|outlook|"
                   r"background (?:&|and) summary|ethics statement|ethical considerations)\b")


def _repeated(lines: Sequence[tuple[int, str]]) -> set[str]:
    """Running headers and footers: a line (digits removed) seen on 3 or more pages."""
    pages: dict[str, set[int]] = {}
    for page, line in lines:
        key = _key(line)
        if key:
            pages.setdefault(key, set()).add(page)
    return {k for k, v in pages.items() if len(v) >= 3}


def _key(line: str) -> str:
    return re.sub(r"[\d\s]+", " ", line).strip().lower()


def _end_line(lines: Sequence[tuple[int, str]]) -> int | None:
    """The reference-list heading: the first one after the first fifth of the paper (or the first at all)."""
    hits = [k for k, (_, line) in enumerate(lines) if END_HEAD.match(line)]
    late = [k for k in hits if k > len(lines) // 5]
    return (late or hits or [None])[0]


def headings(lines: Sequence[tuple[int, str]]) -> list[dict[str, Any]]:
    """Numbered-heading reader. Top-level sections must count up 1, 2, 3 ...: among all heading-like numbered lines
    before the reference list the longest such chain is kept (ties: more known section words, more n.1
    subsections). Running headers (lines repeated on 3+ pages) never count. Subsections n.1, n.2 ... count up
    under their section. Unnumbered Limitations / Ethics lines after the last section are kept (ACL style).
    With fewer than 3 numbered sections, unnumbered known headings and ALL-CAPS lines are used instead
    (number None). The reference-list heading ends the list ({"end": True}).
    Returns {line, page, number, level, title}."""
    rep = _repeated(lines)
    end = _end_line(lines)
    stop = end if end is not None else len(lines)
    tops, subs = [], []
    for k in range(stop):
        page, line = lines[k]
        m = NUMBERED.match(line)
        if not m:
            continue
        title = m.group(3).strip().rstrip(".:").strip()
        if not _plausible_heading(title) or _key(line) in rep or title.count(",") >= 3:
            continue
        item = {"line": k, "page": page, "n": int(m.group(1)), "rest": m.group(2), "title": title}
        (subs if m.group(2) else tops).append(item)
    for t in tops:
        t["score"] = 2 * bool(KNOWN.match(t["title"])) + any(
            s["n"] == t["n"] and s["rest"].strip(".") == "1" and t["line"] < s["line"] <= t["line"] + 80 for s in subs)
    # longest chain 1, 2, 3 ... with increasing lines at least 4 lines apart
    best: list[tuple[int, int, int | None]] = []          # per candidate: (length, score, previous index)
    for i, t in enumerate(tops):
        cand: tuple[int, int, int | None] = (1, t["score"], None) if t["n"] == 1 else (0, 0, None)
        for j in range(i):
            p = tops[j]
            if p["n"] == t["n"] - 1 and best[j][0] and t["line"] - p["line"] >= 4:
                c = (best[j][0] + 1, best[j][1] + t["score"], j)
                if c[:2] > cand[:2]:
                    cand = c
        best.append(cand)
    chain: list[dict[str, Any]] = []
    if best:
        i: int | None = max(range(len(tops)), key=lambda x: best[x][:2])
        while i is not None and best[i][0]:
            chain.append(tops[i])
            i = best[i][2]
        chain.reverse()
    found: list[dict[str, Any]] = []
    if len(chain) >= 3:
        for a, t in enumerate(chain):
            nxt = chain[a + 1]["line"] if a + 1 < len(chain) else stop
            found.append({"line": t["line"], "page": t["page"], "number": str(t["n"]), "level": 1, "title": t["title"]})
            want = 1
            for s in subs:
                parts = s["rest"].strip(".").split(".")
                if s["n"] == t["n"] and t["line"] < s["line"] < nxt and len(parts) == 1 and int(parts[0]) == want:
                    found.append({"line": s["line"], "page": s["page"], "number": f"{t['n']}.{want}", "level": 2,
                                  "title": s["title"]})
                    want += 1
        for k in range(chain[-1]["line"] + 1, stop):
            if UNNUMBERED.match(lines[k][1]):
                found.append({"line": k, "page": lines[k][0], "number": None, "level": 1, "title": lines[k][1].strip()})
    else:                                                  # unnumbered headings (Nature, some ACM layouts)
        started = False
        for k in range(stop):
            page, line = lines[k]
            text = line.strip()
            if _key(text) in rep:
                continue
            known = bool(KNOWN.match(text)) and len(text.split()) <= 6 and not re.search(r"[.,;:]$", text)
            caps = started and text.isupper() and 1 <= len(text.split()) <= 8 and sum(c.isalpha() for c in text) >= 4 \
                and not re.search(r"\d", text)
            if known or caps:
                started = True
                found.append({"line": k, "page": page, "number": None, "level": 1, "title": text})
    found.sort(key=lambda h: h["line"])
    if end is not None:
        found.append({"line": end, "page": lines[end][0], "number": None, "level": 1, "title": lines[end][1].strip(),
                      "end": True})
    return found


def _words(lines: Sequence[tuple[int, str]], a: int, b: int) -> int:
    return sum(len(WORD.findall(text)) for _, text in lines[a:b])


def captions(lines: Sequence[tuple[int, str]], end: int | None = None) -> list[dict[str, Any]]:
    """Table and figure captions (first occurrence of each number with ':' or '.' after it). The caption text runs
    on for up to 3 more lines until a sentence ends. `in_body`: before the reference list."""
    seen: set[tuple[str, int]] = set()
    out = []
    for k, (page, line) in enumerate(lines):
        m = CAPTION.match(line)
        if not m:
            continue
        kind = "table" if m.group(1).lower().startswith("tab") else "figure"
        key = (kind, int(m.group(2)))
        rest = m.group(3).strip()
        if key in seen or (not rest and kind == "figure"):
            continue
        if rest and rest[0].islower() and not rest.startswith(("(a)", "a ")):
            continue                                  # "Table 2. shows ..." is running text
        seen.add(key)
        text = rest
        j = k + 1
        while j < len(lines) and j <= k + 3 and not re.search(r"[.!?]\s*$", text):
            nxt = lines[j][1].strip()
            if CAPTION.match(nxt):
                break
            text = (text[:-1] if text.endswith("-") else text + " ") + nxt
            j += 1
        out.append({"kind": kind, "number": key[1], "page": page, "line": k, "text": re.sub(r"\s+", " ", text).strip(),
                    "in_body": end is None or k < end})
    return out


def equations(lines: Sequence[tuple[int, str]], end: int) -> int:
    """Numbered display equations before the reference list: distinct numbers (n) at a line end, counted only on
    lines that look like mathematics and only while the numbers count up (1, 2, 3 ...)."""
    nums: set[int] = set()
    for _, line in lines[:end]:
        for m in re.finditer(r"\((\d{1,2})\)", line):
            if m.end() < len(line.rstrip()) and not re.fullmatch(r"[\s()\d]*", line[m.end():]):
                continue
            head = line[: m.start()]
            if (MATHISH.search(head) or not head.strip()) and len(head.split()) <= 25:
                nums.add(int(m.group(1)))
    k = 0
    while k + 1 in nums:
        k += 1
    return k


def parse(pages: Sequence[str]) -> dict[str, Any]:
    """The parts of one paper. Body = from the first numbered heading to the reference list (or the end)."""
    lines = lines_of(pages)
    heads = headings(lines)
    end_head = next((h for h in heads if h.get("end")), None)
    ref_start = end_head["line"] if end_head else len(lines)
    body_start = heads[0]["line"] if heads else 0
    sections: list[dict[str, Any]] = []
    tops = [h for h in heads if h["level"] == 1 and not h.get("end")]
    for i, h in enumerate(tops):
        stop = tops[i + 1]["line"] if i + 1 < len(tops) else ref_start
        subs = [s["title"] for s in heads if s["level"] == 2 and h["line"] < s["line"] < stop]
        if re.match(r"(?i)acknowledge?ments?", h["title"]):
            continue
        sections.append({"number": h["number"], "title": h["title"], "page": h["page"], "subsections": subs,
                         "words": _words(lines, h["line"] + 1, stop)})
    # an appendix after the references is not body; the reference list ends at an appendix heading
    ref_end = len(lines)
    for k in range(ref_start + 1, len(lines)):
        text = lines[k][1]
        lettered = re.match(r"^\s*[A-H](?:\.\d)?\.?\s+([A-Z][A-Za-z ,&:-]{2,60})$", text)
        after = " ".join(t for _, t in lines[k + 1:k + 4])
        title_case = lettered and all(w[0].isupper() for w in lettered.group(1).split() if len(w) >= 4) \
            and not re.search(r"\b(?:19|20)\d\d\b|\bpages\b|\bProceedings\b|\bpp\.", after)
        if (title_case or re.match(r"(?i)^\s*(?:appendix\b.*|appendices|supplementary material.*)$", text)) \
                and not re.search(r"\d{4}|[.,]$", text):
            ref_end = k
            break
    ref_text = "\n".join(t for _, t in lines[ref_start + 1:ref_end]) if end_head else ""
    caps = captions(lines, ref_start)
    return {
        "sections": sections,
        "subheadings": [h for h in heads if h["level"] == 2],
        "words": _words(lines, body_start, ref_start),
        "abstract_words": _words(lines, 0, body_start),
        "captions": caps,
        "tables": len({c["number"] for c in caps if c["kind"] == "table" and c["in_body"]}),
        "tables_all": len({c["number"] for c in caps if c["kind"] == "table"}),
        "figures": len({c["number"] for c in caps if c["kind"] == "figure" and c["in_body"]}),
        "equations": equations(lines, ref_start),
        "algorithm": any(ALGORITHM.match(t) for _, t in lines[:ref_start]),
        "references": split_references(ref_text),
        "has_reference_list": end_head is not None,
        "ref_page": end_head["page"] if end_head else None,
    }


def body_text(pages: Sequence[str]) -> str:
    """Body text (first numbered heading to the reference list), for counting and searching."""
    lines = lines_of(pages)
    heads = headings(lines)
    end = next((h["line"] for h in heads if h.get("end")), len(lines))
    start = heads[0]["line"] if heads else 0
    return "\n".join(t for _, t in lines[start:end])


# ---------------------------------------------------------------------------------------------- 3. references

YEAR = re.compile(r"\b(19[5-9]\d|20[0-3]\d)[a-z]?\b")


def _entries(text: str) -> list[list[str]]:
    """Candidate splits of a reference list into entries, one per shape: [n] markers, "n." numbering that counts
    up, author-year lines. split_references keeps the one that parses into the most references."""
    text = text.replace("\r", "")
    out: list[list[str]] = []
    if len(re.findall(r"(?m)^\s*\[\d{1,3}\]", text)) >= 3:
        parts = re.split(r"(?m)^\s*\[\d{1,3}\]\s*", text)
        out.append([p for p in parts[1:] if p.strip()])
    lines = text.splitlines()
    starts, want = [], 1
    for i, line in enumerate(lines):
        m = re.match(r"^\s*(\d{1,3})\.\s+\S", line)
        if m and int(m.group(1)) == want:
            starts.append(i)
            want += 1
    if len(starts) >= 3:
        out.append(["\n".join(lines[a:b]) for a, b in zip(starts, starts[1:] + [len(lines)])])
    # author-year (ACL, ACM unnumbered): a new entry starts on a line beginning "Surname, X." or "Firstname Surname"
    # right after a line that ended an entry (ends with '.', a year, a page range or a URL)
    entries: list[list[str]] = []
    for line in lines:
        prev = entries[-1][-1] if entries else ""
        new = (not entries or re.search(r"(\.|\d{4}[a-z]?\)?\.?|\d+[\u2013-]\d+\.?|\S+/\S*)\s*$", prev)) and \
            re.match(r"^\s*[A-Z][\w'\u2019-]+(?:,\s*[A-Z]|\s+[A-Z][\w.'\u2019-]*)", line)
        if new and (not entries or YEAR.search(" ".join(entries[-1]))):
            entries.append([line])
        elif entries:
            entries[-1].append(line)
        else:
            entries.append([line])
    out.append(["\n".join(e) for e in entries if YEAR.search(" ".join(e))])
    return out


def _join(lines: str) -> str:
    out = ""
    for line in lines.splitlines():
        line = line.strip()
        if not out:
            out = line
        elif out.endswith("-") and line[:1].islower():
            out = out[:-1] + line
        else:
            out += " " + line
    return re.sub(r"\s+", " ", out).strip()


def parse_reference(entry: str) -> dict[str, Any] | None:
    """Authors, year, title, venue of one entry, by the three common shapes:
         ACM     Authors. 2020. Title. In Venue ...
         LNCS    Authors: Title. In: Venue ... (2020)
         CEUR    A. Name, B. Name, Title, in: Venue, 2020, pp. ...  (also arXiv: Title, CoRR abs/..., 2020)"""
    text = _join(entry)
    text = re.sub(r"\s*(?:URL:?\s*|doi:\s*)?(?:https?://|doi\.org/|10\.\d{4,}/)\S*", "", text)
    text = re.sub(r"\s*\b(?:URL|doi|arXiv):\s*\S*", "", text).strip()
    years = YEAR.findall(text)
    if not years or len(text) < 25:
        return None
    m = re.match(r"^(?P<a>.+?)\.\s+\(?(?P<y>(?:19|20)\d\d)[a-z]?\)?\.\s+(?P<t>.+?[.?!])\s+(?P<v>.*)$", text)
    if m:                                                    # ACM / ACL
        authors, year, title, venue = m.group("a"), m.group("y"), m.group("t"), m.group("v")
    else:
        m = re.match(r"^(?P<a>[^:]{3,400}?):\s+(?P<t>.+?[.?!])\s+(?P<v>.*)$", text)
        if m and re.search(r"[A-Z]\.", m.group("a")) and not re.search(r"(?i)\bin$", m.group("a").strip()):  # LNCS
            authors, title, venue = m.group("a"), m.group("t"), m.group("v")
            year = YEAR.findall(venue)[-1] if YEAR.findall(venue) else years[-1]
        else:                                                # CEUR: initials-first names separated by commas
            parts = [p.strip() for p in text.split(",")]
            k = 0
            while k < len(parts) and re.fullmatch(r"(?:and\s+)?(?:[A-Z]\.\s*-?)+\s*[\w'’ -]+", parts[k]):
                k += 1
            if 0 < k < len(parts):
                authors = ", ".join(parts[:k])
                rest = ", ".join(parts[k:])
                t = re.match(r"^(.+?),\s*(?:in:|CoRR|arXiv|[A-Z][\w.]*\s+\d|\d{4})(.*)$", rest)
                title, venue = (t.group(1), rest[len(t.group(1)) + 1:].strip()) if t else (rest, "")
            else:                                            # Authors. Title. Venue, 2020.  (year at the end)
                segs = re.split(r"(?<!\s[A-Z])(?<!^[A-Z])(?<!-[A-Z])(?<!\s[A-Z][a-z])\.\s+", text, maxsplit=2)
                if len(segs) < 3 or re.search(r"\d", segs[0]) or not re.search(r"[A-Z][a-z]", segs[0]) \
                        or len(segs[0]) > 400:
                    return None
                authors, title, venue = segs[0], segs[1] + ".", segs[2]
            year = years[-1]
    title = title.strip().rstrip(".").strip()
    venue = re.sub(r"^In:?\s+", "", venue.strip()).strip()
    venue = re.split(r"[,.(]\s*(?:pp\.|pages|\d{4}|vol\.|Vol\.)", venue)[0].strip(" .,")
    if len(title.split()) < 2 or len(title) > 300:
        return None
    names = [a.strip() for a in re.split(r",\s*(?:and\s+)?|\s+and\s+|\s*&\s*", authors.replace(", and ", ", "))
             if a.strip() and a.strip() not in {"et al", "et al."}]
    # LNCS "Surname, X.," lists split into surname and initials: glue them back
    glued: list[str] = []
    for a in names:
        if glued and re.fullmatch(r"(?:[A-Z]\.\s*-?)+", a):
            glued[-1] = f"{glued[-1]}, {a}"
        else:
            glued.append(a)
    return {"authors": glued[:30], "year": int(year), "title": title, "venue": venue[:200] or None}


def split_references(text: str) -> list[dict[str, Any]]:
    """Parsed references of a reference list, by the split that parses best."""
    best: list[dict[str, Any]] = []
    for split in _entries(text):
        refs = [r for r in (parse_reference(e) for e in split) if r]
        if len(refs) > len(best):
            best = refs
    return best


def norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(__doc__)
        return 2
    failed = cache_pdfs(Path(args[0]), Path(args[1]))
    for paper, err in failed.items():
        print(f"failed {paper}: {err}")
    print(f"cached {len(list(Path(args[1]).glob('*.json')))} papers, {len(failed)} failed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
