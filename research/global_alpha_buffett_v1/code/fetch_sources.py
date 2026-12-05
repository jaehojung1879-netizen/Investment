"""Re-capture the external academic sources registered in sources/source-manifest.jsonl (and its addenda).

Outcome-free: downloads bytes and records SHA-256 and HTTP headers. It never parses
returns. Vendor files are revised in place (French: every CRSP update; AQR: "reconstructs
the full history each time"), so a re-capture is a NEW VINTAGE and its hash is expected
to differ from the registered one. Comparing vintages is a data-integrity question, not a
performance computation.

Usage: python -I research/global_alpha_buffett_v1/code/fetch_sources.py OUT_DIR [--family french|aqr|jkp|osap|brk]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import time
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parents[1]
MANIFEST = HERE / "sources" / "source-manifest.jsonl"


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--family")
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    rows = [json.loads(line) for m in [MANIFEST, *sorted(MANIFEST.parent.glob("source-manifest-addendum-*.jsonl"))]
            for line in m.read_text().splitlines() if line.strip()]
    report = []
    for row in rows:
        if args.family and row["family"] != args.family:
            continue
        dest = out / row["family"] / row["localName"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = row["url"]
        parts = urllib.parse.urlsplit(url)
        url = urllib.parse.urlunsplit(parts._replace(path=urllib.parse.quote(urllib.parse.unquote(parts.path))))
        subprocess.run(["curl", "-s", "-L", "--max-time", "600", "-o", str(dest), url], check=False)
        got = sha256(dest) if dest.exists() else None
        if got and dest.read_bytes()[:2] != b"PK" and dest.suffix == ".zip":
            got = "NOT_A_ZIP"  # JKP answers a wrong path with HTTP 200 and an HTML 'File not found' page
        report.append({"localName": row["localName"], "registered": row["sha256"], "recaptured": got,
                       "identical": got == row["sha256"]})
        time.sleep(0.2)
    print(json.dumps({"files": len(report), "identical": sum(r["identical"] for r in report),
                      "changed": [r["localName"] for r in report if not r["identical"]]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
