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
import re
import zipfile
import xml.etree.ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "pr": "http://schemas.openxmlformats.org/package/2006/relationships"}


class InputRefused(RuntimeError):
    pass


def _month(v) -> str | None:
    if isinstance(v, datetime.datetime):
        return f"{v.year}{v.month:02d}"
    if isinstance(v, float) and 1 < v < 100000:  # Excel 1900 date serial
        d = datetime.datetime(1899, 12, 30) + datetime.timedelta(days=v)
        return f"{d.year}{d.month:02d}"
    if isinstance(v, str):
        try:
            d = datetime.datetime.strptime(v.strip(), "%m/%d/%Y")
        except ValueError:
            return None
        return f"{d.year}{d.month:02d}"
    return None


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def sheet_rows(data: bytes, sheet: str) -> list[list]:
    """Rows of one worksheet as lists of str/float/None, read with the standard library only (no openpyxl: it is not a
    repository dependency, and a reader the CI does not install would fail after the lock)."""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rid = next((s.get(f"{{{NS['r']}}}id") for s in wb.iter(f"{{{NS['m']}}}sheet") if s.get("name") == sheet), None)
        if rid is None:
            raise InputRefused(f"SHEET_NOT_FOUND {sheet!r}")
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        target = next(r.get("Target") for r in rels.iter(f"{{{NS['pr']}}}Relationship") if r.get("Id") == rid)
        target = target.lstrip("/")
        target = target if target.startswith("xl/") else "xl/" + target
        shared = []
        if "xl/sharedStrings.xml" in zf.namelist():
            for si in ET.fromstring(zf.read("xl/sharedStrings.xml")).iter(f"{{{NS['m']}}}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        rows = []
        for row in ET.fromstring(zf.read(target)).iter(f"{{{NS['m']}}}row"):
            out: list = []
            for c in row.iter(f"{{{NS['m']}}}c"):
                j = _col(c.get("r"))
                out.extend([None] * (j + 1 - len(out)))
                t, v = c.get("t"), c.find("m:v", NS)
                if v is None and t != "inlineStr":
                    continue
                if t == "s":
                    out[j] = shared[int(v.text)]
                elif t == "inlineStr":
                    out[j] = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
                elif t in ("str", "e"):
                    out[j] = v.text if v is not None else None
                elif v is not None and v.text is not None:
                    out[j] = float(v.text)
            rows.append(out)
        return rows


def monthly_column(path: pathlib.Path, sha256: str, sheet: str, column: str) -> dict[str, float]:
    data = path.read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if got != sha256:
        raise InputRefused(f"INPUT_HASH_MISMATCH {path.name}: {got} != {sha256}")
    header, out, j = None, {}, None
    for row in sheet_rows(data, sheet):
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
        v = row[j] if j < len(row) else None
        if v is None or v == "":
            continue
        if not isinstance(v, float):
            raise InputRefused(f"NON_NUMERIC {sheet} {column} {m}")
        if m in out:
            raise InputRefused(f"DUPLICATE_MONTH {sheet} {column} {m}")
        out[m] = v
    if header is None or not out:
        raise InputRefused(f"NO_DATE_TABLE {sheet!r}")
    return out


def complete_years(months) -> list[str]:
    """Years with all twelve months present, from month KEYS only (structure checks; no return is touched)."""
    ms = set(months)
    return [y for y in sorted({m[:4] for m in ms}) if all(f"{y}{k:02d}" in ms for k in range(1, 13))]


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
