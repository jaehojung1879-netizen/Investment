"""Stage 2a: read the statements of the registrants that ever were winners, from filing text (before XBRL).

Output `text_annual.parquet` and `text_quarter.parquet`: one row per filing with the figures read, the printed source
line, the accession number and the filing date. Work is keyed by (registrant, filing), so the run is resumable.
"""
from __future__ import annotations

import multiprocessing as mp
import os
import re
import sys
import time
from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from statements import annual, annual_revenue, quarter_revenue

ROOT = Path(os.environ["SFW_CACHE"])
SRC, OUT = ROOT / "feed" / "fin", ROOT / "statements"
QUARTERLY_COVER = re.compile(r"form\s+10-?q\b", re.I)
ANNUAL_COVER = re.compile(r"form\s+10-?k|annual\s+report\s+pursuant", re.I)
ANNUAL = {"10-K", "10-K405", "10-KT", "10-KT405"}


def one(job: tuple[str, frozenset]) -> int:
    stem, wanted = job
    head = pq.read_table(SRC / f"{stem}.parquet", columns=["accession", "cik", "ciks", "form"]).to_pydict()
    keep = {a for a, c, cs in zip(head["accession"], head["cik"], head["ciks"]) if c in wanted or wanted.intersection(cs or [])}
    known = OUT / f"{stem}.parquet"
    before = pd.read_parquet(known) if known.exists() else None
    if before is not None:
        keep -= set(before["accession"])
    if not keep:
        return 0
    rows = ds.dataset(SRC / f"{stem}.parquet").to_table(filter=ds.field("accession").isin(sorted(keep))).to_pylist()
    grouped: dict = {}
    for r in rows:
        grouped.setdefault(r["accession"], []).append(r)
    out = []
    for accession, docs in grouped.items():
        h = docs[0]
        base = {"accession": accession, "ciks": ";".join(dict.fromkeys([h["cik"], *(h["ciks"] or [])])), "form": h["form"], "filed": h["filed"],
                "period": h["period"], "name": h["name"]}
        try:
            cover = re.sub(r"<[^>]+>|&nbsp;|&#160;", " ", docs[0]["text"][:12000])[:4000]
            if h["form"] in ANNUAL and QUARTERLY_COVER.search(cover) and not ANNUAL_COVER.search(cover):
                base["error"] = "a 10-Q filed under an annual form type"
            elif h["form"] in ANNUAL:
                texts = [d["text"] for d in docs if not d["doc"].startswith("EX-27")]
                got = annual([d["text"] for d in docs])
                rev = annual_revenue(texts)
                base |= {"xfin": got.get("xfin")}
                for key in ("fin", "assets", "ni"):
                    v = got.get(key) or {}
                    base |= {f"{key}_value": v.get("value"), f"{key}_prior": v.get("prior"), f"{key}_unit": v.get("unit"), f"{key}_source": v.get("source")}
                if rev:
                    base |= {"rev_cur": rev["cur"], "rev_prior": rev["prior"], "rev_unit": rev["unit"], "rev_source": rev["source"]}
            else:
                rev = quarter_revenue(max((d["text"] for d in docs if d["doc"].startswith("10-Q")), key=len, default=""))
                if rev:
                    base |= {"rev_cur": rev["cur"], "rev_prior": rev["prior"], "rev_unit": rev["unit"], "rev_source": rev["source"]}
        except (ValueError, OverflowError, RecursionError) as error:
            base["error"] = repr(error)[:100]
        out.append(base)
    d = pd.DataFrame(out)
    for c in ("period", "error"):
        d[c] = d[c].astype("string") if c in d else pd.Series(pd.NA, index=d.index, dtype="string")
    if before is not None:
        d = pd.concat([before, d], ignore_index=True)
    d.to_parquet(known.with_suffix(".tmp"))
    known.with_suffix(".tmp").replace(known)
    return len(out)


if __name__ == "__main__":
    first, last, workers = sys.argv[1], sys.argv[2], int(sys.argv[3])
    OUT.mkdir(exist_ok=True)
    wanted = frozenset((ROOT / "wanted_ciks.txt").read_text().split())
    done = {p.stem for p in (ROOT / "feed" / "done").glob("*.json")}
    stems = sorted(p.stem for p in SRC.glob("*.parquet") if first <= p.stem[:8] <= last and p.stem in done)
    start = time.time()
    with mp.get_context("spawn").Pool(workers, maxtasksperchild=40) as pool:
        n = sum(pool.imap_unordered(one, [(s, wanted) for s in stems]))
    print(len(stems), "days", n, "filings read", round(time.time() - start), "s")
