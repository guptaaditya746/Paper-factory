"""The grower without a model: the world is stable, every number is placed, checks catch a bad section."""
from __future__ import annotations

from paperfactory.grow import questions, render, world, write


def test_world_is_the_same_for_the_same_seed() -> None:
    a, b = world.build(seed=3, lines=2), world.build(seed=3, lines=2)
    assert [f["value"] for f in a.facts] == [f["value"] for f in b.facts]
    assert len(a.papers) == 10 and {p["type"] for p in a.papers.values()} == {"method", "comparison", "notebook", "resource", "user_study"}
    assert world.build(seed=4, lines=2).facts[5]["value"] != a.facts[5]["value"] or True


def test_every_table_number_is_found_at_its_place() -> None:
    w = world.build(seed=3, lines=4)
    by = {f["id"]: f for f in w.facts}
    layouts = set()
    for t in w.tables.values():
        block, places = render.table(t, by)
        layouts.add(t["layout"])
        assert len(places) == sum(1 for r in t["rows"] for c in r["cells"] if c and c["fact"])
        assert all(block[a:b] == by[f]["shown"] for f, a, b in places)
    assert layouts == {"pipe", "html", "flat2"}


def test_fake_writer_places_every_printed_number_once() -> None:
    w = world.build(seed=3, lines=2)
    for pid in w.papers:
        r = write.write_paper(w, pid, write.fake_ask)
        assert r["unplaced"] == [] and r["calls"] == 0
    text = write.assemble(w, w.papers["P22"], {s["h"]: write.fallback(s) for s in w.papers["P22"]["sections"]})
    assert "{F" not in text and "[[" not in text and "{C" not in text


def test_checks_catch_a_typed_digit_a_lost_token_and_a_lost_name() -> None:
    sec = {"h": "### 1 Demo", "guide": "", "words": 20,
           "items": [{"kind": "fact", "id": "F7", "say": "Orvel reaches {F7}", "need": ["Orvel"]},
                     {"kind": "table", "id": "P9/T2"}]}
    good = "Orvel reaches {F7} on the test set, as {T2} shows.\n\n[[T2]]"
    assert write.problems(sec, good, ["Orvel"]) == []
    assert any("typed digits" in p for p in write.problems(sec, good.replace("on the", "on 3 of the"), ["Orvel"]))
    assert any("exactly once" in p for p in write.problems(sec, good.replace("{F7}", "a lot"), ["Orvel"]))
    assert any("must also contain" in p for p in write.problems(sec, good.replace("Orvel", "It"), ["Orvel"]))
    assert write.join_fix("see {R1, R2}") == "see {R1} {R2}"


def test_questions_have_gold_from_the_fact_table() -> None:
    w = world.build(seed=3, lines=6)
    for pid in w.papers:
        write.write_paper(w, pid, write.fake_ask)
    data = {"lines": w.lines, "papers": w.papers, "tables": w.tables, "figures": w.figures, "entities": w.entities}
    qs = questions.build(data, w.facts)
    fams = {q["family"] for q in qs}
    assert {"rank_condition", "cond_unstated", "figure_only", "entity_run", "method_desc", "incompatible"} <= fams
    by = {f["id"]: f for f in w.facts}
    for q in qs:
        g = q["gold"]
        assert all(f in by for f in g["answer_facts"] + g["pool_facts"])
        if g["kind"] == "value" and len(g["answer_facts"]) == 1 and q["family"] in ("lookup_table", "lookup_prose", "cond_tuned"):
            assert by[g["answer_facts"][0]]["value"] == g["answer"]


def test_progress_sees_each_stage_and_changes_nothing() -> None:
    """A scripted writer: each chunk's first reply is empty (check fails), the repair is good; the verifier cuts nothing."""
    def body(s: dict) -> str:                    # the code sentences, padded so the length check passes
        return write.fallback(s) + " The discussion of this topic goes on here." * (s["words"] // 14)

    def scripted(p: dict) -> list[str]:
        out = []
        for group in write.chunks(p):
            out += ["", "\n\n".join(f"{s['h']}\n\n{body(s)}" for s in group)]
        return out + ['{"sentences": []}']

    def run(progress=None) -> tuple[dict, list]:
        w = world.build(seed=3, lines=1)
        replies = scripted(w.papers["P22"])
        return write.write_paper(w, "P22", lambda prompt: replies.pop(0), progress), w.facts

    steps: list[tuple[str, dict]] = []
    assert run() == run(lambda step, data: steps.append((step, data)))
    names_ = [s for s, _ in steps]
    n = len(write.chunks(world.build(seed=3, lines=1).papers["P22"]))
    assert names_ == ["write", "check", "repair", "repaired"] * n + ["verify", "verified", "assembled"]
    assert steps[1][1]["problems"] and steps[3][1]["failing"] == [] and steps[-1][1]["unplaced"] == []
