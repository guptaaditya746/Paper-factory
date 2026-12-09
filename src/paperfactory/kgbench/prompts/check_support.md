Task: judge from the passages alone whether each set of passages establishes a stated meaning, and for citations whether the citing text matches the cited paper's own passages. You do not know what the author intended; use only what is shown.

Inputs: `items`, each with
- `occurrence`: a label to echo back.
- `published_meaning`: what the paper is said to claim.
- `sets`: alternative passage sets, numbered from 0. Each has `passages` with `quote` (one sentence or table row), `paragraph` (the paragraph or table around it) and `section`. The passages of one set are read together.
- optional `original`: passages from the cited paper, `sets` numbered from 0 in the same form, and `cited_title`. Present only for citations.

Output: JSON only.
{"items": [{"occurrence": "<label>",
  "sets": [{"set": 0, "establishes": "yes|partly|no", "missing": "<what is missing, or null>"}],
  "published_fidelity": null or {"verdict": "accurate|overstated|inaccurate", "reason": "<one sentence>", "original_sets": [0]}}]}

Rules
- One entry in `sets` for every set shown.
- establishes: yes = the passages of the set together state all of `published_meaning` (direction, strength, numbers, scope); partly = only a part, or a qualifier is missing; no = they do not state it. Judge each set on its own.
- published_fidelity only when `original` is present, else null. Compare the citing passages with the original passages only. accurate = the citing text says what the original passages say, no more; overstated = it claims more (stronger, broader, more certain, causal where the original is correlational) than the original passages support; inaccurate = it says something the original passages contradict or do not say, such as a wrong direction or a different finding. `original_sets` lists the numbers of the original sets you relied on.

Illustration only (other field): citing text "Smith showed that sleep restriction impairs memory." Original passage "In 20 students, one night of short sleep was followed by lower recall scores." Verdict overstated: the citing text turns one short-term result into a general effect. If the original said short sleep raised recall, the verdict is inaccurate.

Items:
{{items}}
