"""Metadata-only inspection of captured external sources.

Writes sources/source-manifest.jsonl (one row per captured file) and
sources/table-coverage.csv (one row per table/series inside a file).

OUTCOME FIREWALL. This module reads dates, column names, row counts, header notes and
missing-value sentinels. It never sums, averages, compounds or regresses a return, and
it never writes a return value. An AST test scans this file for the
calls that would be needed to do so (tests/test_global_alpha_buffett_v1.py).

Usage: python -I research/global_alpha_buffett_v1/code/inspect_sources.py RAW_DIR
RAW_DIR holds french/ aqr/ jkp/ osap/ brk/ as written by the capture.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import pathlib
import re
import sys
import zipfile

HERE = pathlib.Path(__file__).resolve().parents[1]
FRENCH_BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
AQR_BASE = "https://www.aqr.com/-/media/AQR/Documents/Insights/Data-Sets/"
JKP_BASE = "https://data.jkpfactors.com/public/"
OSAP_REV = "ad1dfba5a6d80c4ce53ce6b8127f5a949dda1e40"
OSAP_BASE = f"https://huggingface.co/datasets/OpenSourceAP/CrossSection/resolve/{OSAP_REV}/"
BRK_BASE = "https://www.berkshirehathaway.com/"

RIGHTS = {
    "french": {
        "license": "NONE_STATED",
        "rightsNote": "Copyright Eugene F. Fama and Kenneth R. French (stated in every file). The library grants no explicit redistribution licence.",
        "redistributionInPublicRepo": False,
        "researchUse": "PUBLIC_DOWNLOAD_FOR_RESEARCH_CUSTOMARY",
    },
    "aqr": {
        "license": "AQR_TERMS_OF_USE",
        "rightsNote": "aqr.com Terms of Use: 'You may not reproduce, modify, copy, ... distribute ... or publish any information obtained from this Website without AQR's express prior written consent.'",
        "redistributionInPublicRepo": False,
        "researchUse": "PERSONAL_RESEARCH_READ_ONLY",
    },
    "jkp": {
        "license": "CC-BY-NC-4.0",
        "rightsNote": "jkpfactors.com data page links CC BY-NC 4.0; code MIT. Underlying CRSP/Compustat licences are WRDS's. Redistribution permitted only non-commercially with attribution.",
        "redistributionInPublicRepo": False,
        "researchUse": "PERMITTED_NONCOMMERCIAL_WITH_ATTRIBUTION",
    },
    "osap": {
        "license": "CC-BY-4.0",
        "rightsNote": "Hugging Face dataset card licence cc-by-4.0 (Chen & Zimmermann 2022, CFR). Portfolio returns only; firm-level files not captured.",
        "redistributionInPublicRepo": True,
        "researchUse": "PERMITTED_WITH_ATTRIBUTION",
    },
    "brk": {
        "license": "COPYRIGHT_BERKSHIRE_HATHAWAY",
        "rightsNote": "Shareholder letters and annual reports are copyrighted documents. Published numerical facts may be transcribed with citation; the documents are not redistributed.",
        "redistributionInPublicRepo": False,
        "researchUse": "PUBLIC_DOCUMENT_READ_AND_CITE",
    },
}

DATE_RE = re.compile(r"^\s*(\d{4}|\d{6}|\d{8})\s*,")
SENTINELS = {"-99.99", "-999", "-99.990", "-999.00"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def headers_meta(path: pathlib.Path) -> dict:
    hp = path.with_name(path.name + ".headers")
    out = {}
    if hp.exists():
        for line in hp.read_text(errors="ignore").splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                k = k.strip().lower()
                if k in {"last-modified", "date", "etag", "content-length"}:
                    out[k] = v.strip()
    return out


def freq_of(token: str) -> str:
    return {4: "annual", 6: "monthly", 8: "daily"}[len(token)]


def iso(token: str) -> str:
    if len(token) == 4:
        return token
    if len(token) == 6:
        return f"{token[:4]}-{token[4:]}"
    return f"{token[:4]}-{token[4:6]}-{token[6:]}"


def french_tables(text: str):
    """Split a French CSV into titled tables; return notes and per-table metadata."""
    lines = text.splitlines()
    notes, tables = [], []
    title, columns, dates, sentinel, ncells = None, None, [], 0, 0
    seen_data = False

    def flush():
        if columns is not None and dates:
            tables.append({
                "table": (title or "(untitled first table)").strip(),
                "columns": columns,
                "frequency": freq_of(dates[0]),
                "first": iso(dates[0]),
                "last": iso(dates[-1]),
                "rows": len(dates),
                "missingSentinelCells": sentinel,
                "cells": ncells,
            })

    pending_title = None
    for raw in lines:
        line = raw.rstrip()
        m = DATE_RE.match(line)
        if m:
            if columns is None:  # headerless table (e.g. ME_Breakpoints)
                columns, title = [], pending_title
            seen_data = True
            parts = [p.strip() for p in line.split(",")]
            dates.append(m.group(1))
            vals = parts[1:]
            ncells += len(vals)
            sentinel += sum(v in SENTINELS for v in vals)
            continue
        if line.lstrip().startswith(",") or line.lower().lstrip().startswith("date,"):
            flush()
            columns = [c.strip() for c in line.split(",")[1:]]
            title, dates, sentinel, ncells = pending_title, [], 0, 0
            if not seen_data and pending_title and notes and notes[-1] == pending_title:
                notes.pop()
            pending_title = None
            continue
        if line.strip():
            if not seen_data and columns is None:
                notes.append(line.strip())
            pending_title = line.strip()
        elif not seen_data and columns is None:
            pending_title = None
    flush()
    return notes, tables


def inspect_french(raw: pathlib.Path):
    for path in sorted((raw / "french").glob("*.zip")):
        data = path.read_bytes()
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            members = zf.infolist()
            texts = [(m, zf.read(m).decode("latin-1")) for m in members]
        member_meta, table_rows, notes_all = [], [], []
        for m, text in texts:
            notes, tables = french_tables(text)
            notes_all.extend(notes)
            member_meta.append({"member": m.filename, "memberDate": "%04d-%02d-%02d" % m.date_time[:3],
                                "bytes": m.file_size, "tables": len(tables)})
            for t in tables:
                table_rows.append({"member": m.filename, **t})
        vint = next((re.search(r"(\d{6}) (CRSP|Bloomberg)", n).groups() for n in notes_all
                     if re.search(r"\d{6} (CRSP|Bloomberg)", n)), (None, None))
        bloomberg = vint[1] == "Bloomberg"
        yield {
            "family": "french",
            "localName": path.name,
            "url": FRENCH_BASE + path.name,
            "sha256": sha256_bytes(data),
            "bytes": len(data),
            "http": headers_meta(path),
            "members": member_meta,
            "vendorVintage": {"database": vint[1], "databaseVintage": vint[0], "memberDate": member_meta[0]["memberDate"] if member_meta else None},
            "headerNotes": notes_all[:40],
            "mentionsBloomberg": bloomberg,
            "withoutDividends": "Wout_Div" in path.name,
        }, table_rows


def xl_date(v):
    import datetime as dt
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, str) and re.match(r"^\d{2}/\d{2}/\d{4}$", v.strip()):
        mm, dd, yy = v.strip().split("/")
        return f"{yy}-{mm}-{dd}"
    return None


def inspect_aqr(raw: pathlib.Path):
    import openpyxl
    for path in sorted((raw / "aqr").glob("*.xlsx")):
        data = path.read_bytes()
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        sheets, table_rows, notes = [], [], []
        for ws in wb.worksheets:
            header, coverage, first, last, nrows = None, {}, None, None, 0
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if header is None:
                    cells = [c for c in row if c not in (None, "")]
                    if row and isinstance(row[0], str) and row[0].strip().upper() == "DATE":
                        header = [str(c).strip() if c is not None else "" for c in row]
                        continue
                    if cells and len(notes) < 60 and ws.title == wb.sheetnames[0]:
                        notes.append(" | ".join(str(c) for c in cells)[:400])
                    if i > 60:
                        break
                    continue
                d = xl_date(row[0]) if row else None
                if d is None:
                    continue
                nrows += 1
                first = first or d
                last = d
                for name, v in zip(header[1:], row[1:]):
                    if name and isinstance(v, (int, float)):
                        c = coverage.setdefault(name, [d, d, 0])
                        c[1] = d
                        c[2] += 1
            sheets.append({"sheet": ws.title, "hasDateTable": header is not None, "rows": nrows,
                           "first": first, "last": last, "series": len(coverage)})
            for name, (f, l, n) in coverage.items():
                table_rows.append({"member": ws.title, "table": name, "columns": [], "frequency":
                                   "daily" if "Daily" in path.name else "monthly", "first": f, "last": l,
                                   "rows": n, "missingSentinelCells": None, "cells": n})
        yield {
            "family": "aqr",
            "localName": path.name,
            "url": AQR_BASE + path.name,
            "sha256": sha256_bytes(data),
            "bytes": len(data),
            "http": headers_meta(path),
            "sheets": sheets,
            "headerNotes": notes,
            "vendorVintage": {"note": "AQR reconstructs the full history each time the portfolios are updated (stated in file)."},
        }, table_rows


def inspect_jkp(raw: pathlib.Path):
    for path in sorted((raw / "jkp").glob("*.zip")):
        data = path.read_bytes()
        name = path.name
        rel = name[len("portfolios_"):] if name.startswith("portfolios_") else name
        url = JKP_BASE + ("portfolios/" if name.startswith("portfolios_") else "") + rel
        table_rows, members = [], []
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for m in zf.infolist():
                members.append({"member": m.filename, "memberDate": "%04d-%02d-%02d" % m.date_time[:3], "bytes": m.file_size})
                with zf.open(m) as fh:
                    reader = csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8"))
                    cols = reader.fieldnames
                    cov = {}
                    for r in reader:
                        key = (r["location"], r["name"], r.get("pf", ""), r.get("direction", ""))
                        c = cov.setdefault(key, [r["date"], r["date"], 0, 0, None])
                        c[0] = min(c[0], r["date"])
                        c[1] = max(c[1], r["date"])
                        c[2] += 1
                        c[3] += 1 if r["ret"] in ("", "NA", "nan") else 0
                        ns = r.get("n_stocks") or r.get("n")
                        if ns not in (None, "", "NA"):
                            v = int(float(ns))
                            c[4] = v if c[4] is None else min(c[4], v)
                    for (loc, nm, pf, direction), (f, l, n, miss, nmin) in cov.items():
                        table_rows.append({"member": m.filename, "table": f"{loc}:{nm}" + (f":pf{pf}" if pf else ""),
                                           "columns": cols, "frequency": "monthly", "first": f, "last": l, "rows": n,
                                           "missingSentinelCells": miss, "cells": n, "direction": direction,
                                           "minStocksInPortfolio": nmin})
        yield {
            "family": "jkp",
            "localName": name,
            "url": url.replace("[", "%5B").replace("]", "%5D"),
            "sha256": sha256_bytes(data),
            "bytes": len(data),
            "http": headers_meta(path),
            "members": members,
            "vendorVintage": {"memberDate": members[0]["memberDate"] if members else None},
        }, table_rows


def inspect_osap(raw: pathlib.Path):
    import pyarrow.parquet as pq
    for path in sorted((raw / "osap").iterdir()):
        if path.suffix == ".headers" or path.name == "hfmeta.json":
            continue
        data = path.read_bytes()
        original = path.name.replace("Portfolios_Full_Sets_OP_", "Portfolios/Full Sets OP/").replace(
            "Portfolios_Full_Sets_Alt_", "Portfolios/Full Sets Alt/").replace("Release_Notes_", "Release Notes ")
        row = {"family": "osap", "localName": path.name, "url": OSAP_BASE + original.replace(" ", "%20"),
               "sha256": sha256_bytes(data), "bytes": len(data), "http": {},
               "vendorVintage": {"huggingFaceRevision": OSAP_REV, "release": "2026-10-28 (October 2026)"}}
        table_rows = []
        if path.suffix == ".parquet":
            t = pq.read_table(path)
            cols = t.column_names
            row["columns"] = cols
            row["rows"] = t.num_rows
            if "signalname" in cols and "date" in cols:
                sig = t.column("signalname").to_pylist()
                dates = [str(d)[:10] for d in t.column("date").to_pylist()]
                ports = t.column("port").to_pylist() if "port" in cols else [""] * len(sig)
                cov = {}
                for s, p, d in zip(sig, ports, dates):
                    c = cov.setdefault((s, p), [d, d, 0])
                    c[0] = min(c[0], d)
                    c[1] = max(c[1], d)
                    c[2] += 1
                for (s, p), (f, l, n) in cov.items():
                    table_rows.append({"member": path.name, "table": f"{s}:{p}", "columns": [], "frequency": "monthly",
                                       "first": f, "last": l, "rows": n, "missingSentinelCells": None, "cells": n})
            elif "date" in cols:
                dates = sorted(str(d)[:10] for d in t.column("date").to_pylist())
                row["first"], row["last"] = dates[0], dates[-1]
        yield row, table_rows


def inspect_brk(raw: pathlib.Path):
    import subprocess
    for path in sorted((raw / "brk").iterdir()):
        if path.suffix not in {".pdf", ".html"} or path.name.startswith(("links", "letters")):
            continue
        data = path.read_bytes()
        stem = path.stem
        if stem.startswith("letter_"):
            year = int(stem.split("_")[1])
            if year <= 1997:
                url = f"{BRK_BASE}letters/{year}.html"
            else:
                url = {1998: "letters/1998pdf.pdf", 1999: "letters/final1999pdf.pdf", 2000: "letters/2000pdf.pdf",
                       2001: "letters/2001pdf.pdf", 2002: "letters/2002pdf.pdf"}.get(year, f"letters/{year}ltr.pdf")
                url = BRK_BASE + url
        else:
            year = int(stem[:4])
            url = f"{BRK_BASE}{year}ar/{year}ar.pdf"
        pages = None
        if path.suffix == ".pdf":
            info = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True).stdout
            m = re.search(r"Pages:\s+(\d+)", info)
            pages = int(m.group(1)) if m else None
        yield {"family": "brk", "localName": path.name, "url": url, "sha256": sha256_bytes(data), "bytes": len(data),
               "http": {}, "documentYear": year, "pages": pages}, []


def main() -> int:
    raw = pathlib.Path(sys.argv[1])
    out_manifest = HERE / "sources" / "source-manifest.jsonl"
    out_cov = HERE / "sources" / "table-coverage.csv.gz"
    capture = json.loads((raw / "capture.json").read_text())
    manifest, coverage = [], []
    for fn in (inspect_french, inspect_aqr, inspect_jkp, inspect_osap, inspect_brk):
        for row, tables in fn(raw):
            fam = row["family"]
            row["capturedAt"] = capture[fam]
            row.update({k: v for k, v in RIGHTS[fam].items()})
            row["rawCommitted"] = False
            manifest.append(row)
            for t in tables:
                coverage.append({"family": fam, "file": row["localName"], **{k: t.get(k) for k in (
                    "member", "table", "frequency", "first", "last", "rows", "missingSentinelCells", "cells",
                    "direction", "minStocksInPortfolio")}})
    if out_manifest.exists():  # a pinned digest is never overwritten: a new vendor vintage is a new manifest and a new spec
        old = {json.loads(x)["localName"]: json.loads(x)["sha256"] for x in out_manifest.read_text().splitlines() if x.strip()}
        changed = sorted(r["localName"] for r in manifest if r["localName"] in old and old[r["localName"]] != r["sha256"])
        if changed:
            raise SystemExit(f"REFUSED: PINNED_DIGEST_WOULD_CHANGE {changed}; record the new vintage in a new manifest file")
    with out_manifest.open("w") as fh:
        for row in manifest:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    keys = ["family", "file", "member", "table", "frequency", "first", "last", "rows", "missingSentinelCells",
            "cells", "direction", "minStocksInPortfolio"]
    import gzip
    with gzip.GzipFile(out_cov, "wb", compresslevel=9, mtime=0) as gz, io.TextIOWrapper(gz, newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, lineterminator="\n")
        w.writeheader()
        for r in sorted(coverage, key=lambda r: (r["family"], r["file"], str(r["member"]), str(r["table"]))):
            w.writerow(r)
    print(json.dumps({"files": len(manifest), "tables": len(coverage)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
