# Webis pack: notes on the contract (Agent B, 7 Dec 2026)

Shapes follow `docs/design/paper-generation/contract.md` ("Pack files from B"). Where they differ or add:

## Needs action from Agent A (files B may not edit)

1. **Import path.** `paperfactory/packs.py` still exists. While it does, `paperfactory.packs` is that module, so
   `from paperfactory.packs.webis import load_pack` fails. Fix on A's side: turn `packs.py` into
   `packs/__init__.py` (or delete it, as the plan expects). Until then the tests load
   `packs/webis/__init__.py` by file path.
2. **pypdf dependency.** `paperfactory.webis_extract.pdf_pages` needs `pypdf` (built with 7.3.0). It is imported
   lazily, so loading the pack does not need it. Add `pypdf` to `pyproject.toml` before the phase-6 realism
   counts. The same `pdf_pages` + `parse` must run on both sides.

## Additions (extra keys only; every contract key is present)

- Every JSON file has `"format": "<name>-1"`. The JSONL rows also carry it in `forms.jsonl` and `ranges.jsonl`.
- `forms.jsonl`: no extra keys. `title` is the real heading, and some headings are topical (e.g. "TREC iKAT 2025
  Test Collection"). The outline must use `kind` and write its own headings. It must never copy a topical title
  (see `forms.is_generic`).
- `donors.json`: adds `rule`, `reasons` {id: {type: reason}}, `scores` and `<type>_typed_available`. The
  collection list holds only 13 papers typed `collection`. The other 12 are `other`-typed fillers, marked
  "filler" in their reason.
- `catalogue.json`: entries add `notes_pattern`, `count` (captions sorted into the entry) and `papers`. Each
  `caption_patterns` item is `{source, page, caption}`, where caption is the first sentence of a real caption.
  The top-level keys `method` and `unclassified` (captions no rule took) are extra too. M6 has 0 matching captions;
  its shape is written by hand.
- `vocab.json`: `aliases` holds the regex used. Entries add `papers` (papers naming it), `mentions` and
  `example_papers`. Cut-off measures (nDCG@10, MRR@10, ...) are counted per cut-off. Webis corpora
  (`Webis-XXX-NN`) are found by pattern.
- `ranges.jsonl`: adds `papers`, `confidence` (medium | low), `why_low` and `sources[].via` (sentence | table n).
  `low`/`high` are p5/p95 with 10 or more values, otherwise min/max. Only values from 0.05 to 1 count.
- `references.jsonl`: ids are `REF0001`... and rows add `cited_by` (how many entries merged). The dedupe key is the
  first 12 normalized title words.
- `lengths.json`: `shares[type].kinds[kind] = {n, median, p5, p95, present_in}` and
  `realism[type][count] = {n, median, p5, p95}`. `per_paper` holds the raw counts.
- Extra file `extract-report.json`: per-paper parse results, type reason and problems.
- Extra modules: `build.py` (rebuilds everything), `vocab_patterns.py`, `catalogue_spec.py` (data).

## Where things live

- Extracted page texts are cached outside the repo. The build used
  `<scratchpad>/webis-cache/<id>.json`, passed as an argument. The pack holds only counts, headings, caption
  first sentences, reference metadata, and the real values in `ranges.jsonl` (kept as evidence).
- Rebuild: `python -I src/paperfactory/packs/webis/build.py <repo>/data/cache/webis <cache_dir>` (needs pypdf).
