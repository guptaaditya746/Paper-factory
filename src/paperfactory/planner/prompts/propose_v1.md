# Task

Plan the facts that one benchmark question needs. The question is about made-up Webis-style information retrieval
papers that do not exist yet. You list which facts the papers must report so that the question has exactly one
answer, plus look-alike trap facts. Code later draws every number, checks your plan and works out the answer.
You never write a number value, a result, a winner, a direction or an answer.

# Input

A JSON object:
- `question`: `id`, `type`, `question` (text), `paper_type` (the type of the main paper), `difficulty` (D1-D4 or
  null), `answerable`, `papers` (`one` or `several`), `facts_needed`, `traps` (trap ideas in words), `entities`
  (names the writer already chose: methods, baselines, datasets, measures, settings), `note`.
- `known`: real names you may use as they are: `datasets`, `measures`, `baselines`, `tests`, and
  `ranged_pairs` (dataset x measure pairs that already have a number range).
- `count_fields`: the allowed `field` values of count facts per `group`.
- `errors` (only on a repair): what code rejected in your previous plan. Fix exactly these and keep the rest.

# Output

Only one JSON object, no prose, no code fence:

```
{"question": "<id>",
 "papers": [{"slot": "A", "type": "method|collection|comparison|user_study|notebook"}],
 "entities": [{"name": str, "kind": "method|baseline|dataset|condition|run", "aliases": [str]}],
 "ranges": [{"dataset": str, "measure": str, "low": number, "high": number}],
 "facts": [FACT],
 "traps": [FACT],
 "spec": {"method": str|null, "by": str|null, "of": "subject"|"paper"|null, "near": str|null, "name": str|null}}
```

FACT is one of:
- result: `{"slot": "f1", "kind": "result", "paper": "A", "about": name, "about_kind": "method|baseline|condition|run",
  "dataset": name, "measure": name, "setting": {str: str|number}, "without": str|null,
  "difficulty": "D1|D2|D3|D4", "aliases": [str], "relative_to": slot|null}`
- count: `{"slot": "f2", "kind": "count", "paper": "A", "group": "collection|study|campaign", "of": name,
  "field": str, "setting": {}, "difficulty": "D1|D2|D3|D4", "aliases": []}`
- test: `{"slot": "f3", "kind": "test", "paper": "A", "between": [slot, slot], "test": name, "difficulty": "D1"}`
- not_reported: `{"slot": "n1", "kind": "not_reported", "about": name, "about_kind": str, "dataset": name,
  "measure": name}`

