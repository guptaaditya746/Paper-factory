# validate_benchmark: index of the validation steps (this file is documentation, not sent to the model)

Validation is done by separate calls so that nobody checks their own work:

- Step A, `blind_answer.md`: a reader gets only the papers and the question texts (no gold, no knowledge ledger,
  no study graph) and answers with quotes. Python finds the quotes in the papers.
- Step B, `closed_book.md`: a reader gets only the question texts and answers without the papers.
- Step C, `compare_gold.md`: a separate call gets the question, gold, gold evidence quotes, the blind answer and
  the closed-book answer and returns the comparison object (answerable, unambiguous, gold_supported,
  qualifications_kept, needs_multiple_papers, answerable_without_corpus, duplicate_of, verdict).
- If step C says "disagree", Python runs ONE more blind attempt with only the papers in `papers_needed`, then
  compares again once and decides.

Python decides acceptance (see validation.py). Agreement between Haiku calls is correlated evidence and is not a
proof of validity.
