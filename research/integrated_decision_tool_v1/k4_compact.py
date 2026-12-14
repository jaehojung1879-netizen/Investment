"""Small-capital implementations of the K4 group book, compared on exposure only (never on returns).

Rule declared before anything was computed: for a sleeve of capital C, the compact book is the top-N K4 names by
K4 weight, renormalised, with N the LARGEST value whose integer-share deviation is within the policy's
sleeveMaxDeviation. A second option keeps all 165 names and rounds to whole shares (the deviation it produces is
reported). No combination is chosen by performance, and the original K4's academic or development evidence is NOT
attributed to a compact book: it is a different portfolio whose distance from K4 is published here.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def integer_deviation(weights: dict, prices: dict, capital: float) -> tuple[float, dict]:
    qty = {t: round(w * capital / prices[t]) for t, w in weights.items()}
    real = {t: qty[t] * prices[t] / capital for t in weights}
    dev = 0.5 * sum(abs(real[t] - w) for t, w in weights.items()) + 0.5 * (1 - sum(real.values()))
    return dev, real


def profile(real: dict, hold: dict) -> dict:
    """Exposure profile of a realised weight vector (weights may sum below 1; residual is cash)."""
    inv = sum(real.values()) or 1.0
    w = {t: v / inv for t, v in real.items() if v > 0}
    legs = {k: 0.0 for k in ("ocf_me", "ret_12_1", "ope_be")}
    chars = {k: 0.0 for k in legs}
    cover = {k: 0.0 for k in legs}
    ind, k200 = {}, 0.0
    for t, x in w.items():
        h = hold[t]
        lw = h.get("legWeights") or {}
        tot = sum(lw.values()) or 1.0
        for k in legs:
            legs[k] += x * lw.get(k, 0.0) / tot
            if h.get(k) is not None:
                chars[k] += x * h[k]
                cover[k] += x
        ind[h.get("industry") or "UNKNOWN"] = ind.get(h.get("industry") or "UNKNOWN", 0.0) + x
        k200 += min(x, h.get("kospi200ProxyWeight") or 0.0)
    return {"namesHeld": len(w), "invested": round(sum(real.values()), 4),
            "legMix": {k: round(v, 4) for k, v in legs.items()},
            "weightedCharacteristic": {k: round(chars[k] / cover[k], 4) if cover[k] else None for k in legs},
            "industry": {k: round(v, 4) for k, v in sorted(ind.items(), key=lambda kv: -kv[1])},
            "overlapWithKospi200Proxy": round(k200, 4)}


def active_share(a: dict, b: dict) -> float:
    keys = set(a) | set(b)
    sa, sb = sum(a.values()) or 1.0, sum(b.values()) or 1.0
    return 0.5 * sum(abs(a.get(k, 0.0) / sa - b.get(k, 0.0) / sb) for k in keys)


def compact(book: dict, sleeve_capital: float, max_dev: float) -> dict:
    hold = {h["ticker"]: h for h in book["holdings"]}
    full = {t: h["weight"] for t, h in hold.items()}
    prices = {t: h["close"] for t, h in hold.items()}
    order = sorted(full, key=lambda t: (-full[t], t))
    full_dev, full_real = integer_deviation(full, prices, sleeve_capital)
    best = None
    for n in range(len(order), 0, -1):
        sub = {t: full[t] for t in order[:n]}
        s = sum(sub.values())
        sub = {t: v / s for t, v in sub.items()}
        dev, real = integer_deviation(sub, prices, sleeve_capital)
        if dev <= max_dev:
            best = (n, sub, dev, real)
            break
    ref = profile(full, hold)
    out = {"sleeveCapitalKRW": sleeve_capital,
           "allNamesWholeShares": {"names": len(full), "integerDeviation": round(full_dev, 4),
                                   "implementable": full_dev <= max_dev,
                                   "activeShareVsK4": round(active_share(full_real, full), 4),
                                   "profile": profile(full_real, hold)}}
    if best is None:
        out["topN"] = {"implementable": False, "reason": "no N meets the deviation limit"}
        return out
    n, sub, dev, real = best
    p = profile(real, hold)
    out["topN"] = {"implementable": True, "names": n, "integerDeviation": round(dev, 4),
                   "k4WeightCovered": round(sum(full[t] for t in order[:n]), 4),
                   "activeShareVsK4": round(active_share(real, full), 4),
                   "profile": p,
                   "industryDifferenceVsK4": {k: round(p["industry"].get(k, 0.0) - ref["industry"].get(k, 0.0), 4)
                                              for k in sorted(set(p["industry"]) | set(ref["industry"]),
                                                              key=lambda k: -abs(p["industry"].get(k, 0.0)
                                                                                 - ref["industry"].get(k, 0.0)))[:6]},
                   "holdings": [{"ticker": t, "name": hold[t]["name"], "targetWeight": round(sub[t], 4),
                                 "shares": round(sub[t] * sleeve_capital / prices[t]),
                                 "legs": hold[t].get("legs")} for t in order[:n]]}
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(HERE / "manifest-20261209.json"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    m = json.loads(Path(a.manifest).read_text())
    book = json.loads((ROOT / m["inputs"]["krGroupBook"]).read_text())
    policy = json.loads((ROOT / m["inputs"]["policy"]).read_text())["allocation"]
    s_w, max_dev = policy["strategySleeve"]["KR"]["weight"], policy["sleeveMaxDeviation"]
    hold = {h["ticker"]: h for h in book["holdings"]}
    res = {"rule": __doc__.strip(), "asOf": m["asOf"], "sleeveWeight": s_w, "sleeveMaxDeviation": max_dev,
           "k4Reference": profile({t: h["weight"] for t, h in hold.items()}, hold),
           "evidenceAttribution": "NONE: original K4 evidence is not attributed to a compact book",
           "byCapital": {}}
    for cap in policy["capitals"]["KR"]:
        res["byCapital"][str(int(cap))] = compact(book, s_w * cap, max_dev)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
