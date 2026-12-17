"""Local-only public source cache."""

import json, time, requests, concurrent.futures
from pathlib import Path
import os

P = Path(os.environ.get("FC_CACHE", "/tmp/contrafund"))
P.mkdir(exist_ok=True)


def download(name, url):
    path = P / name
    if path.exists():
        return path.read_bytes()
    try:
        r = requests.get(
            url,
            headers={
                "User-Agent": os.environ.get("SEC_AGENT", "Investment research (jaehojung1879-netizen/Investment)")
                if "sec.gov/" in url
                else "Mozilla/5.0"
            },
            timeout=35,
        )
        if r.ok and not r.content.startswith(b"<html"):
            path.write_bytes(r.content)
            return r.content
        print(name, r.status_code, flush=True)
    except requests.RequestException as exc:
        print(exc)
    return b""


def filings():
    j = json.loads(download("sec.json", "https://data.sec.gov/submissions/CIK0000024238.json"))["filings"]
    assert not j["files"]
    for row in zip(*j["recent"].values()):
        a = dict(zip(j["recent"], row))
        if a["form"].startswith("NPORT-P") and a["filingDate"] <= "2026-12-16":
            yield a


def sec(a):
    key = a["accessionNumber"].replace("-", "")
    url = f"https://www.sec.gov/Archives/edgar/data/24238/{key}/"
    data = download(key + ".xml", url + "primary_doc.xml")
    if b"S000006037" in data:
        print(a["reportDate"], key, flush=True)
        if a["reportDate"] in ("2024-09-30", "2025-03-31", "2025-09-30", "2026-03-31"):
            download(key + ".htm", url + "QTLY_22_" + a["reportDate"].replace("-", "") + ".htm")


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for a in filings():
            pool.submit(sec, a)
            time.sleep(0.45)
