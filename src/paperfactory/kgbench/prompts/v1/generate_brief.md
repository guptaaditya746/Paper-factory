# Task
You plan one research paper. Using only the material below, write the paper's purpose, its argument (narrative), and the competing explanations a careful author would discuss. Do not write the paper.

# Input
PAPER: title, year, kind, and contribution of the paper to plan.
FINDINGS: what this paper reports. Each item has `type` (e.g. Method, Observation, Hypothesis, Limitation), `status` (tested, hypothesised, inferred, uncertain), `statement`, `scope`.
ATTRIBUTIONS: statements this paper makes about earlier work (`cited_paper`, `statement`).
BACKGROUND: facts from earlier papers that this paper builds on.
RESULTS: the results table(s). These are the only numbers that exist.

PAPER:
{{paper}}

FINDINGS:
{{findings}}

ATTRIBUTIONS:
{{attributions}}

BACKGROUND:
{{background}}

RESULTS:
{{results}}

# Output
Return only one JSON object:
{"purpose": "one or two sentences: why this paper exists",
 "narrative": ["4 to 8 short strings, in reading order, each one step of the argument; combine related findings into one step"],
 "competing_explanations": ["0 to 4 short strings: other explanations for the findings that the paper should admit"]}

# Rules
- Use only facts from the input. Add no new findings and no new numbers.
- Keep hedging and scope: a hypothesised item stays a hypothesis; an uncertain item stays uncertain.
- Do not write ids such as K01 or PaperA, and do not use the word "proposition". Name papers by title.
- Competing explanations are possibilities, not findings.

# Illustration (another field, shape only)
{"purpose": "Tests whether the drug effect from the earlier trial holds in older patients.",
 "narrative": ["The earlier trial left older patients out.", "Here the same protocol is run on older patients.", "The effect is smaller, and the authors suggest dose timing as a possible reason."],
 "competing_explanations": ["Older patients may differ in baseline severity."]}
