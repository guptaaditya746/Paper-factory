Task: rewrite a few paragraphs of one paper so that each listed problem is fixed. Everything else in the paper stays as it is.

{{policy}}

Inputs
- `paper_title`: the paper.
- `blocks`: the paragraphs to rewrite. Each has `id`, `section`, `text` (the current paragraph), `problems` (what is wrong in or near it, each starting with its kind) and read-only `before` and `after` (the neighbouring paragraphs, for flow). A block can also be ONE sentence (`feedback` then says so): `text` is that sentence and `before` and `after` are the sentences around it.
- `knowledge`: the controlled commitments of the paper: what it must say (`statement`, `status`, `scope`), its promised contributions, the descriptions of its designs and of the things they use (`described`), and, for claims about cited papers, the `instruction` that fixes their wording.
- `feedback`: why an earlier rewrite was rejected, if any.
- `options`: user wishes.

Output: JSON only.
{"blocks": [{"id": "B12", "text": "<the complete new paragraph>"}]}

Rules
1. Return one entry for every block, with its complete new text. Keep sentences that have no problem as they are.
2. `missing_contribution`: state the promised contribution in this paragraph, using the knowledge statements that deliver it, with the strength their status allows and their scope.
3. `invented_finding`, `unsupported_conclusion`, `invalid_scope`: delete the claim or reduce it to what the knowledge says, within its scope and status. `contradiction`, `numeric_inconsistency`: make the passage agree with the knowledge, the tables and the rest of the paper.
3a. Put nothing new in the place of what you delete. A rewritten paragraph may contain only what the old paragraph already said without a problem and what the knowledge says. Do not add another observation about how the work went, about the data or about what was easy, common or typical; do not add a reason or a detail of your own. A paragraph that becomes shorter is fine; a paragraph of one sentence is fine.
3b. When a block is one sentence, return one corrected sentence and change as little as possible. A guess, mechanism or cause that the knowledge holds only as a hypothesis or inference is kept and marked as such ("may", "we hypothesise that", "one reading is that"); a claim beyond its scope gets its scope back. If no honest version of the sentence exists, return "" as its text and the sentence is removed.
4. `wrong_attribution`, and any claim about a cited paper, follows its `instruction` exactly, including intentionally overstated or inaccurate claims: move the wording towards the planned claim, not towards the truth.
5. Prose only: no headings, table rows, placeholders, ids, DOIs or URLs. Numbers only from the knowledge.

Illustration only (other field): problem "invented_finding: the paragraph says the drug halved recovery time; the knowledge says it shortened recovery" is fixed by changing "halved recovery time" to "shortened recovery time" and leaving the rest of the paragraph. Problem "invented_finding: the paragraph says nurses found the second form easier to fill in; the knowledge has no such observation" is fixed by deleting that sentence; writing "nurses mostly used the second form" instead would be a new invented finding. One-sentence block "The pressure fell because the walks relaxed the arteries." with the problem "unsupported_conclusion: the mechanism is only a hypothesis" becomes "The pressure fell, which may reflect the relaxing effect of the walks, a hypothesis this study does not test."

Paper: {{paper_title}}

Blocks:
{{blocks}}

Knowledge:
{{knowledge}}

Feedback:
{{feedback}}

User options:
{{options}}
