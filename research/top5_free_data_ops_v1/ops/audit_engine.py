"""명단 한 번분의 입력 점검표. 고치지 않고 세기만 한다. 사용: audit_engine.py --prices --facts --ranking --month --asof --out"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_month as R                          # noqa: E402
import signals as SG                           # noqa: E402
import site_payload                            # noqa: E402


def audit(prices, facts, ranking, month, asof):
    d = pd.read_csv(ranking, encoding="utf-8-sig").set_index("ticker"); top = d[d["rank"].notna()].sort_values("rank"); R.init(str(prices), str(facts), month, pd.Timestamp(asof)); unit, late = [], 0
    for t, r in d.iterrows():
        f = Path(facts) / f"{int(r.cik)}.pq" if r.cik == r.cik else None
        if f is None or not f.exists():
            continue
        F = SG.Firm(str(facts), int(r.cik)).at(R.G["asof"]); late += int((F.fl.filed > R.G["asof"]).sum() + (F.bs.filed > R.G["asof"]).sum()); v = SG.shares(F, R.G["px"], t, month, None); g = R.unit_guard(v, R.G["px"].P(t, month), r.dv)
        if v == v and g != v:
            unit.append(dict(ticker=t, reported=float(v), used=float(g)))
    sp = pd.read_parquet(Path(prices) / "splits.parquet"); sp = sp[sp.t.isin(top.index[:30]) & (sp.d > pd.Timestamp(asof) - pd.Timedelta(days=730))]; many = d[d.issuer.notna() & d.issuer.duplicated(keep=False)]
    return dict(month=month, asOf=asof, universe=len(d), issuerIdMissing=d.index[d.issuer.isna()].tolist(), multiClassInUniverse=[g.index.tolist() for _, g in many.groupby("issuer")], linkedOut=d[d.excluded.fillna("").str.contains("LINKED")].excluded.to_dict(), duplicateIssuerInTop20=int(top.issuer.head(20).duplicated().sum()),
                signalsCount={str(k): int(v) for k, v in d.signals.value_counts().sort_index().items()}, factsFiledAfterAsOf=late, latestAnnualFiled=d.annual_filed.dropna().max(), latestQuarterFiled=d.qtr_filed.dropna().max(), shareUnitRepaired=unit, denominatorDiffers={k: int(v) for k, v in d.basis_kind.value_counts().items()},
                splitsInTop30Last2Years=[dict(ticker=r.t, date=str(r.d.date()), ratio=float(r.k)) for r in sp.itertuples()], candidates=len(top), candidatesNotTechBySic=int(sum(site_payload.is_tech(x) is False for x in top.sic)), top20NotTechBySic=[t for t in top.index[:20] if site_payload.is_tech(d.sic[t]) is False], nearMcapCutInTop20=top.index[:20][top.near_mcap_cut.head(20).astype(bool)].tolist(), mcapMissing=int(d.mcap.isna().sum()))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__)
    for k in ("prices", "facts", "ranking", "asof", "out"):
        a.add_argument(f"--{k}", required=True)
    a.add_argument("--month", type=int, required=True); a = a.parse_args(argv); r = audit(a.prices, a.facts, a.ranking, a.month, a.asof); Path(a.out).write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"); print(json.dumps(r, ensure_ascii=False)); return 0


if __name__ == "__main__":
    sys.exit(main())
