"""Outcome-free: K4 vs uncapped KOSPI200 proxy exposures per month (weights only, no returns read)."""
import json, sys
from collections import defaultdict
sys.path.insert(0, sys.argv[1])
import backtest_runner as R
BUILD = R.BUILD
p = R.RealKRProvider("origin/signal-history", "2016-01-01")
ind = BUILD.industry_map()
out = []
for m in p.months:
    if m[:7] < (sys.argv[3] if len(sys.argv) > 3 else "2016-04") or m[:7] > (sys.argv[4] if len(sys.argv) > 4 else "9999"):
        continue
    ch = p.chars(m)
    k4, legs, bps, consts = BUILD.jkp_k4(ch)
    px = BUILD.kospi200_proxy(ch)
    pool = ch[ch.common].sort_values("marketCap", ascending=False).head(200)
    cap = consts["capKrw"]
    capped = pool.marketCap.clip(upper=cap)
    pxc = (capped / capped.sum()); pxc.index = pool.ticker.values; pxc = pxc.to_dict()
    def iw(w):
        d = defaultdict(float)
        for t, x in w.items(): d[ind.get(t, "UNCL")] += x
        return d
    ik, ip, ipc = iw(k4), iw(px), iw(pxc)
    inds = set(ik) | set(ip)
    act = 0.5 * sum(abs(k4.get(t, 0) - px.get(t, 0)) for t in set(k4) | set(px))
    indact = 0.5 * sum(abs(ik[i] - ip[i]) for i in inds)
    sam, hyn = "005930.KS", "000660.KS"
    out.append({"month": m, "capKrwTn": cap / 1e12, "namesAboveCap": int((pool.marketCap > cap).sum()),
                "shareOfProxyAboveCap": float((pool.marketCap - cap).clip(lower=0).sum() / pool.marketCap.sum()),
                "k4": {"samsung": k4.get(sam, 0), "hynix": k4.get(hyn, 0), "names": len(k4)},
                "proxy": {"samsung": px.get(sam, 0), "hynix": px.get(hyn, 0)},
                "cappedProxy": {"samsung": pxc.get(sam, 0), "hynix": pxc.get(hyn, 0)},
                "legsHolding": {leg: [t for t in (sam, hyn) if t in legs[leg]] for leg in legs},
                "activeShareVsProxy": act, "industryActiveShareVsProxy": indact,
                "activeShareCappedProxyVsProxy": 0.5 * sum(abs(pxc.get(t, 0) - px.get(t, 0)) for t in set(pxc) | set(px)),
                "industryK4": dict(ik), "industryProxy": dict(ip)})
    print(m, round(out[-1]["k4"]["samsung"] + out[-1]["k4"]["hynix"], 3), round(out[-1]["proxy"]["samsung"] + out[-1]["proxy"]["hynix"], 3), flush=True)
json.dump({"evidenceClass": "OUTCOME_FREE_EXPOSURE_WEIGHTS_ONLY", "commit": p.commit, "rows": out},
          open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
