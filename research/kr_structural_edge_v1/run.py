"""python -m research.kr_structural_edge_v1.run --work WORK [--out results] [--hash-only]

WORK/dart/{c001.json,perf,fix,band}, WORK/yi(공모주·지수 Yahoo), WORK/yp(우선주 쌍 Yahoo), WORK/P.pkl(KRX 원장 일별 패널)
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree(folder, pattern):
    h, n = hashlib.sha256(), 0
    for p in sorted(Path(folder).glob(pattern)):
        h.update(f"{p.name}\t{sha(p)}\n".encode())
        n += 1
    return {"files": n, "sha256OfNamesAndHashes": h.hexdigest()}


def identities(work):
    w = Path(work)
    return {"dart/c001.json": sha(w / "dart/c001.json"), "dart/perf": tree(w / "dart/perf", "*.zip"), "dart/fix": tree(w / "dart/fix", "*.zip"),
            "dart/band": tree(w / "dart/band", "*.zip"), "yahoo/ipo": tree(w / "yi", "*.json"), "yahoo/pairs": tree(w / "yp", "*.json"),
            "krx/P.pkl": sha(w / "P.pkl"), "krxLedgerCommit": "7e73b030c4627c82cbf1837520654f4ceae0ab07",
            "inputs/ipo_facts.csv": sha(HERE / "inputs/ipo_facts.csv"), "inputs/pairs_universe.csv": sha(HERE / "inputs/pairs_universe.csv"),
            "bok-policy-rates.json": sha(ROOT / "data/bok-policy-rates.json"),
            "code": {p: sha(HERE / p) for p in ("ipo_data.py", "pairs_data.py", "stats.py", "study_ipo.py", "study_pairs.py")}}


def clean(x):
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if hasattr(x, "item"):
        x = x.item()
    if isinstance(x, float):
        return None if x != x or x in (float("inf"), float("-inf")) else round(x, 10)
    return x


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--work", required=True)
    a.add_argument("--out", default=str(HERE / "results"))
    a.add_argument("--part", choices=("ipo", "pairs", "all"), default="all")
    a.add_argument("--hash-only", action="store_true")
    a = a.parse_args()
    ids = identities(a.work)
    if a.hash_only:
        (HERE / "INPUTS.json").write_text(json.dumps(ids, ensure_ascii=False, indent=1) + "\n")
        return
    locked = json.loads((HERE / "INPUTS.json").read_text())
    changed = [k for k in locked if locked[k] != ids[k]]
    print("LOCK 대비 바뀐 입력:", changed or "없음")
    out, w = Path(a.out), Path(a.work)
    out.mkdir(parents=True, exist_ok=True)
    if a.part in ("ipo", "all"):
        from research.kr_structural_edge_v1 import study_ipo as A
        res, tabs = A.run(HERE / "inputs/ipo_facts.csv", w / "yi", w / "P.pkl", ROOT / "data/bok-policy-rates.json")
        write(out, "ipo", res, tabs, changed)
    if a.part in ("pairs", "all"):
        from research.kr_structural_edge_v1 import study_pairs as B
        res, tabs, _ = B.run(HERE / "inputs/pairs_universe.csv", w / "yp", w / "P.pkl")
        write(out, "pairs", res, tabs, changed)


def write(out, name, res, tabs, changed):
    (out / f"{name}.json").write_text(json.dumps(clean(dict(res, inputsChangedSinceLock=changed)), ensure_ascii=False, indent=1) + "\n")
    for f, t in tabs.items():
        t.to_csv(out / f, index=False, float_format="%.8g", lineterminator="\n")


if __name__ == "__main__":
    main()
