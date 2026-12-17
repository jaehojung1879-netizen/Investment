"""Download only to the supplied off-repo working directory."""

import os

import sys, time, json, hashlib, urllib.request as u
from pathlib import Path

ids = dict(
    zip(
        "MMM GE NKE PFE AAPL HD PG BA INTC IBM CAT CVX JNJ RTX CSCO KO MCD VZ MRK WMT XOM DIS WBA DOW AMGN HON CRM AMZN SHW NVDA AVGO MU META SNAP MSFT COST V MA PYPL NFLX AMD ZM DD DISold".split(),
        [
            66740,
            40545,
            320187,
            78003,
            320193,
            354950,
            80424,
            12927,
            50863,
            51143,
            18230,
            93410,
            200406,
            101829,
            858877,
            21344,
            63908,
            732712,
            310158,
            104169,
            34088,
            1744489,
            1618921,
            1751788,
            318154,
            773840,
            1108524,
            1018724,
            89800,
            1045810,
            1730168,
            723125,
            1326801,
            1564408,
            789019,
            909832,
            1403161,
            1141391,
            1633917,
            1065280,
            2488,
            1585521,
            30554,
            1001039,
        ],
        strict=True,
    )
)
etfs = "SPY QQQ SPMO DIA XLE XLY XLP XLI XLK XLV XLC XLB SMH XLF 000660.KS 005930.KS 069500.KS 091160.KS 009540.KS 010140.KS 267260.KS 010120.KS KRW=X".split()
if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(exist_ok=True, parents=True)

    def fetch(name, url):
        path = root / name
        if path.exists():
            return
        for i in range(3):
            time.sleep(0.32 * 2**i)
            try:
                req = u.Request(
                    url,
                    headers={"User-Agent": os.environ["SEC_USER_AGENT"]},
                )
                data = u.urlopen(req, timeout=35).read()
                json.loads(data)
                path.write_bytes(data)
                print(name, len(data), flush=True)
                return
            except Exception as exc:
                print(name, exc, flush=True)

    for t, cik in ids.items():
        fetch(t + ".sec", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010}.json")
    for t in list(ids)[:-1] + etfs:
        fetch(
            t + ".px",
            f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?period1=1293840000&period2=1796083200&interval=1d&events=div%2Csplits",
        )
    for f in sorted(root.glob("*.*")):
        if f.suffix in (".px", ".sec"):
            print(f.name, hashlib.sha256(f.read_bytes()).hexdigest())
