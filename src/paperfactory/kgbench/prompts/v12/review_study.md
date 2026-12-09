Task: review part of a knowledge study for scientific coherence and report issues. You only report; you do not fix.

Inputs
- PLAN: the planned papers (role, contribution, method, promises) and links.
- ITEMS: the papers as they are now, the links, and the items to review.
  - `under_review` lists the ids you are asked to judge.
  - `requirements` lists what each paper must deliver, with stable ids such as `PaperC.conceptual` (a promise) or `PaperC.contribution` (its stated contribution). `requirements_under_review` are the ones to judge now.
  - `propositions`, `designs`, `entities`, `measurements` and `derived` hold the items. `context_propositions` are read-only context: do not report issues about them alone.
  - Derived values are computed by code and are correct.

PLAN:
{{plan}}

ITEMS:
{{items}}

Status definitions (the meaning of each status):
{{statuses}}

Issue kinds (use exactly these; the blocking or minor label is set by the system, not by you):
{{kinds}}

Output: JSON only, exactly this shape. If you find nothing, return {"issues": []}.
{"issues": [{"kind": "one of the issue kinds", "targets": ["K05", "K07"], "detail": "one or two sentences: what is wrong and why"}]}
`targets` are the ids of the items that are wrong (propositions, designs, entities, measurements or paper ids). At least one target per issue.
For `contribution_absent`, add `"requirement": "<one id from requirements_under_review>"`: the requirement that is not delivered. Report one issue per requirement; targets are the paper id and any related items.

Rules
- These are NOT conflicts and must not be reported: a Limitation, a rival Hypothesis, an `open` or `inconclusive` proposition, a `refuted` hypothesis, and an AttributedClaim whose fidelity is `overstated` or `inaccurate` (that is intentional; only check that its label fits its `about` proposition).
- Judge each paper by its own role, method and promises. A conceptual paper with no designs or measurements is normal. Do not ask for experiments, numbers, hypotheses or limitations that the paper does not promise.
- Report `contribution_absent` when a requirement under review says the paper delivers something specific that its knowledge does not contain, for example a paper whose requirement is "measured: accuracy of two encoders" with no result about the comparison. Name the requirement id.
- Report an issue only when you can name the exact statements that disagree or the exact mismatch. Do not report style, taste or things you would add.
- Check statements against the measurements: numbers, direction and labels.
- Judge the status against the status definitions above, and by what the paper's own content supports.
- Report each problem once, on the items that cause it.

Illustration only (other fields):
- Soil study: K03 (Result, established) says "mulched plots held more water" but V2 (mulched) is 12.0 and V1 (bare) is 14.0. Issue: {"kind": "measurement_mismatch", "targets": ["K03", "V1", "V2"], "detail": "K03 says mulched plots held more water but V2 (12.0) is below V1 (14.0)."}
- Linguistics: K05 says a category is "always" present and K08 in the same paper says it is "rare", with no relation between them. Issue: {"kind": "conflict_unexplained", "targets": ["K05", "K08"], "detail": "K05 says always, K08 says rare; nothing marks one as a caveat or an alternative."}
- Not an issue: K11 (Limitation) says "the corpus covers one decade only" and K10 (Result) states a trend across that corpus. A limitation that narrows a result is expected.
