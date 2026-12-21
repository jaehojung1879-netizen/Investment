"""연구 B — 같은 회사의 우선주·보통주 상대가치. LOCK-ko.md의 규칙을 그대로 구현한다."""
from __future__ import annotations

import csv
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from research.kr_investable_alpha_construction_v1.engine import sell_tax_bps
from research.kr_structural_edge_v1 import pairs_data as D
from research.kr_structural_edge_v1 import stats as ST

WINDOW, MIN_OBS, Z, SIDE_BPS, DIV_TAX = 252, 200, 1.0, 20.0, 0.154
SPLITS = {"S1_KR_2013_2026": ("KR", "2013-01-01", "2026-12-31"), "S2_KR_2005_2012": ("KR", "2005-10-01", "2012-12-31")}


def despike(f):
    """해외 Yahoo: 하루 만에 되돌아온 1.8배·0.56배 밖의 종가(볼보 A 2000년 등)는 표시 오류로 보고 직전 종가로 바꾼다."""
    c = f["close"]
    up = c / c.shift()
    back = c.shift(-1) / c.shift()
    bad = ((up > 1.8) | (up < 1 / 1.8)) & (np.log(back).abs() < 0.15)
    return f.assign(close=c.where(~bad).ffill())


def load_pair(row, ydir, krx):
    if row["sample"] == "KR":
        a, b = (D.series(row[k][:6], ydir, krx) for k in ("pref", "common"))
        if a is None or b is None or not len(a[1]) and a[0]["src"].eq("KRX_RAW_ONLY").all():
            return None
    else:
        a, b = (D.yahoo(Path(ydir) / f"{row[k]}.json") for k in ("pref", "common"))
        if a is None or b is None:
            return None
        a, b = ((despike(f[0]).assign(value=lambda x: x["close"] * x["volume"]), f[1]) for f in (a, b))
    j = a[0].index.intersection(b[0].index)
    out = {}
    for k, (f, div) in (("p", a), ("c", b)):
        g = f.loc[j]
        d = pd.Series(0.0, index=j)
        for day, amt in div.items():           # 배당락일이 공동 세션이 아니면 다음 공동 세션에 반영
            pos = j.searchsorted(day)
            if 0 < pos < len(j):
                d.iloc[pos] += amt * (1 - DIV_TAX)
        prev = g["close"].shift()
        out[k] = g["close"]
        out[k + "r"] = ((g["close"] + d) / prev - 1).fillna(0.0)
        out[k + "v"] = g["volume"]
        out[k + "m"] = g["value"].rolling(60, min_periods=60).median()
    out = pd.DataFrame(out)
    out["brk"] = False
    if row["sample"] == "KR":                    # 가격제한(±30%) 밖의 하루 변동은 분할·권리락 조정 누락이다
        x = pd.concat([out[k] / out[k].shift() for k in ("p", "c")], axis=1)
        out["brk"] = ((x > 1.31) | (x < 0.69)).any(axis=1)
    return out


