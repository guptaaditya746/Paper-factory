"""IR worlds: method facts, test-collection facts, their slots and plain statements (code only).

An IR world is a paper-builder world (formats/world.schema.json) with:
- entity kinds `method`, `baseline`, `dataset`, `measure`, `encoder`, `test`;
- result facts `{id: R<n>, study, about: {"method"|"baseline": id}, dataset, measure, value, spread, unit, without,
  decimals, setting}`. Rule: one value per (about, dataset, measure, setting) across the world (the first fact of a
  key sets it), except facts that a question's planned conflict lists (`questions[].answer.op == "conflict"`, its `facts`);
- collection facts `{id: F<n>, kind: "collection", paper, entity, field, value, unit, decimals?, setting?}`;
- absence facts `{kind: "absence", role: "not_reported", about, dataset, measure, setting?}`: never written; with
  a setting only results having that setting count as reporting it;
- (fact planner, planner/) count facts `{id: N<n>, kind: "count", group: collection|study|campaign, paper, of, field,
  value, unit, decimals, setting?, basis?}`: study counts keep kept = recruited - excluded and group sizes summing to
  kept; a campaign rank follows from its hidden leaderboard `basis`; test facts `{id: H<n>, kind: "test", paper,
  between: [R_a, R_b], test, significant, alpha, p?}`; `role: "prior"` results quote an earlier paper's value (a
  trap, exempt from the one-value rule); `about` may also be a `condition` (user study) or a `run` (notebook).

Slots. The writer never sees a number: a result's value is the slot `{R12}`, its spread `{R12.sd}`; a collection
fact's value is `{F3}`. `slots(world)` maps every slot id to its printed text (the fact's own decimals)."""
from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any

from paperfactory import formats
from paperfactory.quant import number_text

KINDS = ("method", "baseline", "dataset", "measure", "encoder", "test", "condition", "run", "team")
ABOUT_KINDS = ("method", "baseline", "condition", "run")
COLLECTION_FIELDS = ("documents", "queries", "judgments", "judgment_depth", "agreement_kappa", "label_levels",
                     "label_share")
SLOT = re.compile(r"\{([A-Z][A-Za-z0-9-]*)(\.sd)?\}")


def name(world: dict[str, Any], eid: str) -> str:
    e = world["entities"].get(eid)
    return e["name"] if e else eid


def facts_by_id(world: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f["id"]: f for f in world["facts"]}


def subject(f: dict[str, Any]) -> str | None:
    """The method or baseline a result is about."""
    for k in ABOUT_KINDS:
        if k in f.get("about", {}):
            return f["about"][k]
    return None


def decimals(f: dict[str, Any]) -> int | None:
    d = f.get("decimals")
    if d is not None:
        return d
    v = f.get("value")
    if isinstance(v, (int, float)) and float(v) == int(v):
        return 0
    return None


def slots_of(f: dict[str, Any]) -> dict[str, str]:
    """{slot id: printed text} of one fact."""
    d = decimals(f)
    if f["kind"] == "result":
        out = {f["id"]: number_text(f["value"], d)}
        if f.get("spread"):
            out[f["id"] + ".sd"] = number_text(f["spread"], d)
        return out
    if f["kind"] in ("collection", "count"):
        return {f["id"]: number_text(f["value"], d)}
    if f["kind"] == "test" and f.get("p") is not None:
        return {f["id"] + ".p": number_text(f["p"], 3)}
    return {}


