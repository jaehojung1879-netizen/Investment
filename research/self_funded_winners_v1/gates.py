"""Stage 1 and 2 gates. Nothing here values a cohort: prices, links, coverage and a value-weighted market check only."""
from __future__ import annotations

import json
import os
import random
from pathlib import Path

import numpy as np
import pandas as pd

from panel import QE, SPY, Panel
from study import distributions, fund_returns

ROOT = Path(os.environ["SFW_CACHE"])
HERE = Path(__file__).resolve().parent
PINNED = {"1999-12-31": {"17275R102": 107.13, "594918104": 116.75, "458140100": 82.31, "293561106": 44.38},
          "2000-12-31": {"17275R102": 38.25, "293561106": 83.13, "98157D106": 14.06, "656568102": 32.06},
          "2002-12-31": {"17275R102": 13.10, "98157D106": 0.15, "524908100": 53.29},
          "2007-12-31": {"037833100": 198.07, "524908100": 65.44, "172967101": 29.44},
          "2008-12-31": {"172967101": 6.71, "037833100": 85.35}}


def pinned(folder: Path = ROOT) -> pd.DataFrame:
    rows = []
    for q, names in PINNED.items():
        p = pd.read_parquet(folder / "quarters" / f"price-{q.replace('-', '')}.parquet").set_index("cusip")
        for c, want in names.items():
            got = p.loc[c] if c in p.index else None
            price = float(got["price"]) if got is not None else np.nan
            # the brief prints cents, so a price below a dollar is compared after the same rounding
            ok = abs(price / want - 1) <= 0.01 or round(price, 2) == want
            rows.append((q, c, got["issuer"].strip() if got is not None else "", want, price, int(got["holders"]) if got is not None else 0,
                         bool(got["valid"]) if got is not None else False, ok))
    return pd.DataFrame(rows, columns=["quarter", "cusip", "issuer", "brief", "measured", "holders", "valid", "pass"])


def next_quarter(panel: Panel) -> pd.DataFrame:
    rows = []
    for q in panel.quarters[:-1]:
        top = panel.ranked(q, 500, financials=True)
        kinds = pd.Series([panel.step(c, q)[1] for c in top]).value_counts()
        priced = int(kinds.get("OK", 0))
        documented = int(kinds.get("END:MERGER", 0) + kinds.get("END:BANKRUPT", 0))
        rows.append((q, len(top), priced, int(kinds.get("GAP", 0)), documented, int(kinds.get("END:UNKNOWN", 0))))
    d = pd.DataFrame(rows, columns=["quarter", "names", "priced", "gap", "documentedEnd", "unknownEnd"])
    d["pricedShare"] = d["priced"] / d["names"]
    d["computableShare"] = (d["priced"] + d["documentedEnd"]) / d["names"]
    return d


def french_factors(path: Path) -> pd.DataFrame:
    """Monthly rows (YYYYMM) of the Ken French three-factor file, in percent."""
    rows = [[x.strip() for x in line.split(",")] for line in path.read_text().splitlines()]
    rows = [r for r in rows if len(r) == 5 and len(r[0]) == 6 and r[0].isdigit()]
    return pd.DataFrame([[float(v) for v in r[1:]] for r in rows], index=pd.to_datetime([r[0] for r in rows], format="%Y%m"),
                        columns=["mkt_rf", "smb", "hml", "rf"])


def french_market(path: Path) -> pd.Series:
    ff = french_factors(path)
    total = (1 + (ff["mkt_rf"] + ff["rf"]) / 100).groupby(ff.index + pd.offsets.QuarterEnd(0)).agg(["prod", "size"])
    return total.loc[total["size"] == 3, "prod"] - 1


def market(panel: Panel) -> dict:
    french = french_market(ROOT / "aux" / "ff.csv")
    paid = distributions(ROOT / "aux" / "ssga_spy.csv")
    spy = fund_returns(panel, (SPY,), paid)
    out = {}
    for q in panel.quarters[:-1]:
        top = panel.ranked(q, 500, financials=True)
        w = np.array([panel.value[q][c] for c in top])
        r = []
        for c in top:
            name, status, worth = panel.path(c, q, 1)[0]
            r.append(worth - 1)
        price_spy = panel.price[q].get(SPY)
        after = q + QE
        carry = float(paid[(paid.index > q) & (paid.index <= after)].sum()) / price_spy
        out[after] = float(np.average(r, weights=w)) + carry
    book = pd.Series(out)
    j = pd.concat([book, french, spy], axis=1, keys=["top500", "french", "spy"]).dropna(subset=["top500", "french"])
    years = len(j) / 4
    rate = {k: float((1 + j[k]).prod() ** (1 / years) - 1) for k in ("top500", "french")}
    return {"quarters": len(j), "correlation": float(j["top500"].corr(j["french"])), "annualTop500": rate["top500"], "annualFrench": rate["french"],
            "gapPp": 100 * (rate["top500"] - rate["french"]), "correlationSpy": float(j["spy"].corr(j["french"])), "series": j}


def split_sample(panel: Panel, seed: int = 20261225, size: int = 50) -> pd.DataFrame:
    """Random splits among those that touch the study: securities inside the 500-name universe the quarter before."""
    used = []
    for (c, q1), k in sorted(panel.split.items(), key=lambda x: (x[0][1], x[0][0])):
        q0 = q1 - QE
        if q0 in panel.price and c in set(panel.ranked(q0, 500, financials=False)):
            used.append((c, panel.issuer[q1].get(c, panel.issuer[q0].get(c, "")), q0, q1, k, panel.price[q0].get(c), panel.price[q1].get(c)))
    d = pd.DataFrame(used, columns=["cusip", "issuer", "q0", "q1", "k", "price0", "price1"])
    d.attrs["population"] = len(d)
    return d.sample(min(size, len(d)), random_state=random.Random(seed).randrange(2**31)).sort_values(["q1", "cusip"])


if __name__ == "__main__":
    p = pinned()
    print(p.to_string())
    panel = Panel()
    n = next_quarter(panel)
    print(n.to_string())
    m = market(panel)
    print({k: v for k, v in m.items() if k != "series"})
    folder = HERE / "results"
    folder.mkdir(exist_ok=True)
    split_sample(panel).to_csv(ROOT / "split_sample.csv", index=False)
    (ROOT / "gate1.json").write_text(json.dumps({"pinned": p.to_dict("records"), "nextQuarter": json.loads(n.to_json(orient="records", date_format="iso")),
                                                 "market": {k: v for k, v in m.items() if k != "series"}}, default=str))
