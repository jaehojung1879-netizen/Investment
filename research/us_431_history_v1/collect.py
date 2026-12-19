import pandas as pd, time, concurrent.futures as cf
from pathlib import Path
from refs import grab


def prepare():
    a = pd.read_csv("list.csv", keep_default_na=False)
    a = a[
        (a.form != "NPORT-P")
        & (a.reportDate >= "1994-01-01")
        & (a.filingDate < "2019-09")
        & ((a.cik == 36405) | a.reportDate.str[5:7].isin(["03", "06", "09", "12"]))
    ].copy()
    a["book"] = a.cik.map({36405: "V", 1100663: "I"})
    a["file"] = "sec/" + a.book + a.reportDate + "_" + a.accessionNumber
    for i, r in a.iterrows():
        if not r.primaryDocument:
            a.loc[i, "url"] = r.url + r.accessionNumber + ".txt"
    a.to_csv("sources.csv", index=False)
    return a


if __name__ == "__main__":
    a = prepare()
    Path("sec").mkdir(exist_ok=True)
    with cf.ThreadPoolExecutor(3) as e:
        for row in a.sort_values(["book", "reportDate"], ascending=[True, False]).itertuples():
            if Path(row.file).exists() or row.file.startswith("sec/I2000-09-30_"):
                continue
            e.submit(grab, (row.file, row.url))
            time.sleep(0.32)
