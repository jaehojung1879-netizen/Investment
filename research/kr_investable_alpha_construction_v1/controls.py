"""POST_OUTCOME controls added after the main run was read (labelled; not part of the frozen protocol).

They decompose B5 (quality-and-value screen, cap x momentum tilt) one element at a time and test the size/semiconductor explanation of
the EW books. Every rung here was chosen AFTER seeing B5's result.

  python controls.py <monthly.pkl> <out.json>
"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine as E  # noqa: E402
import run as R  # noqa: E402
import strategies as S  # noqa: E402


def cw(screens):
    def rule(f, prev):
        x = R.screened(f, screens)
        return S.weights(x, "CW") if len(x) else {}
    return rule


def tilt_on(screens, col, k):
    def rule(f, prev):
        x = R.screened(f, screens)
        return S.tilt(x, col, k) if len(x) else {}
    return rule


def shuffled_tilt(screens, col, seed):
    """Same screen and cap weights, momentum percentile permuted across the screened names (keeps the tilt's shape)."""
    rng = np.random.default_rng(seed)

    def rule(f, prev):
        x = R.screened(f, screens).copy()
        if not len(x):
            return {}
        x[col] = rng.permutation(x[col].to_numpy())
        return S.tilt(x, col, 1.0)
    return rule


QV = [("p_qual", 0.5), ("p_value", 0.5)]
SPECS = {
    "K1_QV_HALF_CW": cw(QV),
    "K2_Q_HALF_CW": cw([("p_qual", 0.5)]),
    "K3_V_HALF_CW": cw([("p_value", 0.5)]),
    "K4_QV_HALF_CW_MOM12_1_TILT": tilt_on(QV, "p_mom", 1.0),
    "K5_QV_HALF_CW_RAMOM_TILT_K0.5": tilt_on(QV, "p_ramom", 0.5),
    "K6_QV_THIRD_CW_RAMOM_TILT": tilt_on([("p_qual", 1 / 3), ("p_value", 1 / 3)], "p_ramom", 1.0),
    "K7_QV_HALF_CW_QUALITY_IS_EP_FREE": cw([("p_qual", 0.5), ("p_bm", 0.5)]),
    "K8_UNIVERSE_CW_RAMOM_TILT": lambda f, prev: S.tilt(f, "p_ramom", 1.0),
}


def run_lab(lab):
    out = {}
    for name, rule in SPECS.items():
        lab.run(name, rule)
        out[name] = R.summarize(lab, name)
    perm = []
    for seed in range(20):
        nm = f"K9_QV_HALF_CW_PERMUTED_MOM_{seed}"
        lab.run(nm, shuffled_tilt(QV, "p_ramom", seed), cost_stress=False)
        perm.append(R.summarize(lab, nm, full=False)["TERMINAL_AT_LAST_PRICE"]["excessCagrVsRef"])
    out["K9_PERMUTED_MOM_TILT_vsCW"] = {"draws": perm, "mean": float(np.mean(perm)), "p95": float(np.percentile(perm, 95))}
    # holdings anatomy of B5: mean names, share of weight in the top-10 caps, semis weight
    lab.run("B5_QUAL_VALUE_HALF_MOM_TILT", R.rule_hier(QV, tilt_col="p_ramom"))
    dec = lab.runs["B5_QUAL_VALUE_HALF_MOM_TILT"]["decisions"]
    semis = [sum(w.get(t, 0) for t in S.SEMIS) for _, w in dec]
    names = [len(w) for _, w in dec]
    top1 = [max(w.values()) if w else 0 for _, w in dec]
    held = pd.Series([t for _, w in dec for t in w]).value_counts()
    out["B5_anatomy"] = {"meanNames": float(np.mean(names)), "minNames": int(np.min(names)), "meanSemisWeight": float(np.mean(semis)),
                         "meanTopNameWeight": float(np.mean(top1)), "maxTopNameWeight": float(np.max(top1)),
                         "mostHeld": {k: int(v) for k, v in held.head(12).items()}, "decisions": len(dec)}
    return out


def kodex_split(lab, name):
    nav = lab.runs[name]["sims"]["TERMINAL_AT_LAST_PRICE"]["nav"]
    out = {}
    for label, a, b in (("pre2025", None, R.PRE_POST_SPLIT), ("from2025", R.PRE_POST_SPLIT, None)):
        n = nav[nav.index >= a] if a else nav
        n = n[n.index < b] if b else n
        m = E.metrics(n, lab.bench.reindex(n.index), lab.ref_nav.reindex(n.index))
        out[label] = {"cagr": m["cagr"], "benchCagr": m["benchCagr"], "excessVsKodex": m["excessCagr"], "excessVsCW": m["excessCagrVsRef"],
                      "mdd": m["mdd"], "benchMdd": m["benchMdd"], "cumulativeExcessVsKodex": float(n.iloc[-1] / n.iloc[0] / (lab.bench.reindex(n.index).iloc[-1] / lab.bench.reindex(n.index).iloc[0]) - 1)}
    return out


def main(src, out):
    data = pickle.loads(Path(src).read_bytes())
    monthly, prices = data["monthly"], data["prices"]
    report = {"evidenceClass": "POST_OUTCOME_EXPLORATORY_CONTROLS", "note": "chosen after the main run; decomposition, not discovery"}
    for variant, ex in (("withSemis", False), ("exSemis", True)):
        lab = R.build_lab(monthly, prices, ex, "primary")
        report[variant] = run_lab(lab)
        report[variant]["kodexSplit"] = {n: kodex_split(lab, n) for n in ("B5_QUAL_VALUE_HALF_MOM_TILT", "K1_QV_HALF_CW", "A1_UNIVERSE_CW", "K8_UNIVERSE_CW_RAMOM_TILT")}
        report[variant]["strategies"] = len(lab.runs)
    Path(out).write_text(json.dumps(report, indent=1, default=float))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
