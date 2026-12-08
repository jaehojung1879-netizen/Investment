"""Orderable share counts and company-card numbers for Active Alpha Portfolio v1 (an integer-allocation step only).

Targets come unchanged from kr-book-20261201.json and us-book-20261207.json; this script moves no name in or out
and changes no target weight. Prices: KRX closes of 2026-12-08 and US closes of 2026-12-07 (Yahoo chart API).

Market-implied growth is a stated-assumption reading, not a forecast: with a required return r and a free-cash-flow
yield y on a perpetuity, the growth the price needs is g = r - y. r is an assumption (KR 9%, US 8%), so g is
reported for r +- 1pp and never as a target price.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "kr_vmp_model_portfolio_v1"))

R_KR, R_US = 0.09, 0.08
KR_CAPITALS = (10_000_000, 30_000_000, 100_000_000)
US_CAPITALS_USD = (10_000, 30_000)
US_ETF_TARGET = {"SPY": 0.80, "SPMO": 0.20}  # the one ETF design IAR tested (not confirmed: +0.88pp/yr, CI incl. 0)


def plan(weights: dict, prices: dict, capital: float) -> dict:
    qty = {t: int(round(weights[t] * capital / prices[t])) for t in weights if prices.get(t)}
    spent = sum(qty[t] * prices[t] for t in qty)
    while spent > capital:
        t = max((t for t in qty if qty[t] > 0), key=lambda t: qty[t] * prices[t] / capital - weights[t])
        qty[t] -= 1
        spent -= prices[t]
    realised = {t: qty.get(t, 0) * prices.get(t, 0) / capital for t in weights}
    return {"capital": capital, "invested": spent, "cashPct": 100 * (capital - spent) / capital,
            "namesHeld": sum(1 for q in qty.values() if q > 0),
            "weightDeviationOneWay": 0.5 * sum(abs(realised[t] - w) for t, w in weights.items())
            + 0.5 * (capital - spent) / capital,
            "lines": [{"ticker": t, "targetWeight": weights[t], "price": prices.get(t), "shares": qty.get(t, 0),
                       "amount": qty.get(t, 0) * prices.get(t, 0)} for t in sorted(weights, key=lambda t: -weights[t])]}


def implied_growth(fcf_yield, r):
    if fcf_yield is None:
        return None
    return {f"r={r - 0.01:.2f}": r - 0.01 - fcf_yield, f"r={r:.2f}": r - fcf_yield, f"r={r + 0.01:.2f}": r + 0.01 - fcf_yield}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kr-prices", required=True, help="json {ticker: [[date, close], ...]} of KRX closes")
    ap.add_argument("--us-px", required=True, help="dir of Yahoo chart json per US ticker")
    ap.add_argument("--out", default=str(HERE / "orders-20261208.json"))
    a = ap.parse_args()
    kr = json.loads((HERE / "kr-book-20261201.json").read_text())
    us = json.loads((HERE / "us-book-20261207.json").read_text())
    krp = json.loads(Path(a.kr_prices).read_text())
    kr_close = {t: rows[-1][1] for t, rows in krp.items()}
    kr_date = {rows[-1][0] for rows in krp.values()}
    w_kr = kr["books"]["PRIMARY_MULTI_EVIDENCE"]["weights"]

    def us_close(t):
        r = json.loads((Path(a.us_px) / f"{t}.json").read_text())["chart"]["result"][0]
        return [c for c in r["indicators"]["quote"][0]["close"] if c][-1]

    us_prices = {t: us_close(t) for t in US_ETF_TARGET}
    cards_kr = []
    for h in kr["holdings"]:
        p1 = kr_close.get(h["ticker"])
        cards_kr.append({"ticker": h["ticker"], "name": h["name"], "type": h["type"], "families": h["families"],
                         "weight": w_kr.get(h["ticker"]), "industry": h["industry"], "holding": h["holding"],
                         "marketCapKrwTrn": h["marketCap"] / 1e12, "ocfYield": h["ocf_me"], "fcfYield": h["fcf_me"],
                         "earningsYield": h["ep"], "opBe": h["ope_be"], "mom121": h["ret_12_1"], "vol63": h["vol63"],
                         "close20261201": h["close"], "close20261208": p1,
                         "moveSinceSignal": p1 / h["close"] - 1 if p1 and h["close"] else None,
                         "impliedGrowth": implied_growth(h["fcf_me"], R_KR), "filing": h["filing"]})
    cards_us = []
    for h in us["holdings"]:
        if h["type"] != "ALL_THREE":
            continue
        cards_us.append({k: h[k] for k in ("ticker", "name", "sector", "ocfMe", "fcfMe", "opBe", "epTtm", "mom121",
                                            "vol252", "close", "closeDate", "filing", "spmoReplicaWeight")}
                        | {"marketCapUsdBn": h["me"] / 1e3, "impliedGrowth": implied_growth(h["fcfMe"], R_US)})
    doc = {"evidenceClass": "CURRENT_STATE_CONSTRUCTION_NOT_A_BACKTEST",
           "priceDates": {"KR": sorted(kr_date), "US": "2026-12-07"},
           "krPrimaryPlans": [plan(w_kr, kr_close, c) for c in KR_CAPITALS],
           "usEtfPlans": [plan(US_ETF_TARGET, us_prices, c) for c in US_CAPITALS_USD],
           "usEtfPrices": us_prices, "cardsKR": cards_kr, "cardsUSAllThree": cards_us,
           "assumptions": {"requiredReturnKR": R_KR, "requiredReturnUS": R_US,
                           "impliedGrowth": "g = r - FCF yield, perpetuity; a reading of the price, not a forecast"}}
    Path(a.out).write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    for p in doc["krPrimaryPlans"] + doc["usEtfPlans"]:
        print(p["capital"], round(p["invested"]), round(p["cashPct"], 2), p["namesHeld"], round(p["weightDeviationOneWay"], 4))


if __name__ == "__main__":
    main()
