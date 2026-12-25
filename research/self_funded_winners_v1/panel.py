"""Stage 1f: quarter-end price panel with splits, CUSIP successions and terminations, and the universe/winner lists.

`Panel.step` answers the one question every later number rests on: what is one dollar of this security at quarter q
worth at q+1, and what became of it.
"""
from __future__ import annotations

import math
import os
from functools import lru_cache
from pathlib import Path

import pandas as pd

ROOT = Path(os.environ["SFW_CACHE"])
QE = pd.offsets.QuarterEnd(1)
FIRST = "19990331"  # 1998-12-31 has 18 electronic filings in the source
SPY, QQQ = "78462F103", ("631100104", "73935A104", "46090E103")


class Panel:
    def __init__(self, folder: Path = ROOT, prices: dict | None = None, actions: pd.DataFrame | None = None,
                 securities: pd.DataFrame | None = None, status: dict | None = None):
        if prices is None:
            prices = {}
            bundle = folder / "prices.parquet"  # the committed extract: every security that ever ranked in the top 900
            if bundle.exists():
                for q, p in pd.read_parquet(bundle).groupby("quarter"):
                    prices[q] = p.set_index("cusip")
            for path in [] if prices else sorted((folder / "quarters").glob("price-*.parquet")):
                if path.stem[6:] < FIRST:
                    continue
                p = pd.read_parquet(path, columns=["cusip", "price", "issuer", "value", "valid", "holders"]).set_index("cusip")
                prices[pd.Timestamp(path.stem[6:])] = p[p["valid"]]
            actions = pd.read_parquet(folder / "actions.parquet")
            securities = pd.read_parquet(folder / "securities.parquet")
            known = folder / "terminations.parquet"
            if known.exists():
                t = pd.read_parquet(known)
                status = {(c, pd.Timestamp(q)): s for c, q, s in zip(t["cusip"], t["last"], t["status"])}
                for r in t[t["kind"] == "FADED"].itertuples():
                    for q in prices:
                        if q > r.last and r.cusip in prices[q].index:
                            prices[q] = prices[q].drop(r.cusip)
        self.quarters = sorted(prices)
        self.price = {q: p["price"].to_dict() for q, p in prices.items()}
        self.value = {q: p["value"].to_dict() for q, p in prices.items()}
        self.issuer = {q: p["issuer"].to_dict() for q, p in prices.items()}
        self.holders = {q: p["holders"].to_dict() for q, p in prices.items()}
        self.status = status or {}
        self.split = {(r.cusip, r.q1): r.k for r in actions[actions["kind"] == "SPLIT"].itertuples()}
        links = actions[actions["kind"] == "LINK"]
        self.link = {(r.old, r.q1): (r.cusip, r.k) for r in links.itertuples()}
        self.olds: dict = {}
        self.ended: dict = {}
        for r in links.itertuples():
            self.olds.setdefault((r.cusip, r.q1), []).append((r.old, r.k))
            self.ended[r.old] = min(r.q1, self.ended.get(r.old, r.q1))
        self.sec = securities.set_index("cusip")

    def alive(self, cusip: str, q: pd.Timestamp) -> bool:
        return not (cusip in self.ended and q >= self.ended[cusip])

    def step(self, cusip: str, q: pd.Timestamp) -> tuple[str, str, float | None]:
        """(cusip at q+1, status, gross return factor). Status: OK, GAP, END:<class>, OUT_OF_SAMPLE."""
        p0 = self.price[q].get(cusip)
        if p0 is None:
            raise KeyError((cusip, q))
        name, k, at = cusip, 1.0, q
        for hop in range(1, 3):
            at = at + QE
            if at not in self.price:
                return cusip, "OUT_OF_SAMPLE" if hop == 1 else "GAP", None if hop == 1 else 1.0
            if (name, at) in self.link:
                name, ratio = self.link[name, at]
                k *= ratio
            else:
                k *= self.split.get((name, at), 1.0)
            p1 = self.price[at].get(name)
            if p1 is not None:
                return (name, "OK", p1 * k / p0) if hop == 1 else (cusip, "GAP", 1.0)
        return cusip, "END:" + self.status.get((cusip, q), "UNKNOWN"), None

    def path(self, cusip: str, q: pd.Timestamp, periods: int, unknown: float = -0.30) -> list[tuple]:
        """Per-quarter (cusip, status, value of 1 invested) with gaps carried flat and caught up."""
        out, worth, anchor, anchor_q, k, name = [], 1.0, self.price[q][cusip], q, 1.0, cusip
        end = {"MERGER": 1.0, "BANKRUPT": 0.0, "UNKNOWN": 1.0 + unknown}
        base, missing = 1.0, 0
        for i in range(periods):
            at = q + (i + 1) * QE
            if at not in self.price:
                break
            if (name, at) in self.link:
                name, ratio = self.link[name, at]
                k *= ratio
            else:
                k *= self.split.get((name, at), 1.0)
            p1 = self.price[at].get(name)
            if p1 is not None:
                worth, missing = base * p1 * k / anchor, 0
                base, anchor, k = worth, p1, 1.0
                anchor_q = at
                out.append((name, "OK", worth))
                continue
            missing += 1
            nxt = at + QE
            again = False
            if nxt in self.price and missing == 1:
                other = self.link[name, nxt][0] if (name, nxt) in self.link else name
                again = other in self.price[nxt]
            if again or (missing == 1 and nxt not in self.price and (name, anchor_q) not in self.status):
                out.append((name, "GAP", worth))
                continue
            kind = self.status.get((name, anchor_q), "UNKNOWN")
            out.append((name, "END:" + kind, worth * end[kind]))
            break
        return out

    @lru_cache(maxsize=None)
    def before(self, cusip: str, q: pd.Timestamp) -> tuple[str, float] | None:
        """Security that became `cusip` at q, as (cusip at q-1, share ratio)."""
        prior = q - QE
        options = [(self.value.get(prior, {}).get(o, 0.0), o, k) for o, k in self.olds.get((cusip, q), [])]
        if cusip in self.price.get(prior, {}) or not options:
            options.append((self.value.get(prior, {}).get(cusip, 0.0), cusip, self.split.get((cusip, q), 1.0)))
        _, name, k = max(options)
        return name, k

    def trailing(self, cusip: str, q: pd.Timestamp, quarters: int = 4) -> float | None:
        """Split-adjusted price change over the last `quarters`; None without a price at both ends."""
        name, k, at = cusip, 1.0, q
        for _ in range(quarters):
            name, ratio = self.before(name, at)
            k *= ratio
            at = at - QE
        p0, p1 = self.price.get(at, {}).get(name), self.price[q].get(cusip)
        return None if p0 is None or p1 is None else p1 * k / p0 - 1.0

    def ranked(self, q: pd.Timestamp, count: int, financials: bool) -> list[str]:
        out = []
        for c, _ in sorted(self.value[q].items(), key=lambda x: (-x[1], x[0])):
            if c not in self.sec.index or not self.alive(c, q):
                continue
            s = self.sec.loc[c]
            if s["fund"] or s["depositary"] or (s["financial"] and not financials):
                continue
            out.append(c)
            if len(out) == count:
                break
        return out

    def forward(self, cusip: str, q: pd.Timestamp) -> str:
        return self.link[cusip, q + QE][0] if (cusip, q + QE) in self.link else cusip

    def winners(self, t: pd.Timestamp, financials: bool = False, count: int = 500, share: float = 0.20) -> pd.DataFrame:
        """Rule 1 and 2: largest `count` by the holding value of t-1, then the top fifth of the four-quarter change."""
        universe = self.ranked(t - QE, count, financials)
        rows, seen = [], set()
        for c in universe:
            now = self.forward(c, t - QE)
            if now in seen or now not in self.price[t]:
                continue
            seen.add(now)
            r = self.trailing(now, t)
            if r is not None:
                rows.append((now, r, self.value[t - QE][c]))
        d = pd.DataFrame(rows, columns=["cusip", "momentum", "value"]).sort_values(["momentum", "cusip"], ascending=[False, True])
        top = d.head(math.ceil(share * len(d)))
        top = top[top["momentum"] > 0].reset_index(drop=True)
        top.attrs.update(universe=len(universe), measured=len(d))
        return top
