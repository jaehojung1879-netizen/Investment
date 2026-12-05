"""Read ONE monthly table of a Kenneth French CSV zip, after its bytes match a pinned SHA-256.

Only the gated runner calls this on real files. It refuses a hash mismatch, an absent table or column, a duplicate or
non-consecutive month, and any missing-value sentinel in a requested column (never zero-fills or drops a month).
"""
from __future__ import annotations

import hashlib
import io
import pathlib
import re
import zipfile

DATE6 = re.compile(r"^\s*(\d{6})\s*,")
SENTINELS = {"-99.99", "-999", "-99.990", "-999.0"}


class InputRefused(RuntimeError):
    pass


def verified_text(path: pathlib.Path, sha256: str) -> str:
    data = path.read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if got != sha256:
        raise InputRefused(f"INPUT_HASH_MISMATCH {path.name}: {got} != {sha256}")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = zf.namelist()
        if len(names) != 1:
            raise InputRefused(f"UNEXPECTED_MEMBERS {path.name}: {names}")
        return zf.read(names[0]).decode("latin-1")


def monthly_table(text: str, title: str | None, columns: list[str], first_month: str | None = None) -> dict[str, list[float]]:
    """Return {column: [percent values]} plus '__months__' for the table whose title line equals `title`.
    title None selects the first (untitled) table. `first_month` (YYYYMM, fixed in the spec before any outcome) skips earlier
    rows; it exists only for a leg whose vendor column carries missing-value sentinels before that month."""
    lines = text.splitlines()
    start = None
    if title is None:
        for i, ln in enumerate(lines):
            if ln.lstrip().startswith(","):
                start = i
                break
    else:
        for i, ln in enumerate(lines):
            if ln.strip() == title and i + 1 < len(lines) and lines[i + 1].lstrip().startswith(","):
                start = i + 1
                break
    if start is None:
        raise InputRefused(f"TABLE_NOT_FOUND {title!r}")
    header = [c.strip() for c in lines[start].split(",")[1:]]
    missing = [c for c in columns if c not in header]
    if missing:
        raise InputRefused(f"COLUMN_NOT_FOUND {missing} in {title!r}; header {header}")
    pos = {c: header.index(c) for c in columns}
    out = {c: [] for c in columns}
    months = []
    for ln in lines[start + 1:]:
        m = DATE6.match(ln)
        if not m:
            break
        if first_month is not None and m.group(1) < first_month:
            continue
        parts = [p.strip() for p in ln.split(",")[1:]]
        for c, j in pos.items():
            if parts[j] in SENTINELS:
                raise InputRefused(f"MISSING_SENTINEL {title!r} {c} {m.group(1)}")
            out[c].append(float(parts[j]))
        months.append(m.group(1))
    _check_consecutive(months, title)
    out["__months__"] = months
    return out


def _check_consecutive(months: list[str], title) -> None:
    if not months:
        raise InputRefused(f"EMPTY_TABLE {title!r}")
    for a, b in zip(months, months[1:]):
        ya, ma, yb, mb = int(a[:4]), int(a[4:]), int(b[:4]), int(b[4:])
        if (yb * 12 + mb) - (ya * 12 + ma) != 1:
            raise InputRefused(f"NON_CONSECUTIVE {title!r} {a}->{b}")


YEAR4 = re.compile(r"^\s*(\d{4})\s*,")


def annual_table(text: str, title: str, columns: list[str]) -> dict[str, list[float]]:
    """Return {column: [percent values]} plus '__years__' for the ANNUAL table whose title line equals `title`
    (French annual tables compound the monthly returns January-December). Same refusals as monthly_table."""
    lines = text.splitlines()
    start = next((i + 1 for i, ln in enumerate(lines)
                  if ln.strip() == title and i + 1 < len(lines) and lines[i + 1].lstrip().startswith(",")), None)
    if start is None:
        raise InputRefused(f"TABLE_NOT_FOUND {title!r}")
    header = [c.strip() for c in lines[start].split(",")[1:]]
    missing = [c for c in columns if c not in header]
    if missing:
        raise InputRefused(f"COLUMN_NOT_FOUND {missing} in {title!r}; header {header}")
    out, years = {c: [] for c in columns}, []
    for ln in lines[start + 1:]:
        m = YEAR4.match(ln)
        if not m:
            break
        parts = [p.strip() for p in ln.split(",")[1:]]
        for c in columns:
            if parts[header.index(c)] in SENTINELS:
                raise InputRefused(f"MISSING_SENTINEL {title!r} {c} {m.group(1)}")
            out[c].append(float(parts[header.index(c)]))
        years.append(m.group(1))
    if not years or any(int(b) - int(a) != 1 for a, b in zip(years, years[1:])):
        raise InputRefused(f"EMPTY_OR_NON_CONSECUTIVE_YEARS {title!r}")
    out["__years__"] = years
    return out
