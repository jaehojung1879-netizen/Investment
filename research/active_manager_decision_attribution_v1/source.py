import json
from xml.etree import ElementTree as ET
from pathlib import Path
import pandas as pd
from collect import P, filings

mapping = json.loads(
    (Path(__file__).resolve().parents[1] / "us_rank_independent_check_v1/inputs/openfigi-cusip-map.json").read_text()
)
if Path("extra.json").exists():
    mapping.update(json.loads(Path("extra.json").read_text()))


def read():
    rows = []
    funds = []
    for a in filings():
        key = a["accessionNumber"].replace("-", "")
        path = P / (key + ".xml")
        assert path.exists(), key
        if b"S000006037" not in path.read_bytes():
            continue
        x = ET.parse(path)
        for el in x.iter():
            el.tag = el.tag.split("}")[-1]
        assert x.findtext(".//regCik").lstrip("0") == "24238" and x.findtext(".//genInfo/seriesId") == "S000006037"
        d = x.findtext(".//repPdDate")
        r = x.find('.//monthlyTotReturn[@classId="C000016601"]')
        assert r is not None and d == a["reportDate"]
        flow = [x.find(f".//mon{i}Flow").attrib for i in range(1, 4)]
        funds.append(
            dict(
                date=d,
                key=key,
                accepted=a["acceptanceDateTime"],
                filed=a["filingDate"],
                form=a["form"],
                nav=float(x.findtext(".//netAssets")),
                cash=float(x.findtext(".//cshNotRptdInCorD", "0")),
                flow=sum(float(t["sales"]) - float(t["redemption"]) for t in flow),
                reinvest=sum(float(t["reinvestment"]) for t in flow),
                ret=(1 + pd.Series(r.attrib).filter(regex="rtn").astype(float) / 100).prod() - 1,
            )
        )
        for h in x.findall(".//invstOrSec"):
            g = h.findtext
            c = g("cusip")
            rows.append(
                dict(
                    key=key,
                    date=d,
                    c=c,
                    t=(mapping.get(c) or "").replace("/", "-") or None,
                    name=g("name"),
                    q=float(g("balance")),
                    value=float(g("valUSD")),
                    pct=float(g("pctVal")),
                    country=g("invCountry"),
                    cat=g("assetCat"),
                    private=g("isRestrictedSec"),
                    level=g("fairValLevel"),
                    side=g("payoffProfile"),
                    currency=g("curCd"),
                    units=g("units"),
                )
            )
    f = pd.DataFrame(funds).sort_values("accepted")
    f.to_csv(P / "filings.csv", index=False)
    f = f.drop_duplicates("date").set_index("date")
    h = pd.DataFrame(rows)
    h = h[h.key.isin(f.key)]
    h.to_csv(P / "raw.csv", index=False)
    return f, h.query(
        'cat=="EC" and side=="Long" and country=="US" and currency=="USD" and private=="N" and units=="NS" and level=="1"'
    ).copy()


if __name__ == "__main__":
    f, h = read()
    print(len(f), h.shape, h.t.nunique(), h.dropna(subset=["t"]).groupby("date").pct.sum().describe())
    print(h[h.t.isna()].groupby("c").agg({"name": "last", "pct": "sum"}).nlargest(45, "pct"))
