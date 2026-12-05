"""Write the frozen pre-registration specs, the MDE table and the E1 approval packet. Outcome-free.

Reads only the source manifest (hashes, vintages) and the publication timeline. Writes:
  prereg/horizon-structure-v1.json   E1 (first execution candidate) + its staged successors
  prereg/era-decay-v1.json           Phase D design
  prereg/buffett-replication-v1.json Phase E design
  prereg/mde-table.csv               minimum detectable effects from assumed tracking errors (no data)
  approval/approval-packet-e1.json   exact digests of spec, code, inputs and command; NOT an authorization
"""
from __future__ import annotations

import csv
import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import horizon_stats as hs  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parents[1]
ERAS = {"ERA_E1_1926_1962": ["192607", "196212"], "ERA_E2_1963_1989": ["196301", "198912"],
        "ERA_E3_1990_2009": ["199001", "200912"], "ERA_E4_2010_2019": ["201001", "201912"],
        "ERA_E5_2020_PLUS": ["202001", "202609"]}

# leg: file, exact table title, exact column, and the economic direction fixed by the ORIGINAL papers, never by a result.
LEGS = [
    ("VALUE_BM_D10", "Portfolios_Formed_on_BE-ME_CSV.zip", "Value Weight Returns -- Monthly", "Hi 10", "high B/M (Fama-French 1992)"),
    ("VALUE_EP_D10", "Portfolios_Formed_on_E-P_CSV.zip", "Value Weight Returns -- Monthly", "Hi 10", "high E/P (Basu 1977)"),
    ("VALUE_CFP_D10", "Portfolios_Formed_on_CF-P_CSV.zip", "Value Weight Returns -- Monthly", "Hi 10", "high CF/P (Lakonishok-Shleifer-Vishny 1994)"),
    ("YIELD_DP_D10", "Portfolios_Formed_on_D-P_CSV.zip", "Value Weight Returns -- Monthly", "Hi 10", "high D/P"),
    ("PROFIT_OP_D10", "Portfolios_Formed_on_OP_CSV.zip", "Average Value Weight Returns -- Monthly", "Hi 10", "high operating profitability (Fama-French 2015)"),
    ("INVEST_CONS_D1", "Portfolios_Formed_on_INV_CSV.zip", "Average Value Weight Returns -- Monthly", "Lo 10", "low asset growth (Cooper-Gulen-Schill 2008)"),
    ("MOM_12_2_D10", "10_Portfolios_Prior_12_2_CSV.zip", "Value Weight Returns -- Monthly", "Hi PRIOR", "past winners (Jegadeesh-Titman 1993)"),
    ("LTREV_60_13_D1", "10_Portfolios_Prior_60_13_CSV.zip", "Value Weight Returns -- Monthly", "Lo PRIOR", "long-term losers (DeBondt-Thaler 1985)"),
    ("LOWBETA_D1", "Portfolios_Formed_on_BETA_CSV.zip", "Value Weighted Returns -- Monthly", "Lo 10", "low beta (Black-Jensen-Scholes 1972; Frazzini-Pedersen 2014), UNLEVERED"),
    ("LOWVAR_D1", "Portfolios_Formed_on_VAR_CSV.zip", "Value Weighted Returns -- Monthly", "Lo 10", "low total variance (Ang et al. 2006)"),
    ("LOWRESVAR_D1", "Portfolios_Formed_on_RESVAR_CSV.zip", "Value Weighted Returns -- Monthly", "Lo 10", "low residual variance (Ang et al. 2006)"),
    ("LOWACCRUAL_D1", "Portfolios_Formed_on_AC_CSV.zip", "Value Weighted Returns -- Monthly", "Lo 10", "low accruals (Sloan 1996)"),
    ("REPURCHASER_NI_NEG", "Portfolios_Formed_on_NI_CSV.zip", "Value Weighted Returns -- Monthly", "< 0", "net repurchasers (Pontiff-Woodgate 2008)"),
    ("SMALL_ME_D1", "Portfolios_Formed_on_ME_CSV.zip", "Average Value Weight Returns -- Monthly", "Lo 10", "small size (Banz 1981)"),
]
BENCH_FILE = "F-F_Research_Data_Factors_CSV.zip"


