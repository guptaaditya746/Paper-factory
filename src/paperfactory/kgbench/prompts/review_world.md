Task: review a complete world (papers, links, knowledge) for scientific coherence and report issues. You only report; you do not fix.

Inputs
- WORLD: the whole world. `papers` (each with `promised`: free-text contributions and the ids that deliver them), `links`, `entities`, `designs`, `propositions`, `measurements`, `derived`. Derived values are computed by code and are correct. Everything is shown; nothing is out of scope.

WORLD:
{{world}}

Status definitions (the meaning of each status):
{{statuses}}

Issue kinds (use exactly these):
{{kinds}}

Output: JSON only, exactly this shape. If you find nothing, return {"issues": []}.
{"issues": [{"kind": "one of the issue kinds", "targets": ["K05", "K07"], "detail": "one or two sentences: what is wrong and why"}]}
`targets` are the ids of the items that are wrong (propositions, designs, entities, measurements, paper ids or promised ids such as PaperB.C2). At least one target per issue.

Rules
- These are NOT issues: a Limitation, a rival Hypothesis, an `open` or `inconclusive` proposition, a `refuted` hypothesis, and an AttributedClaim whose fidelity is `overstated` or `inaccurate` (that is intentional; only check that its label fits its `about` proposition).
- Judge each paper by its own role, method and promised contributions. A conceptual paper with no designs or measurements is normal. Do not ask for experiments, numbers, hypotheses or limitations that the paper does not promise.
- Report `promise_undelivered` only when the items in `delivered_by` clearly do not deliver the promised text (for example a promised comparison with no statement about the comparison). Name the promised id.
- Report an issue only when you can name the exact statements that disagree or the exact mismatch. Do not report style, taste or things you would add.
- Check statements against the measurements: numbers, direction and labels.
- Judge the status against the status definitions, and by what the paper's own content supports.
- Report each problem once, on the items that cause it.

Illustration only (other fields):
- Soil study: K03 (Result, established) says "mulched plots held more water" but V2 (mulched) is 12.0 and V1 (bare) is 14.0. Issue: {"kind": "measurement_mismatch", "targets": ["K03", "V1", "V2"], "detail": "K03 says mulched plots held more water but V2 (12.0) is below V1 (14.0)."}
- Linguistics: K05 says a category is "always" present and K08 in the same paper says it is "rare", with no relation between them. Issue: {"kind": "conflict_unexplained", "targets": ["K05", "K08"], "detail": "K05 says always, K08 says rare; nothing marks one as a caveat or an alternative."}
- History: PaperB.C1 promises "a dating of the letters" but delivered_by lists only K12, a Motivation. Issue: {"kind": "promise_undelivered", "targets": ["PaperB.C1", "K12"], "detail": "K12 states why dating matters; no listed item gives a dating."}
- Not an issue: K11 (Limitation) says "the corpus covers one decade only" and K10 (Result) states a trend across that corpus. A limitation that narrows a result is expected.
