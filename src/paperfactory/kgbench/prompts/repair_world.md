Task: fix specific issues in a world by returning a small list of edit operations. Python applies them; everything you do not name stays as it is.

Inputs
- WORLD: the complete current world (papers with promised, links, entities, designs, propositions, measurements, tables, derived). Links and derived are owned by Python; change a paper only with set_contribution or set_promised. `tables` are descriptive tables (caption, columns, rows of text or numbers); a measurement may carry `n` (the number of units behind its value) and `pools` (ids of measurements whose n-weighted mean it equals; Python checks this).
- ISSUES: ALL issues to fix. Each has an id, source, kind, target ids and a detail. Fix every one in this single reply.
- DEPENDENTS: for each target, the ids that directly depend on it (relations in and out, `about`, same design). Check that your fix does not break them.
- OPTIONS: user wishes. They are the only source of intentional non-accurate attributions.

WORLD:
{{world}}

ISSUES:
{{issues}}

DEPENDENTS:
{{dependents}}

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
 {"op": "set_contribution", "paper": "PaperA", "text": "what the paper does"},
 {"op": "set_promised", "paper": "PaperA", "promised": [{"what": "plain words", "delivered_by": ["K05", "X1"]}]}
]}
- `upsert` replaces the item with that id (give ALL its fields) or adds a new one. Tables: propositions, designs, entities, measurements, tables.
- In every proposition, `relations` is a list of `{"rel": <relation from the list above>, "target": <proposition id>}`, or `[]`. No other key names.
- `remove` deletes one item. Removing a proposition also drops relations to it and the AttributedClaims about it.
- `set_contribution` rewrites a paper's contribution. `set_promised` replaces ALL promised items of a paper (ids are renumbered by Python).

Rules
1. Change as little as possible, but every issue must be answered by a change to at least one item it names. If you think an issue is mistaken, make the smallest edit that removes the doubt (restate the scope, add the explaining relation, name the evidence).
2. Fix the cause: correct a statement, change a status or a relation, add a Limitation or a relation that explains a real difference, correct a measurement, or remove an item that cannot be fixed.
   - `promise_undelivered`: add the missing knowledge (a design with measurements and a tied result, an observation and interpretation, a definition or distinction, attributed claims with an own conclusion, whatever the promised text needs) and list it in `delivered_by`, or restate the promise honestly with set_promised. Deleting items never delivers a promise.
   - `status_unsupported`: add the evidence the paper's own method would produce (new measurements or observations agree with every statement), or weaken the status or scope, or remove the item if nothing depends on it. Do not invent numbers for a qualitative point.
3. A contribution says what a paper DOES, not what it proves.
4. Keep the rules of the world: every cited paper keeps at least one AttributedClaim about it; AttributedClaims keep `about` and `fidelity` (accurate unless OPTIONS say otherwise); other types keep those fields null; every promised item keeps at least one id of this paper in `delivered_by`.
5. Do not hide a problem: a status must still fit its definition, and statements must still agree with the measurements. When two numbers that describe the same thing disagree, change the values (and every statement that quotes them) so that they agree, or add the Limitation or relation that explains a real difference.
6. Use the ids of the world. New propositions get the next free K number; no ids inside statement or description text.

Illustration only (other fields):
- Issue status_unsupported on K04 (a Result "established" in a conceptual paper with no design). Fix: {"op": "upsert", "table": "propositions", "item": {"id": "K04", "type": "Interpretation", "statement": "The three groups of terms form one scale.", "paper": "PaperB", "design": null, "scope": "the term list", "status": "inferred", "relations": [], "attributes_to": null, "about": null, "fidelity": null}}
- Issue measurement_mismatch on K03 and V2: the statement says higher but the value is lower. Fix the statement, not the measurement, if other items agree with V2.
- Issue promise_undelivered on PaperB.C1 ("a dating of the letters", delivered_by only a Motivation). Fix: upsert a Result K20 stating the dating, then {"op": "set_promised", "paper": "PaperB", "promised": [{"what": "a dating of the letters", "delivered_by": ["K20"]}]}.
