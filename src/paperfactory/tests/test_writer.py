"""The section writer end to end on the toy input with the fake writer (no model), and its repair and polish rules."""
from __future__ import annotations

import json

from paperfactory import formats, ir, run, writer

INP = run.load(run.TOY)


def write(pid: str, w=None, **kw):
    return writer.write_paper(INP["plans"][pid], INP["world"], INP["tables"], INP["settings"][pid], INP["pool"],
                              INP["style"], w or writer.FakeWriter(), run.forbidden_values(INP["ranges"]), **kw)


def test_toy_end_to_end_with_the_fake_writer(tmp_path) -> None:
    rep = run.run(run.TOY, tmp_path)
    assert {p: r["status"] for p, r in rep["papers"].items()} == {"P1": "ok", "P2": "ok"}
    for pid in ("P1", "P2"):
        paper = json.loads((tmp_path / "papers" / f"{pid}.json").read_text(encoding="utf-8"))
        assert formats.validate(paper, "paper") == []
        assert (tmp_path / "papers" / f"{pid}.md").read_text(encoding="utf-8") == paper["text"]


def test_every_planted_fact_is_found_at_its_position() -> None:
    paper, extra = write("P1")
    text, slots = paper["text"], ir.slots(INP["world"])
    planned = {p["fact"] for s in INP["plans"]["P1"]["sections"] for para in s["paragraphs"]
               for p in para["placements"]}
    sentence = {sp["id"] for sp in paper["spans"] if sp["form"] == "sentence"}
    assert planned <= sentence
    table_facts = {c["fact"] for t in ("T1", "T2") for row in INP["tables"][t]["rows"] for c in row if "fact" in c}
    assert table_facts <= {sp["id"] for sp in paper["spans"] if sp["form"] == "table"}
    for sp in paper["spans"]:
        got = text[sp["start"]:sp["end"]]
        assert slots[sp["id"]] in got, (sp, got)
    for n in paper["numbers"]:
        assert text[n["start"]:n["end"]] == slots[n["placeholder"]]
    assert "⟦" not in text and "{R" not in text and "{CITE" not in text and "[[T" not in text
    assert "## References" in text and "[1] " in text
    assert "**Table 1.**" in text and "**Table 2.**" in text and "\\tag{2}" in text and "Algorithm 1:" in text


class Scripted(writer.FakeWriter):
    """Fake writer whose first answer for one section is bad, and whose polish changes a token."""

    def __init__(self, bad_section: str, bad: str, polish_drop: bool = False) -> None:
        super().__init__()
        self.bad_section, self.bad, self.polish_drop, self.seen = bad_section, bad, polish_drop, 0

    def write(self, req):
        good = super().write(req)
        if req["section"]["id"] == self.bad_section and req.get("previous_answer") is None:
            self.seen += 1
            return good + " " + self.bad
        return good

    def polish(self, req, text):
        super().polish(req, text)
        return text.replace("⟦/", "⟦X/", 1) if self.polish_drop else "Polished. " + text


def test_a_failed_section_gets_a_repair_call_with_its_problems() -> None:
    w = Scripted("s5_results", "BM25 reaches 0.506 with a Wilcoxon test.")
    paper, extra = write("P1", w)
    assert paper["status"] == "ok" and "s5_results" in paper["repairs"]
    rep = [c for c in w.calls if c["section"] == "s5_results" and c["step"] == "write"]
    assert len(rep) == 2


def test_a_section_that_stays_bad_fails_the_paper() -> None:
    class AlwaysBad(writer.FakeWriter):
        def write(self, req):
            t = super().write(req)
            return t + " A gain of 12 points." if req["section"]["kind"] == "results" else t
    paper, _ = write("P1", AlwaysBad(), max_repairs=1)
    assert paper["status"] == "failed" and paper["text"] == "" and paper["spans"] == []
    assert any(p["check"] == "typed-number" for p in paper["problems"])


def test_polish_is_undone_when_a_token_changes_and_kept_otherwise() -> None:
    _, extra = write("P1", Scripted("none", "", polish_drop=True))
    with_spans = {s["name"] for s in INP["plans"]["P1"]["sections"] if s["paragraphs"][0]["placements"]}
    assert {e["polish"] for e in extra["log"] if e["section"] in with_spans} == {"undone: tokens changed"}
    paper, extra = write("P1", Scripted("none", ""))
    assert {e["polish"] for e in extra["log"]} == {"kept"} and "Polished." in paper["text"]


def test_the_request_holds_the_settings_sheet_and_style_examples() -> None:
    import collections
    plan = INP["plans"]["P1"]
    sec = next(s for s in plan["sections"] if s["kind"] == "setup")
    r = writer.request(plan, sec, INP["world"], INP["tables"], INP["settings"]["P1"], INP["pool"], INP["style"], [],
                       collections.Counter())
    assert r["settings"]["significance_test"] == "paired t-test" and r["settings"]["datasets"] == [
        "TREC DL 2019", "ClarQ-Web"]
    assert r["style_examples"] and r["references"][0]["cite"] == "{CITE:P2}"
    msg = writer.render_request(r)
    assert "## settings" in msg and "## tables_here" in msg and "0.712" not in msg
