"""원전 복제 시총과 회사 전체 시총의 차이를 표로 낸다. 명단을 고르지 않고 두 결과를 나란히 보여줄 뿐이다."""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

CAP = ("CashProd", "BM", "CF")
BOUNDARY = 30


def tables(d):
    """d: ranking_YYYYMM.csv. 반환 (분모가 다른 종목표, 순위 비교표, 구성 변화)"""
    d = d.copy()
    for f in CAP:      # 높을수록 좋은 방향으로 맞춘 업종 안 백분위. 순위 점수에는 쓰지 않는 참고값이다
        up = -1 if f == "CashProd" else 1
        for k in ("raw_", "co_raw_"):
            d[k.replace("raw_", "sector_pct_") + f] = (d[k + f] * up).groupby(d.sector).rank(pct=True) * 100
    x = d[d.basis_kind.notna()].copy(); x["used_share_pct"] = x.shares_replica / x.shares_company * 100
    cols = ["name", "sector", "basis_kind", "used_share_pct", "shares_replica", "shares_company", "shares_company_asof", "score", "rank", "co_score", "co_rank"] + [f"{p}{f}" for f in CAP for p in ("raw_", "co_raw_", "pct_", "co_pct_", "sector_pct_", "co_sector_pct_")]
    b = d[(d["rank"] <= BOUNDARY) | (d.co_rank <= BOUNDARY)].sort_values("rank")[["name", "score", "rank", "co_score", "co_rank", "signals", "co_signals", "near_mcap_cut", "basis_kind"]]
    a, c = d[d["rank"].notna()].sort_values("rank").index, d[d.co_rank.notna()].sort_values("co_rank").index; S = {}
    for n in (5, 10, 20):
        S[f"top{n}"] = dict(replica=a[:n].tolist(), company=c[:n].tolist(), out=[t for t in a[:n] if t not in c[:n]], into=[t for t in c[:n] if t not in a[:n]])
    g = lambda ids, k, i: (ids[i], round(float(d.loc[ids[i], k]), 2)); S["boundary5to6"] = dict(replica=[g(a, "score", 4), g(a, "score", 5)], company=[g(c, "co_score", 4), g(c, "co_score", 5)])
    return x.sort_values("used_share_pct")[cols].round(4), b.round(3), S


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--ranking", required=True); a.add_argument("--out", required=True); a = a.parse_args(argv); o = Path(a.out); o.mkdir(parents=True, exist_ok=True)
    x, b, S = tables(pd.read_csv(a.ranking, encoding="utf-8-sig").set_index("ticker")); x.to_csv(o / "denominator-names.csv", encoding="utf-8-sig"); b.to_csv(o / "denominator-ranks.csv", encoding="utf-8-sig"); (o / "denominator-summary.json").write_text(json.dumps(S, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"); print(json.dumps(S, ensure_ascii=False)); return 0


if __name__ == "__main__":
    sys.exit(main())