def pair_months(row, f, side_bps=SIDE_BPS, delay=1, window=WINDOW, z_cut=Z, kr=True, rotate=0):
    """월별 레코드: 신호일, 체결일, 상태 비중 w, 우선주·보통주 월수익, 비용."""
    x = np.log(f["p"] / f["c"])
    minp = int(round(window * MIN_OBS / WINDOW))
    z = (x - x.rolling(window, min_periods=minp).mean()) / x.rolling(window, min_periods=minp).std()
    last = np.flatnonzero(np.append(f.index[1:].to_period("M") != f.index[:-1].to_period("M"), False))   # 월말 세션(미완결 월 제외)
    zs = z.to_numpy()[last]
    if rotate:
        zs = np.roll(zs, rotate)
    elig = (np.minimum(f["pm"], f["cm"]) >= float(row["min_value"])).to_numpy()[last] & np.isfinite(z.to_numpy()[last])
    ip, ic = np.cumprod(1 + f["pr"].to_numpy()), np.cumprod(1 + f["cr"].to_numpy())
    vol = np.minimum(f["pv"], f["cv"]).to_numpy()
    nb = np.r_[0, np.cumsum(f["brk"].to_numpy())] if "brk" in f else np.zeros(len(f) + 1)
    recs, state, held = [], 0.5, 0.5
    for k in range(len(last) - 1):
        e0, e1 = last[k] + delay, last[k + 1] + delay
        if np.isfinite(zs[k]):
            state = 1.0 if zs[k] <= -z_cut else 0.0 if zs[k] >= z_cut else state
        if e1 >= len(f):
            break
        if not elig[k] or nb[e1 + 1] - nb[max(0, last[k] - window + 1)] > 0:      # 신호 창·보유기간에 조정 누락이 있으면 그 달을 뺀다
            held = 0.5
            continue
        w = state if vol[e0] > 0 else held
        day = f.index[e0]
        tax = sell_tax_bps(day.date()) if kr else 0.0
        cost = abs(w - held) * (2 * side_bps + tax) / 1e4
        recs.append((row["pref"], row["issuer"], f.index[last[k]], day, zs[k], w, ip[e1] / ip[e0] - 1, ic[e1] / ic[e0] - 1, cost))
        held = w
    return pd.DataFrame(recs, columns="pref issuer signal exec z w rp rc cost".split())


def panel(rows, frames, **kw):
    out = [pair_months(r, frames[r["pref"]], kr=r["sample"] == "KR", **kw) for r in rows if frames.get(r["pref"]) is not None]
    m = pd.concat([o for o in out if len(o)], ignore_index=True)
    m["month"] = m["signal"].dt.to_period("M")
    m["diff"] = m["rp"] - m["rc"]
    m["rev"] = (m["w"] - 0.5) * m["diff"] - m["cost"]
    return m


def monthly(m, col):
    """발행사 안에서 평균한 뒤 발행사 간 동일가중."""
    return m.groupby(["month", "issuer"])[col].mean().groupby("month").mean()


def summarize(m, col, block=12, alpha=ST.ALPHA):
    s = monthly(m, col)
    d = ST.block_bootstrap_mean(s.to_numpy(), block) * 12
    iss = m.groupby(["issuer", "month"])[col].mean().groupby("issuer").sum()
    n = m.groupby("month")["issuer"].nunique()
    contrib = (m.groupby(["month", "issuer"])[col].mean() / n).groupby("issuer").sum()          # 월평균 합에 대한 기여
    tot = contrib.sum()
    top = contrib.abs().idxmax()
    loo = monthly(m[m["issuer"] != (contrib.idxmax() if tot > 0 else contrib.idxmin())], col).mean() * 12
    return {"months": int(len(s)), "issuers": int(m["issuer"].nunique()), "pairs": int(m["pref"].nunique()),
            "issuersPerMonth": float(n.mean()), "annualPct": float(s.mean() * 1200),
            "ciPrimaryPct": [v * 100 for v in ST.interval(d, alpha)], "ci95Pct": [v * 100 for v in ST.interval(d, 0.05)],
            "positiveMonthsPct": float((s > 0).mean() * 100), "monthlyStdPct": float(s.std() * 100),
            "largestAbsIssuer": str(top), "largestAbsIssuerSharePct": float(contrib[top] / tot * 100) if tot else None,
            "excludeMostHelpfulIssuerPct": float(loo * 100), "issuersPositive": int((iss > 0).sum())}


def rows_for(universe, samples):
    with open(universe, encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r["sample"] in samples]


def cut(m, a, b):
    return m[(m["signal"] >= a) & (m["signal"] <= b)]


_CTX = None


def _keep(ctx):
    global _CTX
    _CTX = ctx


def _placebo(shift):
    rows, frames, span = _CTX
    q = cut(panel(rows, frames, rotate=shift), *span)
    return float(monthly(q.assign(gross=(q["w"] - 0.5) * q["diff"]), "gross").mean() * 12)


