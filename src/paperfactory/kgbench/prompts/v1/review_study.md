Task: review the scientific coherence of a structured knowledge collection and list problems. Do not rewrite it.

Input: STUDY, a JSON collection of papers, propositions (with type, status, relations), experiments and results.
The AttributedClaim items are meant to include at most one deliberate misreading (fidelity "overstated" or
"inaccurate"); that one is intended and is not an issue.

STUDY:
{{study}}

Report an issue only when it is one of these kinds
1. Unintended contradiction: two propositions in the same paper, or in an accurate attributed claim and its target, say incompatible things.
2. Correlation stated as causation: a statement claims a cause but no experiment in the study isolates it
   (an Interpretation or Hypothesis with status inferred/hypothesised is fine; a Result or Observation with status tested is not).
3. Untested hypothesis treated as false or as established: status "hypothesised" or "uncertain" but another proposition
   states it is wrong or proven.
4. Lack of support treated as contradiction: a "contradicts" relation where the source only fails to support the target.
5. Numbers in statements that do not match the "results" list.
6. Missing required content: no Limitation that blocks a causal conclusion, or no pair of competing Hypotheses.
Do not report style, wording, or things you would have written differently.

Output: JSON only.
{"issues": ["K07: short description of the problem and which ids are involved"]}
Use {"issues": []} when there is nothing to report.

Illustration only (another field): {"issues": ["K09: states that the fertiliser caused the yield gain, but X2 compares
different fields, so only an association is shown (status should be inferred)"]}
