"""연구 A — 공모주 일반청약(균등배정) 배정가중 순손익. LOCK-ko.md의 규칙을 그대로 구현한다."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.kr_investable_alpha_construction_v1.engine import SELL_BPS, sell_tax_bps
from research.kr_structural_edge_v1 import pairs_data as D
from research.kr_structural_edge_v1 import stats as ST

FEE, MIN_SHARES, DEPOSIT, CAPITAL, CAP_SHARE = 2000.0, 10, 0.5, 1e8, 0.05
END = "2026-12-18"
NEW_TICK, NEW_LIMIT = "2023-01-25", "2023-06-26"


def tick(p, day, kospi):
    if day >= NEW_TICK:
        table = [(2000, 1), (5000, 5), (20000, 10), (50000, 50), (200000, 100), (500000, 500), (np.inf, 1000)]
    elif kospi:
        table = [(1000, 1), (5000, 5), (10000, 10), (50000, 50), (100000, 100), (500000, 500), (np.inf, 1000)]
    else:
        table = [(1000, 1), (5000, 5), (10000, 10), (50000, 50), (np.inf, 100)]
    return next(t for u, t in table if p < u)


def on_tick(p, day, kospi):
    t = tick(p, day, kospi)
    return abs(p / t - round(p / t)) < 0.02


def limits(day, offer, which="close"):
    """상장일 가격제한. 2023-06-26 이전: 시초가 90~200%, 장중 그 ±30%. 이후: 60~400%."""
    lo, hi = (0.6, 4.0) if day >= NEW_LIMIT else (0.9, 2.0) if which == "open" else (0.63, 2.6)
    return offer * lo * 0.995, offer * hi * 1.005


BREAK = (0.685, 1.32)            # 일일 가격제한 ±30% 밖의 종가 비율


def basis(f, events, day):
    """상장일 값을 원 체결가로 되돌리는 계수와, 상장 뒤 10세션 안의 설명 안 되는 단절 여부.

    Yahoo는 일부 무상증자에서 권리락 며칠 전부터만 수정가를 준다. 그런 단절이 이벤트 앞 15세션 안에 있고 크기가 1/계수와 맞으면
    단절 이전 값은 이미 원 체결가이므로 그 계수를 곱하지 않는다.
    """
    g = f["close"][f.index >= day]
    x = (g / g.shift()).iloc[1:]
    jumps = x[(x < BREAK[0]) | (x > BREAK[1])]
    fac, explained = 1.0, set()
    for e, v in events.items():
        if e <= day:
            continue
        i = f.index.searchsorted(e)
        near = jumps[(jumps.index >= f.index[max(0, i - 15)]) & (jumps.index <= f.index[min(len(f) - 1, i + 2)])]
        hit = [d for d, b in near.items() if abs(np.log(b) + np.log(v)) < 0.35]
        if hit:
            explained.add(hit[0])
        else:
            fac *= v
    early = [d for d in jumps.index if d not in explained and d <= g.index[min(10, len(g) - 1)]]
    return fac, bool(early), jumps.index


def first_day(facts, ydir, krx):
    """상장일 시가·종가 판정. 상태: OK / LEDGER / LAG(첫 행이 상장일 뒤) / OFFTICK(수정가) / OUT_OF_LIMIT / BREAK / NONE."""
    out = []
    idx = {m: D.yahoo(Path(ydir) / f)[0]["close"] for m, f in (("KOSPI", "^KS11.json"), ("KOSDAQ", "^KQ11.json"))}
    for r in facts:
        rec = dict(corp_code=r["corp_code"], state="NONE", transfer=0, open=np.nan, close=np.nan, lag_open=np.nan, lag_days=np.nan,
                   bhar126=np.nan, ret126=np.nan)
        day, code, kospi, offer = r["list_date"], r["stock_code"], r["market"] == "KOSPI", float(r["offer_price"])
        path = Path(ydir) / f"{code}{'.KS' if kospi else '.KQ'}.json"
        k = krx.get(code)
        y = D.yahoo(path) if code and path.exists() else None
        if y is not None and day:
            f, _, sp = y
            L = pd.Timestamp(day)
            rec["transfer"] = int(f.index[0] < L - pd.Timedelta(days=30))
            fac, early, jumps = basis(f, sp, L)
            if L in f.index and np.isfinite(f.loc[L, "open"]):
                o, c = f.loc[L, "open"] * fac, f.loc[L, "close"] * fac
                (lo, hi), (cl, ch) = limits(day, offer, "open"), limits(day, offer)
                rec.update(open=o, close=c, state="OK" if on_tick(round(o, 2), day, kospi) and on_tick(round(c, 2), day, kospi) else "OFFTICK")
                if early:
                    rec["state"] = "BREAK"
                elif not (lo <= o <= hi and cl <= c <= ch):
                    rec["state"] = "OUT_OF_LIMIT"
            later = f.index[f.index >= L]
            if len(later) and rec["state"] == "NONE" and (later[0] - L).days <= 10 and np.isfinite(f.loc[later[0], "open"]):
                e = later[0]                                    # 상장일 행이 없을 때만 쓰는 첫 Yahoo 시가. 그날까지의 가격제한으로 거른다
                n = int(np.busday_count(L.date(), e.date()))
                (_, hi), (lo, _) = limits(day, offer), limits(day, offer)
                o = f.loc[e, "open"] * fac
                rec.update(state="LAG", lag_days=(e - L).days)
                if not early and lo * 0.7 ** n <= o <= hi * 1.3 ** n:
                    rec["lag_open"] = o
            if len(later) and (later[0] - L).days <= 10:
                p0 = f.index.get_loc(later[0])
                if p0 + 126 < len(f) and not any(f.index[p0] < q <= f.index[p0 + 126] for q in jumps):
                    a, b = f.index[p0], f.index[p0 + 126]
                    ix = idx[r["market"]]
                    rec["ret126"] = f["close"].iloc[p0 + 126] / f["close"].iloc[p0] - 1
                    rec["bhar126"] = rec["ret126"] - (ix.asof(b) / ix.asof(a) - 1)
        if k is not None and day and str(k.index[0].date()) == day and k["open"].iloc[0] > 0:
            rec.update(state="LEDGER", open=float(k["open"].iloc[0]), close=float(k["close"].iloc[0]))
        out.append(rec)
    return pd.DataFrame(out)


def krx_opens(pickle_path):
    p = pd.read_pickle(pickle_path)
    p["date"] = pd.to_datetime(p["date"])
    p["code"] = p["ticker"].str[:6]
    return {c: g.set_index("date").sort_index()[["open", "close"]].astype(float) for c, g in p.groupby("code")}


def table(facts_csv, prices):
    with open(facts_csv, encoding="utf-8") as f:
        t = pd.DataFrame(list(csv.DictReader(f)))
    for c in "offer_price al_q sub_n sub_q eq_q pr_q band_lo band_hi".split():
        t[c] = pd.to_numeric(t[c], errors="coerce")
    t["spac"] = t["spac"].astype(int)
    t = t.merge(prices, on="corp_code", how="left")
    ok = t["state"].isin(["OK", "LEDGER"])
    t["measured"] = ok
    t["exit_open"] = t["open"].where(ok)
    t["exit_close"] = t["close"].where(ok)
    t["exit_lag"] = t["exit_open"].fillna(t["lag_open"]).fillna(t["open"].where(t["state"] == "OFFTICK"))
    t["year"] = t["sub_start"].str[:4].astype(int)
    t["cluster"] = t["sub_start"].str[:7]
    t["eq_shares"] = np.minimum(MIN_SHARES, t["eq_q"] / t["sub_n"])
    return t


def net_per_share(t, col, haircut=0.0):
    day = t["list_date"].where(t["list_date"] != "", t["sub_start"])
    cost = np.array([(SELL_BPS + sell_tax_bps(d)) / 1e4 for d in day])
    return t[col] * (1 - haircut) * (1 - cost) - t["offer_price"]


def equal_pnl(t, col="exit_open", fee=FEE, haircut=0.0, cap=MIN_SHARES):
    q = np.minimum(cap, t["eq_q"] / t["sub_n"])
    return q * net_per_share(t, col, haircut) - fee


def years_span(end=END):
    return {y: 1.0 for y in range(2021, 2026)} | {2026: (pd.Timestamp(end) - pd.Timestamp("2025-12-31")).days / 365.0}


def annual_total(year, pnl, all_counts, idx=None):
    """연도별 (측정된 IPO 평균) × (그 해 전체 IPO 수)의 합 ÷ 연수."""
    if idx is not None:
        year, pnl = year[idx], pnl[idx]
    tot = 0.0
    for y, n in all_counts.items():
        v = pnl[(year == y)]
        v = v[np.isfinite(v)]
        tot += (v.mean() if len(v) else np.nan) * n
    return tot / sum(years_span().values())


def account(t, pnl, missing="mean"):
    """missing='mean': 미측정 IPO는 그 해 측정 평균, 'zero': 손익 0, 'asis': 넘겨받은 값만."""
    counts = t["year"].value_counts().to_dict()
    p = pnl.to_numpy(float).copy()
    if missing == "zero":
        p[~np.isfinite(p)] = 0.0
    y, cl = t["year"].to_numpy(), t["cluster"].to_numpy()
    f = lambda idx=None: annual_total(y, p, counts, idx)
    d = ST.cluster_bootstrap(p, cl, f, strata=y, draws=4000)
    by = {int(k): float(np.nanmean(p[y == k]) * n) for k, n in sorted(counts.items())}
    return {"annualKrw": float(f()), "ciPrimaryKrw": ST.interval(d, ST.ALPHA), "ci95Krw": ST.interval(d, 0.05), "byYearKrw": by,
            "ipoCount": int(len(t)), "measured": int(np.isfinite(pnl).sum())}


def policy_rate(path):
    ev = json.loads(Path(path).read_text())["events"]
    s = pd.Series({pd.Timestamp(e["date"]): float(e["annualRatePct"]) for e in ev}).sort_index()
    return lambda day: float(s.asof(pd.Timestamp(day))) / 100


def proportional(t, rate, capital=CAPITAL, only_top=True, col="exit_open", cap_share=CAP_SHARE):
    """청약 마지막 날 남은 현금을 그날 마감하는 공모주에 똑같이 나눠 넣는다. 미측정 상장가는 손익 0에 비용만 차감."""
    u = t[(t["sub_q"] > 0) & (t["pay_date"] != "")].copy()
    if only_top:
        u = u[u["band_state"].isin(["TOP", "ABOVE"])]
    nps = net_per_share(u, col)
    u = u.assign(nps=nps.to_numpy()).sort_values(["sub_end", "corp_code"])
    locks, rows = [], []
    for day, g in u.groupby("sub_end"):
        locks = [(e, c) for e, c in locks if e > day]
        free = capital - sum(c for _, c in locks)
        for i, r in g.iterrows():
            cash = max(0.0, free / len(g))
            q = min(cash / (DEPOSIT * r.offer_price), cap_share * r.al_q) // 10 * 10
            if q < MIN_SHARES:
                rows.append((i, 0, 0.0, 0.0, 0.0))
                continue
            dep = q * DEPOSIT * r.offer_price
            got = min(q, min(q, r.eq_q / r.sub_n) + r.pr_q * q / r.sub_q, cash / r.offer_price)
            days = max(0, (pd.Timestamp(r.pay_date) - pd.Timestamp(day)).days)
            held = max(0, (pd.Timestamp(r.list_date) - pd.Timestamp(r.pay_date)).days) if r.list_date else 7
            carry = rate(day) * (dep * days + got * r.offer_price * held) / 365
            gain = got * r.nps if np.isfinite(r.nps) else 0.0
            locks.append((r.pay_date, max(dep, got * r.offer_price)))
            rows.append((i, q, got, gain - FEE - carry, dep))
    p = pd.DataFrame(rows, columns="i request got pnl deposit".split()).set_index("i")
    return u.join(p)


def proportional_summary(u, capital, years):
    y, cl, p = u["year"].to_numpy(), u["cluster"].to_numpy(), u["pnl"].to_numpy(float)
    span = sum(years.values())
    f = lambda idx=slice(None): p[idx].sum() / span / capital * 100
    d = ST.cluster_bootstrap(p, cl, f, strata=y, draws=4000)
    return {"annualExcessPctOfCapital": float(f()), "ciPrimaryPct": ST.interval(d, ST.ALPHA), "ci95Pct": ST.interval(d, 0.05),
            "byYearPct": {int(k): float(p[y == k].sum() / capital * 100) for k in np.unique(y)}, "ipoCount": int(len(u)),
            "priced": int(np.isfinite(u["nps"]).sum()), "worstIpoKrw": float(p.min()),
            "medianDepositKrw": float(u["deposit"].median()), "meanGotKrw": float((u["got"] * u["offer_price"]).mean())}


def group_diff(t, value, flag):
    v, g, cl = t[value].to_numpy(float), t[flag].to_numpy(bool), t["cluster"].to_numpy()
    ok = np.isfinite(v)
    v, g, cl = v[ok], g[ok], cl[ok]

    def f(idx=slice(None)):
        a, b = v[idx][g[idx]], v[idx][~g[idx]]
        return a.mean() - b.mean() if len(a) and len(b) else np.nan

    d = ST.cluster_bootstrap(v, cl, f, draws=4000)
    return {"nTrue": int(g.sum()), "nFalse": int((~g).sum()), "meanTrue": float(v[g].mean()), "meanFalse": float(v[~g].mean()),
            "lossShareTrue": float((v[g] < 0).mean()), "lossShareFalse": float((v[~g] < 0).mean()), "diff": float(f()), "ci95": ST.interval(d, 0.05)}


def describe(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    return {"n": int(len(x)), "mean": float(x.mean()), "median": float(np.median(x)), "p10": float(np.quantile(x, .1)),
            "p90": float(np.quantile(x, .9)), "lossShare": float((x < 0).mean())} if len(x) else {"n": 0}


def run(facts_csv, ydir, krx_pickle, rates):
    with open(facts_csv, encoding="utf-8") as f:
        facts = list(csv.DictReader(f))
    prices = first_day(facts, ydir, krx_opens(krx_pickle))
    t = table(facts_csv, prices)
    t["open_ret"] = t["exit_open"] / t["offer_price"] - 1
    t["close_ret"] = t["exit_close"] / t["offer_price"] - 1
    listed = t["list_date"].where(t["list_date"] != "", t["sub_start"]) <= END
    main = t[(t["regime"] == "EQUAL") & (t["spac"] == 0) & (t["sub_start"] >= "2021-01-01") & listed].copy()
    spac = t[(t["regime"] == "EQUAL") & (t["spac"] == 1) & (t["sub_start"] >= "2021-01-01") & listed].copy()
    old = t[(t["regime"] != "EQUAL") & (t["spac"] == 0) & (t["sub_start"] < "2021-01-01")].copy()
    pnl = equal_pnl(main)
    main["equal_pnl"] = pnl
    res = {"coverage": {n: g["state"].value_counts().to_dict() for n, g in (("main", main), ("spac", spac), ("old2015_2020", old))},
           "coverageByYear": {int(k): v for k, v in main.groupby("year")["measured"].mean().round(4).to_dict().items()}}
    top10 = pnl.nlargest(10).index
    eq = {"primary": account(main, pnl), "missing_lagged_first_yahoo_open": account(main, equal_pnl(main, "exit_lag")),
          "missing_zero": account(main, pnl, "zero"), "exclude_top10_ipos_as_zero": account(main, pnl.where(~pnl.index.isin(top10), 0.0)),
          "stress_open_minus5pct_fee5000": account(main, equal_pnl(main, fee=5000.0, haircut=0.05)),
          "exit_at_close": account(main, equal_pnl(main, "exit_close")), "request_cap_50_shares": account(main, equal_pnl(main, cap=50)),
          "band_top_or_above_only": account(main, pnl.where(main["band_state"] != "BELOW", 0.0)),
          "exclude_konex_transfers": account(main[main["transfer"] == 0], pnl[main["transfer"] == 0])}
    res["A1_equal_account"] = eq
    res["A1_per_ipo"] = {"pnlKrw": describe(pnl), "shares": describe(main["eq_shares"]), "openReturn": describe(main["open_ret"]),
                         "closeReturn": describe(main["close_ret"]),
                         "allocationWeightedOpenReturn": float((main["eq_shares"] * main["offer_price"] * main["open_ret"])[main["measured"]].sum()
                                                               / (main["eq_shares"] * main["offer_price"])[main["measured"]].sum()),
                         "openReturnByYear": {int(k): describe(v) for k, v in main.groupby("year")["open_ret"]}}
    rate = policy_rate(rates)
    span = years_span()
    pa = proportional(main, rate)
    res["A2_proportional_1e8"] = {"primary_band_top": proportional_summary(pa, CAPITAL, span),
                                  "all_ipos": proportional_summary(proportional(main, rate, only_top=False), CAPITAL, span),
                                  "exit_at_close": proportional_summary(proportional(main, rate, col="exit_close"), CAPITAL, span),
                                  "missing_lagged": proportional_summary(proportional(main, rate, col="exit_lag"), CAPITAL, span),
                                  "capital_3e7": proportional_summary(proportional(main, rate, capital=3e7), 3e7, span),
                                  "old_regime_2015_2020_all": proportional_summary(proportional(old[old["sub_start"] >= "2015-01-01"], rate, only_top=False),
                                                                                   CAPITAL, {y: 1.0 for y in range(2015, 2021)})}
    b = main[main["band_state"] != ""].assign(top=lambda x: x["band_state"] != "BELOW")
    res["A3_band_filter"] = {"openReturn": group_diff(b, "open_ret", "top"), "equalPnlKrw": group_diff(b, "equal_pnl", "top")}
    res["A4_hold_126_after_listing"] = {}
    for n, g in (("main", main), ("old2015_2020", old)):
        x = g[np.isfinite(g["bhar126"])]
        d = ST.cluster_bootstrap(x["bhar126"].to_numpy(), x["cluster"].to_numpy(), lambda i, v=x["bhar126"].to_numpy(): v[i].mean(), draws=4000)
        res["A4_hold_126_after_listing"][n] = dict(describe(x["bhar126"]), ci95=ST.interval(d, 0.05))
    res["SPAC"] = {"openReturn": describe(spac["open_ret"]), "closeReturn": describe(spac["close_ret"]),
                   "pnlKrw": describe(equal_pnl(spac)), "openReturnByYear": {int(k): describe(v) for k, v in spac.groupby("year")["open_ret"]}}
    res["old_regime_open_return"] = {int(k): describe(v) for k, v in old.groupby("year")["open_ret"]}
    keep = ("corp_code corp stock_code market spac regime year sub_start sub_end pay_date list_date offer_price al_q sub_n sub_q eq_q pr_q band_state state transfer "
            "open close lag_open lag_days open_ret close_ret eq_shares ret126 bhar126").split()
    tab = t[keep].copy()
    tab["equal_pnl"] = pnl.reindex(tab.index)
    tab = tab.join(pa[["request", "got", "pnl", "deposit"]].add_prefix("prop_"))
    return res, {"ipo_outcomes.csv": tab}
