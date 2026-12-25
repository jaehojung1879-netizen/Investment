"""Stage 2c: the winner list of every formation quarter with the signals on file that day. No later price is read.

Steps: `wanted` writes the registrants whose filings must be read, `build` joins the signals and reports coverage,
`sample` draws the 80 filings that are checked by hand against the printed statement.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd

import signals as S
from panel import Panel
from study import label

ROOT = Path(os.environ["SFW_CACHE"])


def formations(panel: Panel) -> list[pd.Timestamp]:
    return panel.quarters[4:-1]


def wanted(panel: Panel) -> set[str]:
    names = {c for t in formations(panel) for c in panel.winners(t)["cusip"]}
    return {k for c in names if c in panel.sec.index for k in (panel.sec.at[c, "ciks"] or "").split(";") if k}


def facts(ciks: set[str]) -> pd.DataFrame:
    f = pd.read_parquet(ROOT / "xfacts.parquet", filters=[("cik", "in", sorted(ciks))])
    f["val"] = f["val_dec"].astype(float).fillna(pd.to_numeric(f["val_text"], errors="coerce"))
    for c in ("filed", "end", "start"):
        f[c] = pd.to_datetime(f[c])
    return f[f["val"].notna()]


def build(panel: Panel) -> pd.DataFrame:
    ciks = wanted(panel)
    text = pd.concat([pd.read_parquet(p) for p in sorted((ROOT / "statements").glob("*.parquet"))], ignore_index=True)
    x = facts(ciks)
    annual = pd.concat([S.text_annual(text), S.xbrl_annual(x)], ignore_index=True)
    annual["filed"], annual["period"] = pd.to_datetime(annual["filed"]), pd.to_datetime(annual["period"])
    annual.to_parquet(ROOT / "annual.parquet")
    quarters = pd.concat([S.text_quarters(text), S.xbrl_quarters(x)], ignore_index=True)
    quarters.to_parquet(ROOT / "quarterly_revenue.parquet")
    book = S.Signals(annual, quarters, panel.sec)
    out = []
    for t in formations(panel):
        w = panel.winners(t)
        rows = pd.DataFrame([book.at(c, t) for c in w["cusip"]])
        m = pd.concat([w, rows], axis=1)
        m.insert(0, "formation", t)
        m["name"] = [panel.issuer[t].get(c, "") for c in m["cusip"]]
        m["sic"] = [panel.sec.at[c, "sic"] for c in m["cusip"]]
        m["group"] = label(m)
        m["universe"], m["measured"] = w.attrs["universe"], w.attrs["measured"]
        out.append(m)
    d = pd.concat(out, ignore_index=True)
    for c in ("xfin", "broad", "accel"):
        d[c] = d[c].astype(float)
    return d


def coverage(members: pd.DataFrame) -> pd.DataFrame:
    g = members.groupby(members["formation"].dt.year)
    out = pd.DataFrame({"winners": g.size(), "financing": g["xfin"].apply(lambda s: s.notna().mean()), "broad": g["broad"].apply(lambda s: s.notna().mean()),
                        "acceleration": g["accel"].apply(lambda s: s.notna().mean())})
    out.loc["all"] = [len(members), *(members[c].notna().mean() for c in ("xfin", "broad", "accel"))]
    return out


def sample(members: pd.DataFrame, size: int = 80, seed: int = 20261225) -> pd.DataFrame:
    used = members[members["xfin"].notna()].drop_duplicates("accession")
    return used.sample(min(size, len(used)), random_state=seed).sort_values("formation")


if __name__ == "__main__":
    panel = Panel()
    if sys.argv[1] == "wanted":
        ciks = wanted(panel)
        (ROOT / "wanted_ciks.txt").write_text("\n".join(sorted(ciks)))
        print(len(ciks), "registrants")
    else:
        m = build(panel)
        m.to_parquet(ROOT / "members.parquet")
        c = coverage(m)
        print(c.round(3).to_string())
        sample(m).to_csv(ROOT / "audit80.csv", index=False)
        (ROOT / "gate2.json").write_text(json.dumps(json.loads(c.to_json(orient="index"))))
