"""한 달치 Top 5/10/20을 무료 자료만으로 만든다.

시점 규칙: 공시일 <= asof, 거래대금은 두 달 전, 연간 결산은 여섯 달 전, 분기 결산은 세 달 전까지.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import warnings
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rules                                   # noqa: E402
import signals as SG                           # noqa: E402

NOT_COMMON = (r"depositar|\bADS\b|\bADR\b|closed.end|acquisition corp|REIT\b|partners,? l\.?p|limited par|"
              r"beneficial interest|\bfund\b")
G = {}


def init(price_dir, fact_dir, month, asof):
    G.update(px=SG.Px(price_dir), facts=fact_dir, month=month, asof=asof,
             anchor=pd.read_csv(HERE / "data/foreign_shares.csv").set_index("ticker").shares.to_dict(),
             listed=pd.read_csv(HERE / "data/listed_ratio.csv").set_index("ticker").T.to_dict())


def unit_guard(shares, price, dollar_volume):
    """천·백만 단위로 신고된 주식 수를 바로잡는다. 한 달 거래대금이 시총의 20배를 넘거나 시총이 20조 달러를 넘으면 단위 오류로 본다"""
    if not (shares > 0 and price > 0 and dollar_volume > 0):
        return shares
    while dollar_volume / (shares * price) > 20:
        shares *= 1e3
    while shares * price > 2e13:
        shares /= 1e3
    return shares


def one(row):
    t, cik, sic, foreign, dv = row; o = {"ticker": t}
    if cik != cik or not os.path.exists(f"{G['facts']}/{int(cik)}.pq"):
        return {**o, "error": "NO_FACTS"}
    px, m = G["px"], G["month"]
    try:
        F = SG.Firm(G["facts"], int(cik)).at(G["asof"]); memo = {}
        now = unit_guard(SG.shares(F, px, t, m, None), px.P(t, m), dv); ratio = G["listed"].get(t, {})

        def me(ym):
            if ym not in memo:
                # 외국기업은 원전과 같이 미국 상장분 주식 수(2025-10)를 전 기간에 쓴다. 회사 전체 주식 수를 쓰면 BM이 달라진다
                fixed = G["anchor"].get(t, np.nan); n = fixed if foreign and fixed == fixed else SG.unitfix(SG.shares(F, px, t, ym, None), now)
                # 신호에는 원전과 같이 발행사의 상장 클래스 합산 시총을 쓴다. 상장되지 않은 의결권 주식은 뺀다(2025-10 비율 고정)
                n *= 1 if foreign else ratio.get("issuer_ratio", 1.)
                memo[ym] = (n if n == n else fixed) * px.P(t, ym)
            return memo[ym]
        s = SG.one(F, px, t, m, G["asof"], me, {}, sic if sic == sic else None); s.update(o, mcap=me(m) * (1 if foreign else ratio.get("listed_ratio", 1.) / ratio.get("issuer_ratio", 1.)), price=px.P(t, m)); return s
    except Exception as e:
        return {**o, "error": f"{type(e).__name__}: {e}"[:120]}


def universe(px, umap, month):
    """두 달 전 거래대금 상위 1,000 보통주. ETF·리츠·ADR은 순위에 넣지 않는다.

    598개월 원장으로 확인한 정의다: 보통주만 세면 교정 Top 5가 2010년 이후 98.4% 달에서 같고, ETF까지 세면 59.5%로 떨어진다.
    """
    d = px.sort_values("ts").drop_duplicates(["t", "ym"], keep="last"); v = SG.add(month, -2)
    q = d[d.ym == v].assign(dv=lambda x: x.c * x.v).set_index("t").dv; now = d[d.ym == month].set_index("t").c.dropna(); q = q[q.index.isin(now.index)].dropna()
    u = umap.drop_duplicates("ticker").set_index("ticker").reindex(q.index); odd = u.name.fillna("").astype(str).map(lambda s: bool(re.search(NOT_COMMON, s, re.I)))
    # 보통주로 확인된 종목, 또는 2024-12 이후 새로 상장한 보통주만. 목록에 없는 종목은 넣지 않고 따로 센다
    ok = (u.common_verified == 1) | ((u.first_trade.fillna("") >= "2024-12-01") & ~odd)
    out = u[ok].assign(dv=q[ok]).nlargest(rules.UNIVERSE, "dv")
    if len(out) < rules.UNIVERSE:
        raise SystemExit(f"유니버스 {len(out)}종목 — 가격 자료가 부족하다")
    out.attrs["unmapped"] = sorted(q.index[(q > out.dv.min()) & ~q.index.isin(umap.ticker)])
    return out


def roll_cut(anchor, px, mcap, month):
    """1,000위 시총 기준선: 기준일 값에 기준선 근처 종목들의 가격 변화율 중앙값을 곱한다"""
    a = int(anchor["asOf"][:4]) * 100 + int(anchor["asOf"][5:7]); c0 = anchor["mcapCutBn"] * 1e9
    if month == a:
        return c0
    d = px.sort_values("ts").drop_duplicates(["t", "ym"], keep="last").pivot(index="ym", columns="t", values="adj"); r = (d.loc[month] / d.loc[a]).reindex(mcap.index); base = mcap / r
    return c0 * float(r[(base > .5 * c0) & (base < 2 * c0)].median())


def build(price_dir, fact_dir, month, asof, sector_file, workers=4, umap=None):
    umap = pd.read_csv(umap or HERE / "data/universe_map.csv", dtype={"sic": str}); anchor = json.loads((HERE / "data/anchor.json").read_text()); px = pd.read_parquet(Path(price_dir) / "px.parquet"); asof = pd.Timestamp(asof)
    last = px[px.ts.dt.normalize() <= asof].ts.max(); u = universe(px[px.ts.dt.normalize() <= asof], umap, month)
    with Pool(workers, init, (str(price_dir), str(fact_dir), month, asof)) as p:
        X = pd.DataFrame(p.map(one, list(zip(u.index, u.cik, u.sic, u.foreign_convert, u.dv)), chunksize=10)).set_index("ticker")
    for f in rules.FS:
        X[f] = X[f] if f in X else np.nan
    X.loc[(u.gp_na == 1).reindex(X.index), "GP"] = np.nan; X.loc[(u.op_na == 1).reindex(X.index), "OperProfRD"] = np.nan
    fin = pd.to_numeric(u.sic, errors="coerce").between(6000, 6999).reindex(X.index); X.loc[fin, ["GP", "OperProfRD"]] = np.nan
    sec = pd.read_csv(sector_file).drop_duplicates("ticker").set_index("ticker").sector
    # 시총을 공시 주식 수로 못 구한 종목은 결측으로 두고 제외 사유에 남긴다
    cut = roll_cut(anchor, px, X.mcap, month); iss = u.cik.astype("float"); info, z = rules.rank(X, anchor["sign"], sec, X.mcap, cut, iss)
    info["near_mcap_cut"] = (info.mcap / cut - 1).abs() < .10; info = info.join(X[["price", "fye", "annual_filed", "annual_accn", "qtr_end", "qtr_filed"] + (["error"] if "error" in X else [])]).join(z.add_prefix("pct_") * 100 + 50); cov = dict(universe=len(X), withFacts=int((info.signals > 0).sum()), eightSignals=int((info.signals >= 8).sum()), unmappedHighVolume=u.attrs["unmapped"][:50])
    return info, dict(ruleVersion=rules.RULE_VERSION, signalMonth=month, asOf=str(asof.date()), lastPrice=str(last), mcapCutBn=round(cut / 1e9, 3), coverage=cov)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--prices", required=True); a.add_argument("--facts", required=True); a.add_argument("--month", type=int, required=True); a.add_argument("--asof", required=True); a.add_argument("--out", required=True)
    a.add_argument("--sector", default=str(HERE / "data/sector_2026.csv")); a.add_argument("--map"); a.add_argument("--min-coverage", type=float, default=.90); a = a.parse_args(argv)
    if str(a.month // 100) not in Path(a.sector).name:
        raise SystemExit(f"{a.month // 100}년 선정에는 그 해 업종 분류 파일이 필요하다(sector.py)")
    info, meta = build(a.prices, a.facts, a.month, a.asof, a.sector, umap=a.map); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    share = meta["coverage"]["eightSignals"] / meta["coverage"]["universe"]; meta["status"] = "APPROXIMATE" if share >= a.min_coverage else "BLOCKED_LOW_COVERAGE"
    info.to_csv(out / f"ranking_{a.month}.csv", encoding="utf-8-sig"); top = info[info["rank"].notna()].sort_values("rank")
    code = hashlib.sha256(b"".join((HERE / f).read_bytes() for f in ("signals.py", "rules.py", "run_month.py"))).hexdigest(); meta["codeSha256"] = code
    meta["lists"] = {} if meta["status"].startswith("BLOCKED") else {f"top{n}": [dict(ticker=t, score=round(r.score, 2), signals=int(r.signals), nearMcapCut=bool(r.near_mcap_cut)) for t, r in top.head(n).iterrows()] for n in (5, 10, 20)}
    (out / f"list_{a.month}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8"); print(json.dumps({k: v for k, v in meta.items() if k != "lists"}, ensure_ascii=False)); print("Top20", [x["ticker"] for x in meta["lists"].get("top20", [])]); return 0


if __name__ == "__main__":
    sys.exit(main())
