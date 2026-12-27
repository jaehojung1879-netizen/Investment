"""한 달치 Top 5/10/20을 무료 자료만으로 만든다.

시점 규칙: 공시일 <= asof, 거래대금은 두 달 전, 연간 결산은 여섯 달 전, 분기 결산은 세 달 전까지.

시가총액 분모는 두 가지로 계산해 나란히 남긴다.
- REPLICA: 원전 복제. 외국기업은 2025-10 미국 상장분 주식 수를 고정하고, 상장되지 않은 의결권 주식은 뺀다. 고정 규칙의 명단은 이것이다.
- COMPANY: 재무제표와 같은 범위인 회사 전체 유통주식 수(자기주식 제외). CashProd·BM·CF 세 신호만 달라진다.
  유니버스와 시총 기준선은 두 경로가 같다. 비교용이며 규칙을 바꾸지 않는다.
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


CAP = ("CashProd", "BM", "CF")           # 시가총액이 들어가는 신호


def company_shares(F, px, t, ym, asof):
    """회사 전체 유통주식 수와 그 기준일. 분기 주식 수를 내지 않는 20-F 신고사는 18개월 안의 가장 최근 신고값을 쓴다"""
    v = SG.shares(F, px, t, ym, None)
    if v == v:
        return v, None
    lim = SG.eom(ym); q = F.bs[F.bs.tag.isin(["EntityCommonStockSharesOutstanding", "CommonStockSharesOutstanding"]) & (F.bs.end <= lim) & (F.bs.end > lim - pd.Timedelta(days=550)) & (F.bs.val > 0)]
    if q.empty:
        q = F.fl[(F.fl.tag == "WeightedAverageNumberOfSharesOutstandingBasic") & (F.fl.end <= lim) & (F.fl.end > lim - pd.Timedelta(days=550)) & (F.fl.val > 0)]
    if q.empty:
        return np.nan, None
    r = q[q.end == q.end.max()].sort_values("filed").iloc[0]; return r.val * px.adj(t, r.end), r.end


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
        s = SG.one(F, px, t, m, G["asof"], me, {}, sic if sic == sic else None); fixed = G["anchor"].get(t, np.nan)
        if (foreign and fixed == fixed) or ratio.get("issuer_ratio", 1.) != 1:
            seen = {}

            def me_company(ym):
                if ym not in seen:
                    seen[ym] = company_shares(F, px, t, ym, G["asof"])
                n = SG.unitfix(seen[ym][0], now if now == now else fixed); return (n if n == n else memo.get(ym, np.nan) / px.P(t, ym)) * px.P(t, ym)
            x = SG.one(F, px, t, m, G["asof"], me_company, {}, sic if sic == sic else None); me_company(m); n, d = SG.unitfix(seen[m][0], now if now == now else fixed), seen[m][1]
            s.update({"co_" + f: x[f] for f in CAP}, basis_kind="FOREIGN_REGISTERED_SHARES" if foreign else "UNLISTED_CLASS", shares_replica=me(m) / px.P(t, m), shares_company=n, shares_company_asof=d)
        s.update(o, mcap=me(m) * (1 if foreign else ratio.get("listed_ratio", 1.) / ratio.get("issuer_ratio", 1.)), price=px.P(t, m)); return s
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


def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def manifest(price_dir, fact_dir, ciks, sector_file, umap=None):
    """이 명단에 들어간 입력의 식별값. 재무는 유니버스 기업 파일만 모아 한 값으로 줄인다"""
    h = hashlib.sha256(); n = 0
    for c in sorted({int(c) for c in ciks if c == c}):
        f = Path(fact_dir) / f"{c}.pq"
        if f.exists():
            h.update(f"{c}:{sha(f)}\n".encode()); n += 1
    o = {f"prices/{f}": sha(Path(price_dir) / f) for f in ("px.parquet", "splits.parquet", "quotes.parquet") if (Path(price_dir) / f).exists()}
    o.update({"facts": h.hexdigest(), "factsFiles": n, "sector": sha(sector_file), "universeMap": sha(umap or HERE / "data/universe_map.csv")}, **{k: sha(HERE / "data" / k) for k in ("anchor.json", "foreign_shares.csv", "listed_ratio.csv")})
    c = Path(price_dir) / "collected.json"; o["pricesCollectedAt"] = json.loads(c.read_text(encoding="utf-8"))["collectedAt"] if c.exists() else None; return o


def entry(t, r, quotes):
    """명단 한 줄. 점수는 50 + 기여도 합이다"""
    d = lambda v: None if v is None or v != v else str(pd.Timestamp(v).date()); P = {f: r["pct_" + f] for f in rules.FS if r["pct_" + f] == r["pct_" + f]}; q = quotes.loc[t] if quotes is not None and t in quotes.index else None; num = lambda v, k=2: None if v is None or v != v else round(float(v), k)
    return dict(ticker=t, score=round(r.score, 2), signals=int(r.signals), nearMcapCut=bool(r.near_mcap_cut), name=r["name"] if r["name"] == r["name"] else None, issuer=r.issuer, sic=None if r.sic != r.sic else str(r.sic), price=num(r.price, 4), priceDate=None if q is None else d(q.lastTrade), mcapBn=num(r.mcap / 1e9),
                fiscalYearEnd=d(r.fye), annualFiled=d(r.annual_filed), annualAccession=r.annual_accn if r.annual_accn == r.annual_accn else None, quarterEnd=d(r.qtr_end), quarterFiled=d(r.qtr_filed), percentiles={f: round(v, 1) for f, v in P.items()}, contributions={f: round((v - 50) / len(P), 2) for f, v in P.items()},
                shareBasisConflict=None if r.basis_kind != r.basis_kind or r.basis_kind is None else dict(kind=r.basis_kind, usedShares=num(r.shares_replica, 0), companyShares=num(r.shares_company, 0), companySharesAsOf=d(r.shares_company_asof)), companyBasis=dict(score=num(r.co_score), rank=None if r.co_rank != r.co_rank else int(r.co_rank)))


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
    X2 = X.copy()
    for f in CAP:      # 분모가 다른 종목만 세 신호를 바꾸고 백분위는 1,000종목 전체에서 다시 매긴다
        if "co_" + f in X2:
            X2[f] = X2["co_" + f].where(X2.basis_kind.notna(), X2[f])
    alt, z2 = rules.rank(X2, anchor["sign"], sec, X.mcap, cut, iss)
    for k in ("basis_kind", "shares_replica", "shares_company", "shares_company_asof"):
        X[k] = X[k] if k in X else np.nan
    info["near_mcap_cut"] = (info.mcap / cut - 1).abs() < .10; info = info.join(X[["price", "fye", "annual_filed", "annual_accn", "qtr_end", "qtr_filed", "basis_kind", "shares_replica", "shares_company", "shares_company_asof"] + (["error"] if "error" in X else [])]).join(z.add_prefix("pct_") * 100 + 50)
    info = info.join(X[rules.FS].add_prefix("raw_")).join(alt[["score", "signals", "rank"]].add_prefix("co_")).join((z2[list(CAP)] * 100 + 50).add_prefix("co_pct_")).join(X2[list(CAP)].add_prefix("co_raw_")).join(u[["cik", "sic", "name", "dv"]]); info["issuer"] = info.cik.map(lambda c: f"CIK{int(c):010d}" if c == c else None); cov = dict(universe=len(X), withFacts=int((info.signals > 0).sum()), eightSignals=int((info.signals >= 8).sum()), unmappedHighVolume=u.attrs["unmapped"][:50])
    return info, dict(ruleVersion=rules.RULE_VERSION, signalMonth=month, asOf=str(asof.date()), lastPrice=str(last), mcapCutBn=round(cut / 1e9, 3), coverage=cov)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--prices", required=True); a.add_argument("--facts", required=True); a.add_argument("--month", type=int, required=True); a.add_argument("--asof", required=True); a.add_argument("--out", required=True)
    a.add_argument("--sector", default=str(HERE / "data/sector_2026.csv")); a.add_argument("--map"); a.add_argument("--min-coverage", type=float, default=.90); a = a.parse_args(argv)
    if str(a.month // 100) not in Path(a.sector).name:
        raise SystemExit(f"{a.month // 100}년 선정에는 그 해 업종 분류 파일이 필요하다(sector.py)")
    info, meta = build(a.prices, a.facts, a.month, a.asof, a.sector, umap=a.map); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    share = meta["coverage"]["eightSignals"] / meta["coverage"]["universe"]; meta["status"] = "APPROXIMATE" if share >= a.min_coverage else "BLOCKED_LOW_COVERAGE"; meta["shareBasis"] = "REPLICA"
    info.to_csv(out / f"ranking_{a.month}.csv", encoding="utf-8-sig"); top = info[info["rank"].notna()].sort_values("rank"); alt = info[info.co_rank.notna()].sort_values("co_rank")
    code = hashlib.sha256(b"".join((HERE / f).read_bytes() for f in ("signals.py", "rules.py", "run_month.py"))).hexdigest(); meta["codeSha256"] = code; meta["inputs"] = manifest(a.prices, a.facts, info.cik, a.sector, a.map)
    f = Path(a.prices) / "quotes.parquet"; Q = pd.read_parquet(f).set_index("t") if f.exists() else None; blocked = meta["status"].startswith("BLOCKED"); rows = [entry(t, r, Q) for t, r in top.head(20).iterrows()]
    if Q is not None:      # 월말 하루라도 거래가 없던 종목 수. 유니버스 안에서 센다
        x = Q.lastTrade.reindex(info.index); meta["coverage"]["staleOrMissingPrice"] = int((x.isna() | (x.dt.strftime("%Y-%m-%d") < a.asof)).sum()); meta["lastPrice"] = str(x.max())
    meta["lists"] = {} if blocked else {f"top{n}": rows[:n] for n in (5, 10, 20)}; meta["nextInLine"] = [] if blocked else [entry(t, r, Q) for t, r in top.iloc[20:25].iterrows()]
    meta["companyBasisLists"] = {} if blocked else {f"top{n}": alt.index[:n].tolist() for n in (5, 10, 20)}
    (out / f"list_{a.month}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8"); print(json.dumps({k: v for k, v in meta.items() if k not in ("lists", "inputs", "nextInLine")}, ensure_ascii=False)); print("Top20", [x["ticker"] for x in meta["lists"].get("top20", [])]); return 0


if __name__ == "__main__":
    sys.exit(main())
