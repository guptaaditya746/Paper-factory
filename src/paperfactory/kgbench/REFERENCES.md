# References: methodology we draw on

Rewritten 2026-12-09. Bibliographic data checked on the same day against ACL Anthology, arXiv and PMLR pages
and the GitHub licence API. Marked "unverified" where I could not check. This is the only REFERENCES.md in the
repo for kgbench (no docs/REFERENCES.md exists).
Rule: **no code, prompt text or data from any of these works is in kgbench.** I read the kgbench code
and prompts and found no copied material; what is shared is concepts. Earlier drafts of this file listed
"patterns" (for example greedy set cover, objectiveness scores, weighted rubrics, aspect-span inverse
indexes). Those are NOT in the current code and are not claimed as adopted.

## 1. MDBench
- Peper, Qiu, Payani, Wang. "MDBench: A Synthetic Multi-Document Reasoning Benchmark Generated with Knowledge Guidance." Findings of ACL 2025, pp. 25592-25621. DOI 10.18653/v1/2025.findings-acl.1312. arXiv:2506.14927 (arXiv id found by web search; not opened). Verified: title, authors, venue, DOI (ACL Anthology).
- Code: github.com/jpeper/MDBench. Licence: the GitHub licence API returns no licence (verified 2026-12-09); the paper text is CC BY 4.0 (Anthology). Treat the code as not reusable.
- Concept adopted: generate structured knowledge first, then text from it, with the gold answer fixed
  before the prose; "knowledge-guided" is also our name for the approach. In kgbench: `study.py` builds
  the knowledge, `papers.py` builds a brief per paper then Haiku writes prose, Python checks it
  (CONTRACT section 0: "Python checks, Haiku interprets").
- Not adopted: tables of rows as the knowledge form, one document per row, edit-plans on a table, their
  prompts and scoring. We use claims and links between papers. Whether kgbench's "knowledge-edit" ideas
  came from MDBench or are our own design is not separable from the code; do not claim more than the concept.
- Unverified: details of the MDBench pipeline in the previous draft came from the repo's prompt file,
  not from the paper text I could read today.

## 2. EvidenceBench
- Wang, Cao, Wang, Wang, Dalvi, Prasad, Liang, Her, Wang, Yang, Yeo, Neal, Khan, Rosin, Paturi, Bergen. "EvidenceBench: A Benchmark for Extracting Evidence from Biomedical Papers." COLM 2025. arXiv:2504.18736, DOI 10.48550/arXiv.2504.18736. Verified (arXiv page). **Correction:** the earlier draft called this "Wadden-style"; Wadden is not an author.
- Code: github.com/EvidenceBench/EvidenceBench, MIT (verified in LICENSE). Data licences (CC BY 4.0 test, CC BY-NC-SA train/dev, CC BY-NC 4.0 100k) are from the previous draft and unverified today. We use no data.
- Concept adopted: an evidence item is tied to the specific sentences or passages that support it, and
  one question may need several such evidence sets. In kgbench: gold has `required_propositions`, each with
  `evidence_sets` of passage ids that the ledger checks (`benchmark.py`, `annotations.py`).
- Not adopted: biomedical hypotheses, LLM labelling of real papers, the aspect list structure, coverage
  metrics, minimal covering sets by code (I found no set-cover code).

## 3. QASA
- Lee, Lee, Park, Hwang, Kim, Lee, Lee. "QASA: Advanced Question Answering on Scientific Articles." ICML 2023 (PMLR 202:19036-19052). Verified (PMLR page). No arXiv id found.
- Code and data: github.com/lgresearch/QASA, MIT (verified in LICENSE). Separate data licence: not stated; unverified.
- Concept adopted: questions on scientific papers differ in depth (surface, testing, deep), so a benchmark
  should mix them. kgbench uses its own nine categories (`CATEGORIES` in `benchmark.py`: explanation,
  synthesis, claim_verification, citation_fidelity, methodology, conceptual, scope_limitations,
  contradiction_uncertainty, factual) and caps plain factual lookups at 20 percent. This is inspired by,
  not a copy of, QASA's types. Question-type definitions in the previous draft were not checked against the PDF.
- Not adopted: their questions, annotator workflow, trigger sentences, unanswerable-as-class (kgbench drops
  unanswerable questions instead).

## 4. ScholarQABench (OpenScholar)
- Asai et al. "OpenScholar: Synthesizing Scientific Literature with Retrieval-augmented LMs." arXiv:2411.14199 (Nov 2024), DOI 10.48550/arXiv.2411.14199, 25 authors. Verified (arXiv page). ScholarQABench is the benchmark introduced in that paper. Peer-reviewed venue: none listed on arXiv; a later journal version may exist; unverified.
- Code and data: github.com/AkariAsai/ScholarQABench, code MIT (verified through GitHub API). Data licence ODC-By 1.0 is from the previous draft; unverified today.
- Concept adopted: judge long answers against a list of required points (rubric items) rather than a
  single reference string. In kgbench the required points are `required_propositions` with evidence ids
  and a coverage check (`compare_coverage`, `judge_gold`). Weights, tiers, length bands and citation
  scores from ScholarQABench are not implemented.
- Not adopted: rubrics, snippets, judge prompt (not read), scripts.

## 5. SciFact
- Wadden, Lin, Lo, Wang, van Zuylen, Cohan, Hajishirzi. "Fact or Fiction: Verifying Scientific Claims." EMNLP 2020, pp. 7534-7550. DOI 10.18653/v1/2020.emnlp-main.609. arXiv:2004.14974. Verified (ACL Anthology; arXiv via search).
- Dataset: github.com/allenai/scifact. Code licence: previous draft said Apache 2.0; today's API check returned an unrecognised licence file, so unverified. Claims/annotations CC BY 4.0 (LICENSE text, verified). Corpus licence (ODC-By) unverified.
- Concept adopted: claim verification with three outcomes plus evidence. kgbench has `VERDICTS`
  (supported, contradicted, insufficient_support) for `claim_verification` and `citation_fidelity` questions. The label set is analogous (SUPPORT, CONTRADICT, no information), renamed.
- Not adopted: claims, corpus, models, rationale sentence indices, label-flipping data construction by code.
- Note: "SciFact" also appears in `checks.py` only as a word on a list of benchmark names that must not occur in papers.

## What kgbench has that none of these provide
Study plan with promises, content policy, claim ledger with verification and local repair, blind answering
and closed-book check, per-stage cache. These are our own design; do not attribute them to the works above.

## Open checks
- Read MDBench and QASA full texts to confirm the concept descriptions above.
- Confirm ScholarQABench data licence and a journal version, if any.
- Confirm EvidenceBench and SciFact data licences if any data is ever used (none is today).
