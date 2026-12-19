from pathlib import Path
import urllib.request as u, concurrent.futures as cf


def grab(kv):
    k, v = kv
    try:
        if Path(k).exists():
            return
        req = u.Request(
            v, headers={"User-Agent": "Investment Lab research jaehojung1879-netizen@users.noreply.github.com"}
        )
        with u.urlopen(req, timeout=60) as r:
            b = r.read()
            Path(k).write_bytes(b)
            print(k, len(b), b[:26], r.url[:110], flush=True)
    except Exception as e:
        print(k, e, flush=True)


urls = {
    "nd.pdf": "https://indexes.nasdaq.com/docs/NDXE%20Performance%20Update_Dec%202025.pdf",
    "sd.pdf": "https://www.spglobal.com/spdji/en/documents/performance-reports/dashboard-sp-500-factor-2025-12.pdf",
    "mom.pdf": "https://www.spglobal.com/spdji/en/documents/methodologies/methodology-sp-momentum-indices.pdf",
    "ndwa.pdf": "https://indexes.nasdaq.com/docs/methodology_NDXDWA.pdf",
    "ndx.pdf": "https://indexes.nasdaq.com/docs/methodology_NDX.pdf",
    "pros.htm": "https://www.sec.gov/Archives/edgar/data/1378872/000119312526502868/d883237d497k.htm",
    "nt.htm": "https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets",
    "gics": "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv",
    "faq.pdf": "https://indexes.nasdaq.com/docs/2026_NDX_Changes_FAQ.pdf",
}
if __name__ == "__main__":
    with cf.ThreadPoolExecutor(3) as e:
        list(e.map(grab, urls.items()))
