import requests, json, pandas as pd, time
from pathlib import Path
import xml.etree.ElementTree as et

f = Path("qsec")
if not f.exists():
    f.write_bytes(
        requests.get("https://data.sec.gov/submissions/CIK0001067839.json").content
    )
x = pd.DataFrame(json.load(open(f))["filings"]["recent"])
rows = []
for r in x.query("form=='NPORT-P' & filingDate<='2026-11-30'").itertuples():
    u = (
        "https://www.sec.gov/Archives/edgar/data/1067839/"
        + r.accessionNumber.replace("-", "")
        + "/primary_doc.xml"
    )
    p = Path(r.accessionNumber + ".xml")
    if not p.exists():
        time.sleep(0.35)
        a = requests.get(u, timeout=25)
        if a.status_code != 200:
            print(a.status_code, r.reportDate)
            continue
        p.write_bytes(a.content)
    doc = et.parse(p)
    for v in doc.findall(".//{*}invstOrSec"):
        t = v.find(".//{*}ticker")
        rows.append(
            [
                r.reportDate,
                r.filingDate,
                v.findtext("{*}name"),
                v.findtext("{*}cusip"),
                t.get("value") if t is not None else "",
                float(v.findtext("{*}pctVal")) / 100,
                u,
            ]
        )
pd.DataFrame(
    rows, columns=["asof", "public", "name", "cusip", "ticker", "weight", "url"]
).to_csv("qqq.csv", index=False)
