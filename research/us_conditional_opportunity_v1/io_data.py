"""Readers for raw public inputs (parsing only). Readers vendored from
us-regime-attention-v1 so this study runs without importing another study."""
import io
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
ETF_FILE = REPO / "data/research/us-dual-benchmark-v1/spy-qqq-total-return.csv.gz"


def read_xlsx(path, **kw):
    """xlsx whose docProps/core.xml openpyxl rejects (Philadelphia Fed files)."""
    src = zipfile.ZipFile(path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
        for n in src.namelist():
            if n != "docProps/core.xml":
                out.writestr(n, src.read(n))
    buf.seek(0)
    return pd.read_excel(buf, **kw)


def french_tables(zpath):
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
    """Monthly (YYYYMM) or daily (YYYYMMDD) table `section` in decimal returns."""
    t = french_tables(zpath)[section]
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
    x = read_xlsx(path).set_index("DATE")
    cols = {}
    for c in x.columns:
        m = re.match(rf"^{prefix}(\d\d)M(\d+)$", str(c))
        if m:
            yy, mm = int(m.group(1)), int(m.group(2))
            cols[c] = pd.Period(f"{1900 + yy if yy >= 40 else 2000 + yy}-{mm:02d}", freq="M")
    x = x[list(cols)].rename(columns=cols)
    x.index = pd.PeriodIndex([str(i).replace(":", "-") for i in x.index], freq="M")
    return x.apply(pd.to_numeric, errors="coerce")


def read_etf(path=ETF_FILE):
    d = pd.read_csv(path, parse_dates=["date"])
    out = {c: d.pivot(index="date", columns="ticker", values=c)
           for c in ["totalReturnClose", "rawClose", "dividend"]}
    out["usdKrw"] = d[d.ticker == "SPY"].set_index("date")["usdKrw"]
    return out


def parse_fredmd(text):
    """FRED-MD csv text -> (data DataFrame indexed by Period, tcode Series)."""
    d = pd.read_csv(io.StringIO(text))
    first = d.columns[0]
    tc_row = d[d[first].astype(str).str.lower().str.startswith("transform")]
    tcode = tc_row.iloc[0, 1:].astype(float)
    body = d.drop(tc_row.index)
    body = body[body[first].notna()]
    idx = pd.to_datetime(body[first], format="mixed").dt.to_period("M")
    x = body.iloc[:, 1:].apply(pd.to_numeric, errors="coerce")
    x.index = idx
    x = x[~x.index.duplicated(keep="last")]
    return x, tcode


def fredmd_vintages(fdir):
    """dict Period('M') -> raw csv text, for every available real-time vintage.
    The 2026-08 original is missing; the later 'rev-08' file is not used."""
    fdir = Path(fdir)
    out = {}
    z = zipfile.ZipFile(fdir / "historical_fred-md.zip")
    for n in z.namelist():
        m = re.search(r"(\d{4})-(\d{2})\.csv$", n)
        if m:
            out[pd.Period(f"{m.group(1)}-{m.group(2)}", "M")] = z.read(n).decode("latin-1")
    z = zipfile.ZipFile(fdir / "vint_2015_2025.zip")
    for n in z.namelist():
        m = re.search(r"(\d{4})-(\d{2})\.csv$", n) or re.search(r"(\d{4})m(\d{2})\.csv$", n)
        if m:
            out[pd.Period(f"{m.group(1)}-{m.group(2)}", "M")] = z.read(n).decode("latin-1")
    for p in sorted(fdir.glob("20??-??-md.csv")):
        m = re.match(r"(\d{4})-(\d{2})-md\.csv$", p.name)
        out[pd.Period(f"{m.group(1)}-{m.group(2)}", "M")] = p.read_text(encoding="latin-1")
    return dict(sorted(out.items()))


def fredmd_groups(fdir):
    z = zipfile.ZipFile(Path(fdir) / "appendix.zip")
    a = pd.read_csv(io.BytesIO(z.read("FRED-MD Appendix/FRED-MD_updated_appendix.csv")),
                    encoding="latin-1")
    return dict(zip(a["fred"].astype(str), a["group"].astype(int)))


def monthly_fred_gz(path):
    d = pd.read_csv(path)
    d.columns = ["date", "value"]
    s = pd.to_numeric(d["value"], errors="coerce")
    s.index = pd.to_datetime(d["date"]).dt.to_period("M")
    return s.dropna()


def load_all(raw):
    raw = Path(raw)
    fr = raw / "french"
    data = {
        "ff": read_french(fr / "F-F_Research_Data_Factors.zip"),
        "ff_d": read_french(fr / "F-F_Research_Data_Factors_daily.zip"),
        "ff5": read_french(fr / "F-F_Research_Data_5_Factors_2x3.zip"),
        "umd": read_french(fr / "F-F_Momentum_Factor.zip"),
        "ind12": read_french(fr / "12_Industry_Portfolios.zip"),
        "ind12_d": read_french(fr / "12_Industry_Portfolios_daily.zip"),
        "ind30": read_french(fr / "30_Industry_Portfolios_CSV.zip"),
        "mom10": read_french(fr / "10_Portfolios_Prior_12_2.zip"),
        "mom10_d": read_french(fr / "10_Portfolios_Prior_12_2_Daily_CSV.zip"),
        "var5": read_french(fr / "Portfolios_Formed_on_VAR_CSV.zip"),
        "employ": read_rtdsm(raw / "rtdsm" / "employMvMd.xlsx", "EMPLOY"),
        "baa": monthly_fred_gz(raw / "fred" / "fred-BAA-current.csv.gz"),
        "gs10": monthly_fred_gz(raw / "fred" / "fred-GS10-current.csv.gz"),
        "dtb3": read_fred(raw / "fred" / "DTB3.csv"),
        "krw": read_fred(raw / "fred" / "DEXKOUS_repo.csv"),
        "etf": read_etf(),
        "fredmd_dir": raw / "fredmd",
    }
    return data
