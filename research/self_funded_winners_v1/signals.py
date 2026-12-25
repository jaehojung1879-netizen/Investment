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
    f = facts[facts["form"].isin(ANNUAL) & facts["item"].isin(FINANCING + ASSETS + INCOME)]
    days = (f["end"] - f["start"]).dt.days
    flow = f[f["item"].isin(FINANCING + INCOME) & (days.between(300, 400) | ((f["form"] == "10-KT") & days.between(60, 400)))]
    levels: dict = {}
    for r in f[f["item"].isin(ASSETS)].sort_values("item", ascending=False).itertuples():
        levels.setdefault((r.cik, r.accn), {})[r.end] = float(r.val)  # "Assets" is written last and wins
    filings: dict = {}
    for r in flow.itertuples():
        filings.setdefault((r.cik, r.accn), {"form": r.form, "filed": r.filed, "rows": []})["rows"].append((r.item, r.end, r.start, float(r.val)))
    out = []
    for (cik, accn), g in filings.items():
        fin = None
        for item in FINANCING:
            x = [r for r in g["rows"] if r[0] == item]
            if x:
                _, end, start, fin = max(x, key=lambda r: r[1])
                break
        if fin is None:
            continue
        ni = next((r[3] for item in INCOME for r in g["rows"] if r[0] == item and r[1] == end), None)
        level = levels.get((cik, accn), {})
        assets = level.get(end)
        prior = next((v for d, v in level.items() if abs((d - start).days) <= 10), None)
        xfin, broad = rates(fin, assets, prior, ni)
        out.append((cik, accn, g["form"], g["filed"], end, xfin, broad, fin, assets, prior, ni, "XBRL", ""))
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
    """Quarterly revenue pairs (quarter, same quarter a year earlier) as printed in each filing; annual pairs give Q4."""
    f = facts[facts["item"].isin(REVENUE) & facts["form"].isin(ANNUAL | INTERIM)]
    rank = {k: i for i, k in enumerate(REVENUE)}
    filings: dict = {}
    for cik, accn, form, filed, item, end, days, val in zip(f["cik"], f["accn"], f["form"], f["filed"], f["item"], f["end"],
                                                            (f["end"] - f["start"]).dt.days, f["val"]):
        filings.setdefault((cik, accn), (form, filed, []))[2].append((rank[item], end, days, float(val)))
    out = []
    for (cik, accn), (form, filed, rows) in filings.items():
        span, low, high = ("FY", 340, 380) if form in ANNUAL else ("Q", 75, 120)  # grocers and restaurants close a 16-week first quarter
        latest = max(r[1] for r in rows)
        fits = [r for r in rows if low <= r[2] <= high]
        for item, _, _, cur in sorted(r for r in fits if r[1] == latest):
            old = [r[3] for r in fits if r[0] == item and 350 <= (latest - r[1]).days <= 380]
            if old and old[0] > 0 and cur > 0:
                out.append((cik, accn, filed, latest, span, cur, old[0]))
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


def interim(rows: pd.DataFrame) -> dict:
    """10-Q pairs by period end, with two reading faults undone: a repeated period label and year-to-date columns.

    A 10-Q filed more than 80 days after its stated period end, when another 10-Q already states that end, is moved to
    the next quarter end. Three 10-Qs in a row whose figures grow like Q1, half year, nine months in both columns are
    year-to-date and are differenced.
    """
    got: dict = {}
    for x in rows[rows["span"] == "Q"].sort_values("filed").itertuples():
        end = x.end
        if (x.filed - end).days > 80 and any(abs((end - q).days) <= 10 and got[q][2] != x.accession for q in got):
            end = end + pd.offsets.MonthEnd(3)
            if not 10 <= (x.filed - end).days <= 80:
                continue
        got[end] = (x.cur, x.prior, x.accession)
    ends = sorted(got)
    follows = {q: next((p for p in ends if 70 <= (p - q).days <= 115), None) for q in ends}
    grows = lambda p, q, low, high: all(low <= got[p][i] / got[q][i] <= high for i in (0, 1))  # noqa: E731
    out, habit = dict(got), False
    for q in ends:
        half = follows[q]
        nine = follows.get(half)
        whole = half and nine and grows(half, q, 1.6, 2.7) and grows(nine, q, 2.3, 4.5) and grows(nine, half, 1.25, 1.9)
        early = half and not nine and habit and grows(half, q, 1.6, 2.7)
        if whole or early:
            habit = True
            out[half] = (got[half][0] - got[q][0], got[half][1] - got[q][1], got[half][2])
            if whole:
                out[nine] = (got[nine][0] - got[half][0], got[nine][1] - got[half][1], got[nine][2])
    return out


def acceleration(rows: pd.DataFrame, t: pd.Timestamp) -> tuple[float | None, str]:
    """Latest quarter's year-over-year growth minus the mean of the four quarters before it, from filings on file at t."""
    r = rows[rows["filed"] <= t]
    if r.empty:
        return None, ""
    quarter = interim(r)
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
    growth = {q: quarter[q][0] / quarter[q][1] - 1 for q in ends if quarter[q][1] > 0}
    for later in ends:  # a year-ago quarter without its own filing: later filing's prior column over the year before's figure
        for early in ends:
            if 700 <= (later - early).days <= 760 and quarter[early][0] > 0 and quarter[later][1] > 0:
                middle = early + (later - early) / 2
                if not any(abs((middle - q).days) <= 20 for q in growth):
                    growth[middle] = quarter[later][1] / quarter[early][0] - 1
    if last not in growth:
        return None, ""
    before = []
    for step in range(1, 5):
        match = sorted((abs((last - q).days - 91.3 * step), q) for q in growth if abs((last - q).days - 91.3 * step) <= 35)
        if not match:
            return None, ""
        before.append(growth[match[0][1]])
    return growth[last] - sum(before) / 4, quarter[last][2]


class Signals:
    def __init__(self, annual: pd.DataFrame, quarters: pd.DataFrame, sec: pd.DataFrame):
        self.annual = {k: g.sort_values("filed") for k, g in annual.groupby("cik")}
        self.quarters = {k: g for k, g in quarters.groupby("cik")}
        self.ciks = sec["ciks"].fillna("").to_dict()

    def at(self, cusip: str, t: pd.Timestamp) -> dict:
        got = {"xfin": None, "broad": None, "accel": None, "profit": None, "accession": "", "filed": None, "source": "", "cik": ""}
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
                    "profit": r["income"] / r["assets"] if pd.notna(r["income"]) and r["assets"] else None,
                    "broad": r["broad"] if pd.notna(r["broad"]) else None}
            break
        for cik in dict.fromkeys([got["cik"], *(self.ciks.get(cusip) or "").split(";")]):
            if cik in self.quarters:
                got["accel"], got["accel_accession"] = acceleration(self.quarters[cik], t)
                if got["accel"] is not None:
                    break
        return got
