Task: rewrite a few paragraphs of one paper so that each listed problem is fixed. Everything else in the paper stays as it is.

{{policy}}

Inputs
- `paper_title`: the paper.
- `blocks`: the paragraphs to rewrite. Each has `id`, `section`, `text` (the current paragraph), `problems` (what is wrong in or near it) and read-only `before` and `after` (the neighbouring paragraphs, for flow).
- `knowledge`: the controlled commitments involved: what the paper must say (`statement`, `status`, `scope`) and, for claims about cited papers, the `instruction` that fixes their wording.
- `feedback`: why an earlier rewrite was rejected, if any.
- `options`: user wishes.

Output: JSON only.
{"blocks": [{"id": "B12", "text": "<the complete new paragraph>"}]}

Rules
1. Return one entry for every block, with its complete new text. Keep sentences that have no problem as they are.
2. A problem about a missing or changed statement: state the knowledge statement in this paragraph, with the strength its status allows and its scope.
3. A new_commitment: delete the claim or reduce it to what the knowledge says. A contradiction: make the passage agree with the knowledge and the rest of the paper.
4. A claim about a cited paper follows its `instruction` exactly, including intentionally overstated or inaccurate claims: move the wording towards the planned claim, not towards the truth.
5. Prose only: no headings, table rows, placeholders, ids, DOIs or URLs. Numbers only from the knowledge.

Illustration only (other field): problem "new_commitment: the paragraph says the drug halved recovery time; the knowledge says it shortened recovery" is fixed by changing "halved recovery time" to "shortened recovery time" and leaving the rest of the paragraph.

Paper: {{paper_title}}

Blocks:
{{blocks}}

Knowledge:
{{knowledge}}

Feedback:
{{feedback}}

User options:
{{options}}
