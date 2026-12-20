"""Codex join layer for SAT-01: export ``decisions.csv`` and check a merge.

    python -m research.qqq_satellite_evidence_v1.merge_check --synthetic
    python -m research.qqq_satellite_evidence_v1.merge_check --codex PATH

Common keys are ``decision_date, issuer_id, security_id, universe_version``.
``issuer_id`` is the 10-digit SEC CIK as a string; a row whose issuer is not
resolved carries ``NO_CIK`` and is never joined. A ticker alone is never a key:
the synthetic example plants a ticker that a different issuer used, and the
check must report it as a ticker-only collision rather than a match.

Decision files carry inputs only. ``outcomes.csv`` and ``tables/`` carry
outcomes; the check refuses a decision file holding an outcome column.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
KEYS = ["decision_date", "issuer_id", "security_id", "universe_version"]
ROW_EXTRA = ["arm", "task", "baseline_rule", "slot_id", "model_version"]
COLUMNS = KEYS + ["packet_id", "evidence_cutoff", "task", "baseline_action", "evidence_action",
                  "reason_code", "source_ids", "abstain", "model_version", "prompt_hash", "arm",
                  "origin_date", "baseline_rule", "slot_id", "judgment_type"]
# rule arm X3 is the state rule X3m; judgment arms are the contaminated X2s/X3s (LOCK §5)
ARM_RULE = {"X0": "X0", "X1": "X1", "X3": "X3m", "MECH": "MECH"}
ARM_JUDGMENT = {"X2": "X2s", "X3": "X3s"}
OUTCOME_PATTERN = re.compile(r"^(R_|rel|ret|excess|outcome|alt_minus|d12$|edge|stockEdge|pnl|final)", re.I)
UNRESOLVED = "NO_CIK"


def cik(value) -> str:
    s = str(value).strip()
    if s.isdigit():
        return s.zfill(10)
    return UNRESOLVED


def build_decisions(res: Path = RES) -> pd.DataFrame:
    """Rule and judgment decisions in one Codex-schema frame (inputs only)."""
    cand = pd.read_csv(res / "candidates.csv", dtype=str)
    ident = cand[["decision_date", "security_id", "issuer_id", "universe_version"]].rename(
        columns={"decision_date": "origin_date"})
    rule = pd.read_csv(res / "decisions_rule.csv", dtype=str)
    rule = rule.merge(ident, on=["origin_date", "security_id"], how="left", validate="many_to_one")
    rule["packet_id"] = ""
    rule["arm"] = rule.arm.map(ARM_RULE)
    judg = pd.read_csv(res / "decisions_judgment.csv", dtype=str)
    judg["arm"] = judg.arm.map(ARM_JUDGMENT)
    out = pd.concat([rule, judg], ignore_index=True)
    out["issuer_id"] = out.issuer_id.map(cik)
    out = out[COLUMNS].fillna("")
    return out.sort_values(KEYS + ROW_EXTRA, kind="mergesort").reset_index(drop=True)


def _day(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s.astype(str).str.slice(0, 10), errors="coerce")


def check(frame: pd.DataFrame, name: str, extra_keys: list[str] | None = None) -> dict:
    """Structural checks of one decision/feature file."""
    missing = [k for k in KEYS if k not in frame.columns]
    if missing:
        return {"file": name, "error": f"MISSING_KEYS {missing}"}
    keys = KEYS + [k for k in (extra_keys if extra_keys is not None else ROW_EXTRA) if k in frame.columns]
    f = frame.copy()
    f["issuer_id"] = f.issuer_id.astype(str)
    dup = f.duplicated(keys, keep=False)
    bad_cik = ~f.issuer_id.str.fullmatch(r"\d{10}") & (f.issuer_id != UNRESOLVED)
    pit = pd.Series(False, index=f.index)
    for col in ("evidence_cutoff", "available_at", "availableFrom"):
        if col in f.columns:
            t = _day(f[col])
            pit |= t.notna() & (t > _day(f.decision_date))
    outcome_cols = [c for c in f.columns if OUTCOME_PATTERN.match(c)]
    return {"file": name, "rows": int(len(f)), "rowKey": keys,
            "duplicateRows": int(dup.sum()), "pitViolations": int(pit.sum()),
            "malformedIssuerId": int(bad_cik.sum()), "unresolvedIssuer": int((f.issuer_id == UNRESOLVED).sum()),
            "outcomeColumns": outcome_cols,
            "pitViolationExamples": f.loc[pit, KEYS].head(3).to_dict("records")}


def match(ours: pd.DataFrame, theirs: pd.DataFrame) -> dict:
    """Key-level match rate on the four common keys; ticker-only collisions reported apart."""
    a = ours[ours.issuer_id != UNRESOLVED][KEYS].drop_duplicates()
    b = theirs[theirs.issuer_id.astype(str) != UNRESOLVED][KEYS].astype(str).drop_duplicates()
    m = a.merge(b, on=KEYS, how="inner")
    t = a.merge(b, on=["decision_date", "security_id", "universe_version"], suffixes=("", "_c"))
    collide = t[t.issuer_id != t.issuer_id_c]
    return {"ourKeys": int(len(a)), "theirKeys": int(len(b)), "matchedKeys": int(len(m)),
            "ourMatchRate": float(len(m) / len(a)) if len(a) else None,
            "theirMatchRate": float(len(m) / len(b)) if len(b) else None,
            "tickerOnlyCollisions": int(len(collide)),
            "tickerOnlyCollisionExamples": collide[["decision_date", "security_id", "issuer_id", "issuer_id_c"]]
            .head(3).to_dict("records")}


def synthetic_codex(cand: pd.DataFrame, ours: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """A Codex-like quant feature file built from our candidate keys, with planted defects."""
    c = cand[cand.issuer_id.str.fullmatch(r"\d{10}")].copy()
    c = c.sort_values(["decision_date", "security_id"]).reset_index(drop=True)
    h = c.security_id + "|" + c.decision_date
    c["quant_score"] = [int(hashlib.sha256(x.encode()).hexdigest()[:8], 16) / 2**32 for x in h]
    c["evidence_cutoff"] = c.decision_date + " close"
    c["model_version"] = "codex-synthetic-v0"
    keep = [int(hashlib.sha256(x.encode()).hexdigest()[8:10], 16) >= 26 for x in h]   # ~90% kept
    f = c[keep][KEYS + ["evidence_cutoff", "model_version", "quant_score"]].reset_index(drop=True)
    planted = {"duplicateRows": 2, "pitViolations": 1, "tickerOnlyCollisions": 1}
    f = pd.concat([f, f.iloc[[0]]], ignore_index=True)                      # one duplicate key -> 2 rows
    f.loc[1, "evidence_cutoff"] = (pd.Timestamp(f.loc[1, "decision_date"]) + pd.Timedelta(days=30)).strftime(
        "%Y-%m-%d") + " close"                                              # one look-ahead row
    held = set(zip(ours.decision_date, ours.security_id))
    i = next(j for j in f.index[2:] if (f.decision_date[j], f.security_id[j]) in held)
    f.loc[i, "issuer_id"] = "0000999999"                                    # ticker reused by another issuer
    return f, planted


def report(ours: pd.DataFrame, theirs: pd.DataFrame, theirs_name: str) -> dict:
    return {"ours": check(ours, "decisions.csv"),
            "theirs": check(theirs, theirs_name, extra_keys=["model_version"]),
            "join": match(ours, theirs)}


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codex", type=Path)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out", type=Path, default=RES / "merge_check_synthetic.json")
    a = ap.parse_args(argv)
    ours = build_decisions()
    if a.synthetic or a.codex is None:
        theirs, planted = synthetic_codex(pd.read_csv(RES / "candidates.csv", dtype=str), ours)
        theirs.to_csv(RES / "codex_synthetic_example.csv", index=False)
        r = report(ours, theirs, "codex_synthetic_example.csv")
        r["planted"] = planted
        r["detected"] = {"duplicateRows": r["theirs"]["duplicateRows"], "pitViolations": r["theirs"]["pitViolations"],
                         "tickerOnlyCollisions": r["join"]["tickerOnlyCollisions"]}
        r["plantedDefectsAllDetected"] = r["detected"] == planted
    else:
        theirs = pd.read_csv(a.codex, dtype=str)
        r = report(ours, theirs, str(a.codex))
    a.out.write_text(json.dumps(r, indent=1, sort_keys=True, default=str) + "\n")
    print(json.dumps({k: r[k] for k in r if k != "ours"}, indent=1, default=str)[:3000])
    return r


if __name__ == "__main__":
    main()