def run(universe, ydir, krx_pickle):
    krx = D.krx_panel(krx_pickle)
    kr = rows_for(universe, {"KR"})
    fx = rows_for(universe, {"DE", "BR", "SE", "CH", "DK", "US"})
    frames = {r["pref"]: load_pair(r, ydir, krx) for r in kr + fx}
    base = panel(kr, frames)
    s1, s2 = cut(base, *SPLITS["S1_KR_2013_2026"][1:]), cut(base, *SPLITS["S2_KR_2005_2012"][1:])
    f3 = cut(panel(fx, frames), "2000-01-01", "2026-12-31")
    low = cut(panel([dict(r, min_value=1e8) for r in kr], frames), "2013-01-01", "2026-12-31")
    low = low.merge(s1[["pref", "signal"]].assign(hi=1), how="left", on=["pref", "signal"])
    low = low[low["hi"].isna()]
    res = {"B1_REV_minus_5050": {}, "B2_pref_minus_common": {}}
    for name, m in (("S1_KR_2013_2026", s1), ("S2_KR_2005_2012", s2), ("S3_foreign", f3), ("S4_KR_lowliq_1e8_1e9", low)):
        res["B1_REV_minus_5050"][name] = summarize(m, "rev")
        res["B2_pref_minus_common"][name] = summarize(m, "diff")
    a = SPLITS["S1_KR_2013_2026"][1:]
    sens = {}
    for k, kw in {"cost_x2": dict(side_bps=2 * SIDE_BPS), "delay_5_sessions": dict(delay=5), "window_126": dict(window=126),
                  "window_504": dict(window=504), "z_0.5": dict(z_cut=0.5), "z_1.5": dict(z_cut=1.5)}.items():
        sens[k] = summarize(cut(panel(kr, frames, **kw), *a), "rev")
    sens["ex_convertible"] = summarize(s1[~s1["pref"].isin([r["pref"] for r in kr if r["note"] == "CONVERTIBLE"])], "rev")
    sens["ex_2020_mania"] = summarize(s1[(s1["signal"] < "2020-05-01") | (s1["signal"] > "2020-12-31")], "rev")
    for lab, lo, hi in (("2013_2019", "2013-01-01", "2019-12-31"), ("2020_2026", "2020-01-01", "2026-12-31")):
        sens["B1_" + lab] = summarize(cut(s1, lo, hi), "rev")
        sens["B2_" + lab] = summarize(cut(s1, lo, hi), "diff")
    sens["B1_block6"] = summarize(s1, "rev", block=6)
    wbar = float((s1["w"] - 0.5).mean() + 0.5)
    timing = s1.assign(timing=(s1["w"] - wbar) * s1["diff"] - s1["cost"])
    sens["B1_timing_vs_constant_mix"] = dict(summarize(timing, "timing"), constantPrefWeight=wbar)
    real = monthly(s1.assign(gross=(s1["w"] - 0.5) * s1["diff"]), "gross").mean() * 12
    shifts = np.random.default_rng(ST.SEED).integers(13, 120, 200)      # 신호 월 순서만 회전한 위약
    live = [r for r in kr if r["pref"] in set(s1["pref"])]
    with ProcessPoolExecutor(4, mp_context=get_context("fork"), initializer=_keep, initargs=((live, frames, a),)) as ex:
        null = list(ex.map(_placebo, shifts.tolist(), chunksize=10))
    sens["placebo_rotation"] = {"realGrossPct": float(real * 100), "nullMeanPct": float(np.mean(null) * 100),
                                "null95Pct": [float(v * 100) for v in np.quantile(null, [0.025, 0.975])],
                                "pOneSided": float((1 + sum(n >= real for n in null)) / (1 + len(null)))}
    res["sensitivity"] = sens
    cols = ["pref", "issuer", "signal", "exec", "z", "w", "rp", "rc", "cost"]
    tables = {"pair_months_kr.csv": base[cols], "pair_months_foreign.csv": f3[cols], "pair_months_kr_lowliq.csv": low[cols]}
    return res, tables, frames
