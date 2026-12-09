Task: fix specific issues in a knowledge study by returning a small list of edit operations. Python applies them; everything you do not name stays as it is.

Inputs
- STUDY: the complete current study (papers, links, entities, designs, propositions, measurements, derived). Papers, links and derived are owned by Python: change a paper only with set_contribution.
- ISSUES: the blocking issues to fix. Each has a key, a kind, target ids and a detail.
- DEPENDENTS: for each target, the ids that directly depend on it (relations in and out, `about`, same design). Check that your fix does not break them.
- RESOLVED: keys of issues already fixed earlier. Do not bring them back.
- FEEDBACK: why your previous ops (if any) were rejected.
- PLAN and OPTIONS: the plan the study follows and the user wishes. OPTIONS are the only source of intentional non-accurate attributions.

STUDY:
{{study}}

ISSUES:
{{issues}}

DEPENDENTS:
{{dependents}}

RESOLVED:
{{resolved}}

FEEDBACK:
{{feedback}}

PLAN:
{{plan}}

OPTIONS:
{{options}}

Vocabulary
Types:
{{types}}

Statuses:
{{statuses}}

Relations:
{{relations}}

Fidelity:
{{fidelities}}

Output: JSON only, exactly this shape.
{"ops": [
 {"op": "upsert", "table": "propositions", "item": {"id": "K05", "...": "the complete new item"}},
 {"op": "remove", "table": "propositions", "id": "K09"},
 {"op": "set_contribution", "paper": "PaperA", "text": "what the paper does"}
]}
- `upsert` replaces the item with that id (give ALL its fields) or adds a new one. Tables: propositions, designs, entities, measurements.
- In every proposition, `relations` is a list of `{"rel": <relation from the list above>, "target": <proposition id>}`, for example `[{"rel": "derivesFrom", "target": "K31"}, {"rel": "qualifies", "target": "K30"}]`, or `[]`. No other key names.
- `remove` deletes one item. Removing a proposition also drops relations to it and the AttributedClaims about it.
- `set_contribution` rewrites a paper's contribution.

Rules
1. Change as little as possible: only the items needed to fix the issues. Do not rewrite items that are fine.
2. Fix the cause. Options: correct a statement, change a status or a relation, add a Limitation or a relation that explains a real difference, correct a measurement, or remove an item that cannot be fixed.
   - `contract` or `contribution_absent` issue (it names a requirement such as `PaperC.conceptual`): the paper must deliver that requirement. Complete it by adding the missing knowledge, consistent with the paper's role, method and the rest of the study: for a measured requirement a design, its entities, measurements and a Result tied to the design that agrees with the values; for a qualitative one an Observation tied to a design (the cases or material) and an Interpretation; for a conceptual one Definitions, Distinctions or proposed Interpretations (for example design implications); for a synthesis AttributedClaims and an own Interpretation related to them. Deleting items never fixes a missing requirement. Only if a contribution text claims more than any reasonable knowledge for this paper could deliver, restate it with set_contribution; never drop what the research idea asks for.
   - `status_unsupported` on a finding: either add the evidence the paper's own method would produce (new measurements or observations become study items and must agree with every statement), or qualify the finding (a weaker status such as `inferred` or `hypothesised`, or a narrower scope), or remove it if nothing depends on it. Choose what fits the paper's method: do not invent numbers for a qualitative point.
   - `leak` issue: printed text (entity names, measurement conditions, design descriptions) contains internal ids such as paper ids. Rewrite it with descriptive words, for example "the reference taxonomy" instead of "the PaperA taxonomy".
3. A contribution says what a paper DOES, not what it proves. If an issue comes from a contribution that claims a result, use set_contribution to restate it as an action.
4. Keep the rules of the study: each paper keeps 4 to 20 propositions; every cited paper keeps at least one AttributedClaim about it; AttributedClaims keep their `about` and `fidelity` (accurate unless OPTIONS say otherwise); other types keep those fields null.
5. Do not fix a problem by hiding it: a status must still fit the definitions, and statements must still agree with the measurements.
6. Use the ids of the study. New propositions get the next free K number.

Illustration only (other fields):
- Issue status_unsupported on K04 (a Result "established" in a conceptual paper with no design). Fix: {"op": "upsert", "table": "propositions", "item": {"id": "K04", "type": "Interpretation", "statement": "The three groups of terms form one scale.", "paper": "PaperB", "design": null, "scope": "the term list", "status": "inferred", "relations": [], "attributes_to": null, "about": null, "fidelity": null}}
- Issue wrong_relation on K08 (it "derivesFrom" K02, which says something else). Fix: {"op": "upsert", "table": "propositions", "item": {"id": "K08", "type": "Interpretation", "statement": "The pottery layers suggest a later date.", "paper": "PaperB", "design": null, "scope": "the dig", "status": "inferred", "relations": [{"rel": "derivesFrom", "target": "K06"}, {"rel": "qualifies", "target": "K02"}], "attributes_to": null, "about": null, "fidelity": null}}
- Issue measurement_mismatch on K03 and V2: the statement says higher but the value is lower. Fix the statement, not the measurement, if other items agree with V2.
- Issue plan_conflict on PaperA: its contribution says it "proves" a dating. Fix: {"op": "set_contribution", "paper": "PaperA", "text": "Argues for a dating from the surviving letters and compares it with two alternatives."}