def slots(world: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for f in world["facts"]:
        out.update(slots_of(f))
    return out


def setting_text(setting: dict[str, Any] | None) -> str:
    if not setting:
        return ""
    return ", ".join(f"{k} {v}" for k, v in sorted(setting.items()))


FIELD_WORDS = {"documents": "documents in the corpus (the collection's size, not the judged pool)",
               "queries": "queries (topics)",
               "judgments": "relevance judgments (judged query-document pairs)",
               "judgment_depth": "pool depth (top-ranked documents per run judged for each query)",
               "agreement_kappa": "inter-annotator agreement (Cohen's kappa)",
               "label_levels": "relevance label levels",
               "label_share": "share of judgments"}


def statement(f: dict[str, Any], world: dict[str, Any], runs: int | None = None) -> str:
    """A plain statement of one fact with its slot tokens and entity names, e.g.
    'DepthGate reaches nDCG@10 = {R3} (± {R3.sd} over 5 runs) on TREC DL 2019 (split test)'."""
    if f["kind"] == "result":
        who = name(world, subject(f) or "")
        if f.get("without"):
            who = f"{who} without {f['without']}"
        sd = f" (± {{{f['id']}.sd}}" + (f" over {runs} runs)" if runs else ")") if f.get("spread") else ""
        unit = f" {f['unit']}" if f.get("unit") and f["unit"] not in ("", "score") else ""
        st = setting_text(f.get("setting"))
        return (f"{who} reaches {name(world, f['measure'])} = {{{f['id']}}}{unit}{sd} on "
                f"{name(world, f.get('dataset', ''))}" + (f" ({st})" if st else ""))
    if f["kind"] == "collection":
        what = FIELD_WORDS[f["field"]]
        if f["field"] == "label_share":
            what = f"share of judgments with relevance label {f.get('setting', {}).get('label', '?')} (label value, not rank)"
        unit = f" {f['unit']}" if f.get("unit") and f["unit"] not in what else ""
        return f"{name(world, f['entity'])}: {what} = {{{f['id']}}}{unit}"
    if f["kind"] == "count":
        what = f["field"].replace("_", " ")
        st = setting_text(f.get("setting"))
        of = f" of {name(world, f['of'])}" if f.get("of") else ""
        unit = f" {f['unit']}" if f.get("unit") else ""
        return f"{f['group']} count{of}: {what}" + (f" ({st})" if st else "") + f" = {{{f['id']}}}{unit}"
    if f["kind"] == "test":
        a, b = f["between"]
        verdict = "significant" if f["significant"] else "not significant"
        p = f" (p = {{{f['id']}.p}})" if f.get("p") is not None else ""
        return f"{name(world, f['test'])} between {{{a}}} and {{{b}}}: {verdict} at alpha {f['alpha']}{p}"
    raise ValueError(f"fact {f['id']} of kind {f['kind']} has no written statement")


def _key(f: dict[str, Any]) -> str:
    # `without` (an ablated variant) is part of what was measured, so it is part of the setting here
    return json.dumps([f.get("about"), f.get("dataset"), f.get("measure"), f.get("setting") or {}, f.get("without")],
                      sort_keys=True)


def _same(a: Any, b: Any) -> bool:
    return Decimal(str(a)) == Decimal(str(b))


def check_world(world: dict[str, Any], forbidden: list[float] | tuple[float, ...] = ()) -> list[str]:
    """Plain-word problems of an IR world: schema, kinds, dataset on every result, the one-value rule, collection
    facts, and no value equal to a forbidden (real published) value at the fact's precision."""
    errs = formats.validate(world, "world")
    if errs:
        return errs
    ents = world["entities"]
    kind = {eid: e["kind"] for eid, e in ents.items()}
    conflict = {fid for q in world.get("questions", []) if q.get("answer", {}).get("op") == "conflict"
                for fid in q.get("facts", [])}
    seen: dict[str, dict[str, Any]] = {}
    for f in world["facts"]:
        fid = f["id"]
        if f["kind"] == "result":
            subj = [k for k in f["about"] if k in ABOUT_KINDS]
            if len(subj) != 1:
                errs.append(f"{fid}: about must name exactly one method or baseline, has {sorted(f['about'])}")
            for k, v in f["about"].items():
                if kind.get(v) != k:
                    errs.append(f"{fid}: about.{k} is {v!r}, which is not a {k} entity")
            if "dataset" not in f:
                errs.append(f"{fid}: a result needs `dataset` (the collection's entity id)")
            elif kind.get(f["dataset"]) != "dataset":
                errs.append(f"{fid}: dataset {f['dataset']!r} is not a dataset entity")
            if kind.get(f["measure"]) != "measure":
                errs.append(f"{fid}: measure {f['measure']!r} is not a measure entity")
            k = _key(f)
            if f.get("role") == "prior":
                continue
            if k in seen and not _same(seen[k]["value"], f["value"]) and fid not in conflict:
                errs.append(f"{fid}: {seen[k]['id']} has another value for the same (about, dataset, measure, "
                            f"setting) {k}; give one of them another setting or list both in a conflict question")
            seen.setdefault(k, f)
        elif f["kind"] == "collection":
            if kind.get(f["entity"]) != "dataset":
                errs.append(f"{fid}: entity {f['entity']!r} is not a dataset entity")
            if f["paper"] not in world["papers"]:
                errs.append(f"{fid}: paper {f['paper']!r} is not in the world")
            if f["field"] == "label_share" and "label" not in (f.get("setting") or {}):
                errs.append(f"{fid}: label_share needs setting.label")
        elif f["kind"] == "absence":
            if kind.get(f["dataset"]) != "dataset" or kind.get(f["measure"]) != "measure":
                errs.append(f"{fid}: an absence names a dataset and a measure entity")
        elif f["kind"] == "count":
            if f["paper"] not in world["papers"]:
                errs.append(f"{fid}: paper {f['paper']!r} is not in the world")
            if f.get("of") is not None and f["of"] not in ents:
                errs.append(f"{fid}: of {f['of']!r} is not an entity")
        elif f["kind"] == "test":
            errs += _check_test(f, world)
        if f["kind"] in ("result", "collection", "count") and isinstance(f.get("value"), (int, float)) \
                and not (f["kind"] == "count" and f["field"] == "rank"):
            d = decimals(f)
            for v in forbidden:
                if d is not None and number_text(v, d) == number_text(f["value"], d):
                    errs.append(f"{fid}: value {f['value']} equals the real published value {v} (draw another)")
    errs += _check_counts(world)
    errs += _check_paper_results(world, conflict)
    for f in world["facts"]:
        if f["kind"] == "absence":
            # with a setting, only results with that setting clash (e.g. {split: test} absent, dev reported)
            need = f.get("setting") or {}
            hit = [g["id"] for g in world["facts"] if g["kind"] == "result" and g["about"] == f["about"]
                   and g.get("dataset") == f["dataset"] and g["measure"] == f["measure"]
                   and all((g.get("setting") or {}).get(k) == v for k, v in need.items())]
            if hit:
                errs.append(f"{f['id']}: says not reported, but results {hit} report it")
    return errs


def _check_test(f: dict[str, Any], world: dict[str, Any]) -> list[str]:
    by = facts_by_id(world)
    a, b = (by.get(x) for x in f["between"])
    if not a or not b or a["kind"] != "result" or b["kind"] != "result":
        return [f"{f['id']}: a test is between two result facts, has {f['between']}"]
    errs = []
    sa, sb = a.get("setting") or {}, b.get("setting") or {}
    if (a.get("dataset"), a["measure"]) != (b.get("dataset"), b["measure"]) or \
            len({k for k in set(sa) | set(sb) if sa.get(k) != sb.get(k)}) > 1:
        errs.append(f"{f['id']}: the tested results differ in dataset or measure, or in more than one setting")
    if world["entities"].get(f["test"], {}).get("kind") != "test":
        errs.append(f"{f['id']}: test {f['test']!r} is not a test entity")
    if f.get("p") is not None and (f["p"] < f["alpha"]) != f["significant"]:
        errs.append(f"{f['id']}: significant is {f['significant']} but p {f['p']} vs alpha {f['alpha']} says otherwise")
    return errs


def _check_counts(world: dict[str, Any]) -> list[str]:
    """Study rules per (paper, of): kept = recruited - excluded; group sizes sum to kept. Campaign rank: 1 + the
    number of hidden leaderboard values better than the run's result. One value per collection/campaign count."""
    errs: list[str] = []
    by = facts_by_id(world)
    blocks: dict[tuple[str, Any], dict[str, list[dict[str, Any]]]] = {}
    seen: dict[str, dict[str, Any]] = {}
    for f in world["facts"]:
        if f["kind"] != "count":
            continue
        if f["group"] == "study":
            blocks.setdefault((f["paper"], f.get("of")), {}).setdefault(f["field"], []).append(f)
        elif f["field"] != "rank":
            k = json.dumps([f["group"], f.get("of"), f["field"], f.get("setting") or {}], sort_keys=True)
            if k in seen and not _same(seen[k]["value"], f["value"]):
                errs.append(f"{f['id']}: {seen[k]['id']} states another value for the same count {k}")
            seen.setdefault(k, f)
        if f["field"] == "rank":
            basis = f.get("basis") or {}
            r = by.get(basis.get("result", ""))
            if r is None or not isinstance(basis.get("others"), list):
                errs.append(f"{f['id']}: a rank needs basis.result and basis.others (the hidden leaderboard)")
                continue
            better = (world["entities"].get(r["measure"], {}).get("fields") or {}).get("better", "higher")
            n = sum(1 for v in basis["others"] if (v < r["value"] if better == "lower" else v > r["value"]))
            if f["value"] != 1 + n:
                errs.append(f"{f['id']}: rank {f['value']} does not follow from its leaderboard (expected {1 + n})")
    for (paper, of), b in blocks.items():
        one = {k: v[0]["value"] for k, v in b.items() if k != "group_size"}
        if {"recruited", "excluded", "kept"} <= set(one) and one["kept"] != one["recruited"] - one["excluded"]:
            errs.append(f"{paper}: kept {one['kept']} != recruited {one['recruited']} - excluded {one['excluded']}")
        if "group_size" in b and "kept" in one and sum(g["value"] for g in b["group_size"]) != one["kept"]:
            errs.append(f"{paper}: group sizes sum to {sum(g['value'] for g in b['group_size'])}, kept is "
                        f"{one['kept']}")
    return errs


def _check_paper_results(world: dict[str, Any], conflict: set[str] = frozenset()) -> list[str]:  # type: ignore[assignment]
    """Per paper (priors aside, they quote another paper): no result twice (same about, dataset, measure, setting,
    ablation), unless both are listed in a conflict question; results of one dataset and measure carry the same setting keys (no empty setting next to a filled
    one, so a table row never leaves its setting open)."""
    errs: list[str] = []
    paper = {sid: st["paper"] for sid, st in world.get("studies", {}).items()}
    seen: dict[tuple[str, str], str] = {}
    keys: dict[tuple[str, Any, Any], dict[str, list[str]]] = {}
    for f in world["facts"]:
        if f["kind"] != "result" or f.get("role") == "prior":
            continue
        pid = paper.get(f.get("study"), "")
        k = (pid, _key(f))
        if k in seen and not {f["id"], seen[k]} <= conflict:
            errs.append(f"{f['id']}: the same result as {seen[k]} in paper {pid} (same about, dataset, measure, "
                        "setting); keep one")
        seen.setdefault(k, f["id"])
        ks = ",".join(sorted(f.get("setting") or {}))
        keys.setdefault((pid, f.get("dataset"), f["measure"]), {}).setdefault(ks, []).append(f["id"])
    for (pid, ds, ms), by in keys.items():
        if len(by) > 1:
            errs.append(f"{pid}: results on {ds} x {ms} carry different setting keys "
                        f"({'; '.join(f'[{k}]: {v}' for k, v in sorted(by.items()))}); give all the same keys")
    return errs
