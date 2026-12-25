"""Decode every extracted 13F day file once (resumable). Output: one parquet of filing x CUSIP rows per feed day."""
from __future__ import annotations

import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from parse_13f import parse_filing

ROOT = Path(os.environ["SFW_CACHE"])
SRC, OUT = ROOT / "feed" / "f13", ROOT / "parsed"


def one(path: Path) -> int:
    target = OUT / path.name
    if target.exists():
        return 0
    rows, heads = [], []
    current, texts, meta = None, [], None

    def flush():
        if current is None:
            return
        got = parse_filing(texts)
        heads.append((*meta, len(got), sum(map(len, texts))))
        rows.extend((current, *r) for r in got)

    for batch in pq.ParquetFile(path).iter_batches(batch_size=50):
        for r in batch.to_pylist():
            if r["accession"] != current:
                flush()
                current, texts = r["accession"], []
                meta = (r["accession"], r["form"], r["cik"], r["name"], r["filed"], r["period"])
            texts.append(r["text"])
    flush()
    frame = pd.DataFrame(rows, columns=["accession", "cusip", "flag", "a", "b", "issuer", "lines"])
    head = pd.DataFrame(heads, columns=["accession", "form", "cik", "filer", "filed", "period", "rows", "chars"])
    tmp = target.with_suffix(".tmp")
    frame.merge(head.drop(columns=["rows", "chars", "filer"]), on="accession").to_parquet(tmp, compression="zstd")
    head.to_parquet(OUT / "heads" / path.name)
    tmp.replace(target)
    return len(frame)


if __name__ == "__main__":
    (OUT / "heads").mkdir(parents=True, exist_ok=True)
    first, last, workers = sys.argv[1], sys.argv[2], int(sys.argv[3])
    done = {p.stem for p in (ROOT / "feed" / "done").glob("*.json")}
    files = sorted(p for p in SRC.glob("*.parquet") if first <= p.stem[:8] <= last and p.stem in done)
    start = time.time()
    with mp.get_context("spawn").Pool(workers) as pool:
        total = sum(pool.imap_unordered(one, files, chunksize=1))
    print(len(files), "day files", total, "rows", round(time.time() - start), "s")
