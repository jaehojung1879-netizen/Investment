from refs import grab
import json, pandas as pd, time

frames = []
for cik, files in [(36405, [1]), (1100663, range(8, 14))]:
    if cik == 36405:
        frames.append(pd.DataFrame(json.load(open("vsub"))["filings"]["recent"]).assign(cik=cik))
    for i in files:
        p = f"CIK{cik:010}-submissions-{i:03}.json"
        grab((p, "https://data.sec.gov/submissions/" + p))
        time.sleep(0.28)
        frames.append(pd.DataFrame(json.load(open(p))).assign(cik=cik))
d = pd.concat(frames)
a = d[
    (d.filingDate < "2020") & d.form.isin(["N-Q", "N-CSR", "N-CSRS", "N-30D", "N-30D/A", "NPORT-P", "N-30B-2"])
].sort_values("filingDate")
a["url"] = [
    "https://www.sec.gov/Archives/edgar/data/"
    + str(x.cik)
    + "/"
    + x.accessionNumber.replace("-", "")
    + "/"
    + x.primaryDocument
    for x in a.itertuples()
]
a.to_csv("list.csv", index=False)
print(a.groupby(["cik", "form"]).size())
