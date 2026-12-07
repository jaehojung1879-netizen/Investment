"""Post-registration comparison with Codex Mission 09 (#413 comment 7470443931, 2026-12-07).

Labelled POST_REGISTRATION_INPUT_COMPARISON. The registered ranges, grids and results in
structural-result.json are not changed; this script re-runs the registered Samsung Heavy machinery
with the end-September 2026 backlog that Mission 09 reports (IR published 2026-10-29, i.e. before the
2026-12-01 cutoff, but not found at registration), and checks the SK hynix reinvestment inputs against
Mission 09's cash-flow receipts. Only inputs published on or before 2026-12-01 are used.

  python mission09_comparison.py [out]
"""
import json
import sys
from pathlib import Path

import structural as S

HERE = Path(__file__).resolve().parent
TN = 1e12

MISSION09 = {
    "source": "#413 issue comment 7470443931 (Codex Mission 09 HANDOFF), read 2026-12-07; receipts cite issuer IR and DART/SEC filings",
    "shi": {
        "backlogDate": "2026-09-30", "publishedAt": "2026-10-29 (3Q26 IR)",
        "deliveryBasisUsdBn": 36.3, "units": 156, "revenueBasisKrwTn": 35.0,
        "irCashAndDepositsKrwTn": 2.04, "dartCashPlusShortTermKrwTn": 1.10,
        "contractAssetsKrwTn": [2.18, 3.07], "contractLiabilitiesKrwTn": [4.58, 5.27],
        "note": "Mission 09: the delivery-basis figure is not unrecognised revenue backlog; the revenue-basis figure is.",
    },
    "hynix": {
        "period": "9M 2026", "publishedAt": "2026-11-16 (3Q26 filing, SEC 6-K copy)",
        "ocf": 145.63, "dividendsReceived": 14.02, "capexAndIntangiblesCash": 31.96, "depreciationAndAmortisation": 12.09,
        "receivablesIncrease": 47.44, "inventoryIncrease": 5.28,
        "fabApprovals": {"M17_NAND_2028_12": 19.1, "Y2_DRAM_2029_06": 35.2, "note": "multi-year building approvals; equipment, timing and yield not disclosed"},
    },
}


def shi_required_margin(R0, backlog, EV, mb, kk, r, g, Rm=1.0):
    f = lambda mn: S.shi_ev(R0, backlog, mb, Rm, 1 / (1 - mn) * (1 - mb) - 1, 0.0, kk, r, g)
    try:
        return S.bisect(f, -0.5, 0.6, EV)
    except ValueError:
        return None


