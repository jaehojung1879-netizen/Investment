"""Korean active book for 2026-12-01: one pre-stated decision rule plus fixed controls. No forward return is read.

Primary rule (MULTI_EVIDENCE, stated before any output was looked at):
  1. Universe and the three evidence families are exactly the K4 legs of #416 (`build.characteristics`, `build.jkp_k4`):
     value = OCF/P top tercile, profitability = OP/BE top tercile, momentum = 12-1 return top tercile, breakpoints from
     non-micro names.
  2. Accounting corrections already established in this repository, not tuned here:
     - financials (#407: bank/insurer/broker operating cash flow carries deposit, loan and trading flows) and holding
       companies (#406 ISSUE_CAP_ACCOUNTING_PROXY: whole-group cash flow over one issue's cap) get NO credit from the
       OCF/P family;
  3. A name is held when at least two families support it and it is non-micro (JKP: >= NYSE 20th percentile ME).
     Two low-correlated families agreeing is what separates a quality-value name from a value trap (value alone) and a
     profitable trend from a pure price run (momentum alone).
  4. Weight = capped ME x number of supporting families (the K4 mix restricted to these names), single name <= 10%
     (#406 B5_CAP10 precedent), excess redistributed pro rata.
  5. (R1, implementation omission corrected after the first run; the brief required holding/subsidiary de-duplication
     before any output existed) An economic group whose holding company's value is dominated by one listed subsidiary
     shares ONE 10% cap with that subsidiary. Only SK스퀘어 -> SK하이닉스 qualifies today (#406: daily return correlation
     0.92 in 2026, beta 0.96). The run without R1 is published beside it as PRIMARY_BEFORE_R1.
Controls: K4_FULL (#416), K4_TOP20, K4_TILT (market weight x (1 + (families - mean))), B5_CAP10 (#406 rule on today's
Top120), KOSPI200 proxy.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research" / "kr_vmp_model_portfolio_v1"))
import build as K4  # noqa: E402
from pipeline import dart_derive as DD  # noqa: E402
from pipeline.alpha_opportunity_features import visible_filings  # noqa: E402
from pipeline.kr_value_quality_catalyst import STAGE, _compatible  # noqa: E402

SIGNAL_DATE = "2026-12-01"
SINGLE_CAP = 0.10
HOLDING_MARKERS = ("홀딩스", "지주")
# Listed pure/mixed holding companies whose cash-flow statements consolidate listed subsidiaries. Public-knowledge list,
# not verified against a dated registry in this repository; used only to withhold OCF/P credit, never to select.
HOLDING_NAMES = {"SK", "LG", "GS", "HD현대", "한화", "두산", "LS", "CJ", "SK스퀘어", "삼성물산", "효성", "코오롱", "한진칼",
                 "HD한국조선해양", "SK디스커버리", "한국앤컴퍼니", "LX홀딩스", "세아홀딩스", "농심홀딩스", "롯데지주", "DL", "OCI홀딩스",
                 "아모레퍼시픽홀딩스", "F&F홀딩스", "HL홀딩스", "솔브레인홀딩스", "한솔홀딩스", "HDC"}


ECONOMIC_GROUPS = [("000660.KS", "402340.KS")]  # (subsidiary, holding company) sharing one cap


def group_capped(raw, groups=ECONOMIC_GROUPS, cap=SINGLE_CAP):
    """Cap single names and listed holding/subsidiary pairs at `cap` jointly, redistributing pro rata to the rest."""
    unit_of = {t: t for t in raw}
    for g in groups:
        if all(t in raw for t in g):
            for t in g:
                unit_of[t] = "+".join(g)
    units = {}
    for t, v in raw.items():
        units[unit_of[t]] = units.get(unit_of[t], 0.0) + v
    uw = cap_weights(units, cap)
    return {t: uw[unit_of[t]] * raw[t] / units[unit_of[t]] for t in raw}


def extra_accounts(records, as_of):
    visible = visible_filings(records, as_of, "KR")
    index = DD.index_filings(visible)
    if not index:
        return {}
    year, stage = max(index, key=lambda k: (k[0], STAGE[k[1]]))
    keys = [(year, stage)] if stage == DD.ANNUAL else [(year, stage), (year - 1, DD.ANNUAL), (year - 1, stage)]
    ok = _compatible(index, keys)

    def ttm(a):
        return DD.trailing_twelve_months(index, year, stage, a)[0] if ok else None
    cur = index[(year, stage)]
    return {"niTtm": ttm("당기순이익"), "capexTtm": ttm("유형자산의취득"), "assets": DD.level_amount(cur, "자산총계")}


def is_holding(name):
    return name in HOLDING_NAMES or any(m in name for m in HOLDING_MARKERS)


def cap_weights(raw, cap=SINGLE_CAP):
    w = pd.Series(raw, dtype=float)
    w = w / w.sum()
    for _ in range(100):
        over = w > cap + 1e-12
        if not over.any():
            break
        excess = (w[over] - cap).sum()
        w[over] = cap
        free = ~over & (w < cap)
        w[free] += excess * w[free] / w[free].sum()
    return w.to_dict()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--out", default=str(HERE / "kr-book-20261201.json"))
    a = ap.parse_args()
    frames, universe, filings, digests = K4.load(a.inputs)
    calendar = pd.DatetimeIndex(sorted({d for f in frames.values() for d in f.index}))
    chars, mom = K4.characteristics(SIGNAL_DATE, universe, frames, filings, calendar)
    mix, legs, bps, thr = K4.jkp_k4(chars)
    ind = K4.industry_map()
    ext = {t: extra_accounts(filings.get(t, []), SIGNAL_DATE) for t in chars.ticker}
    c = chars.set_index("ticker")
    c["industry"] = [ind.get(t, "UNCLASSIFIED") for t in c.index]
    c["holding"] = [is_holding(n) for n in c.name]
    c["niTtm"] = [ext[t].get("niTtm") for t in c.index]
    c["capexTtm"] = [ext[t].get("capexTtm") for t in c.index]
    c["assets"] = [ext[t].get("assets") for t in c.index]
    c["ep"] = c.niTtm / c.marketCap
    c["roa"] = c.niTtm / c.assets
    c["ocfTtm"] = c.ocf_me * c.marketCap
    c["fcf_me"] = (c.ocfTtm - c.capexTtm.abs()) / c.marketCap
    # 63-session volatility at the signal date, for the B5 control's risk-adjusted momentum
    vol = {}
    for t in c.index:
        f = frames.get(t)
        if f is None:
            continue
        r = f[f.index <= pd.Timestamp(SIGNAL_DATE)].Close.pct_change().tail(63)
        if len(r) == 63:
            vol[t] = float(r.std() * np.sqrt(252))
    c["vol63"] = pd.Series(vol)

    p20, capme = thr["microThresholdKrw"], thr["capKrw"]
    c["cappedMe"] = c.marketCap.clip(upper=capme)
    fam = {}
    for t in c.index:
        if not c.at[t, "common"]:
            continue
        f = []
        if t in legs["ocf_me"] and not (c.at[t, "industry"] == "FINANCIALS" or c.at[t, "holding"]):
            f.append("VALUE")
        if t in legs["ope_be"]:
            f.append("PROFIT")
        if t in legs["ret_12_1"]:
            f.append("MOMENTUM")
        fam[t] = f
    c["families"] = pd.Series({t: "+".join(v) for t, v in fam.items()})
    c["nFam"] = pd.Series({t: len(v) for t, v in fam.items()})

    def kind(f):
        s = set(f)
        if s == {"VALUE", "PROFIT", "MOMENTUM"}:
            return "ALL_THREE"
        if s == {"PROFIT", "MOMENTUM"}:
            return "A_GROWTH_MOMENTUM"
        if s == {"VALUE", "PROFIT"}:
            return "B_VALUE_PROFIT"
        if s == {"VALUE", "MOMENTUM"}:
            return "D_RECOVERY"
        return None

    sel = [t for t, f in fam.items() if len(f) >= 2 and c.at[t, "marketCap"] >= p20]
    raw_primary = {t: c.at[t, "cappedMe"] * c.at[t, "nFam"] for t in sel}
    before_r1 = cap_weights(raw_primary)
    primary = group_capped(raw_primary)

    k4 = dict(mix)
    top20 = dict(sorted(k4.items(), key=lambda kv: -kv[1])[:20])
    k4_20 = cap_weights(top20, cap=1.0)
    k200 = K4.kospi200_proxy(chars)
    nf = c.nFam.fillna(0)
    mean_f = sum(k200[t] * nf.get(t, 0) for t in k200)
    tilt = {t: max(0.0, k200[t] * (1 + (nf.get(t, 0) - mean_f))) for t in k200}
    tilt = cap_weights(tilt, cap=1.0)
    # B5_CAP10 (#406 §9): Top120 commons, ROA top half AND value (mean of B/M and E/P percentiles) top half,
    # weight = ME x 2 x risk-adjusted-momentum percentile, 10% cap.
    t120 = c[c.common & (c["rank"] <= 120)].copy()
    eq = {}
    for t in t120.index:
        acc = K4.accounting(filings.get(t, []), SIGNAL_DATE)
        eq[t] = acc["bookEquity"] if acc else None
    t120["bm"] = pd.Series(eq) / t120.marketCap
    pv = ((t120.bm.rank(pct=True) + t120.ep.rank(pct=True)) / 2).rank(pct=True)
    pq = t120.roa.rank(pct=True)
    pra = (t120.ret_12_1 / t120.vol63).rank(pct=True)
    b5 = t120[(pq > 0.5) & (pv > 0.5) & pra.notna()]
    b5w = cap_weights({t: b5.at[t, "marketCap"] * 2 * pra[t] for t in b5.index})

    books = {"PRIMARY_MULTI_EVIDENCE": primary, "PRIMARY_BEFORE_R1": before_r1, "K4_FULL": k4, "K4_TOP20": k4_20, "K4_TILT": tilt, "B5_CAP10": b5w,
             "KOSPI200_PROXY": k200}

    def stats(w):
        s = pd.Series(w)
        ind_w = s.groupby(c.industry.reindex(s.index)).sum().sort_values(ascending=False)
        semis = sum(w.get(t, 0) for t in ("005930.KS", "000660.KS", "402340.KS"))
        return {"names": int((s > 0).sum()), "effectiveNames": float(1 / (s ** 2).sum()), "top1": float(s.max()),
                "top10": float(s.sort_values(ascending=False).head(10).sum()),
                "samsungHynixSkSquare": float(semis),
                "financials": float(ind_w.get("FINANCIALS", 0)), "holdingCompanies": float(sum(v for t, v in w.items() if c.at[t, "holding"])),
                "industries": {k: float(v) for k, v in ind_w.head(8).items()},
                "overlapWithPrimary": float(sum(min(w.get(t, 0), primary.get(t, 0)) for t in sorted(set(w) | set(primary))))}

    cols = ["name", "rank", "marketCap", "industry", "holding", "families", "nFam", "ocf_me", "fcf_me", "ope_be", "ep",
            "roa", "ret_12_1", "vol63", "close", "adv60"]
    hold = c.loc[list(primary)].copy()
    hold["weight"] = pd.Series(primary)
    hold["type"] = [kind(fam[t]) for t in hold.index]
    hold["k4Weight"] = [k4.get(t, 0.0) for t in hold.index]
    hold["kospi200ProxyWeight"] = [k200.get(t, 0.0) for t in hold.index]
    hold = hold.sort_values("weight", ascending=False)

    def clean(v):
        if isinstance(v, (np.floating, float)):
            return None if not np.isfinite(v) else float(v)
        if isinstance(v, (np.integer,)):
            return int(v)
        if isinstance(v, (np.bool_,)):
            return bool(v)
        return v
    out = {"study": "active-alpha-portfolio-v1/KR", "evidenceClass": "CURRENT_CROSS_SECTION_MODEL_NOT_A_BACKTEST",
           "signalDate": SIGNAL_DATE, "momentumWindow": mom, "inputs": digests, "thresholds": thr, "legBreakpoints": bps,
           "eligibleMultiEvidence": len(sel),
           "books": {k: {"stats": stats(v), "weights": {t: float(x) for t, x in sorted(v.items(), key=lambda kv: -kv[1])}}
                     for k, v in books.items()},
           "holdings": [{"ticker": t, **{k: clean(hold.at[t, k]) for k in cols + ["weight", "type", "k4Weight", "kospi200ProxyWeight"]},
                         "filing": hold.at[t, "filing"]} for t in hold.index],
           "singleFamily": [{"ticker": t, "name": c.at[t, "name"], "families": c.at[t, "families"], "k4Weight": k4.get(t, 0)}
                            for t in sorted(k4, key=lambda t: -k4[t]) if t not in primary][:25]}
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1, default=clean))
    print(json.dumps({k: v["stats"] for k, v in out["books"].items()}, ensure_ascii=False, indent=1)[:4000])


if __name__ == "__main__":
    main()
