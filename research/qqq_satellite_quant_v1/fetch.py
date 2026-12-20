import json, gzip, requests, pandas as pd, time, concurrent.futures as futures
from pathlib import Path
from threading import Lock
from urllib.parse import quote

p = Path("cache")
p.mkdir(exist_ok=True)
s = pd.read_csv("352/results/US/candidate-support.csv.gz")
symbols = (
    s[s.reason == "IN_REPLICA"]
    .sort_values("proxyWeight", ascending=False)
    .priceTicker.unique()
)
mat = s[(s.date == "2023-05-05") & (s.industry == "Materials")].priceTicker.tolist()
tick = {x["ticker"]: x["cik_str"] for x in json.load(open("test3")).values()}
for row in json.load(gzip.open("snap.gz"))["snapshots"]:
    for t, r in row["rows"].items():
        if r["cik"]:
            tick[t] = int(r["cik"])
gate = Lock()


def get(t):
    sec = t.startswith("sec_")
    z = t[4:] if sec else t
    dest = p / (t + ".gz")
    if dest.exists():
        return
    if sec and z not in tick:
        return
    for i in range(2):
        if sec:
            with gate:
                time.sleep(0.32)
        url = (
            f"https://data.sec.gov/api/xbrl/companyfacts/CIK{tick[z]:010}.json"
            if sec
            else f"https://query{1 + i}.finance.yahoo.com/v8/finance/chart/{quote(t)}?period1=915148800&period2=1796083200&interval=1d&events=div%2Csplits"
        )
        try:
            r = requests.get(
                url,
                timeout=25,
                headers={
                    "User-Agent": "InvestmentResearchData/1.0" if sec else "Mozilla/5.0"
                },
            )
            if r.ok:
                j = r.json()
                if sec:
                    assert int(j["cik"]) == tick[z]
                else:
                    assert j["chart"]["result"][0]["timestamp"]
                dest.write_bytes(gzip.compress(r.content, compresslevel=3, mtime=0))
                return
            if r.status_code == 404:
                break
        except Exception:
            pass
        time.sleep(0.6)
    print("missing", t, flush=True)


with futures.ThreadPoolExecutor(6) as ex:
    list(
        ex.map(
            get,
            dict.fromkeys(
                ["QQQ", "SPY", "SPMO", "KRW=X", "AMZN", "NVDA", "GOOGL", "AAPL", "MSFT"]
                + ["sec_" + z for z in mat]
                + mat
                + list(symbols)
                + ["sec_" + z for z in list(symbols[:85]) + ["GOOG"]]
            ),
        )
    )
