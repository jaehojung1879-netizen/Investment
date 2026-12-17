from collect import download, P
from source import read
from concurrent.futures import ThreadPoolExecutor
import time

BASE = ["SPY", "QQQ", "SPMO", "FCNTX", "TRBCX", "AGTHX"]


def fetch(t):
    if (P / (t + ".json")).exists():
        return
    for host in [1, 2]:
        url = f"https://query{host}.finance.yahoo.com/v8/finance/chart/{t}?range=10y&interval=1d&events=div%2Csplits%2CcapitalGains"
        if download(t + ".json", url):
            return


if __name__ == "__main__":
    f, h = read()
    with ThreadPoolExecutor(5) as pool:
        for t in BASE + ["VUG", "XLK"] + list(h.groupby("t").pct.sum().sort_values(ascending=False).index):
            pool.submit(fetch, t)
            time.sleep(0.15)
