from refs import grab
from pathlib import Path
import time, concurrent.futures as cf


def download(names):
    Path("prices").mkdir(exist_ok=True)
    with cf.ThreadPoolExecutor(6) as e:
        for x in names:
            if Path("prices", x).exists():
                continue
            e.submit(
                grab,
                (
                    "prices/" + x,
                    "https://query1.finance.yahoo.com/v8/finance/chart/"
                    + x
                    + "?period1=725846400&period2=1577923200&interval=1d&events=div%2Csplits",
                ),
            )
            time.sleep(0.24)


if __name__ == "__main__":
    download(
        ["KRW=X", "SPY", "QQQ", "SPMO"]
        + sorted(p.name for p in Path("../ix/px").iterdir() if p.name not in ["KRW=X", "SPY", "QQQ", "SPMO"])
    )
