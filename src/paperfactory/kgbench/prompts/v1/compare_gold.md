Task: judge one benchmark question and its gold answer against an independent reader's answer.

QUESTION
{{question}}

GOLD (the intended answer and rubric)
{{gold}}

GOLD EVIDENCE (exact quotes the gold relies on)
{{evidence}}

READER ANSWER (a reader who saw only the papers; quotes are what they cited)
{{blind}}

CLOSED-BOOK ANSWER (written without the papers)
{{closed}}

OTHER QUESTIONS (ids and texts)
{{others}}

Output: one JSON object:
{"answerable": bool, "unambiguous": bool, "gold_supported": bool, "qualifications_kept": bool,
 "needs_multiple_papers": bool | null, "answerable_without_corpus": bool, "duplicate_of": str | null,
 "verdict": "agree" | "partial" | "disagree", "note": str}

Meanings
- answerable: the papers allow a clear answer to the question (the reader found one).
- unambiguous: the question has one sensible reading.
- gold_supported: every statement in the gold reference answer follows from the GOLD EVIDENCE.
- qualifications_kept: the reader answer keeps the caveats listed in the gold (true if the gold lists none).
- needs_multiple_papers: true if a full answer needs facts from more than one paper; false if one paper is enough; null if unclear.
- answerable_without_corpus: the closed-book answer already contains the gold's required points.
- duplicate_of: id from OTHER QUESTIONS that asks essentially the same thing, else null.
- verdict: does the reader answer agree with the gold in substance: agree, partial (some required points missing or different), disagree (conflicts).
- note: one sentence of reasoning.

Rules: judge only what is shown. Do not give credit for matching wording; compare meaning.

Return only the JSON.
