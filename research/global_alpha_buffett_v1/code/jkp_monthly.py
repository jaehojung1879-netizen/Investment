"""Read JKP (Jensen-Kelly-Pedersen) monthly CSV zips after their bytes match a pinned SHA-256. Used by the gated E2 runner
and by the structure-only preflight; both apply the SAME validity rule (valid_run).

Vendor facts this reader relies on (verified before any outcome; see the E2 spec's returnBasis block):
  * 'ret' is a DECIMAL monthly return in USD in EXCESS of the US 30-day T-bill (portfolios.R uses ret_exc_lead1m;
    the market file is the capped value-weighted country market excess return).
  * tercile portfolios carry 'n' (stocks in the portfolio that month); the market file carries 'n_stocks'.
  * dates are month-ends 'YYYY-MM-DD'; they are mapped to 'YYYYMM'.
A duplicate (name, pf, month) row is refused; a missing month is NOT filled: valid_run keeps the longest run of consecutive
valid months that ends at the last valid month, and a leg whose run is shorter than the registered minimum is not evaluated.
"""
from __future__ import annotations

import csv
import hashlib
import io
import pathlib
import zipfile


class InputRefused(RuntimeError):
    pass


def verified_csv(path: pathlib.Path, sha256: str) -> list[dict]:
    data = path.read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if got != sha256:
        raise InputRefused(f"INPUT_HASH_MISMATCH {path.name}: {got} != {sha256}")
    if not data.startswith(b"PK"):
        raise InputRefused(f"NOT_A_ZIP {path.name}")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = zf.namelist()
        if len(names) != 1:
            raise InputRefused(f"UNEXPECTED_MEMBERS {path.name}: {names}")
        return list(csv.DictReader(io.StringIO(zf.read(names[0]).decode("utf-8"))))


def yyyymm(date: str) -> str:
    if len(date) != 10 or date[4] != "-" or date[7] != "-":
        raise InputRefused(f"BAD_DATE {date!r}")
    return date[:4] + date[5:7]


def series(rows: list[dict], name: str, pf: str | None, count_field: str) -> dict:
    """{month: (ret, n)} for one characteristic (and tercile, if pf is given). Refuses duplicates and non-numeric cells."""
    out = {}
    for r in rows:
        if r["name"] != name or (pf is not None and r["pf"] != pf):
            continue
        m = yyyymm(r["date"])
        if m in out:
            raise InputRefused(f"DUPLICATE_MONTH {name} {pf} {m}")
        try:
            ret = float(r["ret"])
            n = int(float(r[count_field])) if r[count_field] not in ("", "na", "NA") else None
        except ValueError as e:
            raise InputRefused(f"NON_NUMERIC {name} {pf} {m}: {e}") from e
        out[m] = (ret, n)
    if not out:
        raise InputRefused(f"SERIES_NOT_FOUND {name} {pf}")
    return out


def next_month(m: str) -> str:
    y, mo = int(m[:4]), int(m[4:])
    return f"{y + (mo == 12)}{(mo % 12) + 1:02d}"


def valid_run(leg: dict, market: dict, rf_months: set, min_stocks: int) -> list[str]:
    """Longest run of CONSECUTIVE calendar months ending at the last valid month, where a month is valid if the leg has
    n >= min_stocks, the market has a return and the risk-free rate exists. Uses months and counts only."""
    ok = sorted(m for m, (_, n) in leg.items() if n is not None and n >= min_stocks and m in market and m in rf_months)
    if not ok:
        return []
    run = [ok[-1]]
    for m in reversed(ok[:-1]):
        if next_month(m) != run[0]:
            break
        run.insert(0, m)
    return run


def direction(rows: list[dict], name: str) -> int:
    vals = {r["direction"] for r in rows if r["name"] == name}
    if len(vals) != 1:
        raise InputRefused(f"DIRECTION_NOT_UNIQUE {name} {vals}")
    return int(float(vals.pop()))
