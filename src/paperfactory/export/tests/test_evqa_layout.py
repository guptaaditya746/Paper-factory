from __future__ import annotations

from pathlib import Path

from paperfactory.export import load_inputs
from paperfactory.export.evqa_layout import write_papers


def test_copies_seed_papers_to_dataset_layout(tmp_path: Path) -> None:
    (tmp_path / "seed" / "papers").mkdir(parents=True)
    (tmp_path / "seed" / "papers" / "P1.md").write_text("# One\n", encoding="utf-8")
    (tmp_path / "seed" / "papers" / "P1.json").write_text("{}", encoding="utf-8")
    assert write_papers(tmp_path / "seed", tmp_path / "ds") == ["P1"]
    assert (tmp_path / "ds" / "P1" / "paper.md").read_text(encoding="utf-8") == "# One\n"


def test_load_inputs_skips_writer_side_files(tmp_path: Path) -> None:
    (tmp_path / "w.json").write_text('{"papers": {}}', encoding="utf-8")
    (tmp_path / "q.jsonl").write_text("", encoding="utf-8")
    d = tmp_path / "papers"
    d.mkdir()
    (d / "P1.json").write_text('{"paper": "P1", "text": "x"}', encoding="utf-8")
    (d / "P1.log.json").write_text("[]", encoding="utf-8")
    (d / "P1.checks.json").write_text('{"placements": []}', encoding="utf-8")
    _, papers, _, _ = load_inputs(tmp_path / "w.json", d, tmp_path / "q.jsonl")
    assert list(papers) == ["P1"]