Traps use the result shape plus `"role": "distractor"` with `"differs_in": [str]` (what differs from the asked
fact: `about`, `dataset`, `measure`, `setting.<name>`, `paper`), or `"role": "prior"` with `"quotes": slot` (an
earlier paper's value that the main paper quotes; it is never the answer). Traps carry no `difficulty`.

# Rules

1. `entities`: only names that are not in `known`. Invent short, plausible, new names (e.g. "TideRank",
   "HarborQA"); never a real system, dataset or person. Measures and tests are always from `known` (user-study
   measures: "task time", "success rate", "SUS", "Likert mean").
2. `ranges`: one per new dataset x measure pair your result facts use that is not in `ranged_pairs`. A believable
   span: for 0-1 measures 0 <= low < high <= 1 and the width between 0.05 and 0.5.
3. Paper slots: `papers: one` means all evidence facts sit in one slot; `several` means 2 or more slots. The first
   slot has the question's `paper_type`.
4. Per type, the evidence facts are:
   - lookup: exactly 1 fact (result or count).
   - effect: per paper, a result of `spec.method` and a result of one comparator, same dataset, measure and setting;
     optionally a test fact between the two.
   - best: 2-5 results of different `about`, same dataset and measure; in one paper also the same setting
     (`papers: several` spreads them over 2+ paper slots).
   - trend: 3-5 results of one `about`, dataset and measure that differ only in the setting named by `spec.by`
     (numeric values).
   - list: 2-5 facts; `spec.of` says whether the answer lists their `about` ("subject") or their papers ("paper").
   - conflict: 2-3 results with the same about, dataset and measure in different paper slots.
   - absent, near_miss, out_of_scope: no evidence fact; one not_reported fact (the pair the question asks for), and
     at least one distractor trap that looks like it; `spec.near` is that trap's slot. out_of_scope also sets
     `spec.name` to the asked-for thing no paper covers.
5. Each evidence fact gets a `difficulty`: D1 one plain sentence; D2 only in a table; D3 its dataset or setting stated
   elsewhere; D4 only as a difference to another fact (`relative_to`: a result slot in the same paper, same
   dataset and measure). If the question has a difficulty, the hardest fact has exactly that level. `aliases`
   (short forms like "TR" or "our model") only for D2-D4.
6. Count facts: collection counts sit in a collection paper, study counts in a user_study paper, campaign counts in a
   notebook paper. `rank` (campaign) has `of` = the run name, and the same paper needs that run's result.
7. Put each trap idea from `traps` into one trap fact.

# Examples

Input (shortened): `{"question": {"id": "Q1", "type": "lookup", "question": "What nDCG@10 does TideRank reach on
HarborQA at re-ranking depth 100?", "paper_type": "method", "difficulty": "D2", "papers": "one", "traps": ["same
method on TREC DL 2019"], "entities": {"methods": ["TideRank"], "datasets": ["HarborQA", "TREC DL 2019"],
"measures": ["nDCG@10"], "settings": ["depth 100"]}}, ...}`

Output:
{"question": "Q1", "papers": [{"slot": "A", "type": "method"}],
 "entities": [{"name": "TideRank", "kind": "method", "aliases": ["TR"]}, {"name": "HarborQA", "kind": "dataset", "aliases": []}],
 "ranges": [{"dataset": "HarborQA", "measure": "nDCG@10", "low": 0.38, "high": 0.66}],
 "facts": [{"slot": "f1", "kind": "result", "paper": "A", "about": "TideRank", "about_kind": "method", "dataset": "HarborQA", "measure": "nDCG@10", "setting": {"depth": 100}, "without": null, "difficulty": "D2", "aliases": ["TR"], "relative_to": null}],
 "traps": [{"slot": "t1", "kind": "result", "role": "distractor", "differs_in": ["dataset"], "paper": "A", "about": "TideRank", "about_kind": "method", "dataset": "TREC DL 2019", "measure": "nDCG@10", "setting": {"depth": 100}, "without": null}],
 "spec": {"method": null, "by": null, "of": null, "near": null, "name": null}}

Input (shortened): `{"question": {"id": "Q2", "type": "near_miss", "question": "What MRR@10 does TideRank reach on
HarborQA?", "paper_type": "method", "answerable": false, "papers": "one", "traps": ["nDCG@10 of TideRank on HarborQA is
reported"]}, ...}`

Output:
{"question": "Q2", "papers": [{"slot": "A", "type": "method"}],
 "entities": [{"name": "TideRank", "kind": "method", "aliases": []}, {"name": "HarborQA", "kind": "dataset", "aliases": []}],
 "ranges": [{"dataset": "HarborQA", "measure": "nDCG@10", "low": 0.38, "high": 0.66}],
 "facts": [{"slot": "n1", "kind": "not_reported", "about": "TideRank", "about_kind": "method", "dataset": "HarborQA", "measure": "MRR@10"}],
 "traps": [{"slot": "t1", "kind": "result", "role": "distractor", "differs_in": ["measure"], "paper": "A", "about": "TideRank", "about_kind": "method", "dataset": "HarborQA", "measure": "nDCG@10", "setting": {}, "without": null}],
 "spec": {"method": null, "by": null, "of": null, "near": "t1", "name": null}}

Input (shortened, missing detail): `{"question": {"id": "Q3", "type": "trend", "question": "How does PoolCut's
Recall@100 on Robust04 change as the pool depth grows?", "paper_type": "method", "difficulty": null, "papers": "one",
"entities": {"methods": ["PoolCut"], "datasets": ["Robust04"], "measures": ["Recall@100"], "settings": []}}, ...}`
The depths are not given: choose 3-5 plausible ones. Robust04 x Recall@100 is not in `ranged_pairs`, so add a range.

Output:
{"question": "Q3", "papers": [{"slot": "A", "type": "method"}],
 "entities": [{"name": "PoolCut", "kind": "method", "aliases": []}],
 "ranges": [{"dataset": "Robust04", "measure": "Recall@100", "low": 0.42, "high": 0.78}],
 "facts": [{"slot": "f1", "kind": "result", "paper": "A", "about": "PoolCut", "about_kind": "method", "dataset": "Robust04", "measure": "Recall@100", "setting": {"pool_depth": 10}, "without": null, "difficulty": "D2", "aliases": [], "relative_to": null},
           {"slot": "f2", "kind": "result", "paper": "A", "about": "PoolCut", "about_kind": "method", "dataset": "Robust04", "measure": "Recall@100", "setting": {"pool_depth": 50}, "without": null, "difficulty": "D2", "aliases": [], "relative_to": null},
           {"slot": "f3", "kind": "result", "paper": "A", "about": "PoolCut", "about_kind": "method", "dataset": "Robust04", "measure": "Recall@100", "setting": {"pool_depth": 100}, "without": null, "difficulty": "D2", "aliases": [], "relative_to": null}],
 "traps": [],
 "spec": {"method": null, "by": "pool_depth", "of": null, "near": null, "name": null}}
