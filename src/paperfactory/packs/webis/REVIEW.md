# Webis pack: what Aditya must check (7 Dec 2026)

Code read all 100 Webis PDFs, with no model calls. All 100 parsed. Each check below should take a few minutes.
In every file, set `"checked": true` once you have looked at a row.

## 1. Donors (donors.json) — about 15 minutes

- **Method list (25):** all 25 were typed "method" by code. 30 papers had that type. Each reason in
  `reasons` says why.
  - Check: is each paper really a "new method beats baselines" paper?
  - Likely doubt: `frobe-2023-information-retrieval-experiment` and `bondarenko-2022-axiomatic-retrieval-experimentation`
    are tool/platform papers.
  - The 5 argument-mining papers (topic group 3) are at the bottom: `alshomary-*`, `chen-2021-*`, `gurcke-2021-*`.
- **Collection list (25):** only 13 papers were typed "collection". The last 12 are fillers typed "other",
  marked "filler" in their reason (e.g. `parry-2025-variations-relevance-judgments`, `faggioli-2023-*`).
  - Decide: keep the fillers that do look like test-collection papers, drop the rest. A shorter list is fine.
  - Also check `gienapp-2023-large-dataset-scientific`. It is a Nature journal layout, not a usual Webis paper.

## 2. Five form cards to hand-check (forms.jsonl) — about 10 minutes

Open each PDF and compare the section order and the kind of each section:

1. `abbasiantaeb-2026-trec-ikat-2025`: a clean collection paper (expect it right)
2. `schlatt-2025-tite-token-independent`: a method paper where code had to skip table rows that look like
   headings (expect 5 sections)
3. `merker-2025-web-scale-retrieval`: headings start with a lower-case tool name
4. `zelch-2023-commercialized-generative-ai`: no section numbers, so the backup reader was used
5. `gienapp-2023-large-dataset-scientific`: Nature layout, backup reader. Known errors: "Background & Summary"
   is marked related (it is the intro), and "Summary Obfuscation 0.99 0.1" is a table row, not a heading.

## 3. Range sheet (ranges.jsonl) — about 15 minutes. This is a DRAFT and thin.

There are only **13 rows**, and only 1 has medium confidence: TREC DL 2019 × nDCG@10, 0.49–0.80, from 4 papers.
The other 12 are low: one paper only, or table numbers that may mix columns. Most real tables print numbers in
ways code cannot tie to one dataset and one measure.

- For each row, open 1–2 `sources` (paper + page) and check that the value really is that measure on that dataset.
- Expect to add ranges by hand in phase 4 for the datasets and measures your questions use.
- Real values are kept here only as evidence. The generator must never print them.

## 4. Parse problems (extract-report.json)

- `gienapp-2023-large-dataset-scientific`: no numbered headings, no intro or conclusion found (Nature layout).
- `zelch-2023-commercialized-generative-ai`: no numbered headings (backup reader).
- `frobe-2024-webis-trec-2024`: no conclusion. It is a TREC notebook paper, so this is probably real.
- No PDF failed to read.

## 5. Other things that are uncertain

- **Paper types:** 30 method, 13 collection, 57 other. "Other" covers user studies, analyses, shared-task runs and
  NLP papers. The type rule is a simple score; each paper's reason is in `extract-report.json`.
- **Table catalogue:** 383 real table captions were sorted by rules. 315 were sorted into an entry and 68 fit no rule, and M6 ("datasets used")
  got 0. Its shape was written by hand. A few examples sit in the wrong place, e.g. a C2 example that is really
  a list of axioms. Skim `caption_patterns` in `catalogue.json`.
- **Vocabulary:** names are counted by pattern in body text. "Cranfield" (22 papers) counts the word in
  "Cranfield paradigm", not a dataset. "Precision" and "Recall" also count ordinary uses of those words.
- **References:** 4,521 entries were parsed into 2,872 unique references. In a sample of 25, about 3 were broken:
  a wrong title or year from odd layouts. Before citing one, check its title.
- **Length shares** (`lengths.json`) come from pypdf word counts, which include table and footnote text.
  The middle 90% of papers: 2,600–8,900 body words, 0–8 tables, 19–96 references, 5–8 sections.
