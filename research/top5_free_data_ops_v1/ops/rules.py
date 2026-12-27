"""교정 E 규칙. 전체 1,000종목 백분위 -> 업종·시총 거르기 -> 발행사 연결 -> 유효 신호 8개 이상 -> 평균 점수 순위.

연결 발행사의 주식 수 신호는 다른 신호와 같은 -0.5~0.5 척도로 넣는다(기존 코드는 0~1로 넣어 가산점이 생겼다).
성과를 보고 정한 값은 없다. 신호·부호·문턱을 여기서 바꾸면 새 버전으로 기록해야 한다.
"""
import numpy as np
import pandas as pd

RULE_VERSION = "corrected-E-scalefix-1"
FS = ("GP RoE OperProfRD CashProd AssetGrowth Accruals ShareIss1Y NetEquityFinance BM CF "
      "RevenueSurprise EarningsSurprise DelCOA").split()
MIN_SIGNALS = 8
UNIVERSE = 1000


def percentiles(raw, sign):
    r = raw[FS].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
    return pd.DataFrame({f: (r[f] * sign[f]).rank(pct=True) - .5 for f in FS}), r


def rank(raw, sign, sector, mcap, cut, issuer):
    """raw: 종목별 원시 신호. issuer: 종목 -> 발행사 번호. 반환: 순위표, 전체 진단표"""
    z, r = percentiles(raw, sign)
    cand = (sector.reindex(z.index) == "BusEq") & (mcap.reindex(z.index) >= cut)
    dropped = {}
    iss = issuer.reindex(z.index).dropna()
    for _, group in iss[iss.duplicated(keep=False)].groupby(iss):
        ids = [t for t in group.index if sector.get(t) == "BusEq"]
        if len(ids) < 2:
            continue
        base = max(ids, key=lambda t: (z.loc[t].notna().sum(), mcap.get(t, 0) if mcap.get(t) == mcap.get(t) else 0))
        row, w, v = z.loc[base].copy(), mcap.reindex(ids), r.loc[ids, "ShareIss1Y"]
        if w.notna().all() and v.notna().all():
            ref = r["ShareIss1Y"].dropna()
            row["ShareIss1Y"] = (ref * sign["ShareIss1Y"] < (w * v).sum() / w.sum() * sign["ShareIss1Y"]).mean() - .5
        for t in ids:
            z.loc[t] = row
        keep = w.fillna(0).idxmax()
        dropped.update({t: keep for t in ids if t != keep})
    n, score = z.notna().sum(axis=1), z.mean(axis=1)
    ok = cand & (n >= MIN_SIGNALS) & score.notna() & ~z.index.isin(list(dropped))
    top = score[ok].sort_values(ascending=False, kind="stable")
    info = pd.DataFrame({"score": score * 100 + 50, "signals": n, "sector": sector.reindex(z.index),
                         "mcap": mcap.reindex(z.index), "rank": pd.Series(range(1, len(top) + 1), top.index)})
    info["excluded"] = pd.Series([";".join(([f"ISSUER_LINKED_TO_{dropped[t]}"] if t in dropped else [])
                                 + (["MCAP_BELOW_CUT_OR_MISSING"] if not mcap.get(t, np.nan) >= cut else [])
                                 + (["FEWER_THAN_8_SIGNALS"] if n[t] < MIN_SIGNALS else []))
                        if sector.get(t) == "BusEq" else "NOT_BUSEQ" for t in z.index], z.index)
    return info.sort_values(["rank", "score"], ascending=[True, False]), z
