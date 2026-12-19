"""Readers for the raw public inputs. No transformation beyond parsing.

All readers return pandas objects indexed by date (daily) or monthly Period.
French returns are converted from percent to decimal.
"""
import io
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
ETF_FILE = REPO / "data/research/us-dual-benchmark-v1/spy-qqq-total-return.csv.gz"


def read_xlsx(path, **kw):
    """Read an xlsx whose docProps/core.xml openpyxl rejects (Philadelphia Fed files)."""
    src = zipfile.ZipFile(path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
        for n in src.namelist():
            if n != "docProps/core.xml":
                out.writestr(n, src.read(n))
    buf.seek(0)
    return pd.read_excel(buf, **kw)


def _french_tables(zpath):
    z = zipfile.ZipFile(zpath)
    txt = z.read(z.namelist()[0]).decode("latin-1")
    tables, cur = [], None
    for ln in txt.splitlines():
        s = ln.strip()
        if s.startswith(","):
            cur = {"header": [c.strip() for c in s.split(",")[1:]], "rows": []}
            tables.append(cur)
            continue
        m = re.match(r"^(\d{6,8}),", s)
        if m and cur is not None:
            cur["rows"].append((m.group(1), [float(v) for v in s.split(",")[1:]]))
        elif cur is not None and cur["rows"]:
            cur = None
    return [t for t in tables if t["rows"]]


def read_french(zpath, section=0):
    """Monthly (YYYYMM) or daily (YYYYMMDD) table number `section`, decimal returns."""
    t = _french_tables(zpath)[section]
    keys = [r[0] for r in t["rows"]]
    df = pd.DataFrame([r[1] for r in t["rows"]], columns=t["header"])
    df = df.replace([-99.99, -999.0], np.nan) / 100.0
    if len(keys[0]) == 6:
        df.index = pd.PeriodIndex([f"{k[:4]}-{k[4:]}" for k in keys], freq="M")
    else:
        df.index = pd.to_datetime(keys, format="%Y%m%d")
    return df


def read_fred(path):
    df = pd.read_csv(path)
    df.columns = ["date", "value"]
    df["date"] = pd.to_datetime(df["date"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df.dropna().set_index("date")["value"]


def read_rtdsm(path, prefix):
    """Vintage matrix: rows = observation period label, columns = vintage Period('M')."""
    x = read_xlsx(path)
    x = x.set_index("DATE")
    cols = {}
    for c in x.columns:
        m = re.match(rf"^{prefix}(\d\d)M(\d+)$", str(c))
        if not m:
            continue
        yy, mm = int(m.group(1)), int(m.group(2))
        year = 1900 + yy if yy >= 40 else 2000 + yy
        cols[c] = pd.Period(f"{year}-{mm:02d}", freq="M")
    x = x[list(cols)].rename(columns=cols)
    return x.apply(pd.to_numeric, errors="coerce")


def read_emv(path):
    v = pd.read_excel(path)
    v = v[pd.to_numeric(v["Year"], errors="coerce").notna()].copy()
    v.index = pd.PeriodIndex([f"{int(y)}-{int(m):02d}" for y, m in zip(v.Year, v.Month)], freq="M")
    return v.drop(columns=["Year", "Month"]).apply(pd.to_numeric, errors="coerce")


def read_etf(path=ETF_FILE):
    d = pd.read_csv(path, parse_dates=["date"])
    out = {}
    for col in ["totalReturnClose", "rawClose", "dividend"]:
        out[col] = d.pivot(index="date", columns="ticker", values=col)
    out["usdKrw"] = d[d.ticker == "SPY"].set_index("date")["usdKrw"]
    return out


def read_ssga_nav(path):
    x = pd.read_excel(path, header=None, skiprows=4).iloc[:, :2]
    x.columns = ["date", "nav"]
    x["date"] = pd.to_datetime(x["date"], format="%d-%b-%Y", errors="coerce")
    x["nav"] = pd.to_numeric(x["nav"], errors="coerce")
    return x.dropna().set_index("date")["nav"].sort_index()


def load_all(raw):
    raw = Path(raw)
    fr = raw / "french"
    data = {
        "ff": read_french(fr / "F-F_Research_Data_Factors.zip"),
        "ff_d": read_french(fr / "F-F_Research_Data_Factors_daily.zip"),
        "umd": read_french(fr / "F-F_Momentum_Factor.zip"),
        "ind": read_french(fr / "12_Industry_Portfolios.zip"),
        "ind_d": read_french(fr / "12_Industry_Portfolios_daily.zip"),
        "mom10": read_french(fr / "10_Portfolios_Prior_12_2.zip"),
        "emv": read_emv(raw / "emv" / "EMV_Data.xlsx"),
        "employ": read_rtdsm(raw / "rtdsm" / "employMvMd.xlsx", "EMPLOY"),
        "profit": read_rtdsm(raw / "rtdsm" / "ncprofatwMvQd.xlsx", "NCPROFATW"),
        "ipt": read_rtdsm(raw / "rtdsm" / "iptMvMd.xlsx", "IPT"),
        "etf": read_etf(),
        "spy_nav": read_ssga_nav(raw / "issuer" / "spy_navhist.xlsx"),
    }
    for k in ["DTB3", "DGS2", "DGS10", "DBAA", "BAA", "VIXCLS", "CPIAUCNS", "DFII10", "PAYEMS"]:
        p = raw / "fred" / f"{k}.csv"
        if p.exists():
            data[k] = read_fred(p)
    return data