def main(out: Path):
    res = json.loads((HERE / "results" / "structural-result.json").read_text())
    reg = json.loads((HERE / "registration.json").read_text())
    sh, rng = reg["samsungHeavy"], reg["samsungHeavy"]["economicRange"]
    firm = res["firms"]["010140.KS"]
    R0, EV, nc = firm["timeZero"]["R0"] * TN, firm["bridge"]["ev"] * TN, firm["bridge"]["netCash"] * TN
    mb, kk = rng["m_b"]["base"], rng["k"]["base"]
    m9 = MISSION09["shi"]
    backlogs = {
        "registered_endJune_usd35.9_x1345": sh["observable"]["backlogUsd"] * 1e9 * sh["observable"]["krwPerUsd"],
        "endSept_deliveryBasis_usd36.3_x1345": m9["deliveryBasisUsdBn"] * 1e9 * sh["observable"]["krwPerUsd"],
        "endSept_revenueBasis_krw35.0": m9["revenueBasisKrwTn"] * TN,
    }
    shi = {}
    for name, B in backlogs.items():
        req = {f"r{int(r*100)}": shi_required_margin(R0, B, EV, mb, kk, r, 0.03) for r in (0.08, 0.10, 0.12)}
        corners = {}
        for cname, sel in (("bear", "low"), ("base", "base"), ("bull", "high")):
            m_b, p, c, Rm, k = (rng[x][sel] for x in ("m_b", "p", "c", "R_n", "k"))
            fl, mn, _ = S.shi_flows(R0, B, m_b, Rm, p, c, k, 0.03)
            ev = S.pv(fl, S.terminal(fl[-1], 0.10, 0.03), 0.10)
            corners[cname] = {"m_n": mn, "ev": ev / TN, "equityLimitedLiability": max(0.0, ev + nc) / TN}
        allowed = {}
        for c in (0.0, 0.03, 0.08):
            f = lambda p, c=c: S.shi_ev(R0, B, mb, 1.0, p, c, kk, 0.10, 0.03)
            try:
                allowed[f"c{c}"] = S.bisect(f, -0.5, 1.0, EV)
            except ValueError:
                allowed[f"c{c}"] = None
        shi[name] = {"backlogKrwTn": B / TN, "backlogYears": B / R0, "requiredNormalMargin_Rn1_g3": req,
                     "allowedNewbuildPriceChange_mb0.107_R1": allowed, "corners_r10_g3": corners}
    cash_sens = {"addIrMinusDartCash_0.94tn": {
        "ev": (EV - (m9["irCashAndDepositsKrwTn"] - m9["dartCashPlusShortTermKrwTn"]) * TN) / TN,
        "requiredNormalMargin_Rn1_r10_revenueBasis": shi_required_margin(
            R0, backlogs["endSept_revenueBasis_krw35.0"], EV - (m9["irCashAndDepositsKrwTn"] - m9["dartCashPlusShortTermKrwTn"]) * TN, mb, kk, 0.10, 0.03)}}
    d_net = (m9["contractAssetsKrwTn"][1] - m9["contractLiabilitiesKrwTn"][1]) - (m9["contractAssetsKrwTn"][0] - m9["contractLiabilitiesKrwTn"][0])
    shi_contract = {"netContractAssetChange_9M": d_net,
                    "bridgeNetLiabilityAtQ3": firm["bridge"]["contract"]["netLiability"],
                    "mission09NetLiabilityAtQ3": m9["contractLiabilitiesKrwTn"][1] - m9["contractAssetsKrwTn"][1],
                    "note": "Advances are carried once, as contract liabilities; the bridge already treats the net liability as persistent (base) or debt-like (sensitivity)."}

    hx = MISSION09["hynix"]
    reinv = res["firms"]["000660.KS"]["bridge"]["reinvestment9M2026"]
    rev9 = (reinv["capex"] + reinv["intangibles"]) / reinv["grossCapexIntensity"]
    hynix = {
        "receiptsAgree": {
            "ocf": [reinv["ocf"], hx["ocf"]], "dividendsReceived": [reinv["dividendsReceivedInOcf"], hx["dividendsReceived"]],
            "capexAndIntangibles": [reinv["capex"] + reinv["intangibles"], hx["capexAndIntangiblesCash"]]},
        "revenue9M": rev9,
        "netCapexIntensity_capexMinusDA": (hx["capexAndIntangiblesCash"] - hx["depreciationAndAmortisation"]) / rev9,
        "grossCapexIntensity": hx["capexAndIntangiblesCash"] / rev9,
        "receivablesAndInventoryAbsorption": (hx["receivablesIncrease"] + hx["inventoryIncrease"]) / rev9,
        "registeredKGrid": [0.117, 0.167, 0.217],
        "fabApprovalsPerYearIfSpreadOver3y_shareOfR0": (hx["fabApprovals"]["M17_NAND_2028_12"] + hx["fabApprovals"]["Y2_DRAM_2029_06"]) / 3 * TN
        / (res["firms"]["000660.KS"]["timeZero"]["R0"] * TN),
    }
    doc = {"schema": "FEG_STRUCTURAL_V2_MISSION09_COMPARISON", "label": "POST_REGISTRATION_INPUT_COMPARISON",
           "rule": "Registered ranges, grids and structural-result.json unchanged. Readings below are input comparisons, not a re-registration.",
           "mission09": MISSION09, "samsungHeavy": {"backlog": shi, "cashDefinition": cash_sens, "contract": shi_contract},
           "skHynix": hynix}
    out.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "results" / "mission09-comparison.json")
