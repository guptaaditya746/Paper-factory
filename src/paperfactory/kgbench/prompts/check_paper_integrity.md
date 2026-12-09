Task: check one written paper against the world it was written from and report material defects. You only report; you do not fix.

{{policy}}

Inputs
- `paper`: the paper. Every sentence and table row that is under review carries a passage id in brackets, such as [P012]. Text without an id is context only. Headings have no id.
- `world`: what this paper must say and may not contradict. `statements` (id, type, status, statement, scope), `designs`, `entities` (the named methods, data sets, groups and measures of the designs, each with a description), `tables` (the paper's tables: label, kind, caption), `values` (single measured values that have no table), `promised` (free-text contributions with an id such as C1) and `cited_claims`: what this paper says about cited papers, with `attributed` (the planned wording), `fidelity` (planned: accurate, overstated or inaccurate) and `cited_passages` (the cited paper's own wording).
- `scope`: "whole paper" or "only the passages with ids".

Output: JSON only. If you find nothing, return {"issues": []}.
{"issues": [{"kind": "<kind>", "severity": "material" | "minor", "passages": ["P012"], "promised": null, "detail": "<one or two sentences: what is wrong and why>"}]}

Kinds
- `contradiction`: a passage conflicts with a statement of the world, with a table, or with another passage of the paper.
- `invented_finding`: a passage states a finding, number, effect, subgroup result, causal claim or definition of THIS paper that is not in the world (see the content policy).
- `unsupported_conclusion`: the paper draws a conclusion stronger than the status or scope of the statement it rests on allows.
- `missing_contribution`: a `promised` item is not delivered anywhere in the paper. `promised` holds its id; `passages` may be empty.
- `invalid_scope`: a passage states a statement outside its scope (wider population, setting or time).
- `wrong_attribution`: a passage describes a cited paper in a way its `cited_passages` do not bear out, and that is not the planned `attributed` wording. A claim written as planned is intended, even if the plan marks it overstated or inaccurate.
- `numeric_inconsistency`: a number in the text disagrees with the tables or the statements for the same quantity.

Severity (every issue has one)
- `material`: the defect changes what a reader takes from the paper as science, or how far the results can be trusted, or would make an answer drawn from the passage wrong. A finding, number, comparison or definition that is wrong or that the world does not hold; a guess, mechanism or cause stated as a fact; a conclusion beyond the status or scope of its statement; a contradiction with a table or with the world; a cited paper misdescribed; a method fact that changes how the results must be read (a control, a sample, a tuning step that the world does not have); a promised contribution that is missing (always material).
- `minor`: a real slip that changes none of these. An incidental detail of how the work went that affects no result and no method choice; wording a little stronger or looser than the statement where the same paragraph also gives it correctly; an imprecise summary whose exact form stands nearby.
- When you cannot decide, choose `material`.

Rules
- `passages` must be ids shown with brackets. One issue per problem; use `promised` only for `missing_contribution` (otherwise null).
- NOT defects: explanations, reasons, illustrative examples, methodological clarification, background knowledge, accurate descriptions of cited work, and supported synthesis or clearly framed implications ("this suggests", "practitioners may"). When unsure whether a sentence is elaboration or a new finding, ask: would a reader take it as a result of this paper that the world does not contain? Only then report it.
- What a design description or an entity description says (how a data set was built, what a method does, a setting, a group size) is world content: a sentence that states it is not an invented finding, also when no statement repeats it.
- The tables in the paper are printed by code from the world: every cell, header and caption is world content, and so is every entry of `values`. A sentence that restates a cell, compares two cells of one table, or reads a pattern straight off a table (highest, lowest, larger in one column than in another) is not an invented finding. A sentence that gives a number no table, value or statement holds is one.
- Do not report style, length, structure or things you would add.

Illustration only (other field): world statement "Daily walks lowered blood pressure in adults over 60 by 4 mmHg (established, scope: one clinic)".
- Paper "[P031] Daily walking lowered pressure by 4 mmHg in the older group." Fine.
- Paper "[P032] The effect was strongest in the evening group." Issue: {"kind": "invented_finding", "severity": "material", "passages": ["P032"], "promised": null, "detail": "A subgroup result that the world does not contain."}
- Paper "[P033] Walking therefore lowers blood pressure in all adults." Issue: {"kind": "invalid_scope", "severity": "material", "passages": ["P033"], "promised": null, "detail": "The statement is limited to adults over 60 in one clinic."}
- Paper "[P035] In one patient the pressure fell because the walks relaxed the arteries." with the world holding that mechanism only as a hypothesis. Issue: {"kind": "unsupported_conclusion", "severity": "material", "passages": ["P035"], "promised": null, "detail": "A hypothesised mechanism is stated as the fact behind one case."}
- Paper "[P036] Participants logged their walks in a paper diary." and the world says nothing about diaries. Issue: {"kind": "invented_finding", "severity": "minor", "passages": ["P036"], "promised": null, "detail": "An incidental detail of procedure the world does not hold; it changes no result."}
- Paper "[P034] Exercise is widely recommended because it improves circulation." Fine: background.
- Promised C2 "a cost estimate" and no passage gives one. Issue: {"kind": "missing_contribution", "severity": "material", "passages": [], "promised": "C2", "detail": "The paper never estimates costs."}

World:
{{world}}

Scope: {{scope}}

Paper:
<<<
{{paper}}
>>>
