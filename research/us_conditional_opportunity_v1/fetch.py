"""Download the public raw inputs into <raw_dir>. Raw files are not committed
(redistribution terms); their SHA-256 are recorded in results/results.json.

Usage: python3 fetch.py <raw_dir>
Some files come from repository caches; FRED was refusing automated requests
when this study ran, so BAA, GS10 and DEXKOUS are copied from the repository.
"""
import shutil
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FMD = "https://www.stlouisfed.org/-/media/project/frbstl/stlouisfed/research/fred-md/"
PHIL = "https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data/real-time-data/data-files/xlsx/"
FILES = {
    "french/F-F_Research_Data_Factors.zip": FRENCH + "F-F_Research_Data_Factors_CSV.zip",
    "french/F-F_Research_Data_Factors_daily.zip": FRENCH + "F-F_Research_Data_Factors_daily_CSV.zip",
    "french/F-F_Research_Data_5_Factors_2x3.zip": FRENCH + "F-F_Research_Data_5_Factors_2x3_CSV.zip",
    "french/F-F_Momentum_Factor.zip": FRENCH + "F-F_Momentum_Factor_CSV.zip",
    "french/12_Industry_Portfolios.zip": FRENCH + "12_Industry_Portfolios_CSV.zip",
    "french/12_Industry_Portfolios_daily.zip": FRENCH + "12_Industry_Portfolios_daily_CSV.zip",
    "french/30_Industry_Portfolios_CSV.zip": FRENCH + "30_Industry_Portfolios_CSV.zip",
    "french/10_Portfolios_Prior_12_2.zip": FRENCH + "10_Portfolios_Prior_12_2_CSV.zip",
    "french/10_Portfolios_Prior_12_2_Daily_CSV.zip": FRENCH + "10_Portfolios_Prior_12_2_Daily_CSV.zip",
    "french/Portfolios_Formed_on_VAR_CSV.zip": FRENCH + "Portfolios_Formed_on_VAR_CSV.zip",
    "fredmd/historical_fred-md.zip": FMD + "historical_fred-md.zip",
    "fredmd/vint_2015_2025.zip": FMD + "historical-vintages-of-fred-md-2015-01-to-2025-12.zip",
    "fredmd/appendix.zip": FMD + "fred-md_appendix0324.zip",
    "rtdsm/employMvMd.xlsx": PHIL + "employMvMd.xlsx",
    "fred/DTB3.csv": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3",
    "issuer/spy_navhist.xlsx": "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/navhist-us-en-spy.xlsx",
}
for _m in ("01", "02", "03", "04", "05", "06", "07", "09", "10", "11"):
    FILES[f"fredmd/2026-{_m}-md.csv"] = FMD + f"monthly/2026-{_m}-md.csv"
CACHED = {
    "fred/fred-BAA-current.csv.gz": "research/market_valuation_macro_overlay_v1/data/raw/fred-BAA-current.csv.gz",
    "fred/fred-GS10-current.csv.gz": "research/market_valuation_macro_overlay_v1/data/raw/fred-GS10-current.csv.gz",
    "fred/DEXKOUS_repo.csv": "data/kr-market-risk-anatomy-v1/sources/FRED_DEXKOUS/normalized.csv",
}


def main(raw):
    raw = Path(raw)
    for rel, url in FILES.items():
        p = raw / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            continue
        req = urllib.request.Request(url, headers={"User-Agent": "research-script"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                p.write_bytes(r.read())
            print("ok", rel)
        except Exception as e:  # noqa: BLE001
            print("FAILED", rel, e)
    for rel, src in CACHED.items():
        p = raw / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / src, p)


if __name__ == "__main__":
    main(sys.argv[1])
