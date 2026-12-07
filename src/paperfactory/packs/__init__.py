"""Pack types: Field (a field pack: kinds, relations, words; also the "text" rules text.split_rules reads) and Genre.
The old field/genre pack files (medicine, law, materials, llm) and the PaperOrchestra template rendering were removed
on 7 Dec 2026; the Webis pack lives in packs/webis/ (owned by the Webis pack build, `paperfactory.packs.webis`)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PACKS = Path(__file__).resolve().parent   # this package folder: packs/forms, packs/webis (Webis pack build)


@dataclass
class Field:
    raw: dict[str, Any]

    name = property(lambda self: self.raw["field"])
    words = property(lambda self: self.raw["words"])
    kinds = property(lambda self: self.raw["kinds"])
    relations = property(lambda self: self.raw["relations"])
    subject_kinds = property(lambda self: self.raw["subject_kinds"])
    order_attr = property(lambda self: self.raw.get("order_attr"))
    conflict_pairs = property(lambda self: [tuple(p) for p in self.raw.get("conflict_pairs", [])])
    questions = property(lambda self: self.raw["questions"])

    def word(self, key: str) -> str:
        """A field word for prompts and headings ("words" in the pack). A missing key is a clear error."""
        try:
            return self.raw["words"][key]
        except KeyError:
            raise KeyError(f"field pack {self.raw.get('field')!r} has no words.{key}") from None

    def rel_words(self, r: str) -> str:
        return self.relations[r]["words"]


@dataclass
class Genre:
    raw: dict[str, Any]
    folder: Path

    name = property(lambda self: self.raw["genre"])


def field(name: str) -> Field:
    return Field(json.loads((PACKS / "fields" / f"{name}.json").read_text(encoding="utf-8")))


def genre(name: str) -> Genre:
    folder = PACKS / "genres" / name
    return Genre(json.loads((folder / "genre.json").read_text(encoding="utf-8")), folder)


def fill(text: str, values: dict[str, Any]) -> str:
    for k, v in values.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def word_values(f: Field) -> dict[str, str]:
    """{KEY: word, KEY_CAP: Word} for every field word, for {PLACEHOLDERS} in genre texts."""
    return {k.upper(): v for k, v in f.words.items()} | {k.upper() + "_CAP": v[:1].upper() + v[1:]
                                                          for k, v in f.words.items()}


def relation_table(f: Field) -> str:
    """D5: one Markdown table per field: relation, words, definition, allowed kinds, likely confusions."""
    rows = [f"### {f.name} ({f.raw.get('status', 'tested')})", "",
            "| Relation | Words | Definition | Subject kinds | Object kinds | Easily confused with |",
            "|---|---|---|---|---|---|"]
    rows += [f"| {r} | {d['words']} | {d['meaning']} | {', '.join(f.subject_kinds)} | {', '.join(d['object_kinds'])} | "
             f"{', '.join(d.get('confusable_with', [])) or '-'} |" for r, d in f.relations.items()]
    return "\n".join(rows + ["", f.raw.get("confusable_note", ""), ""])

