"""Locate first US Item 2.02 on known case dates. Verify subjects directly."""

import os

import json, time, sys, urllib.request as u
from pathlib import Path
from collect import ids

dates = {
    "META": ["2023-02-01", "2024-02-01", "2025-01-29"],
    "SNAP": ["2023-01-31", "2025-02-04"],
    "NVDA": ["2023-05-24", "2023-08-23", "2024-02-21"],
    "AVGO": ["2024-06-12"],
    "AMD": ["2023-05-02", "2024-01-30"],
    "MU": ["2022-09-29", "2023-06-28", "2024-03-20"],
    "COST": ["2022-09-22"],
    "MSFT": ["2023-01-24"],
    "V": ["2022-01-27"],
    "MA": ["2022-01-27"],
    "PYPL": ["2022-02-01", "2023-02-09"],
    "ZM": ["2021-03-01"],
    "NFLX": ["2022-04-19"],
}
if __name__ == "__main__":
    root = Path(sys.argv[1])

    def grab(url, p):
        if not p.exists():
            time.sleep(0.4)
            p.write_bytes(
                u.urlopen(
                    u.Request(
                        url,
                        headers={"User-Agent": os.environ["SEC_USER_AGENT"]},
                    ),
                    timeout=20,
                ).read()
            )
        return p.read_bytes()

    for t, days in dates.items():
        cik = ids[t]
        try:
            a = json.loads(grab(f"https://data.sec.gov/submissions/CIK{cik:010}.json", root / (t + ".sub")))["filings"][
                "recent"
            ]
            if t in ("META", "NFLX"):
                older = json.loads(
                    grab(f"https://data.sec.gov/submissions/CIK{cik:010}-submissions-001.json", root / (t + ".old"))
                )
                a = {k: a[k] + older[k] for k in a}
            for j, d in enumerate(a["filingDate"]):
                if (
                    a["form"][j] != "8-K"
                    or "2.02" not in a["items"][j]
                    or (d not in days and a["reportDate"][j] not in days)
                ):
                    continue
                acc = a["accessionNumber"][j]
                url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/"
                print(t, d, a["acceptanceDateTime"][j], url + a["primaryDocument"][j], flush=True)
                try:
                    grab(url + acc + ".txt", root / (t + d + ".8k"))
                except Exception as e:
                    print(t, e)
        except Exception as e:
            print(t, e)
