"""Stage 2b: what was on file at a formation date: external financing rate, broad rate and revenue acceleration.

Every figure carries the accession number and filing date it came from; a filing dated after the formation date is
never read. XBRL facts are used when the filing has them, the printed statement otherwise. Nothing is imputed.
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

ROOT = Path(os.environ["SFW_CACHE"])
MAX_AGE, MAX_QUARTER_AGE = 548, 200
FINANCING = ["NetCashProvidedByUsedInFinancingActivities", "NetCashProvidedByUsedInFinancingActivitiesContinuingOperations"]
ASSETS = ["Assets", "LiabilitiesAndStockholdersEquity"]
INCOME = ["ProfitLoss", "NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"]
REVENUE = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax",
           "SalesRevenueNet", "RegulatedAndUnregulatedOperatingRevenue", "HealthCareOrganizationRevenue", "OilAndGasRevenue",
           "ElectricUtilityRevenue", "SalesRevenueGoodsNet", "SalesRevenueServicesNet", "RevenueMineralSales", "SalesRevenueEnergyServices"]
ANNUAL = {"10-K", "10-K405", "10-KT", "10-KT405"}
INTERIM = {"10-Q", "10-QT"}


def rates(fin: float | None, assets: float | None, prior: float | None, income: float | None) -> tuple[float | None, float | None]:
    if assets is None or prior is None or assets + prior <= 0:
        return None, None
    base = (assets + prior) / 2
    return (None if fin is None else fin / base), (None if income is None else (assets - prior - income) / base)


def xbrl_annual(facts: pd.DataFrame) -> pd.DataFrame:
    """One row per annual filing from its own XBRL facts (the values as filed that day, prior-year column included)."""
    f = facts[facts["form"].isin(ANNUAL)]
    days = (f["end"] - f["start"]).dt.days
    flow = f[days.between(300, 400) | ((f["form"] == "10-KT") & days.between(60, 400))]
    out = []
    levels = f[f["item"].isin(ASSETS)]
    for (cik, accn), g in flow[flow["item"].isin(FINANCING + INCOME)].groupby(["cik", "accn"]):
        fin = None
        for item in FINANCING:
            x = g[g["item"] == item]
            if len(x):
                r = x.loc[x["end"].idxmax()]
                fin, end, start = float(r["val"]), r["end"], r["start"]
                break
        if fin is None:
            continue
        ni = None
        for item in INCOME:
            x = g[(g["item"] == item) & (g["end"] == end)]
            if len(x):
                ni = float(x.iloc[0]["val"])
                break
        a = levels[(levels["cik"] == cik) & (levels["accn"] == accn)]
        now = a[a["end"] == end]
        then = a[(a["end"] - start).abs() <= pd.Timedelta(days=10)]
        assets = float(now.sort_values("item").iloc[0]["val"]) if len(now) else None
        prior = float(then.sort_values("item").iloc[0]["val"]) if len(then) else None
        xfin, broad = rates(fin, assets, prior, ni)
        out.append((cik, accn, g["form"].iloc[0], g["filed"].iloc[0], end, xfin, broad, fin, assets, prior, ni, "XBRL", ""))
    return pd.DataFrame(out, columns=COLUMNS)


COLUMNS = ["cik", "accession", "form", "filed", "period", "xfin", "broad", "fin", "assets", "assets_prior", "income", "source", "lines"]


def text_annual(text: pd.DataFrame) -> pd.DataFrame:
    """Printed-statement rows; a missing prior total is taken from the registrant's own previous annual filing."""
    t = text[text["form"].isin(ANNUAL)].copy()
    t["cik"] = t["ciks"].str.split(";")
    t = t.explode("cik")
    t["period"] = pd.to_datetime(t["period"], format="%Y%m%d", errors="coerce")
    t["filed"] = pd.to_datetime(t["filed"])
    out = []
    for cik, g in t.sort_values("filed").groupby("cik"):
        before = None
        for r in g.itertuples():
            scale = {k: (getattr(r, f"{k}_unit") if pd.notna(getattr(r, f"{k}_unit")) else 1.0) for k in ("fin", "assets")}
            value = {k: (float(getattr(r, f"{k}_value")) * scale[k] if pd.notna(getattr(r, f"{k}_value")) else None) for k in ("fin", "assets")}
            prior = float(r.assets_prior) * scale["assets"] if pd.notna(r.assets_prior) else None
            borrowed = False
            if prior is None and before is not None and before[1] is not None and pd.notna(r.period) and 300 <= (r.period - before[0]).days <= 430:
                prior, borrowed = before[1], True
            income = float(r.ni_value) * scale["fin"] if pd.notna(r.ni_value) else None
            xfin, broad = rates(value["fin"], value["assets"], prior, income)
            if not borrowed and r.assets_prior is not None and pd.notna(r.assets_prior):
                xfin = float(r.xfin) if pd.notna(r.xfin) else None  # the reader already reconciled a missed unit caption
                if xfin is not None and income is not None and value["fin"]:
                    base = value["fin"] / xfin if xfin else (value["assets"] + prior) / 2
                    broad = ((value["assets"] - prior) / ((value["assets"] + prior) / 2)) - income / base
            if xfin is not None and abs(xfin) > 3:
                xfin = None
            if broad is not None and abs(broad) > 3:
                broad = None
            lines = f"{r.fin_source} || {r.assets_source} || {r.ni_source}"
            out.append((cik, r.accession, r.form, r.filed, r.period, xfin, broad, value["fin"], value["assets"], prior, income, "TEXT", lines))
            if pd.notna(r.period):
                before = (r.period, value["assets"])
    return pd.DataFrame(out, columns=COLUMNS)


