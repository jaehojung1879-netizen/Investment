import json, time
from collect import P, download


def old():
    j = json.loads((P / "sec.json").read_text())["filings"]["recent"]
    for row in zip(*j.values()):
        a = dict(zip(j, row))
        if "2016-12-31" <= a["reportDate"] <= "2019-06-30" and (
            a["form"] in ("N-CSR", "N-CSRS", "N-Q") or a["primaryDocument"] == "QTLY_22_20190331.htm"
        ):
            key = a["accessionNumber"].replace("-", "")
            url = f"https://www.sec.gov/Archives/edgar/data/24238/{key}/" + a["primaryDocument"]
            yield a, download(key + ".htm", url)
            time.sleep(0.35)


if __name__ == "__main__":
    for a, b in old():
        print(a["reportDate"], len(b))
