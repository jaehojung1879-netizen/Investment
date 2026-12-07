"""Track B (minimal): construction efficiency on identical signals, portfolio-level vendor data (protocol.json trackB).
Gross of costs, academic portfolios. Run: python track_b.py <input_dir> <out_json>"""
from __future__ import annotations

import json
import pathlib
import sys

import numpy as np
import pandas as pd

from track_a import BLOCKS, expost_regimes, table
from sources import french_tables, sha256

HERE = pathlib.Path(__file__).resolve().parent
SORTS = {  # file, VW prefix, EW prefix, columns (10%, 20%, 30%) on the economic side
    "BE-ME": ("Portfolios_Formed_on_BE-ME_CSV.zip", "Value Weight", "Equal Weight", ["Hi 10", "Hi 20", "Hi 30"]),
    "CF-P": ("Portfolios_Formed_on_CF-P_CSV.zip", "Value Weight", "Equal Weight", ["Hi 10", "Hi 20", "Hi 30"]),
    "E-P": ("Portfolios_Formed_on_E-P_CSV.zip", "Value Weight", "Equal Weight", ["Hi 10", "Hi 20", "Hi 30"]),
    "D-P": ("Portfolios_Formed_on_D-P_CSV.zip", "Value Weight", "Equal Weight", ["Hi 10", "Hi 20", "Hi 30"]),
    "OP": ("Portfolios_Formed_on_OP_CSV.zip", "Average Value Weight", "Average Equal Weight", ["Hi 10", "Hi 20", "Hi 30"]),
    "INV_low": ("Portfolios_Formed_on_INV_CSV.zip", "Average Value Weight", "Average Equal Weight", ["Lo 10", "Lo 20", "Lo 30"]),
    "VAR_low": ("Portfolios_Formed_on_VAR_CSV.zip", "Value Weighted", "Equal Weighted", ["Lo 10", "Lo 20"]),
    "BETA_low": ("Portfolios_Formed_on_BETA_CSV.zip", "Value Weighted", "Equal Weighted", ["Lo 10", "Lo 20"]),
}
MOM = ("10_Portfolios_Prior_12_2_CSV.zip", "Value Weight", "Average Equal Weighted")
OSAP_SIGNALS = ["Mom12m", "Mom6m", "IndMom", "BM", "CF", "EP", "GP", "OperProf", "AssetGrowth", "Accruals",
                "IdioVol3F", "Beta", "DivYieldST"]
PERIODS = {"1963-07..end": "1963-07", "2000-01..end": "2000-01"}


def firms(inp, f):
    return next(df for t, df in french_tables(inp / f).items() if t.startswith("Number of Firms")) * 100  # undo /100


def stats(x: pd.Series, reg: pd.Series) -> dict:
    x = x.dropna()
    w = x.cumsum()
    out = {"months": int(len(x)), "annExcessPct": round(1200 * x.mean(), 2),
           "tePct": round(100 * np.sqrt(12) * x.std(), 2),
           "ir": round(np.sqrt(12) * x.mean() / x.std(), 2),
           "relMddPct": round(100 * (np.exp(w - w.cummax()) - 1).min(), 1),
           "worst36mPct": round(100 * (np.exp(x.rolling(36).sum().min()) - 1), 1) if len(x) >= 36 else None}
    r = reg.reindex(x.index)
    out["blocks"] = {b: round(1200 * x[r.isin(s)].mean(), 1) for b, s in BLOCKS.items()}
    return out


def main(inp: pathlib.Path, out: pathlib.Path) -> None:
    ff = table(inp, "F-F_Research_Data_Factors_CSV.zip", "")
    mkt = ff["Mkt-RF"] + ff["RF"]
    lm = np.log1p(mkt)
    reg, _ = expost_regimes(mkt)
    res = {"protocolSha256": sha256(HERE / "protocol.json"), "label": "ACADEMIC_PORTFOLIO_GROSS_OF_COSTS_NOT_INVESTABLE",
           "B1_breadth": {}, "B2_weighting": {}, "B3_rebalance": {}}
    for name, (f, vw, ew, cols) in SORTS.items():
        tv, te_ = table(inp, f, vw), table(inp, f, ew)
        nf = firms(inp, f)
        for p, start in PERIODS.items():
            sel = lambda s: s[s.index >= pd.Period(start, "M")]  # noqa: E731
            res["B1_breadth"].setdefault(name, {})[p] = {
                c: stats(sel(np.log1p(tv[c]) - lm), reg) | {"avgFirms": round(float(sel(nf[c]).mean()), 0)} for c in cols}
            res["B2_weighting"].setdefault(name, {})[p] = {
                "VW": stats(sel(np.log1p(tv[cols[0]]) - lm), reg), "EW": stats(sel(np.log1p(te_[cols[0]]) - lm), reg)}
    tv, te_ = table(inp, MOM[0], MOM[1]), table(inp, MOM[0], MOM[2])
    nf = firms(inp, MOM[0])
    d = ["PRIOR 8", "PRIOR 9", "Hi PRIOR"]
    for p, start in PERIODS.items():
        sel = lambda s: s[s.index >= pd.Period(start, "M")]  # noqa: E731
        res["B1_breadth"].setdefault("MOM_12_2", {})[p] = {
            "top10 (D10)": stats(sel(np.log1p(tv["Hi PRIOR"]) - lm), reg) | {"avgFirms": round(float(sel(nf["Hi PRIOR"]).mean()), 0)},
            "top20 (mean D9,D10)": stats(sel(np.log1p(tv[d[1:]].mean(axis=1)) - lm), reg),
            "top30 (mean D8..D10)": stats(sel(np.log1p(tv[d].mean(axis=1)) - lm), reg),
            "note": "top20/top30 are equal mixes of VW deciles (approximation, not a VW top-30% portfolio)"}
        res["B2_weighting"].setdefault("MOM_12_2", {})[p] = {
            "VW": stats(sel(np.log1p(tv["Hi PRIOR"]) - lm), reg), "EW": stats(sel(np.log1p(te_["Hi PRIOR"]) - lm), reg)}
    # B3: OSAP holding periods, long-short (vendor percent), same signal
    hp = {}
    for h in (1, 3, 6, 12):
        df = pd.read_parquet(inp / f"Portfolios_Full_Sets_Alt_PredictorAltPorts_HoldPer_{h}.parquet")
        df = df[df.signalname.isin(OSAP_SIGNALS)]
        df["m"] = pd.PeriodIndex(pd.to_datetime(df["date"]), freq="M")
        hp[h] = df.pivot_table(index="m", columns=["signalname", "port"], values="ret")
    for s in OSAP_SIGNALS:
        row = {}
        for p, start in PERIODS.items():
            cut = {h: hp[h][s]["LS"].dropna() / 100 for h in hp}
            cut = {h: v[v.index >= pd.Period(start, "M")] for h, v in cut.items()}
            common = cut[1].index
            for h in cut:
                common = common.intersection(cut[h].index)
            row[p] = {f"hold{h}": {"annLSPct": round(1200 * cut[h][common].mean(), 2),
                                   "ir": round(np.sqrt(12) * cut[h][common].mean() / cut[h][common].std(), 2),
                                   "blocks": {b: round(1200 * cut[h][common][reg.reindex(common).isin(ss)].mean(), 1)
                                              for b, ss in BLOCKS.items()}}
                      for h in cut} | {"months": int(len(common))}
        res["B3_rebalance"][s] = row
    out.write_text(json.dumps(res, indent=1, default=str))
    print("written", out)


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]))
