"""Reproduce X-MAN Mission 02. The existing #383 v4 is imported without changes."""
import argparse
from collections import Counter
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
from time import monotonic
from zoneinfo import ZoneInfo


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def structured_sources(ledger, directory):
    for doc in ledger["documents"]:
        raw = (directory / (doc["id"] + ".html")).read_bytes()
        if len(raw) != doc["bytes"] or digest(raw) != doc["sha256"]:
            raise ValueError(f"Changed served bytes: {doc['id']}")
        yield doc, raw


def arm_a(ledger, directory):
    output = []
    for doc, raw in structured_sources(ledger, directory):
        start = monotonic()
        originals = v4.extract(raw)
        elapsed = monotonic() - start
        rows = []
        for row in originals:
            if row["kind"] != "CURRENT":
                continue
            unit = row["unit"]
            rows.append({**row, "scope": "issuer",
                         "currency": "USD" if unit.startswith("USD_") else "none",
                         "conditional": False, "revision": "unknown"})
        output.append({"id": doc["id"], "rows": rows, "abstentions": [],
                       "elapsed_seconds": elapsed, "original_v4": originals})
    return output


def packets(ledger, directory, output):
    output.mkdir(parents=True, exist_ok=True)
    for doc, raw in structured_sources(ledger, directory):
        blocks = doc_blocks.blocks(raw)
        t = datetime.fromisoformat(doc["acceptedEt"]).replace(tzinfo=ZoneInfo("America/New_York"))
        head = {k: doc[k] for k in ("id", "name", "cik", "accession", "url", "sha256")}
        head.update(accepted=t.isoformat(), blocks=len(blocks))
        body = json.dumps(head, ensure_ascii=False) + "\n" + "\n".join(
            f"{i}\t{kind}\t{text}" for i, (kind, text) in enumerate(blocks)
        ) + "\n"
        (output / (doc["id"] + ".txt")).write_text(body)


FIELDS = ("target", "metric", "scope", "basis", "currency", "unit",
          "low", "high", "revision", "conditional")
BASE_FIELDS = FIELDS[:8]
LEGACY_FIELDS = ("target", "metric", "basis", "unit", "low", "high")
NUMBERS = {"low", "high"}


def value(row, key):
    item = row.get(key)
    if key in NUMBERS and item is not None:
        value = Decimal(str(item))
        if not value.is_finite():
            raise ValueError("Nonfinite numerical prediction")
        return value.quantize(Decimal("0.000000001"))
    if isinstance(item, str):
        return " ".join(item.lower().split())
    if key == "conditional" and type(item) is not bool:
        raise ValueError(f"Nonboolean condition flag: {row}")
    return item


def same(pred, label, fields):
    return all(value(pred, k) == value(label, k) for k in fields)


def anchor(pred, label):
    return pred.get("block") in [label["block"], *label.get("alternate_blocks", [])]


def keyed(documents, required):
    index = {d["id"]: d for d in documents}
    if set(index) != set(required) or len(index) != len(documents):
        raise ValueError("Mismatched/duplicate document IDs")
    for doc in documents:
        for row in doc["rows"]:
            if any(key not in row for key in (*FIELDS, "block")):
                raise ValueError(f"Missing required fields: {doc['id']} {row}")
            if type(row["block"]) is not int or row["block"] < 0:
                raise ValueError(f"Invalid block: {doc['id']} {row}")
    return index


def metrics(preds, labels, pairs):
    tp = len(pairs)
    return accuracy(tp, len(preds) - tp, len(labels) - tp)


def association(preds, labels):
    first = one_to_one(preds, labels, lambda p, g: anchor(p, g) and same(p, g, ("metric",)))
    used_p, used_g = {i for i, _ in first}, {j for _, j in first}
    p_map = [i for i in range(len(preds)) if i not in used_p]
    g_map = [i for i in range(len(labels)) if i not in used_g]
    second = one_to_one([preds[i] for i in p_map], [labels[i] for i in g_map], anchor)
    return first + [(p_map[i], g_map[j]) for i, j in second]


