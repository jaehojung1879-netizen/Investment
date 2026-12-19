from refs import grab
import json, time, concurrent.futures as cf
from pathlib import Path

series = dict(
    IVV="S000004310", QQQM="S000069448", SPMO="S000050154", QQQA="S000071850", RSP="S000060812", QQQE="S000033634"
)


def run():
    Path("xml").mkdir(exist_ok=True)
    files = {}
    for k, s in series.items():
        q = "query" + k
        grab(
            (
                q,
                "https://efts.sec.gov/LATEST/search-index?q="
                + s
                + "&forms=NPORT-P&dateRange=custom&startdt=2019-01-01&enddt=2026-11-30",
            )
        )
        time.sleep(0.35)
        if not Path(q).exists():
            continue
        for h in json.load(open(q))["hits"]["hits"]:
            a = h["_source"]
            num = a["adsh"]
            c = int(a["ciks"][0])
            files["xml/" + k + "_" + a["period_ending"] + "_" + a["file_date"] + "_" + num + ".xml"] = (
                f"https://www.sec.gov/Archives/edgar/data/{c}/{num.replace('-', '')}/primary_doc.xml"
            )
    with cf.ThreadPoolExecutor(4) as e:
        for x in files.items():
            if not Path(x[0]).exists():
                e.submit(grab, x)
                time.sleep(0.32)


if __name__ == "__main__":
    run()
