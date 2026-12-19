"""Ancillary public reference downloads. Run only within the input staging directory."""

from refs import grab
from pathlib import Path
import re, time


def main():
    downloads = {
        "v08": "https://www.sec.gov/Archives/edgar/data/36405/000093247108001222/indexfundsfinal.htm",
        "vsub": "https://data.sec.gov/submissions/CIK0000036405.json",
        "names1": "https://raw.githubusercontent.com/dhhagan/stocks/master/scripts/stock_info.csv",
        "fx2": "https://fred.stlouisfed.org/data/DEXKOUS",
        "hist1": "https://www.spglobal.com/spdji/en/idsexport/file.xls?hostIdentifier=48190c8c-42c4-46af-8d1a-0cd5db894797&selectedModule=PerformanceGraphView&selectedSubModule=Graph&indexId=92024475&languageId=1&currencyCode=USD&returnType=T",
        "facts": "https://www.spglobal.com/spdji/en/idsenhancedfactsheet/file.pdf?calcFrequency=M&force_download=true&hostIdentifier=48190c8c-42c4-46af-8d1a-0cd5db894797&indexId=92024474",
        "invesco": "https://www.invesco.com/us/en/financial-products/etfs/invesco-sp-500-momentum-etf.html",
    }
    for x in downloads.items():
        grab(x)
        time.sleep(0.35)


def other():
    Path("F").mkdir(exist_ok=True)
    archive = Path("../Investment/docs/us-readiness/us-departed-public-price-recovery-v1.json").read_text()
    for u in re.findall('https://raw.githubusercontent.com/[^"]+', archive):
        if "jcwill415" in u:
            grab(("F/" + u.split("/")[-1], u))
            time.sleep(0.15)
    for n in ["0000950109-00-004776", "0000950109-00-004778"]:
        grab(
            (
                "sec/I2000-09-30_" + n,
                "https://www.sec.gov/Archives/edgar/data/1100663/" + n.replace("-", "") + "/" + n + ".txt",
            )
        )
        time.sleep(0.4)


if __name__ == "__main__":
    main()
