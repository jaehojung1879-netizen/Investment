"""Post-lock timing audit, not a replacement for H3. Preserve only document IDs."""

import os

from pathlib import Path
import time, sys, json, re, urllib.request as u
import pandas as pd
from bs4 import BeautifulSoup
from collect import ids

root = Path(sys.argv[1])
dest = root.parent / "tables"


def get(url, p):
    if not p.exists():
        time.sleep(0.26)
        p.write_bytes(
            u.urlopen(
                u.Request(
                    url,
                    headers={"User-Agent": os.environ["SEC_USER_AGENT"]},
                ),
                timeout=30,
            ).read()
        )
    return p.read_bytes()


def find(t, lo, hi):
    c = ids[t]
    r = json.loads(get(f"https://data.sec.gov/submissions/CIK{c:010}.json", root / (t + ".sub")))
    a = [r["filings"]["recent"]]
    for f in r["filings"]["files"]:
        if f["filingTo"] >= lo and f["filingFrom"] <= hi:
            a.append(json.loads(get("https://data.sec.gov/submissions/" + f["name"], root / f["name"])))
    for z in a:
        for i, date in enumerate(z["filingDate"]):
            if not lo < date <= hi or z["form"][i] != "8-K" or "2.02" not in z["items"][i]:
                continue
            acc = z["accessionNumber"][i]
            url = f"https://www.sec.gov/Archives/edgar/data/{c}/{acc.replace('-', '')}/"
            s = get(url + acc + ".txt", root / (acc + ".txt")).decode(errors="replace")
            for doc in s.split("<DOCUMENT>"):
                if "<TYPE>EX-99" not in doc:
                    continue
                link = url + re.search(r"<FILENAME>(\S+)", doc)[1]
                text = " ".join(BeautifulSoup(doc.split("<TEXT>")[-1].split("</DOCUMENT>")[0], "lxml").stripped_strings)
                text = " ".join(text.split())
                print(t, hi, date, link, text[:180], flush=True)
                yield dict(t=t, annual=hi, date=date, utc=z["acceptanceDateTime"][i], url=link, lead=text[:550])
                break


if __name__ == "__main__":
    aft = pd.read_csv(dest / "events.csv").drop(columns="end")
    ann = pd.read_csv(dest / "annual.csv")
    receipts = []
    for r in aft.merge(ann[["t", "acc", "end"]], on=["t", "acc"]).itertuples():
        try:
            receipts.extend(find(r.t, r.end, r.day))
        except Exception as exc:
            print("Failed", r.t, r.day, exc, flush=True)
    pd.DataFrame(receipts).to_csv(dest / "candidates.csv", index=False)