def xbrl_quarters(facts: pd.DataFrame) -> pd.DataFrame:
    """Quarterly revenue pairs (quarter, same quarter a year earlier) as printed in each filing; Q4 = year minus nine months."""
    f = facts[facts["item"].isin(REVENUE) & facts["form"].isin(ANNUAL | INTERIM)].copy()
    f["days"] = (f["end"] - f["start"]).dt.days
    f["rank"] = f["item"].map({k: i for i, k in enumerate(REVENUE)})
    out = []
    for (cik, accn), g in f.groupby(["cik", "accn"]):
        form, filed = g["form"].iloc[0], g["filed"].iloc[0]
        latest = g["end"].max()
        for span, low, high in (("Q", 75, 105), ("9M", 255, 290), ("FY", 340, 380)):
            if (span == "FY") != (form in ANNUAL) and span != "Q":
                continue
            now = g[(g["end"] == latest) & g["days"].between(low, high)]
            if form in ANNUAL and span == "Q" or now.empty:
                continue
            for item in now.sort_values(["rank"]).drop_duplicates("item")["item"]:
                cur = now[now["item"] == item].iloc[0]
                old = g[(g["item"] == item) & g["days"].between(low, high) & ((latest - g["end"]).dt.days.between(350, 380))]
                if len(old) and float(old.iloc[0]["val"]) > 0 and float(cur["val"]) > 0:
                    out.append((cik, accn, filed, latest, span, float(cur["val"]), float(old.iloc[0]["val"])))
                    break
    return pd.DataFrame(out, columns=["cik", "accession", "filed", "end", "span", "cur", "prior"])


def text_quarters(text: pd.DataFrame) -> pd.DataFrame:
    t = text[text["rev_cur"].notna()].copy()
    t["cik"] = t["ciks"].str.split(";")
    t = t.explode("cik")
    unit = t["rev_unit"].astype(float).fillna(1.0)
    return pd.DataFrame({"cik": t["cik"], "accession": t["accession"], "filed": pd.to_datetime(t["filed"]),
                         "end": pd.to_datetime(t["period"], format="%Y%m%d", errors="coerce"),
                         "span": ["FY" if f in ANNUAL else "Q" for f in t["form"]],
                         "cur": t["rev_cur"].astype(float) * unit, "prior": t["rev_prior"].astype(float) * unit}).dropna(subset=["end"])


def acceleration(rows: pd.DataFrame, t: pd.Timestamp) -> tuple[float | None, str]:
    """Latest quarter's year-over-year growth minus the mean of the four quarters before it, from filings on file at t."""
    r = rows[rows["filed"] <= t]
    if r.empty:
        return None, ""
    quarter: dict = {}
    for x in r[r["span"] == "Q"].sort_values("filed").itertuples():
        quarter[x.end] = (x.cur, x.prior, x.accession)
    for x in r[r["span"] == "FY"].sort_values("filed").itertuples():
        inside = [q for q in quarter if 60 <= (x.end - q).days <= 300]
        if len(inside) == 3:
            cur, prior = x.cur - sum(quarter[q][0] for q in inside), x.prior - sum(quarter[q][1] for q in inside)
            if cur > 0.05 * x.cur and prior > 0.05 * x.prior:
                quarter[x.end] = (cur, prior, x.accession)
    ends = sorted(quarter)
    if not ends or (t - ends[-1]).days > MAX_QUARTER_AGE:
        return None, ""
    last = ends[-1]
    growth = {q: quarter[q][0] / quarter[q][1] - 1 for q in ends}
    before = []
    for step in range(1, 5):
        match = [q for q in ends if abs((last - q).days - 91.3 * step) <= 25]
        if not match:
            return None, ""
        before.append(growth[match[0]])
    return growth[last] - sum(before) / 4, quarter[last][2]


class Signals:
    def __init__(self, annual: pd.DataFrame, quarters: pd.DataFrame, sec: pd.DataFrame):
        self.annual = {k: g.sort_values("filed") for k, g in annual.groupby("cik")}
        self.quarters = {k: g for k, g in quarters.groupby("cik")}
        self.ciks = sec["ciks"].fillna("").to_dict()

    def at(self, cusip: str, t: pd.Timestamp) -> dict:
        got = {"xfin": None, "broad": None, "accel": None, "accession": "", "filed": None, "source": "", "cik": ""}
        for cik in (self.ciks.get(cusip) or "").split(";"):
            g = self.annual.get(cik)
            if g is None:
                continue
            g = g[(g["filed"] <= t) & ((t - g["period"]).dt.days <= MAX_AGE)]
            if g.empty:
                continue
            newest = g[g["period"] == g["period"].max()].sort_values(["filed", "source"])
            r = newest[newest["xfin"].notna()]
            if r.empty:
                continue
            r = r.sort_values(["source", "filed"]).iloc[-1]  # XBRL sorts after TEXT
            got |= {"xfin": r["xfin"], "accession": r["accession"], "filed": r["filed"], "source": r["source"], "cik": cik,
                    "broad": r["broad"] if pd.notna(r["broad"]) else None}
            break
        for cik in dict.fromkeys([got["cik"], *(self.ciks.get(cusip) or "").split(";")]):
            if cik in self.quarters:
                got["accel"], got["accel_accession"] = acceleration(self.quarters[cik], t)
                if got["accel"] is not None:
                    break
        return got
