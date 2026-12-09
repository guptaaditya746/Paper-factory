Task: write the gold answer (a rubric) for each of the questions below, using only the evidence given.

Inputs: QUESTIONS, a list. Each has `question_id`, `category`, `question`, `aspects` (verified meanings), and `evidence`: a list of {id, paper, section, quote, context}. `quote` is the exact supporting text; `context` is the text around it.

QUESTIONS
{{questions}}

Output: one JSON object {"gold": [ ... ]} with one entry per question:
{"question_id": str,
 "reference_answer": str,                 # 2-5 sentences, only what the evidence supports
 "verdict": "supported" | "contradicted" | "insufficient_support" | null,
 "required_propositions": [{"id": "AP1", "meaning": str, "evidence_sets": [["E05"], ["E06","E07"]]}],
 "sufficient_evidence_sets": [["E05","E06"]],
 "qualifications": [str],
 "unjustified_conclusions": [str]}

Rules
1. required_propositions: the separate statements a correct answer must contain (usually 2-4). Each `meaning` is a full sentence. `evidence_sets` lists alternative ways to support it; the ids inside one inner list are needed together. Use only ids listed in that question's `evidence`.
2. sufficient_evidence_sets: sets of ids that together are enough to support the whole reference answer. Every required proposition must have an evidence set that is inside one of them.
3. verdict: only for claim_verification and citation_fidelity questions. "supported" = evidence confirms the statement; "contradicted" = evidence shows it is wrong or overstated; "insufficient_support" = the papers do not settle it. Use null for every other category.
4. qualifications: conditions or caveats a good answer must keep (scope, limits, uncertainty). Empty list if none.
5. unjustified_conclusions: tempting conclusions the evidence does NOT support. Empty list if none.
6. For factual_numerical questions, every number in the reference_answer appears in a quote or is the difference of two numbers in quotes.
7. Do not add facts that are not in the quotes or contexts.

Shape illustration only (different field):
{"question_id":"Q00","reference_answer":"The cache lowers latency because repeated lookups skip the disk, but the study only tested read-heavy loads.","verdict":null,"required_propositions":[{"id":"AP1","meaning":"Repeated lookups are served from memory instead of disk.","evidence_sets":[["E01"]]},{"id":"AP2","meaning":"Only read-heavy workloads were tested.","evidence_sets":[["E02"]]}],"sufficient_evidence_sets":[["E01","E02"]],"qualifications":["Result limited to read-heavy workloads."],"unjustified_conclusions":["The cache helps write-heavy workloads."]}

Return only the JSON.
