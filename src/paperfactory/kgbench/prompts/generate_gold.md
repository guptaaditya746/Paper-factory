Task: write the gold answer (a rubric) for each question below, using only the passages given for that question.

Inputs: QUESTIONS, a list. Each item has:
- `question_id`, `category`, `question`;
- `fixed_verdict`: for citation_fidelity, the verdict is already decided (it is `supported`, `insufficient_support` or `contradicted`); you only explain it. Null for every other category;
- `points`: what the papers' text says at the target points (`occurrence`, `meaning`);
- `passages`: the evidence, each {`id`, `paper`, `section`, `quote`, `paragraph`}. `quote` is the exact supporting text, `paragraph` is the paragraph around it;
- `original_passages`: citation_fidelity only: the cited paper's passages that the citing paper describes. Otherwise empty.

QUESTIONS
{{questions}}

Output: one JSON object, no other text:
{"gold": [{"question_id": str,
           "reference_answer": str,
           "verdict": "supported" | "contradicted" | "insufficient_support" | null,
           "required_propositions": [{"id": "AP1", "meaning": str, "evidence_sets": [[passage ids]]}],
           "qualifications": [str],
           "unjustified_conclusions": [str]}]}

Meaning of the fields
- reference_answer: 2 to 5 sentences. Only what the passages support.
- required_propositions: the separate statements a correct answer must contain (usually 1 to 4). `meaning` is one full sentence. `evidence_sets` lists alternative ways to support it; ids inside one inner list are needed together. Use only passage ids listed for that question (`passages` and `original_passages`).
- verdict: for claim_verification, `supported` if the passages confirm the claim, `contradicted` if they show it is wrong, `insufficient_support` if they do not settle it. For citation_fidelity copy `fixed_verdict`. Null for all other categories.
- qualifications: conditions or caveats a good answer must keep, when the passages or their paragraphs state them. Always a list of strings; `[]` if none.
- unjustified_conclusions: tempting conclusions the passages do NOT support. Always a list of strings; `[]` if none.

Rules
1. Add no fact that is not in the passages or their paragraphs.
2. Do not use a passage as a required proposition's evidence unless it establishes that proposition.
3. Do not put the paper labels or ids in `reference_answer`; say what each paper did.
4. If a number appears in `reference_answer`, it appears in a passage, or it is the difference of two numbers in passages.

Illustration only (another field; wrong topic for your papers):
{"question_id":"Q00","reference_answer":"The grid operator pays peak prices because storage was not available at dusk, though the audit covered only two winters.","verdict":null,"required_propositions":[{"id":"AP1","meaning":"Storage was not available at dusk.","evidence_sets":[["E01"]]},{"id":"AP2","meaning":"The audit covered two winters.","evidence_sets":[["E02"],["E03","E04"]]}],"qualifications":["The audit covered only two winters."],"unjustified_conclusions":["Summer pricing follows the same pattern."]}
