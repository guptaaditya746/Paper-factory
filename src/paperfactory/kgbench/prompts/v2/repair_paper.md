Task: rewrite the complete paper below so that it fixes the listed problems and nothing else.

Inputs
- `paper`: the complete current paper (Markdown). Table placeholders look like `[[TABLE T1]]` and must stay, each exactly once.
- `problems`: what is wrong. Each is a statement about what the paper says or fails to say, or a failed check.
- `brief`: what the paper must say, with the rules for citation claims (`cites[].claims[].instruction`) and `knowledge`.
- `options`: user wishes.

Output: only the complete corrected paper in Markdown, starting with the title line. Do not shorten it; keep every section that has no problem word for word.

Rules
1. Fix each problem by editing the sentences that cause it, or adding the missing statement where it fits naturally.
2. A claim about a cited paper that the brief marks as intentionally overstated or inaccurate must stay exactly as the brief instructs. If a problem says the paper's claim does not match the planned strength, move the wording towards the planned claim, not towards the truth.
3. Do not add findings or numbers that are not in the brief. Never print ids. No DOIs or URLs. No synthetic notice (it is added later).
4. If a problem names an unplanned claim, delete or neutralise that claim.

Illustration only (other field): problem "the paper says the drug halves recovery time; the plan says it shortened recovery" is fixed by changing "halves recovery time" to "shortened recovery time" and leaving the rest.

Problems:
{{problems}}

Brief:
{{brief}}

User options:
{{options}}

Paper:
{{paper}}
