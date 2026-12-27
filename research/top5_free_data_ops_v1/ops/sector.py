"""연 1회 업종 분류: 직전 연말까지 36개월 초과수익률과 프렌치 12업종 초과수익률의 상관이 가장 높은 업종.

프렌치 자료의 12월분은 보통 1월 하순 이후에 올라온다. 그 전에는 11월까지 35개월로 임시 분류하고 파일명에 provisional을 붙인다.
사용: sector.py --prices 폴더 --ff12 zip --ff3 zip --year 2027 --out sector_2027.csv
"""
import argparse
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

URL = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FILES = {"ff12": "12_Industry_Portfolios_CSV.zip", "ff3": "F-F_Research_Data_Factors_CSV.zip"}


def read_french(path, width):
    z = zipfile.ZipFile(path); body, head = [], None
    for line in z.read(z.namelist()[0]).decode("latin1").splitlines():
        q = [x.strip() for x in line.split(",")]
        if re.fullmatch(r"\d{6}", q[0]) and len(q) > width:
            body.append(q)
        elif body:
            break
        elif len(q) > width:
            head = q
    d = pd.DataFrame(body).set_index(0).astype(float); d.columns = head[1:]; d.index = d.index.astype(int); return d.where(d > -99) / 100


def classify(prices, ff12, ff3, year):
    I, f = read_french(ff12, 12), read_french(ff3, 4); mk = f["Mkt-RF"] + f["RF"]; ms = [y * 100 + m for y in range(year - 3, year) for m in range(1, 13)]; have = [m for m in ms if m in I.index and m in mk.index]
    if len(have) < 35 or have[:len(have)] != ms[:len(have)]:
        raise SystemExit(f"프렌치 자료가 부족하다: {len(have)}/36개월")
    x = pd.read_parquet(Path(prices) / "px.parquet").sort_values("ts").drop_duplicates(["t", "ym"], keep="last"); R = x.pivot(index="ym", columns="t", values="adj").pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).reindex(have).fillna(0)
    a = R.sub(mk.reindex(have), axis=0).values; a = (a - a.mean(0)) / (a.std(0) + 1e-9); b = I.sub(mk.reindex(I.index), axis=0).loc[have].values; b = (b - b.mean(0)) / b.std(0); C = a.T @ b / len(have)
    return pd.DataFrame({"ticker": R.columns, "sector": np.array(I.columns)[C.argmax(1)], "corr_busEq": C[:, list(I.columns).index("BusEq")].round(4)}), len(have) < 36


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--prices", required=True); a.add_argument("--ff12", required=True); a.add_argument("--ff3", required=True); a.add_argument("--year", type=int, required=True); a.add_argument("--out", required=True); a = a.parse_args(argv)
    d, prov = classify(a.prices, a.ff12, a.ff3, a.year); out = Path(a.out); out = out.with_name(out.stem + ".provisional.csv") if prov else out; d.to_csv(out, index=False); print(out, d.sector.value_counts().to_dict()); return 0


if __name__ == "__main__":
    sys.exit(main())
