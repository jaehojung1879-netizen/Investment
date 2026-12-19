import xml.etree.ElementTree as ET
from pathlib import Path
from filings import series
import pandas as pd, json


def parse():
    a = []
    for p in sorted(Path("xml").glob("*.xml")):
        k, d, f, x = p.stem.split("_")
        r = ET.parse(p)
        for v in r.iter():
            v.tag = v.tag.rsplit("}", 1)[-1]
        if r.findtext(".//seriesId") != series[k] or r.findtext(".//repPdDate") != d:
            print("skip", p, r.findtext(".//seriesId"), r.findtext(".//repPdDate"))
            continue
        for v in r.iter("invstOrSec"):
            if v.findtext("assetCat") == "EC" and v.findtext("units") == "NS" and float(v.findtext("valUSD")) > 0:
                t = v.find("identifiers/ticker")
                cus = v.findtext("cusip")
                isin = v.find("identifiers/isin")
                if not cus or cus in ("000000000", "N/A"):
                    cus = isin.get("value")[2:-1] if isin is not None else v.findtext("name")
                a.append(
                    [
                        k,
                        d,
                        f,
                        x,
                        cus,
                        v.findtext("name"),
                        float(v.findtext("valUSD")),
                        float(v.findtext("balance")),
                        float(v.findtext("pctVal")),
                        t.get("value") if t is not None else None,
                    ]
                )
    b = pd.DataFrame(a, columns="fund date filed accession id name val shares pct sym".split())
    m = json.load(open("openfigi.json"))
    m.update(json.load(open("extra.json")))
    if Path("fix.json").exists():
        m.update(json.load(open("fix.json")))
    b["ticker"] = b.id.map(m).fillna(b.sym)
    b = b.merge(b.groupby(["fund", "date"], as_index=False).filed.min())
    b = b.merge(b.groupby(["fund", "date"], as_index=False).accession.min())
    b.to_csv("h.csv", index=False)
    print(b.groupby("fund").agg({"date": "nunique", "id": "nunique", "ticker": "nunique"}))


if __name__ == "__main__":
    parse()
