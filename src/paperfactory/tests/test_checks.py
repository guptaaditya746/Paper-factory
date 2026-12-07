"""The section writer's code checks: marker gate and the five writing fixes, plus final-text and real-value checks."""
from __future__ import annotations

from paperfactory import checks, run, writer

INP = run.load(run.TOY)
PLAN = INP["plans"]["P1"]
SEC = {s["kind"]: s for s in PLAN["sections"]}


def ctx(kind: str = "results") -> checks.Ctx:
    return writer.section_ctx(PLAN, SEC[kind], INP["world"], INP["tables"], INP["settings"]["P1"])


GOOD = ("⟦R3⟧On TREC DL 2019, DepthGate reaches an nDCG@10 of {R3} (± {R3.sd} over 5 runs).⟦/R3⟧ "
        "⟦R1⟧BM25 stays at {R1} on the same queries.⟦/R1⟧ ⟦R4⟧On the ClarQ-Web test queries DepthGate obtains "
        "{R4}.⟦/R4⟧ ⟦R5⟧Removing the stopping loss lowers the score to {R5} (Table 2).⟦/R5⟧ Table 1 shows that "
        "monoT5 trails DepthGate, and the paired t-test with Bonferroni correction marks the gain.\n\n[[T1]]\n\n"
        "The ablation in Table 2 isolates the stopping loss.\n\n[[T2]]")


def names(ps: list[dict]) -> list[str]:
    return sorted({p["check"] for p in ps if p["level"] == "error"})


def test_good_section_passes_every_check() -> None:
    assert names(checks.section(GOOD, ctx())) == []


# ------------------------------------------------------------------ marker gate
def test_marker_gate() -> None:
    c = ctx()
    assert "missing-span" in names(checks.markers(GOOD.replace("⟦R4⟧", "").replace("⟦/R4⟧", ""), c))
    assert "unknown-span" in names(checks.markers(GOOD + " ⟦F1⟧x {R1}⟦/F1⟧", c))
    assert "nested-span" in names(checks.markers("⟦R3⟧a ⟦R1⟧b {R1}⟦/R1⟧ {R3}⟦/R3⟧", c))
    assert "unclosed-span" in names(checks.markers(GOOD.replace("⟦/R5⟧", ""), c))
    assert "slot-outside-span" in names(checks.markers(GOOD.replace("of {R3} (", "of it (") + " {R3}", c))
    assert "table-token" in names(checks.markers(GOOD.replace("\n\n[[T2]]", ""), c))
    assert "table-token" in names(checks.markers(GOOD.replace("\n\n[[T2]]", " [[T2]]"), c))
    assert "typed-citation" in names(checks.markers(GOOD + " as shown before [4].", c))
    assert "unknown-citation" in names(checks.markers(GOOD + " {CITE:r-nope}.", c))
    assert checks.markers(GOOD + "\n\nPrior work {CITE:r-bm25,P2}.", c) == []
    seen_bug = GOOD.replace("⟦R1⟧BM25 stays at {R1} on the same queries.⟦/R1⟧",
                            "BM25 stays at ⟦R1⟧{R1}⟧⟦/R1⟧ on the same queries.")      # observed Haiku output
    assert {"bad-marker", "thin-span"} <= set(names(checks.markers(seen_bug, c)))
    assert "heading-in-body" in names(checks.markers("# Section 5: Results\n\n" + GOOD, c))


# ------------------------------------------------------------------ fix 1: tables the section saw
def test_fix1_tables_seen() -> None:
    r = writer.request(PLAN, SEC["results"], INP["world"], INP["tables"], INP["settings"]["P1"], INP["pool"],
                       INP["style"], [], __import__("collections").Counter())
    views = {t["id"]: t["view"] for t in r["tables_here"]}
    assert set(views) == {"T1", "T2"} and "{R3} ± {R3.sd}" in views["T1"] and "0.712" not in views["T1"]
    assert "table-not-seen" in names(checks.tables_seen(GOOD + " Table 3 agrees.", ctx()))
    assert "table-not-discussed" in names(checks.tables_seen(GOOD.replace("Table 2", "the ablation"), ctx()))
    concl = writer.request(PLAN, SEC["conclusion"], INP["world"], INP["tables"], INP["settings"]["P1"], INP["pool"],
                           INP["style"], [], __import__("collections").Counter())
    assert [t["name"] for t in concl["tables_discussed"]] == ["Table 1"]      # discussed, not placed: still shown
    assert checks.tables_seen("As Table 1 shows, DepthGate leads.", ctx("conclusion")) == []
    assert "table-not-seen" in names(checks.tables_seen("Table 2 shows the ablation.", ctx("conclusion")))


# ------------------------------------------------------------------ fix 2: settings sheet
def test_fix2_settings_sheet() -> None:
    c = ctx()
    assert "settings-test" in names(checks.settings(GOOD + " A Wilcoxon signed-rank test confirms it.", c))
    assert "settings-test" in names(checks.settings(GOOD + " A paired randomisation test confirms it.", c))
    assert "settings-correction" in names(checks.settings(GOOD + " p-values are Holm-corrected.", c))
    assert "settings-model" in names(checks.settings(GOOD + " The encoder is ColBERT.", c))
    assert "settings-dataset" in names(checks.settings(GOOD + " Results on Robust04 agree.", c))
    assert checks.settings(GOOD + " The encoder is T5-base on one NVIDIA A100 GPU.", c) == []
    rel = ctx("related")
    assert checks.settings("ColBERT {CITE:r-colbert} scores late interactions on MS MARCO {CITE:r-msmarco}.", rel) == []
    assert "settings-model" in names(checks.settings("ColBERT scores late interactions.", rel))
    assert "settings-test" in names(checks.settings("Others used a sign test {CITE:r-dl19}.", rel))  # never exempt


