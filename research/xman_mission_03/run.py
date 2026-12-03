"""Read accession-specific first-10-K observations. Values in USD millions."""
import json
from pathlib import Path
from statistics import median


def measure(name, row):
    f = row["facts"]
    def field(key):
        return f.get(key, [None, None])
    equity = field("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest")
    if equity[1] is None and name == "CWST":
        equity = field("StockholdersEquity")
    if name == "WM":
        debt = field("DebtAndCapitalLeaseObligations")
    else:
        debt = [a+b for a,b in zip(field("LongTermDebtAndCapitalLeaseObligationsCurrent"),
                                     field("LongTermDebtAndCapitalLeaseObligations"))]
    cash = field("CashAndCashEquivalentsAtCarryingValue")
    capital = [e+d-c for e,d,c in zip(equity, debt, cash)]
    avg = sum(capital)/2
    revenue = field("RevenueFromContractWithCustomerExcludingAssessedTax")[1]
    nopat = field("OperatingIncomeLoss")[1]*0.79
    margin, turns = nopat/revenue, revenue/avg
    roic = nopat/avg
    assert abs(margin*turns-roic)<1e-10
    goodwill = sum(field("Goodwill"))/2
    leases = field("OperatingLeaseLiabilityCurrent")+field("OperatingLeaseLiabilityNoncurrent")
    capex = field("PaymentsToAcquireProductiveAssets" if name=="WM" else "PaymentsToAcquirePropertyPlantAndEquipment")[1]
    return dict(year=row["y"], revenue=revenue, nopat=nopat, capital=capital,
                margin=margin, turns=turns, roic=roic, ex_goodwill=nopat/(avg-goodwill) if avg>goodwill else None,
                lease_capitalized=nopat/(avg+sum(leases)/2) if None not in leases else None,
                capex=capex, depreciation=field("DepreciationDepletionAndAmortization")[1],
                acquisitions=field("PaymentsToAcquireBusinessesNetOfCashAcquired")[1],
                working_capital=field("AssetsCurrent")[1]-field("LiabilitiesCurrent")[1])


def calculate(data):
    rows = {n:[measure(n,r) for r in docs] for n,docs in data.items()}
    for n, series in rows.items():
        for i,r in enumerate(series):
            peers=[v[i]["roic"] for k,v in rows.items() if k!=n]
            r["peer_gap"]=r["roic"]-median(peers)
            r["cohort_gap"]=r["roic"]-median(peers+[r["roic"]])
            if i:
                prev=series[i-1]
                delta=r["capital"][1]-prev["capital"][1]
                r["incremental_roic_proxy"]=(r["nopat"]-prev["nopat"])/delta if delta>0 else None
        for i in (1,3):
            for key in ("peer_gap","cohort_gap"):
                base=series[0][key]
                series[i][key+"_retention"]=series[i][key]/base if base>=0.01 else None
    return rows


if __name__=="__main__":
    print(json.dumps(calculate(json.loads(Path(__file__).with_name("ledger.json").read_text())), indent=2))
