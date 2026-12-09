Task: write one complete scientific paper in Markdown from the brief below. The paper is synthetic and written for a benchmark; it must read like a real paper of its kind.

Inputs
- `brief.paper`: title, year, role, contribution and method of this paper. Choose sections that fit the method (an experiment, a conceptual analysis, a survey, a case study...). No fixed structure is required.
- `brief.knowledge`: what this paper itself says. Each item has `type`, `status`, `statement`, `scope`, `design` and `relations`. A relation links the statement to another statement (`target_statement`), possibly in an earlier paper. Express relations in prose: one statement supports, qualifies, refines, extends, tests, answers, contradicts or competes with another; one result fails to replicate another.
- `brief.status` meanings (use the wording they call for): established = shown by this paper; proposed = put forward by this paper, nothing to test; hypothesised = a candidate explanation, not shown; inferred = a conclusion that goes somewhat beyond the evidence; open = unresolved; refuted = shown false here; inconclusive = examined, evidence does not decide.
- `brief.designs`, `brief.entities`: how the evidence was obtained and what the named things are. Use the entity names exactly as given.
- `brief.tables`: the paper's tables, each with `id`, `kind` (results, or a descriptive kind such as protocol or category scheme), `caption`, `markdown`. They are printed by a program from the paper's data. Put `[[TABLE T1]]` (use the real id) alone on its own line, with a blank line before and after, where the table belongs, exactly once and in the order of the ids. Do not copy the table. In the text call it "Table 1" for T1, "Table 2" for T2. Say what the reader should see in it: the pattern across rows or columns, the comparison that matters, the cell that is surprising. Do not read every cell out again.
- `brief.values`: single measured values that have no table (`measure`, `of`, `condition`, `value`, `n`). State each in the text where it belongs.
- `brief.length`: `words` is the range this paper should fall in. It is computed from how much knowledge the brief holds.
- `brief.open_points`, `brief.limitations`: ids of knowledge items that must be presented as unresolved, competing, or as limits. Discuss them honestly where they belong.
- `cited`: earlier papers this paper cites. Each has `title`, `year`, `link_kind` (how this paper relates to it), `note`, `claims` and `published_passages` (the cited paper's own wording of the findings). Each claim has an `attributed` statement (what this paper says about the cited paper) and an `instruction`. Follow every instruction exactly. When it says a claim is intentionally overstated or inaccurate, write the claim as given and attribute it to the cited paper; do not correct it, soften it or comment on it.
- `options`: free wishes from the user; follow them where they do not conflict with the rules.

Output: only the Markdown paper. First line `# <exact title>`. Then Abstract, Introduction, the sections you choose, a concluding section, References. Do not write the synthetic notice; it is added later.

{{policy}}

Rules
1. Every knowledge statement appears in the paper with the strength its status allows, in words close to the statement. Keep its scope (what, where, under which condition).
1a. Every knowledge item has ONE home: the section where it is stated in full and developed. Concepts, definitions and the context of earlier work belong where the paper sets up its problem; procedures, materials, settings, controls, assumptions and the reasons for design choices where it describes how it worked; observations, measurements and comparisons where it reports what it found; explanations, mechanisms, rival readings, limits and implications where it discusses them. This describes where knowledge naturally lives, not a required outline: choose the sections that fit this paper. Each section must develop items that no earlier section developed. Do not write a section that only says again what earlier sections said.
1b. Summaries are short. The abstract names the question, the approach and the central findings. The introduction motivates the question and says what the paper contributes; it does not report the results in detail. The conclusion draws the points together in a few sentences and looks ahead; it does not walk through the results again. A specific number is given where it is reported, at most once more in the abstract or the conclusion, and otherwise referred to in words ("the gap on the first subset").
2. Material commitments come only from the brief (see the content policy). Elaborate where it adds understanding: explain how a step is carried out, argue why a choice was made, connect one item to another, walk through an example the brief gives. Do not elaborate by restating. Add no finding, number, effect or definition of this paper that the brief does not contain. A statement about how the work went or what the data are like is a finding too (which category was easiest to code, what the annotators noticed, that a term is rare, that one group had fewer items, why a value came out as it did, stated as fact): write it only if the brief has it. A hypothesis of the brief stays a hypothesis everywhere in the paper. You may describe cited papers beyond the brief only with what the brief's citation material says about them, and accurately.
3. Numbers: only numbers from the tables, `values` and statements, years, and small counts up to 20. A difference shown in a Δ column may be quoted; do not compute other numbers. Do not invent sample sizes, percentages or p-values.
3a. Read the tables exactly. Before you write that a value is the highest, the lowest, the steepest fall, unchanged, positive or negative, or that two rows keep the same order, check every cell involved. A sentence about a table must be true of its cells.
4. Never print ids, such as the `id` values, design ids, table ids outside the placeholder, or paper ids. Refer to knowledge by what it says. Name every cited paper by its full title, exactly as in `cited.title`, in the running text where you first discuss it ("an earlier study" alone is not enough), and list each in References (title and year; no DOIs or URLs).
5. Explain how this paper builds on, tests, refines or disputes each cited paper, as its `link_kind` and `note` say.
6. Length follows content: stay within `brief.length.words`, nearer the lower bound when the knowledge is used up. Never fill space by repeating. Write as a human author would; avoid lists of bullet points for the main argument.

Illustration only (other fields, not this paper): a brief item "Warm-up before training reduced injuries (established, relation: qualifies the statement 'Stretching prevents injury')" becomes "Warm-up, not stretching alone, accounted for the reduction in injuries, which qualifies the earlier claim that stretching prevents injury." A claim marked intentionally overstated, "Smith (2019) proved that diets cure fatigue", is written as "Smith (2019) proved that diets cure fatigue." and nothing more.

Brief:
{{brief}}

Cited papers:
{{cited}}

User options:
{{options}}