# ------------------------------------------------------------------ fix 3: ablations
def test_fix3_ablations() -> None:
    c = ctx()
    assert checks.ablations(GOOD, c) == []
    bad = GOOD + " In a further ablation, removing the calibration head costs more."
    assert "ablation-unknown" in names(checks.ablations(bad, c))
    assert "ablation-unknown" in names(checks.ablations(GOOD + " The variant w/o list context is weaker.", c))
    assert checks.ablations("Without the stopping loss, the variant scores {R5}.", c) == []


# ------------------------------------------------------------------ fix 4: repeats and slots
def test_fix4_repeated_wording_across_sections() -> None:
    span = "On TREC DL 2019, DepthGate reaches an nDCG@10 of {R3} over five runs"
    secs = [("abstract", f"⟦R3⟧{span}.⟦/R3⟧"), ("s5_results", f"As before: ⟦R3⟧{span}.⟦/R3⟧")]
    ps = checks.repeats(secs, {"R3": [("abstract", span), ("s5_results", span)]})
    assert ps and ps[0]["paragraph"] == "s5_results" and ps[0]["check"] == "repeated-fact"
    other = "DepthGate's nDCG@10 on the DL 2019 queries comes to {R3}"
    secs = [("abstract", f"⟦R3⟧{span}.⟦/R3⟧"), ("s5_results", f"⟦R3⟧{other}.⟦/R3⟧")]
    assert checks.repeats(secs, {"R3": [("abstract", span), ("s5_results", other)]}) == []


def test_fix4_unknown_and_foreign_slots() -> None:
    c = ctx()
    assert "unknown-slot" in names(checks.slots(GOOD + " a ratio of {DEPTH_RATIO}", c))
    assert "slot-not-here" in names(checks.slots(GOOD + " vs {R7} in another paper", c))
    assert checks.slots(GOOD + " monoT5 reaches {R2}.", c) == []          # a cell of a table this section saw
    assert checks.slots(r"$$\mathcal{L} = \mathcal{L}_{R} + \lambda^{T} \tag{1}$$", c) == []


def test_fix4_unfilled_slot_and_blank_gap_in_final_text() -> None:
    assert "leftover-token" in names(checks.final("It scores {R12} on DL.", "P1"))
    v2_bug = "adaptive depth matches fixed depth while scoring  of the candidates a fixed-depth system would score."
    assert "blank-gap" in names(checks.final(v2_bug, "P1"))
    assert checks.final("| a  | b |\n\nFine text here.", "P1") == []


# ------------------------------------------------------------------ fix 5: no typed numbers in free text
def test_fix5_free_numbers_rule() -> None:
    c = ctx()
    ok = ("In 2019 the track (Section 4, Table 1 and Table 2, Equation (2), Algorithm 1) used depth 100, "
          "5 runs and alpha 0.05 on TREC DL 2019 with nDCG@10 and T5-base; the steps are (1) score and (2) stop.\n"
          "1. first contribution\n2. second contribution\n"
          "$$ s_i = f(q, d_i) \\tag{1} $$\n```text\nAlgorithm 1: x\nfor t = 1 to K do\n```")
    assert checks.free_numbers(ok, c) == []
    for bad in ("BM25 reaches 0.506 here.", "The pool has 41320 judgments.", "a gain of 12 points",
                "depth 1000 helps", "{R3} vs 0.71"):
        assert "typed-number" in names(checks.free_numbers(bad, c)), bad
    assert "math-decimal" in names(checks.free_numbers("$$ \\tau = 0.35 \\tag{1} $$", c))
    assert checks.free_numbers("⟦R3⟧DepthGate gets {R3} ± {R3.sd}.⟦/R3⟧", c) == []


# ------------------------------------------------------------------ real values, equations, banned phrases
def test_real_values_are_never_printed() -> None:
    assert "real-value" in names(checks.real_values("BM25 reaches 0.506 [3].", [0.506, 0.714], "P1"))
    assert "real-value" in names(checks.real_values("BM25 reaches 0.5060.", [0.506], "P1"))
    assert checks.real_values("BM25 reaches 0.481 in 2019.", [0.506, 2019], "P1") == []


def test_equations_algorithm_and_banned_phrases() -> None:
    m = ctx("method")
    assert m.equations == 2 and m.algorithm
    assert {"equations", "algorithm"} <= set(names(checks.math("$$ a \\tag{1} $$", m)))
    good = "$$ a \\tag{1} $$\n$$ b \\tag{2} $$\n```text\nAlgorithm 1: DepthGate inference\n```"
    assert checks.math(good, m) == []
    assert "banned-phrase" in names(checks.banned("In this paper we delve into ranking.", m))
    assert "banned-phrase" in names(checks.banned("Each slot is filled later.", m))
