from refs import grab
from pathlib import Path
import concurrent.futures as cf, time, sys


def run(names):
    Path("px").mkdir(exist_ok=True)
    with cf.ThreadPoolExecutor(5) as e:
        for k in names:
            p = "px/" + k
            if not Path(p).exists():
                start = 946684800 if k in "SPY RSP QQQ QQQE SPMO QQQA KRW=X".split() else 1514764800
                e.submit(
                    grab,
                    (
                        p,
                        f"https://query1.finance.yahoo.com/v8/finance/chart/{k}?period1={start}&period2=1796083200&interval=1d&events=div%2Csplits",
                    ),
                )
                time.sleep(0.20)


if __name__ == "__main__":
    run(sys.argv[1:])