def evaluate(predicted, gold, required):
    v4_metrics = {k for k, _ in v4.METRICS} | {"gross_profit"}
    p_index, g_index = keyed(predicted, required), keyed(gold, required)
    totals = {mode: Counter() for mode in ("strict", "base_tuple", "legacy_diagnostic")}
    fields = Counter()
    gold_rows = pairs_total = abstentions = emitted = 0
    docs = {}
    for ident in required:
        p, g = p_index[ident]["rows"], g_index[ident]["rows"]
        strict = one_to_one(p, g, lambda a, b: anchor(a, b) and same(a, b, FIELDS))
        base = one_to_one(p, g, lambda a, b: anchor(a, b) and same(a, b, BASE_FIELDS))
        pl = [x for x in p if x["metric"] in v4_metrics]
        gl = [x for x in g if x["metric"] in v4_metrics]
        prior = one_to_one(pl, gl, lambda a, b: same(a, b, LEGACY_FIELDS))
        by_type = {"strict": metrics(p, g, strict), "base_tuple": metrics(p, g, base),
                   "legacy_diagnostic": metrics(pl, gl, prior)}
        pairs = association(p, g)
        stats = {key: sum(same(p[i], g[j], (key,)) for i, j in pairs) for key in FIELDS}
        stats["value_and_unit"] = sum(same(p[i], g[j], ("low","high","unit","currency")) for i, j in pairs)
        candidates_conditional = [(i, j) for i, j in pairs if g[j]["conditional"]]
        stats["conditional_positive_correct"] = sum(p[i]["conditional"] is True for i, j in candidates_conditional)
        stats["conditional_gold"] = sum(gold_row["conditional"] is True for gold_row in g)
        gold_rows += len(g)
        pairs_total += len(pairs)
        count = len(p_index[ident].get("abstentions", []))
        abstentions += count
        emitted += len(p)
        for mode in by_type:
            totals[mode].update({key: by_type[mode][key] for key in ("tp","fp","fn")})
        fields.update(stats)
        docs[ident] = {**by_type, "n_gold":len(g), "n_pred":len(p), "abstentions":count,
                       "seconds":p_index[ident].get("elapsed_seconds"),
                       "n_associated":len(pairs), "fields_correct":stats,
                       "strict_pairs":strict, "associated_pairs":pairs,
                       "unmatched_pred_indices":[i for i in range(len(p)) if i not in {a for a,_ in strict}],
                       "unmatched_gold_indices":[j for j in range(len(g)) if j not in {b for _,b in strict}]}
    return {
        "micro": {k:accuracy(*[v[c] for c in ("tp","fp","fn")]) for k,v in totals.items()},
        "documents":docs, "fields_correct":dict(fields),
        "field_gold_denominator":gold_rows, "field_associated_denominator":pairs_total,
        "abstentions":abstentions, "abstention_denominator":emitted+abstentions,
        "abstention_rate":abstentions/(emitted+abstentions) if emitted+abstentions else None,
        "documents_with_abstention":sum(doc["abstentions"]>0 for doc in docs.values()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy", required=True, type=Path, help="Directory containing pinned #383 tools")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--raw", type=Path, help="Exact EX-99 raw HTMLs, named D01.html etc.")
    parser.add_argument("--packets", type=Path)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(args.legacy))
    import doc_blocks
    import guidance_extract_v4 as v4
    from guidance_evaluate_v4 import accuracy, one_to_one

    ledger = read(args.root / "source-ledger.json")
    ids = [x["id"] for x in ledger["documents"]]
    if args.packets:
        packets(ledger, args.raw, args.packets)
    if args.baseline:
        write(args.root / "baseline.json", arm_a(ledger, args.raw))
    if args.score:
        gold = read(args.root / "gold.json")
        report = {arm: evaluate(read(args.root / file), gold, ids)
                  for arm, file in (("A", "baseline.json"), ("B", "ai.json"))}
        write(args.root / "score.json", report)
