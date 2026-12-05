"""Read ONE column of an AQR monthly factor workbook after its bytes match a pinned SHA-256, and compound it to calendar
years. Used only by the gated E4 runner and its preflight. AQR's terms of use forbid redistributing the data: nothing read
here is written out except derived regression statistics, and only if the owner's authorization accepts that.

Refuses: digest mismatch, missing sheet or column, a non-date or duplicate month, a non-numeric cell. A calendar year is
compounded only when all twelve months are present; otherwise the year is absent (never partially compounded).
"""
from __future__ import annotations

import datetime
import hashlib
import io
import pathlib


class InputRefused(RuntimeError):
    pass


def _month(v) -> str | None:
    if isinstance(v, datetime.datetime):
        return f"{v.year}{v.month:02d}"
    if isinstance(v, str):
        try:
            d = datetime.datetime.strptime(v.strip(), "%m/%d/%Y")
        except ValueError:
            return None
        return f"{d.year}{d.month:02d}"
    return None


def monthly_column(path: pathlib.Path, sha256: str, sheet: str, column: str) -> dict[str, float]:
    import openpyxl
    data = path.read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if got != sha256:
        raise InputRefused(f"INPUT_HASH_MISMATCH {path.name}: {got} != {sha256}")
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    if sheet not in wb.sheetnames:
        raise InputRefused(f"SHEET_NOT_FOUND {sheet!r}")
    header, out = None, {}
    for row in wb[sheet].iter_rows(values_only=True):
        if header is None:
            if row and isinstance(row[0], str) and row[0].strip().upper() == "DATE":
                header = [str(c).strip() if c is not None else "" for c in row]
                if column not in header:
                    raise InputRefused(f"COLUMN_NOT_FOUND {column!r} in {sheet!r}")
                j = header.index(column)
            continue
        m = _month(row[0]) if row else None
        if m is None:
            continue
        v = row[j]
        if v is None or v == "":
            continue
        if not isinstance(v, (int, float)):
            raise InputRefused(f"NON_NUMERIC {sheet} {column} {m}")
        if m in out:
            raise InputRefused(f"DUPLICATE_MONTH {sheet} {column} {m}")
        out[m] = float(v)
    if header is None or not out:
        raise InputRefused(f"NO_DATE_TABLE {sheet!r}")
    return out


def calendar_years(monthly: dict[str, float]) -> dict[str, float]:
    """{YYYY: compounded decimal return} for years with all twelve months; incomplete years are absent."""
    years = {}
    for y in sorted({m[:4] for m in monthly}):
        ms = [f"{y}{k:02d}" for k in range(1, 13)]
        if all(m in monthly for m in ms):
            g = 1.0
            for m in ms:
                g *= 1.0 + monthly[m]
            years[y] = g - 1.0
    return years
