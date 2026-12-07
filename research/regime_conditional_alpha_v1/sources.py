"""Readers for the GAB-pinned vendor files (raw bytes stay outside git). Structure parsing only; no statistic here."""
from __future__ import annotations

import csv
import hashlib
import io
import pathlib
import zipfile

import numpy as np
import pandas as pd


def _zip_text(path: pathlib.Path) -> str:
    with zipfile.ZipFile(path) as zf:
        (name,) = [n for n in zf.namelist() if not n.endswith("/")]
        return zf.read(name).decode("latin-1")


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def french_tables(path: pathlib.Path) -> dict[str, pd.DataFrame]:
    """{title: DataFrame indexed by YYYYMM Period} for every MONTHLY table in a Ken French CSV zip.
    -99.99 / -999 become NaN; values are decimals (vendor percent / 100)."""
    lines = _zip_text(path).splitlines()
    tables: dict[str, pd.DataFrame] = {}
    i = 0
    title = "MAIN"
    while i < len(lines):
        line = lines[i]
        cells = [c.strip() for c in line.split(",")]
        if len(cells) > 1 and cells[0] == "" and any(cells[1:]):
            header = cells[1:]
            rows = []
            j = i + 1
            while j < len(lines):
                c = [x.strip() for x in lines[j].split(",")]
                if not c[0].isdigit():
                    break
                rows.append(c)
                j += 1
            if rows and len(rows[0][0]) == 6:
                idx = pd.PeriodIndex([r[0] for r in rows], freq="M")
                vals = np.array([[float(x) if x else np.nan for x in r[1:len(header) + 1]] for r in rows])
                vals[(vals <= -99.99) | (vals <= -999)] = np.nan
                key = title
                k = 2
                while key in tables:
                    key = f"{title} #{k}"
                    k += 1
                tables[key] = pd.DataFrame(vals / 100.0, index=idx, columns=header)
            i = j
            continue
        if line.strip() and not line.strip()[0].isdigit():
            title = line.strip()
        i += 1
    return tables


def french_main(path: pathlib.Path) -> pd.DataFrame:
    """The first monthly table (factor files, 6/25-portfolio files whose first table is VW monthly)."""
    t = french_tables(path)
    return next(iter(t.values()))


def jkp_rows(path: pathlib.Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(_zip_text(path))))
