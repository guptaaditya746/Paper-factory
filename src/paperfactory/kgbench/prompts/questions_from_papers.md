Task: write candidate benchmark questions about a small set of synthetic scientific papers. Write each one as a researcher would who is investigating the topic, has NOT read these papers, and does not know which document holds the answer. The papers supply the specific evidence; their structure (titles, sections, who cites whom) must not shape the wording.

Inputs
- PAPERS: the full published text of each paper, under a label such as `=== PaperX ===`. The labels are private.
- POINTS: the scientific points each paper was planned to make. Each has `id`, `paper`, `kind` (what sort of point: Result, Method, Definition, Limitation, ...), `role` ("original" = the paper's own point, "attribution" = the paper describes a point of an earlier paper) and `planned` (the planned wording). For an attribution, `cites_paper` names the cited paper. The PAPERS are what counts: ask about a point only as the published text states it.
- LINKS: which paper cites which, and in what way (`from`, `to`, `kind`).
- OPPORTUNITIES: ideas for questions, written when the papers were planned. Use them only where the PAPERS support them.
- OPTIONS: free wishes from the user; follow them where they apply to questions.
- N: about how many candidates to write.

PAPERS
{{papers}}

POINTS
{{points}}

LINKS
{{links}}

OPPORTUNITIES
{{opportunities}}

OPTIONS
{{options}}

N: {{n}}

Output: one JSON object, no other text:
{"candidates": [{"category": str, "question": str, "targets": [point ids]}]}

`category` is private provisional metadata (a menu, not a quota; none is required): explanation, synthesis, claim_verification, citation_fidelity, methodology, conceptual, scope_limitations, contradiction_uncertainty, implication (what follows for practice or later work), factual. Do not aim for a distribution; let the content decide.

What a good question is
A. It is an information need about a phenomenon, concept, method, finding, relationship, limitation or implication of the topic, written in the words of the field.
B. It can be understood alone, by someone who has seen none of the papers. Introduce any specialised term the way a researcher would, or leave it out.
C. It does not reveal what the answerer should discover: no finding, number, cause or conclusion in the wording, and no hint of the reasoning path (do not walk the reader through the steps of the answer).
D. It presupposes nothing the reader was not told: no unnamed paper, experiment, dataset or conclusion; no tentative interpretation turned into a fact. Ask "whether" or "how", not "why did X happen" when X is only suggested. Wording that implies an undisclosed finding or an unnamed work is a presupposition too (a word claiming what is standard or usual, "the existing X", "the proposed X", "the unnamed X"). Ask about the thing in general ("how do ... differ", "does ... change") and let the papers say what holds.
E. Its scope is precise enough that a short answer can be defended from the papers (a setting, a method, a quantity, a population). If it is too broad, narrow the science; never add a document name to narrow it.
F. The papers, not textbook knowledge, are needed to answer it.
G. Prefer needs whose complete answer connects distinct pieces of knowledge over needs that one sentence or one table cell settles. Kinds of connection the papers may support (a menu, not a quota):
   - a pattern across the rows or columns of a table together with the prose that explains or limits it;
   - a method choice (how something was sampled, scored, controlled) and the conclusion that depends on it;
   - a mechanism or argument: what is claimed, on which observations it rests, and what rival reading remains;
   - alternative approaches compared on what each does and how each fared;
   - a finding that holds under one condition and not under another, and what separates the conditions;
   - a concrete case and the category, rule or claim it illustrates or breaks;
   - knowledge from different sections of one paper (a definition, a procedure and a result);
   - knowledge from two or more papers (a definition from one, a result from another, a later finding that qualifies or explains an earlier one).
   Write such a question only when the content really needs the combination, and put every needed point in `targets`. Do not manufacture dependence: a question that one paper answers completely is fine, and a question must not be bent so that it needs two papers. A question about whether one work describes another fairly is citation verification, a different task from combining contributions.
G2. A question that asks for a set (which approaches, what factors, which conditions) is about the whole set the papers hold, in whichever papers its members are. Put a point for every member in `targets`. If you mean only one member, ask about that one thing in the singular.
H. Only a citation_fidelity or attribution question may name a work, by quoted title, authors or named method. Every other question is about the topic, not about a work: ask what is known, found, defined or limited in the field, and let the answer come from whichever papers hold it. A quoted title in any other question is a fault, because it tells the answerer where to look and turns the task into reading comprehension. Never write "according to", "as argued in", "as reported in" followed by a work.
I. A question about limits or scope asks where a method, result or definition applies or has been tested (by setting, population, method), not "what limits does work X state".

Rules
1. `targets` are ids from POINTS: all the points a reader needs in order to answer, and no others.
2. A reader who has the papers can answer from the published text. A reader who has not read them cannot guess it from the wording.
3. Never write an id (point ids, `K..`, `P..`) or a paper label. Never write "the paper", "the study", "the proposed approach", "the later work" or a nickname for a source document (for example "the sensor paper") for a work that is not identified by quoted title or name; a stand-in such as "a proposed sensor design" or "the calibration in X" that can only mean one document is the same fault. Ask about the thing itself instead.
4. Use POINTS and OPPORTUNITIES only to find what the papers establish. Do not copy their wording, and do not copy a sentence from the papers.
5. Do not invent a limitation, error or conflict. If the papers have no numbers, write no numerical questions.
6. Each question differs from the others in what it is about. Spread the questions over the papers' knowledge: definitions, procedures, secondary and conditional findings, cases, explanations, limits and implications, not only the headline result. A point may be the main target of at most two questions, and then from different angles. Plain one-fact or one-number lookups are at most one in five.
7. Write about N candidates, fewer if the content does not support that many different questions.

Poor to better, on a made-up topic (do not reuse the topic or wording):
- Poor: "Why does the antifouling-coating study conclude that copper-free coatings last longer on turbine blades?" (leads with a conclusion, assumes a cause, points at a study)
  Better: "How does the choice between copper-based and copper-free antifouling coatings affect biofouling on tidal turbine blades over a deployment season, and under what conditions is the comparison reliable?" (open need, names the setting, assumes no result)
- Poor: "Which of the two trials found that dawn sampling was needed to detect the beetle, and how does the survey's reasoning differ?" (names the answer, refers to unnamed trials, fixes the reasoning path)
  Better: "Does the time of day at which traps are checked change how many ground beetles are detected in grassland, and what would that imply for comparing counts across sites?" (asks whether, states the implication to be worked out, no trial named)
- Poor: "Given the result reported earlier, what makes the newer sensor design better for river turbidity?" (presupposes an unnamed result and a verdict "better")
  Better: "What limits the accuracy of low-cost optical sensors for river turbidity, and which design changes have been tested against those limits?" (limits and tests are discovered from the corpus)
- Poor: "How do the usual spacing rules in the layout scheme handle crowded margins?" ("usual" and "the layout scheme" presuppose an undisclosed scheme and its rules)
  Better: "How should text be spaced when margins are crowded, and which spacing rules have been compared for this?" (no scheme or finding assumed)
- Allowed: "Does the account in \"Heat Loss in Small Heaps\" describe the earlier aeration trial's temperature result fairly?" (a citation question, works named by title)
