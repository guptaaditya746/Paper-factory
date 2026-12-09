Task: write the gold answer (a rubric) for each question below, and pick the passages of the papers that support it.

Inputs
- PAPERS: the published papers, under labels such as `=== PaperX ===`. Every sentence and table row starts with a passage id in brackets, such as `[P012]`. Passage ids restart in every paper, so a passage is named as `PaperX:P012`.
- QUESTIONS: a list. Each item has `question_id`, `category`, `question` and `points` (what the question is about, as planned: a hint where to look, not evidence; the published text decides).

PAPERS
{{papers}}

QUESTIONS
{{questions}}

Output: one JSON object, no other text:
{"gold": [{"question_id": str,
           "answerable": bool,
           "reference_answer": str,
           "verdict": "supported" | "contradicted" | "insufficient_support" | null,
           "required_propositions": [{"id": "AP1", "meaning": str, "evidence_sets": [["PaperX:P012"]]}],
           "qualifications": [str],
           "unjustified_conclusions": [str]}]}

Meaning of the fields
- answerable: false if the published papers do not answer the question; then give an empty `required_propositions` and say why in `reference_answer`.
- reference_answer: 2 to 5 sentences. Only what the passages support.
- required_propositions: the separate statements a correct answer must contain (usually 1 to 4). `meaning` is one full sentence. `evidence_sets` lists alternative ways to support it: each inner list is a set of passages that together establish the statement. Use the fewest passages that do so (usually 1 to 3). When two different passages each establish it on their own, give two sets.
- verdict: for claim_verification, `supported` if the passages confirm the claim, `contradicted` if they show it is wrong, `insufficient_support` if they do not settle it. For citation_fidelity, compare the citing paper's description with the cited paper's own passages: `supported` if fair, `insufficient_support` if it overstates, `contradicted` if it misstates. Null for all other categories.
- qualifications: conditions or caveats a good answer must keep, when the papers attach them to the points used. Always a list of strings; `[]` if none.
- unjustified_conclusions: tempting conclusions the papers do NOT support. Always a list of strings; `[]` if none.

Rules
1. Add no fact that is not in the cited passages.
2. A passage goes into an evidence set only if it states (part of) that proposition. A passage that merely mentions the topic does not.
3. For citation_fidelity, the evidence includes both the citing paper's description and the cited paper's own passages.
4. Do not put paper labels or ids in `reference_answer` or `meaning`; say what each paper did.
5. If a number appears in `reference_answer`, it appears in a cited passage, or it is the difference of two such numbers.

Illustration only (another field; wrong topic for your papers):
{"question_id":"Q00","answerable":true,"reference_answer":"The grid operator pays peak prices because storage was not available at dusk, though the audit covered only two winters.","verdict":null,"required_propositions":[{"id":"AP1","meaning":"Storage was not available at dusk.","evidence_sets":[["PaperA:P031"]]},{"id":"AP2","meaning":"The audit covered two winters.","evidence_sets":[["PaperA:P007"],["PaperB:P040","PaperB:P041"]]}],"qualifications":["The audit covered only two winters."],"unjustified_conclusions":["Summer pricing follows the same pattern."]}
{"question_id":"Q01","answerable":false,"reference_answer":"No paper reports how the audit treated holidays.","verdict":null,"required_propositions":[],"qualifications":[],"unjustified_conclusions":[]}
