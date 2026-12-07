"""The table catalogue M1-M6 (method papers) and C1-C7 (test-collection papers): fixed shapes plus the caption
rule that sorts real Webis captions into them (data for build.py; 7 Dec 2026, simplify-plan.md point 3).

`match` is tried in ORDER on each real table caption; the first hit wins, so specific kinds come before broad
ones. build.py adds the corpus count and real caption examples. Placeholders in patterns: <method>, <baseline>,
<dataset>, <measure>, <k>, <variant>, <setting>, <label>.
"""
from __future__ import annotations

ORDER = ["C2", "C7", "C3", "C6", "C4", "C1", "C5", "M2", "M5", "M6", "M4", "M3", "M1"]

SPEC: dict[str, dict] = {
    "M1": {
        "name": "main results", "type": "method",
        "match": r"effective|result|performance|n?DCG|\bMAP\b|MRR|precision|recall|\bF1\b|accuracy|ROUGE|BLEU|"
                 r"METEOR|comparison|scores?\b|evaluation|retrieval quality|percentage of (?:test )?cases|mean (?:rank|score)|"
                 r"average (?:rank|score)|approach|classifier|model",
        "columns_pattern": ["Model / Run", "<measure>@<k> per <dataset> (one column each)"],
        "row_kinds": ["lexical baseline (e.g. BM25)", "neural baselines", "proposed <method> (best value bold)",
                      "optional: <method> variants below a rule"],
        "notes_pattern": "Best value per column bold; daggers/asterisks mark significant differences to a named "
                         "baseline (<test>, p < <alpha>).",
        "facts_needed": "one result fact per (row model, dataset, measure); the settings sheet names the test, alpha "
                        "and the baseline the marks refer to",
    },
    "M2": {
        "name": "ablation", "type": "method",
        "match": r"ablation|\bablat|without|w/o|removing|remove|component|variants? of",
        "columns_pattern": ["Variant", "<measure>@<k> (one or two datasets)", "optional: delta to full model"],
        "row_kinds": ["<method> (full)", "- <component> (one row per removed component)", "optional: base model"],
        "notes_pattern": "Rows remove one component each; delta relative to the full model.",
        "facts_needed": "one result fact per variant and dataset, with setting {variant}; variants listed in the "
                        "settings sheet's ablations",
    },
    "M3": {
        "name": "per-dataset results", "type": "method",
        "match": r"per[- ](?:dataset|collection|topic|query|domain|task|language)|each (?:dataset|collection)|"
                 r"across (?:the )?(?:datasets|collections|domains)|\bBEIR\b|individual (?:datasets|collections)",
        "columns_pattern": ["Dataset", "<baseline>", "<method>", "optional: delta"],
        "row_kinds": ["one row per dataset (e.g. BEIR subsets)", "mean row at the bottom"],
        "notes_pattern": "Mean over all datasets in the last row.",
        "facts_needed": "one result fact per (model, dataset, measure); the mean row is computed by code",
    },
    "M4": {
        "name": "setup", "type": "method",
        "match": r"hyper-?parameter|parameter|settings?\b|configuration|prompts?\b|models? used|employed|"
                 r"overview of (?:the )?(?:models|approaches|systems|extractors|methods|features)|features|"
                 r"input features|description of|axioms?\b|operators?\b|classes\b",
        "columns_pattern": ["Component / Model", "Setting", "Value"],
        "row_kinds": ["first stage", "re-ranker / encoder", "training (epochs, lr, batch)", "depth <k>"],
        "notes_pattern": "Settings shared by all runs unless stated.",
        "facts_needed": "values from the settings sheet only (encoder, first stage, depths, runs, hardware)",
    },
    "M5": {
        "name": "efficiency", "type": "method",
        "match": r"efficien|latency|run-?time|throughput|\btime\b|memory|index size|speed|FLOPs|cost",
        "columns_pattern": ["Model", "Latency (ms/query)", "Index size (GB)", "optional: <measure>@<k>"],
        "row_kinds": ["baselines", "<method>", "optional: <method> variants"],
        "notes_pattern": "Measured on <hardware>; mean over all queries.",
        "facts_needed": "efficiency facts (latency, size) per model; hardware from the settings sheet",
    },
    "M6": {
        "name": "datasets used", "type": "method",
        "match": r"(?:datasets|collections|corpora) (?:used|employed|we use)|evaluation (?:datasets|collections)|"
                 r"overview of (?:the )?(?:datasets|collections|corpora)|statistics of (?:the )?datasets used|"
                 r"datasets? (?:statistics|overview)",
        "columns_pattern": ["Dataset", "Documents", "Queries", "Judgments / query"],
        "row_kinds": ["one row per dataset in the settings sheet"],
        "notes_pattern": "Counts for the test split.",
        "facts_needed": "collection facts (documents, queries, judgments) per dataset; same values in every paper",
    },
    "C1": {
        "name": "collection statistics", "type": "collection",
        "match": r"statistic|characteristic|^(?:the |total )?number of|overview of (?:the )?(?:\w+[- ])?(?:corpus|collection|dataset)|"
                 r"number of (?:documents|queries|topics|arguments|instances|pages|posts)|size of|counts?\b|"
                 r"composition|distribution of (?:documents|topics|sources)",
        "columns_pattern": ["Statistic", "Value"] ,
        "row_kinds": ["documents", "queries / topics", "judgments", "judgment depth", "mean judgments per query",
                      "optional: split rows (train / test)"],
        "notes_pattern": "Counts after deduplication.",
        "facts_needed": "collection facts: documents, queries, judgments, judgment_depth",
    },
    "C2": {
        "name": "comparison with older collections", "type": "collection",
        "match": r"(?:comparison|compared) (?:to|with) (?:existing|other|previous|related|prior)|"
                 r"(?:existing|related|previous|other) (?:datasets|corpora|collections|resources|benchmarks)|"
                 r"related work by|coverage|(?:used|proposed) in (?:previous|prior|related) work",
        "columns_pattern": ["Collection", "Year", "Documents", "Queries", "Judgments", "Task"],
        "row_kinds": ["older real collections (named, counts from vocab only)", "the new collection (last row, bold)"],
        "notes_pattern": "Counts as reported by the original papers.",
        "facts_needed": "collection facts for the new collection; older collections only by name and task (no "
                        "real counts printed)",
    },
    "C3": {
        "name": "assessor agreement", "type": "collection",
        "match": r"agreement|kappa|κ|krippendorff|fleiss|cohen|inter-?annotator|inter-?rater|consistency",
        "columns_pattern": ["Assessor pair / Label set", "Cohen's kappa", "Krippendorff's alpha", "optional: % agree"],
        "row_kinds": ["per assessor pair or per label granularity", "overall row"],
        "notes_pattern": "Agreement on the doubly judged subset.",
        "facts_needed": "collection facts: agreement_kappa (per setting)",
    },
    "C4": {
        "name": "label distribution", "type": "collection",
        "match": r"distribution of (?:the )?(?:labels|relevance|judg|grades|classes|annotations|preferences|"
                 r"\w+ labels)|label distribution|relevance (?:labels|grades|levels)|proportions?|^distribution of|frequenc|"
                 r"preferences",
        "columns_pattern": ["Label", "Count", "Share (%)"],
        "row_kinds": ["one row per label level (0, 1, 2, 3)", "total"],
        "notes_pattern": "Labels: 0 = not relevant ... 3 = perfectly relevant.",
        "facts_needed": "collection facts: label_levels, label_share per label",
    },
    "C5": {
        "name": "baseline runs on the new collection", "type": "collection",
        "match": r"(?:baseline|participant|participating|submitted|official) runs?|runs? (?:submitted|of the)|"
                 r"effectiveness of (?:the )?(?:baselines|runs|systems)|baselines? (?:on|for)",
        "columns_pattern": ["Run / System", "<measure>@<k>", "optional: second measure", "optional: judged@<k>"],
        "row_kinds": ["lexical baseline", "neural baselines", "optional: LLM run"],
        "notes_pattern": "Runs evaluated on the new collection's judgments.",
        "facts_needed": "one result fact per (run, new dataset, measure)",
    },
    "C6": {
        "name": "system-ranking correlation", "type": "collection",
        "match": r"correlation|kendall|τ|spearman|rank(?:ing)? (?:stability|similarity)|\bRBO\b",
        "columns_pattern": ["Condition (e.g. judgment subset, assessor)", "Kendall's tau", "optional: Spearman"],
        "row_kinds": ["one row per alternative judgment set or depth"],
        "notes_pattern": "Correlation of system rankings with the official ranking.",
        "facts_needed": "result facts with measure Kendall's tau and a setting per condition",
    },
    "C7": {
        "name": "example entry", "type": "collection",
        "match": r"^\W*(?:\(a\)\s*)?(?:an? )?(?:\w+ )?examples?\b|\bexample (?:of|from|query|topic|argument)|"
                 r"\bsamples? (?:of|from)\b|^\W*(?:\(a\)\s*)?sample text|excerpt|snippet of|illustrat",
        "columns_pattern": ["Field", "Content"],
        "row_kinds": ["query / topic text", "description / narrative", "judged document excerpt", "label"],
        "notes_pattern": "One topic from the collection.",
        "facts_needed": "invented example text only; no numbers except the label",
    },
}