def manifest() -> dict:
    rows = [json.loads(x) for x in (HERE / "sources" / "source-manifest.jsonl").read_text().splitlines()]
    return {r["localName"]: r for r in rows if r["family"] == "french"}


def sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def dump(path: pathlib.Path, obj) -> bytes:
    """v1 outputs are FROZEN: an existing file is never replaced by different bytes (v2 lives in build_prereg_v2.py)."""
    data = (json.dumps(obj, indent=1, ensure_ascii=False) + "\n").encode()
    if path.exists() and path.read_bytes() != data:
        raise SystemExit(f"REFUSED: FROZEN_V1_OUTPUT_WOULD_CHANGE {path.name}")
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(data)
    return data


def horizon_spec(man: dict) -> dict:
    files = sorted({x[1] for x in LEGS} | {BENCH_FILE})
    return {
        "schema": "global-alpha-buffett-v1/prereg/horizon-structure/1",
        "studyId": "global-alpha-buffett-v1-e1-us-long-only-horizon",
        "status": "PREREGISTERED_NOT_EXECUTED",
        "evidenceClass": "PUBLISHED_HISTORY_RECOMPUTATION_NOT_OUT_OF_SAMPLE",
        "question": "For US value-weighted long-only sort legs, how do win rate, dispersion and annualised excess over the "
                    "CRSP VW market behave from 1 to 120 months, and is any change with horizon more than the i.i.d. "
                    "arithmetic of a positive-mean series?",
        "whatThisCannotAnswer": [
            "Annualised LOG excess of a monthly-rebalanced leg is horizon-invariant by identity; a rise with horizon is not a finding.",
            "Single-stock fixed buy-and-hold over h months (buy the first selection, never rebalance) is NOT_ESTIMABLE from portfolio returns.",
            "Published French history is not new out-of-sample evidence; every number re-reads data the literature has already mined.",
            "No transaction costs, taxes or capacity are in French returns; long-only legs carry their own market beta.",
            "Vendor vintage: French re-computes the full history each update (CRSP 202609); this is today's vintage, not the real-time one.",
        ],
        "inputs": [{"file": f, "sha256": man[f]["sha256"], "bytes": man[f]["bytes"], "url": man[f]["url"],
                    "vendorVintage": man[f]["vendorVintage"], "rawCommitted": False,
                    "rights": "no licence stated; (c) Fama/French; re-capture with code/fetch_sources.py and verify the digest"} for f in files],
        "benchmark": {"file": BENCH_FILE, "table": None, "construct": "MKT = (Mkt-RF) + RF, CRSP VW all NYSE/AMEX/NASDAQ, dividends included",
                      "riskFree": "RF (one-month T-bill) from the same table"},
        "legs": [{"legId": a, "file": b, "table": c, "column": d, "economicDirection": e,
                  "construction": "value-weighted, monthly returns incl. dividends, NYSE breakpoints, annual (June) re-sort for accounting legs, monthly for prior-return legs"}
                 for a, b, c, d, e in LEGS],
        "secondaryLegs": "quintile versions (Hi 20 / Lo 20) and equal-weight tables are NOT in E1; a later spec may add them",
        "estimands": {
            "d_t": "ln(1+R_leg,t) - ln(1+R_MKT,t)",
            "annualisedLogExcess(h)": "(12/h) mean over overlapping windows of sum_h d (identity check, not a finding)",
            "annualisedGeometricExcessMeanOverWindows(h)": "mean over windows of [prod(1+R_leg)^(12/h) - prod(1+R_MKT)^(12/h)]",
            "winRate(h)": "share of overlapping h-month windows with sum_h d > 0",
            "iidGaussianImpliedWinRate(h)": "Phi(sqrt(h) mu/sigma) of monthly d",
            "winRateMinusImplied(h)": "the horizon effect that is NOT i.i.d. arithmetic",
            "varianceRatio(h)": "Var(sum_h d) / (h Var(d)); <1 mean reversion of relative performance, >1 persistence",
            "vsRiskFree": "same statistics against RF, secondary",
        },
        "statistics": {"horizonsMonths": list(hs.HORIZONS), "primaryHorizons": list(hs.PRIMARY_HORIZONS),
                       "meanInference": "Newey-West HAC on overlapping window sums, Bartlett lag max(h-1, floor(4(T/100)^(2/9)))",
                       "intervals": "stationary bootstrap (Politis-Romano) of the paired monthly series, mean block max(h,12), percentile 95%",
                       "bootstrapReps": 2000, "iidNullReps": 2000, "seedBase": 20261205,
                       "iidNull": "permutation of paired months; two-sided, +1 correction",
                       "minNonOverlappingWindows": 4,
                       "multiplicity": {"primary": "Holm within each statistic family (MEAN, WINGAP, VR) over 14 legs x {12,60,120} on the primary sample (42 tests each)",
                                        "secondary": "Benjamini-Yekutieli over every inference test in the inference samples",
                                        "missingP": "treated as 1, never dropped"}},
        "samples": {"fixed": {"COMMON": ["196307", "202609"], **ERAS},
                    "inferenceSamples": ["MAXIMAL", "COMMON"], "primary": "COMMON",
                    "recentWindow": ["201301", "202609"],
                    "eraBoundariesFixedBeforeOutcome": True,
                    "note": "MAXIMAL is each leg's own first-to-last month; eras get point estimates and NW only"},
        "decisionLanguage": {
            "allowed": ["horizon pattern consistent with i.i.d. arithmetic", "variance ratio below/above 1 with Holm-adjusted p",
                        "win rate above the i.i.d.-implied value with Holm-adjusted p", "recent window percentile"],
            "forbidden": ["alpha", "out-of-sample", "investable", "Investment model supported/refuted", "premium is dead"],
            "economicVsStatistical": "every MEAN reading is reported in %/yr beside its p-value and the MDE row for its sample length",
        },
        "execution": {"command": "python -I research/global_alpha_buffett_v1/code/run_e1_horizon.py --execute research/global_alpha_buffett_v1/results/e1 --raw RAW_DIR --authorization research/global_alpha_buffett_v1/approval/authorization-e1.json",
                      "oneShot": True, "outputs": ["results/e1/e1-result.json"],
                      "rawDir": "a directory holding the exact input zips; obtained by code/fetch_sources.py and accepted only if every digest matches"},
        "stagedSuccessors": [
            {"stage": "E2", "what": "JKP country tercile long legs (pf3 or pf1 by factor direction) vs each country's market, incl. Korea from 1988; also developed/emerging/world",
             "inputs": "jkp portfolios_{loc} zips listed in sources/source-manifest.jsonl", "status": "SPEC_TO_BE_FROZEN_AFTER_E1_REVIEW",
             "rightsNote": "CC BY-NC 4.0; derived statistics only, raw not committed"},
            {"stage": "E3", "what": "OSAP HoldPer 1/3/6/12 long legs: event-time decay of the signal up to 12 months (beyond 12 NOT_ESTIMABLE)",
             "status": "SPEC_TO_BE_FROZEN_AFTER_E1_REVIEW"},
            {"stage": "E4", "what": "Buffett annual regression (prereg/buffett-replication-v1.json)", "status": "SPEC_FROZEN_HERE_SEPARATE_APPROVAL"},
        ],
    }


