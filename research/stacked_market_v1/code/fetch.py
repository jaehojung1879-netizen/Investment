"""무료 공개 자료를 내려받아 data/raw에 저장하고 해시 목록을 남긴다. 원본은 커밋하지 않는다."""
import concurrent.futures as cf
import csv
import hashlib
import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
RAW = HERE / "data" / "raw"
UA = "Mozilla/5.0 (X11; Linux x86_64)"
AQR = "https://www.aqr.com/-/media/AQR/Documents/Insights/Data-Sets/"
FF = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="
BUBA = "https://api.statistiken.bundesbank.de/rest/download/BBEX3/"
STATIC = {
    "aqr_tsmom.xlsx": AQR + "Time-Series-Momentum-Factors-Monthly.xlsx",
    "aqr_comm.xlsx": AQR + "Commodities-for-the-Long-Run-Index-Level-Data-Monthly.xlsx",
    "ff_factors.zip": FF + "F-F_Research_Data_Factors_CSV.zip",
    "ff_countries.zip": FF + "F-F_International_Countries.zip",
    "jst.xlsx": "https://www.macrohistory.net/app/download/9834512569/JSTdatasetR6.xlsx",
    "shiller.xls": "https://img1.wsimg.com/blobby/go/e5e77e0b-59d1-44d9-ab25-4763ac982e53/downloads/ie_data.xls",
    "gold_boe.csv": "https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom=01/Jan/1963"
                    "&Dateto=01/Dec/2026&SeriesCodes=XUDLGPD&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N",
    "gold_frankfurt.csv": BUBA + "D.XAU.DEM.EA.AC.C01?format=csv&lang=en",
    "bis_xru.zip": "https://data.bis.org/static/bulk/WS_XRU_csv_flat.zip",
}
FRED_IDS = ["TB3MS", "DGS10", "GS10", "LTGOVTBD", "DEXKOUS", "IR3TIB01DEM156N", "IR3TIB01EZM156N",
            "INTDSRJPM193N", "IRSTCI01JPM156N", "IR3TIB01JPM156N"]
YAHOO = ["^GSPC", "^SP500TR", "^N225", "^BCOM", "GC=F", "KRW=X", "SPY", "GLD", "IAU", "GLDM", "RSST", "GDE", "RSSB", "NTSX", "BIL",
         "DBC", "AGG", "VT", "SSO", "DJP"]


def curl(url: str, dest: Path, timeout: int = 60) -> str:
    tmp = dest.with_suffix(dest.suffix + ".part")
    agent = [] if "stlouisfed" in url else ["-A", UA]  # FRED는 브라우저를 흉내 낸 이름을 거절한다
    code = subprocess.run(["curl", "-sL", "-m", str(timeout), *agent, "-o", str(tmp), "-w", "%{http_code}", url],
                          capture_output=True, text=True, check=False).stdout
    if code == "200" and tmp.exists() and tmp.stat().st_size > 100:
        tmp.rename(dest)
    else:
        tmp.unlink(missing_ok=True)
    return code


def yahoo(ticker: str) -> str:
    dest = RAW / "yahoo" / f"{ticker.replace('^', '_').replace('=', '-')}.json"
    if dest.exists():
        return "cached"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker.replace('^', '%5E')}?period1=-1500000000&period2=1798000000&interval=1d&events=div"
    code = ""
    for wait in (0, 6, 15, 30, 45):
        time.sleep(wait)
        code = curl(url, dest)
        if code in ("200", "404", "400"):
            break
    time.sleep(1.5)
    return code


def bis_extract() -> None:
    """BIS 원본(450MB)에서 네 통화의 월말 환율만 뽑는다."""
    out = RAW / "bis_fx.csv"
    if out.exists() or not (RAW / "bis_xru.zip").exists():
        return
    rows = []
    with zipfile.ZipFile(RAW / "bis_xru.zip") as z, z.open(z.namelist()[0]) as fh:
        for raw in fh:
            if b",M: Monthly," in raw and b",E: End of period," in raw:
                c = raw.decode("utf-8", "replace").split(",")
                if c[4][:3] in ("KR:", "DE:", "XM:", "JP:"):
                    rows.append(",".join(c[3:9]))
    out.write_text("\n".join(rows) + "\n")


def nport() -> None:
    """SEC N-PORT 분기 자료의 공개 사본. 공용 IP 제한이 있어 하나씩 천천히 받는다."""
    (RAW / "nport").mkdir(exist_ok=True)
    base = "https://huggingface.co/datasets/trader298/sec-nport/resolve/main"
    quarters = [(y, q) for y in range(2019, 2027) for q in range(1, 5) if (2019, 4) <= (y, q) <= (2026, 3)]
    for table in ("FUND_REPORTED_INFO", "MONTHLY_TOTAL_RETURN", "SUBMISSION"):
        for y, q in quarters:
            dest = RAW / "nport" / f"{table}_{y}q{q}.parquet"
            for wait in (0, 10, 20, 40, 60):
                if dest.exists():
                    break
                time.sleep(wait)
                curl(f"{base}/{table}/year={y}/quarter={q}/data.parquet", dest, 120)


def main() -> None:
    (RAW / "yahoo").mkdir(parents=True, exist_ok=True)
    log = {}
    jobs = {k: v for k, v in STATIC.items() if not (RAW / k).exists()}
    jobs.update({f"fred_{i}.csv": FRED + i for i in FRED_IDS if not (RAW / f"fred_{i}.csv").exists()})
    with cf.ThreadPoolExecutor(4) as ex:
        for name, code in zip(jobs, ex.map(lambda kv: curl(kv[1], RAW / kv[0]), jobs.items()), strict=True):
            log[name] = code
    bis_extract()
    nport()
    if "--no-yahoo" not in sys.argv:
        with open(HERE / "data" / "fund_list.csv") as fh:
            tickers = YAHOO + [r["yahoo_ticker"] for r in csv.DictReader(fh) if r["yahoo_ticker"]]
        for t in tickers:
            log["yahoo:" + t] = yahoo(t)
    man = {str(p.relative_to(RAW)): {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size}
           for p in sorted(RAW.rglob("*")) if p.is_file()}
    (HERE / "data" / "manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in log.items() if v not in ("200", "cached")}, indent=1))


if __name__ == "__main__":
    main()
