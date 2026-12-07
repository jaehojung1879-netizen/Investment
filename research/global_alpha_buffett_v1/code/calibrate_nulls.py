"""Synthetic calibration of E1's tests: empirical size under i.i.d., fat-tailed and volatility-clustered nulls and power
under persistence, mean reversion and a constant premium. INVENTED DATA ONLY; no market series is read.

Writes prereg/null-calibration-v1-n<N>.json. Usage: python -I code/calibrate_nulls.py [--sims 1000] [--perms 199] [--n 759] [--horizons 12,60,120]
"""
from __future__ import annotations

import json
import multiprocessing as mp
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import horizon_stats as hs  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parents[1]
HS = (12, 60, 120)
SD = 0.03  # monthly sd of the log differential: ~10.4%/yr tracking error


def dgp(name: str, n: int, rng: np.random.Generator) -> np.ndarray:
    if name == "H0_IID_NORMAL":
        return rng.normal(0, SD, n)
    if name == "H0_IID_T3":
        return rng.standard_t(3, n) * SD / np.sqrt(3.0)
    if name == "H0_GARCH11_T5":  # no serial correlation in level, strong volatility clustering
        a, b = 0.08, 0.90
        w = SD ** 2 * (1 - a - b)
        z = rng.standard_t(5, n + 200) / np.sqrt(5 / 3)
        out, s2, e = np.empty(n + 200), SD ** 2, 0.0
        for t in range(n + 200):
            s2 = w + a * e * e + b * s2
            e = np.sqrt(s2) * z[t]
            out[t] = e
        return out[200:]
    if name == "H1_PERSIST_AR1_0.10":
        e = rng.normal(0, SD * np.sqrt(1 - 0.01), n + 200)
        x = np.empty(n + 200)
        x[0] = e[0]
        for t in range(1, n + 200):
            x[t] = 0.10 * x[t - 1] + e[t]
        return x[200:]
    if name == "H1_REVERT_TEMPORARY_COMPONENT":  # Poterba-Summers: d = e + (u_t - u_{t-1}), u AR(1) phi 0.98
        u = np.empty(n + 301)
        u[0] = 0.0
        s = rng.normal(0, 0.02, n + 301)
        for t in range(1, n + 301):
            u[t] = 0.98 * u[t - 1] + s[t]
        return rng.normal(0, 0.025, n) + np.diff(u)[-n:]
    if name == "H1_MEAN_2PCT":
        return rng.normal(0.02 / 12, SD, n)
    if name == "H1_MEAN_4PCT":
        return rng.normal(0.04 / 12, SD, n)
    raise ValueError(name)


def one(args):
    name, n, perms, seed, HS = args
    rng = np.random.default_rng(seed)
    d = dgp(name, n, rng)
    leg, bench = np.expm1(d), np.zeros(n)
    se = hs.nw_se_mean(d, hs.nw_lag(n))
    row = {"MONTHLY": {"MEAN_NW_MONTHLY": hs.p_from_t(float(d.mean()) / se)}}
    for h in HS:
        p = hs.horizon_point(leg, bench, h)
        perm = hs.iid_null_pvalues(leg, bench, h, perms, seed + h)
        _, lm_p = hs.lo_mackinlay_z2(d, h)
        t = p["annualisedLogExcess"] / p["annualisedLogExcessNwSe"]
        row[h] = {"VR_PERM": perm["varianceRatio"], "VR_LM_Z2": lm_p, "WIN_PERM": perm["winRate"], "MEAN_NW": hs.p_from_t(t)}
    return row


def main(argv):
    sims = int(argv[argv.index("--sims") + 1]) if "--sims" in argv else 1000
    perms = int(argv[argv.index("--perms") + 1]) if "--perms" in argv else 199
    n = int(argv[argv.index("--n") + 1]) if "--n" in argv else 759
    hs_ = tuple(int(x) for x in argv[argv.index("--horizons") + 1].split(",")) if "--horizons" in argv else HS
    names = ["H0_IID_NORMAL", "H0_IID_T3", "H0_GARCH11_T5", "H1_PERSIST_AR1_0.10", "H1_REVERT_TEMPORARY_COMPONENT",
             "H1_MEAN_2PCT", "H1_MEAN_4PCT"]
    out = {"evidenceClass": "SYNTHETIC_CALIBRATION_NOT_EVIDENCE", "months": n, "sims": sims, "perms": perms, "alpha": 0.05,
           "monthlySdOfDifferential": SD, "seedBase": 7_000_000, "rejectionRates": {}}
    if hs_ != HS:  # the default output keeps the byte layout of the committed n759/n1203 files
        out["horizons"] = list(hs_)
    with mp.Pool() as pool:
        for k, name in enumerate(names):
            rows = pool.map(one, [(name, n, perms, 7_000_000 + 100_000 * k + i, hs_) for i in range(sims)])
            ps = [r["MONTHLY"]["MEAN_NW_MONTHLY"] for r in rows]
            rej = float(np.mean([q <= 0.05 for q in ps]))
            rates = {"MONTHLY|MEAN_NW_MONTHLY": {"rate": round(rej, 4), "mcSe": round(float(np.sqrt(rej * (1 - rej) / len(ps))), 4), "n": len(ps)}}
            for h in hs_:
                for test in ("VR_PERM", "VR_LM_Z2", "WIN_PERM", "MEAN_NW"):
                    ps = [r[h][test] for r in rows if r[h][test] is not None]
                    rej = float(np.mean([q <= 0.05 for q in ps]))
                    rates[f"H{h}|{test}"] = {"rate": round(rej, 4), "mcSe": round(float(np.sqrt(rej * (1 - rej) / len(ps))), 4), "n": len(ps)}
            out["rejectionRates"][name] = rates
            print(name, {k2: v["rate"] for k2, v in rates.items()}, flush=True)
    out_name = argv[argv.index("--out") + 1] if "--out" in argv else f"null-calibration-v1-n{n}.json"
    (HERE / "prereg" / out_name).write_text(json.dumps(out, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