def era_spec() -> dict:
    tl = json.loads((HERE / "theory" / "publication-timeline-summary.json").read_text())
    return {
        "schema": "global-alpha-buffett-v1/prereg/era-decay/1", "status": "PREREGISTERED_NOT_EXECUTED",
        "evidenceClass": "PUBLISHED_HISTORY_RECOMPUTATION_NOT_OUT_OF_SAMPLE",
        "eras": ERAS, "eraBoundariesFixedBeforeOutcome": True,
        "decayWindowsPerPredictor": {
            "IN_SAMPLE": "original paper SampleStartYear..SampleEndYear",
            "POST_SAMPLE_PRE_PUBLICATION": "SampleEndYear+1 .. Year (publication year)",
            "POST_PUB_0_5": "Year+1 .. Year+5", "POST_PUB_5_10": "Year+6 .. Year+10", "POST_PUB_10_PLUS": "Year+11 .. last full year"},
        "dateGranularity": "YEAR_ONLY: SignalDoc records publication year; SSRN first-posting date not recorded, so the pre-publication window may contain working-paper exposure",
        "predictors": tl["predictors"], "publicationYearRange": tl["publicationYearRange"],
        "eligibleWithTenPostPublicationYears": tl["postPublicationEligibleH120"],
        "inputs": "OSAP PredictorPortsFull.csv (LS and long-leg ports), PredictorLSretWide variants incl. LiqScreen, HoldPer 1/3/6/12, SignalDoc.csv (committed, CC BY 4.0)",
        "primaryModel": "R_{i,t} / mean_IS(R_i) = a_i + b1 PostSample_{i,t} + b2 PostPub_{i,t} + e, predictor fixed effects, SE clustered by month (McLean-Pontiff 2016 design); long-short AND long-leg-only versions",
        "secondary": [
            "same model with PostPub split into 0-5 / 5-10 / 10+ years",
            "LiqScreen variant vs full: decay where trading costs bind",
            "long leg vs short leg decay (does decay live in the leg a long-only investor cannot hold?)",
            "mechanism label (A/B/C/D, theory/publication-timeline.csv) interaction: behavioural labels predicted to decay more",
            "original-paper t-statistic interaction: weaker original evidence predicted to decay more (Harvey-Liu-Zhu)",
            "2013-2026 window percentile among rolling windows (descriptive, per E1 recentWindow)"],
        "mediatorsNotTestable": ["crowding (no institutional-ownership series captured)", "costs over time beyond the LiqScreen proxy"],
        "decisionLanguage": {"forbidden": ["premium is permanently dead", "anomaly arbitraged away (causal)"],
                             "allowed": ["post-publication mean as a fraction of in-sample mean with CI", "difference between mechanism groups with CI"]},
        "multiplicity": "b1, b2 primary (2 tests, Holm); secondary interactions BY",
    }


