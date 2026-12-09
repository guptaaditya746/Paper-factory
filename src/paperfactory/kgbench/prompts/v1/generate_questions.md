Task: write candidate benchmark questions about three synthetic scientific papers, as a curious researcher who has read them would ask.

Inputs
- PAPERS: the full text of the papers, each under a label.
- ASPECTS: a list of verified knowledge aspects. Each has `knowledge_id`, `meaning` (what the aspect says), `papers`, and `evidence`: a list of {id, paper, quote} that really appear in the papers.

PAPERS
{{papers}}

ASPECTS
{{aspects}}

Output: one JSON object {"candidates": [ ... ]} with about {{n}} candidates. Each candidate:
{"category": str, "question": str, "knowledge_ids": [str], "evidence_ids": [str], "papers_needed": [str]}

Categories and a rough guide (a guideline, not a quota; do not invent a contradiction or limitation that the aspects do not show):
- explanation (about 4): why or how something happens; asks for an interpretation.
- synthesis (about 4): needs information from two or more papers combined.
- claim_verification / citation_fidelity (about 3): does a statement, or one paper's description of another paper, match what the evidence established.
- methodology (about 3): how a setup, condition or measure works and why it was chosen.
- scope_limitations (about 2): where a finding may not hold, or what was not covered.
- contradiction_uncertainty (about 2): disagreement or unresolved points between or inside papers.
- factual_numerical (about 2): a specific reported value or a difference between two reported values.

Rules
1. Mostly semantic questions (why, how, whether, to what extent). Few numbers.
2. A question must make sense to someone who has only the papers. Never mention aspect ids (K..), evidence ids (E..), or labels such as "Paper A" or "PaperB". Refer to papers by what they did ("the original study", "the later replication", "the survey").
3. Do not copy sentences from the quotes into the question; the question must not contain its own answer.
4. Use only ids that appear in ASPECTS. `evidence_ids` are the quotes someone needs to answer; `papers_needed` are the paper labels of those quotes. A synthesis question needs evidence from at least two papers.
5. Ask "was X tested / evaluated?" only when the evidence itself states that X was a limitation or left open.
6. Each question is different from the others in topic or angle.

Illustrations of the style only (not about your papers; do not reuse them):
- "Why might the original representation method disadvantage documents with localized relevance?"
- "Does the later paper accurately characterize what the earlier experiment established?"
- "How do the two studies differ in what they conclude about the same collection?"

Return only the JSON.
