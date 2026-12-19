"""Download public inputs into a raw directory (not committed: redistribution limits).

Every file is saved verbatim; SOURCES.csv in the study records URL, size, sha256
and capture time. Only public, unauthenticated endpoints are used.
"""
import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"
FRED_IDS = [
    "DGS10", "DGS2", "DTB3", "DGS3MO", "DFF", "DBAA", "DAAA", "VIXCLS", "DCOILWTICO",
    "DFII10", "T10YIE", "CPIAUCNS", "CPILFENS", "UNRATE", "PAYEMS", "INDPRO",
    "DTWEXBGS", "NFCI", "BAA", "GS10", "TB3MS", "USREC",
]
PHIL = "https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data/real-time-data/data-files/xlsx/{}"
PHIL_FILES = ["employMvMd.xlsx", "iptMvMd.xlsx", "ncprofatwMvQd.xlsx"]
FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/{}_CSV.zip"
FRENCH_FILES = [
    "F-F_Research_Data_Factors", "F-F_Momentum_Factor", "10_Portfolios_Prior_12_2",
    "12_Industry_Portfolios", "Portfolios_Formed_on_ME", "F-F_Research_Data_5_Factors_2x3",
]
EMV = "https://www.policyuncertainty.com/media/EMV_Data.xlsx"
SSGA_SPY = "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/navhist-us-en-spy.xlsx"
FREDMD = "https://files.stlouisfed.org/files/htdocs/fred-md/monthly/current.csv"


def get(url, path, ok=lambda b: len(b) > 200):
    for attempt in range(6):
        r = subprocess.run(["curl", "-s", "-L", "--max-time", "90", url], capture_output=True)
        body = r.stdout
        if r.returncode == 0 and ok(body) and b"Access Denied" not in body[:400]:
            path.write_bytes(body)
            return True
        time.sleep(8 * (attempt + 1))
    return False


def main(raw):
    raw = Path(raw)
    raw.mkdir(parents=True, exist_ok=True)
    jobs = [(FRED.format(i), raw / "fred" / f"{i}.csv") for i in FRED_IDS]
    jobs += [(PHIL.format(f), raw / "rtdsm" / f) for f in PHIL_FILES]
    jobs += [(FRENCH.format(f), raw / "french" / f"{f}.zip") for f in FRENCH_FILES]
    jobs += [(EMV, raw / "emv" / "EMV_Data.xlsx"), (SSGA_SPY, raw / "issuer" / "spy_navhist.xlsx"),
             (FREDMD, raw / "fredmd" / "current.csv")]
    log = []
    for url, path in jobs:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > 200 and b"Access Denied" not in path.read_bytes()[:400]:
            status = "CACHED"
        else:
            status = "OK" if get(url, path) else "FAILED"
            time.sleep(4)
        entry = {"url": url, "file": str(path.relative_to(raw)), "status": status}
        if path.exists() and status != "FAILED":
            b = path.read_bytes()
            entry.update(bytes=len(b), sha256=hashlib.sha256(b).hexdigest(),
                         captured=datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat())
        log.append(entry)
        print(status, url, flush=True)
    (raw / "fetch-log.json").write_text(json.dumps(log, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