def buffett_spec(man: dict) -> dict:
    return {
        "schema": "global-alpha-buffett-v1/prereg/buffett-replication/1", "status": "PREREGISTERED_NOT_EXECUTED",
        "evidenceClass": "PUBLISHED_HISTORY_RECOMPUTATION_NOT_OUT_OF_SAMPLE (2017-2025 is post-sample for FKP 2018)",
        "stageE4_annual": {
            "dependent": "Berkshire per-share market value change (buffett/berkshire-published-performance-1965-2025.csv) minus RF, calendar years",
            "excluded": "1965-1967 (fiscal years ending 9/30 and a 15-month 1967): not calendar-aligned",
            "regressors": {"M1": ["Mkt-RF"], "M2": ["Mkt-RF", "SMB", "HML", "UMD"], "M3": ["Mkt-RF", "SMB", "HML", "UMD", "BAB"],
                           "M4": ["Mkt-RF", "SMB", "HML", "UMD", "BAB", "QMJ"], "M5_FF5": ["Mkt-RF", "SMB", "HML", "RMW", "CMA", "UMD"]},
            "regressorSources": {"FF": "French annual tables (Jan-Dec) of F-F_Research_Data_Factors, 5_Factors_2x3, Momentum",
                                 "BAB_QMJ": "AQR monthly USA series compounded to calendar years (AQR terms of use: no redistribution; derived coefficients only)"},
            "samples": {"FKP_ORIGINAL_ANNUAL_APPROX": [1977, 2016], "POST_SAMPLE": [2017, 2025], "LAST_5": [2021, 2025], "LAST_10": [2016, 2025],
                        "LAST_20": [2006, 2025], "LAST_30": [1996, 2025], "FULL": [1968, 2025]},
            "inference": "OLS with White SE; with n=9 (post-sample) report MDE and the alpha CI, not a verdict",
            "comparison": "intercepts against FKP Table 4 (13.4% CAPM / 5.4% full model, monthly 1976-2017) are a consistency check of frequency and sample, not a replication",
        },
        "stageE5_monthly_blocked": {
            "status": "SOURCE_ADMISSION_REQUIRED",
            "needs": ["Berkshire Class A monthly total return 1976- (candidate: Yahoo BRK-A adjusted close; research use, not redistributed; needs admission review)",
                      "13F public portfolio (SEC EDGAR; blocked from CI egress per repository vendor-refusal findings)",
                      "insurance float and its cost by year (hand-collected from letters 1977-2024 captured in sources; FKP Table 3 method)"],
        },
        "decomposition": ["market beta", "value (HML)", "profitability/quality (RMW, QMJ)", "low beta (BAB)", "momentum (UMD)",
                          "leverage (~1.7x in FKP) and financing cost (float cost vs T-bill)", "cash", "residual"],
        "distinctions": ["unlevered long-only individual vs permanent capital with float",
                         "whole-company stock return vs public stock portfolio vs private businesses (residual, imprecise)",
                         "BAB/QMJ built decades later: loadings describe WHAT was bought, not what was knowable"],
        "investmentComparison": {"weights": {"momentum": 0.30, "value": 0.25, "quality": 0.25, "lowvol": 0.20},
                                 "fkpBerkshireLoadings": {"HML": 0.40, "QMJ": 0.47, "BAB": 0.27, "UMD": -0.05},
                                 "label": "EXTERNAL_PROXY_NOT_REPLICA: a blend of academic long-short factors is not Investment's 3-5 name long-only book"},
        "inputsNeeded": [{"file": f, "sha256": man[f]["sha256"]} for f in ("F-F_Research_Data_Factors_CSV.zip", "F-F_Research_Data_5_Factors_2x3_CSV.zip", "F-F_Momentum_Factor_CSV.zip")],
    }


