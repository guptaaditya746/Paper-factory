Task: write the gold answer (a rubric) for each question below, and pick the passages of the papers that support it.

Inputs
- PAPERS: the published papers, under labels such as `=== PaperX ===`. Every sentence and table row starts with a passage id in brackets, such as `[P012]`. Passage ids restart in every paper, so a passage is named as `PaperX:P012`.
- QUESTIONS: a list. Each item has `question_id`, `category`, `question` and `points` (what the question is about, as planned: a hint where to look, not evidence; the published text decides). For a citation_fidelity question, `citing_paper` and `cited_paper` name the two papers.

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
           "essential_qualifications": [{"text": str, "evidence_sets": [["PaperX:P012"]]}],
           "optional_context": [{"text": str, "evidence_sets": [["PaperX:P012"]]}],
           "unjustified_conclusions": [str]}]}

Meaning of the fields
- answerable: false if the published papers do not answer the question; then give an empty `required_propositions` and say why in `reference_answer`.
- required_propositions: the separate statements a correct answer MUST contain because the question asks for them (usually 1 to 4). `meaning` is one full sentence. A fact that the question itself already states is not required. A statement the question does not ask for is not required.
- essential_qualifications: a limit or condition that the papers attach to the points you use, and without which the answer would mislead (for example "only in one setting", "the cause is not established"). Each needs evidence. `[]` if none.
- optional_context: true statements from the papers that help but that a correct answer can leave out. Each needs evidence. They are never required. `[]` if none.
- evidence_sets (in every item): a list of alternatives. Each inner list holds ALL passages needed together to establish the statement (AND). Different inner lists are alternatives, and each one alone must be enough (OR). Use the fewest passages that do the job (usually 1 to 3). Give a second inner list only when a different passage or group of passages establishes the same statement completely on its own.
- reference_answer: the shortest correct answer, 1 to 4 sentences. It may contain only the required propositions, the essential qualifications and, if you wish, optional context. Every factual statement in it must come from one of those items. A short answer that is correct is a good answer; do not pad.
- verdict: for claim_verification, `supported` if the passages confirm the claim, `contradicted` if they show it is wrong, `insufficient_support` if they do not settle it. For citation_fidelity, compare the citing paper's description with the cited paper's own passages: `supported` if fair, `insufficient_support` if it overstates, `contradicted` if it misstates. Null for all other categories.
- unjustified_conclusions: tempting conclusions the papers do NOT support. Always a list of strings; `[]` if none.

Rules
1. Add no fact that is not in the cited passages.
2. A passage goes into an evidence set only if it states (part of) that statement. A passage that merely mentions the topic does not.
3. For citation_fidelity, every evidence set of a required proposition must contain passages of both papers: the citing paper's description AND the cited paper's own passages. The citing paper alone never establishes that it describes the cited paper fairly.
4. Do not put paper labels or ids in `reference_answer`, `meaning` or `text`; say what each paper did.
5. If a number appears in `reference_answer`, it appears in a cited passage, or it is the difference of two such numbers.
6. Use words that the cited passages use. If your sentence names a setting, group or practice, the cited passages must name it too, or you must cite passages that do.

Illustration only (another field; wrong topic for your papers):
{"question_id":"Q00","answerable":true,"reference_answer":"The grid operator pays peak prices because storage was not available at dusk, though the audit covered only two winters.","verdict":null,"required_propositions":[{"id":"AP1","meaning":"Storage was not available at dusk.","evidence_sets":[["PaperA:P031"]]}],"essential_qualifications":[{"text":"The audit covered only two winters.","evidence_sets":[["PaperA:P007"],["PaperB:P040","PaperB:P041"]]}],"optional_context":[],"unjustified_conclusions":["Summer pricing follows the same pattern."]}
{"question_id":"Q01","answerable":true,"reference_answer":"The later report restates the first audit's dusk finding fairly.","verdict":"supported","required_propositions":[{"id":"AP1","meaning":"The later report's statement about dusk storage matches what the first audit found.","evidence_sets":[["PaperB:P012","PaperA:P031"]]}],"essential_qualifications":[],"optional_context":[{"text":"The first audit covered two winters.","evidence_sets":[["PaperA:P007"]]}],"unjustified_conclusions":[]}
{"question_id":"Q02","answerable":false,"reference_answer":"No paper reports how the audit treated holidays.","verdict":null,"required_propositions":[],"essential_qualifications":[],"optional_context":[],"unjustified_conclusions":[]}
