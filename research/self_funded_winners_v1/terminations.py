"""Stage 1g: why a large security stopped being priced, from the issuer's own filings around the last price."""
from __future__ import annotations

import os
import re
from pathlib import Path

import duckdb
import pandas as pd

from panel import QE, Panel

ROOT = Path(os.environ["SFW_CACHE"])
MERGER_FORMS = re.compile(r"^(DEFM14|PREM14|SC TO-T|SC 14D9|SC 14D1|SC 13E3)")
PETITION = re.compile(r"(?:filed|filing|commenced|petitions?)[^.]{0,200}(?:chapter\s+(?:11|7)|bankruptcy)|chapter\s+11[^.]{0,120}petition|"
                      r"bankruptcy\s+or\s+receivership|debtors?[- ]in[- ]possession", re.I)
DONE = re.compile(r"consummat|complet|became|effective", re.I)
DEREGISTERED = re.compile(r"^(15-12|15-15|15$|25)")
FADED, MIN_PRICE = 0.25, 2.0


def last_prices(panel: Panel, top: int = 900) -> pd.DataFrame:
    """Every large security that is priced at q and then no longer, plus those most holders left (stale reporters remain)."""
    big: dict = {}
    for q in panel.quarters:
        for c, _ in sorted(panel.value[q].items(), key=lambda x: -x[1])[:top]:
            big.setdefault(c, q)
    rows = []
    latest = panel.quarters[-1]
    for c in big:
        held = [q for q in panel.quarters if c in panel.price[q] and panel.alive(c, q)]
        for a, b in zip(held, held[1:] + [None]):
            linked = (c, a + QE) in panel.link or (c, a + 2 * QE) in panel.link
            if a == latest or linked:
                continue
            if b is None or b > a + 2 * QE:
                rows.append((c, a, "ABSENT", panel.price[a][c]))
            elif b == a + QE and panel.holders[a].get(c, 0) >= 20 and panel.holders[b].get(c, 0) < FADED * panel.holders[a][c]:
                rows.append((c, a, "FADED", panel.price[a][c]))
    return pd.DataFrame(rows, columns=["cusip", "last", "kind", "price"])


def classify(ended: pd.DataFrame, ciks: dict[str, str], events: pd.DataFrame) -> pd.DataFrame:
    by = {k: g for k, g in events.groupby("cik")}
    out = []
    for r in ended.itertuples():
        own = [x for x in (ciks.get(r.cusip) or "").split(";") if x]
        near = [by[k] for k in own if k in by]
        near = pd.concat(near) if near else events.iloc[:0]
        near = near[(near["filed"] >= r.last - pd.DateOffset(months=12)) & (near["filed"] <= r.last + pd.DateOffset(months=9))].sort_values("filed")
        merger_form = near[near["form"].str.match(MERGER_FORMS)]
        eight = near[near["form"].str.startswith("8-K")]
        petition = eight[eight["bankrupt"].str.contains(PETITION)]
        closing = eight[eight["merged"].str.contains(DONE)]
        if len(merger_form):
            status, hit, text = "MERGER", merger_form.iloc[-1], merger_form.iloc[-1]["form"]
        elif len(petition):
            status, hit, text = "BANKRUPT", petition.iloc[0], petition.iloc[0]["bankrupt"]
        elif len(closing):
            status, hit, text = "MERGER", closing.iloc[-1], closing.iloc[-1]["merged"]
        elif r.price >= MIN_PRICE and len(gone := near[near["form"].str.match(DEREGISTERED) & (near["filed"] >= r.last - pd.DateOffset(months=3))]):
            status, hit, text = "MERGER", gone.iloc[0], f"{gone.iloc[0]['form']} (deregistered above ${MIN_PRICE:.0f}, no bankruptcy text)"
        else:
            status, hit, text = "UNKNOWN", None, ""
        out.append((r.cusip, r.last, r.kind, status, hit["accession"] if hit is not None else "", str(hit["filed"].date()) if hit is not None else "",
                    text[:240], len(near)))
    return pd.DataFrame(out, columns=["cusip", "last", "kind", "status", "accession", "filed", "evidence", "filings"])


def load_events(ciks: set[str]) -> pd.DataFrame:
    con = duckdb.connect()
    con.execute("set threads=2")
    con.register("wanted", pd.DataFrame({"cik": sorted(ciks)}))
    e = con.execute(f"""select distinct w.cik, e.accession, e.form, e.filed, e.bankrupt, e.merged from (
        select accession, form, filed, bankrupt, merged, unnest(list_distinct(list_append(ciks, cik))) as c
        from read_parquet('{ROOT}/feed/events/*.parquet')) e join wanted w on w.cik = e.c""").df()
    e["filed"] = pd.to_datetime(e["filed"])
    e[["bankrupt", "merged"]] = e[["bankrupt", "merged"]].fillna("")
    return e


def main() -> None:
    known = ROOT / "terminations.parquet"
    known.unlink(missing_ok=True)
    panel = Panel()
    ended = last_prices(panel)
    ciks = panel.sec["ciks"].to_dict()
    events = load_events({x for c in ended["cusip"] for x in (ciks.get(c) or "").split(";") if x})
    got = classify(ended, ciks, events)
    # stale reporters of an acquired company: only a documented merger removes the remaining price
    got = got[(got["kind"] == "ABSENT") | (got["status"] == "MERGER")]
    got.to_parquet(known)
    print(got.groupby(["kind", "status"]).size().to_dict())


if __name__ == "__main__":
    main()