def mde_table() -> list[dict]:
    rows = []
    for name, years in [("COMMON_1963_2026", 63.25), ("MAXIMAL_1926_2026", 100.25), ("ERA_E4_2010_2019", 10.0),
                        ("ERA_E5_2020_PLUS", 6.75), ("RECENT_2013_2026", 13.75), ("KR_JKP_1988_2026", 38.0),
                        ("BUFFETT_POST_SAMPLE_2017_2025", 9.0)]:
        for te in (0.05, 0.10, 0.15, 0.20):
            rows.append({"sample": name, "years": years, "assumedTrackingErrorAnnual": te,
                         "mdeAnnualAlpha05Power80": round(hs.mde_annualised(te, years), 4),
                         "basis": "i.i.d. monthly differences; a two-sided 5% test with 80% power; serial correlation raises it"})
    return rows


def main() -> int:
    man = manifest()
    spec_bytes = dump(HERE / "prereg" / "horizon-structure-v1.json", horizon_spec(man))
    dump(HERE / "prereg" / "era-decay-v1.json", era_spec())
    dump(HERE / "prereg" / "buffett-replication-v1.json", buffett_spec(man))
    rows = mde_table()
    with (HERE / "prereg" / "mde-table.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    spec = json.loads(spec_bytes)
    code = {f: sha(HERE / f) for f in ("code/run_e1_horizon.py", "code/horizon_stats.py", "code/french_monthly.py")}
    packet = {
        "schema": "global-alpha-buffett-v1/approval-packet/1",
        "study": spec["studyId"], "historical_execution_authorized": False,
        "whatApprovalWouldAllow": "one execution of the command below on inputs whose digests match, producing results/e1/e1-result.json",
        "specFile": "prereg/horizon-structure-v1.json", "specSha256": hashlib.sha256(spec_bytes).hexdigest(),
        "codeSha256": code, "inputs": spec["inputs"], "command": spec["execution"]["command"],
        "authorizationTemplate": {"historicalExecutionAuthorized": True, "ownerApproval": "<owner name and date>",
                                  "specSha256": hashlib.sha256(spec_bytes).hexdigest(), "codeSha256": code,
                                  "command": spec["execution"]["command"], "independentReview": "<reviewer and PR comment link>"},
        "requiredBeforeAuthorization": ["independent review of spec + code (#292 rules)", "owner approval written as approval/authorization-e1.json in a reviewed commit",
                                        "inputs re-captured and every digest matched; a changed French vintage needs a new spec, never an edited digest"],
        "riskOfRunning": "none to production; reads public portfolio returns; result is PUBLISHED_HISTORY_RECOMPUTATION, not out-of-sample evidence",
        "syntheticCheck": "python -I code/run_e1_horizon.py --synthetic OUT runs the full pipeline on invented series",
    }
    dump(HERE / "approval" / "approval-packet-e1.json", packet)
    print(json.dumps({"specSha256": packet["specSha256"], "code": code}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
