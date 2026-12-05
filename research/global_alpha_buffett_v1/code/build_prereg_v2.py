"""Write the EXECUTABLE pre-registrations and their approval packets. Outcome-free: reads the source manifest, the
synthetic null calibration and the v1 spec (to cite what it supersedes); never an input zip.

  prereg/horizon-structure-v2.json          E1   14 US VW long-only decile legs (supersedes v1, which had no exact argv)
  prereg/horizon-structure-largecap-v1.json E1B  13 of the same characteristics inside the BIG size group
  approval/approval-packet-e1-v2.json       exact spec/code/input digests, argv, paths, lock ref; NOT an authorization
  approval/approval-packet-e1b-v1.json

Freeze rules (enforced here, before any write):
  * an existing spec is rewritten only while its study has NO authorization file; after that a change needs a new file
  * an input digest already pinned by an existing spec is never replaced: a new vendor vintage needs a new spec version
  * the v1 spec and the v1 packet are never touched by this script
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_prereg as v1  # noqa: E402
import economics as ec  # noqa: E402
import horizon_stats as hs  # noqa: E402

HERE = v1.HERE
ROOT_REL = "research/global_alpha_buffett_v1"
REPOSITORY = "jaehojung1879-netizen/Investment"
CODE_FILES = [f"{ROOT_REL}/code/{x}" for x in
              ("run_e1_horizon.py", "horizon_stats.py", "french_monthly.py", "economics.py", "exec_gate.py")]
CALIBRATION = ["prereg/null-calibration-v1-n759.json", "prereg/null-calibration-v1-n1203.json"]

# Large-cap legs: the same characteristic and direction as an E1 leg, restricted to the BIG size group.
# 5x5 files: BIG = top NYSE size quintile. 2x3 files: BIG = above the NYSE median (broader). Kept apart in the spec.
LARGECAP_LEGS = [
    ("BIG_VALUE_BM_Q5", "VALUE_BM_D10", "25_Portfolios_5x5_CSV.zip", "Average Value Weighted Returns -- Monthly", "BIG HiBM", "TOP_QUINTILE_5x5", "BM quintile 5"),
    ("BIG_VALUE_EP_T3", "VALUE_EP_D10", "6_Portfolios_ME_EP_2x3_CSV.zip", "Value Weight Average Returns -- Monthly", "BIG HiEP", "ABOVE_MEDIAN_2x3", "E/P top 30%"),
    ("BIG_VALUE_CFP_T3", "VALUE_CFP_D10", "6_Portfolios_ME_CFP_2x3_CSV.zip", "Value Weight Average Returns -- Monthly", "BIG HiCFP", "ABOVE_MEDIAN_2x3", "CF/P top 30%"),
    ("BIG_YIELD_DP_T3", "YIELD_DP_D10", "6_Portfolios_ME_DP_2x3_CSV.zip", "Value Weight Average Returns -- Monthly", "BIG HiDP", "ABOVE_MEDIAN_2x3", "D/P top 30%"),
    ("BIG_PROFIT_OP_Q5", "PROFIT_OP_D10", "25_Portfolios_ME_OP_5x5_CSV.zip", "Average Value Weighted Returns -- Monthly", "BIG HiOP", "TOP_QUINTILE_5x5", "OP quintile 5"),
    ("BIG_INVEST_CONS_Q1", "INVEST_CONS_D1", "25_Portfolios_ME_INV_5x5_CSV.zip", "Average Value Weighted Returns -- Monthly", "BIG LoINV", "TOP_QUINTILE_5x5", "INV quintile 1"),
    ("BIG_MOM_12_2_Q5", "MOM_12_2_D10", "25_Portfolios_ME_Prior_12_2_CSV.zip", "Average Value Weighted Returns -- Monthly", "BIG HiPRIOR", "TOP_QUINTILE_5x5", "prior 12-2 quintile 5"),
    ("BIG_LTREV_60_13_Q1", "LTREV_60_13_D1", "25_Portfolios_ME_Prior_60_13_CSV.zip", "Average Value Weighted Returns -- Monthly", "BIG LoPRIOR", "TOP_QUINTILE_5x5", "prior 60-13 quintile 1"),
    ("BIG_LOWBETA_Q1", "LOWBETA_D1", "25_Portfolios_ME_BETA_5x5_CSV.zip", "Average Value Weighted Returns -- Monthly", "BIG LoBETA", "TOP_QUINTILE_5x5", "beta quintile 1, UNLEVERED"),
    ("BIG_LOWVAR_Q1", "LOWVAR_D1", "25_Portfolios_ME_VAR_5x5_CSV.zip", "Average Value Weighted Returns -- Monthly", "BIG LoVAR", "TOP_QUINTILE_5x5", "variance quintile 1"),
    ("BIG_LOWRESVAR_Q1", "LOWRESVAR_D1", "25_Portfolios_ME_RESVAR_5x5_CSV.zip", "Average Value Weighted Returns -- Monthly", "BIG LoVAR", "TOP_QUINTILE_5x5", "residual variance quintile 1 (column label is LoVAR in the RESVAR file)"),
    ("BIG_LOWACCRUAL_Q1", "LOWACCRUAL_D1", "25_Portfolios_ME_AC_5x5_CSV.zip", "Average Value Weighted Returns -- Monthly", "BIG LoAC", "TOP_QUINTILE_5x5", "accruals quintile 1"),
    ("BIG_REPURCHASER_NI_NEG", "REPURCHASER_NI_NEG", "25_Portfolios_ME_NI_5x5_CSV.zip", "Average Value Weighted Returns -- Monthly", "BIG NegNI", "TOP_QUINTILE_5x5", "net issuance < 0"),
]

# Found by the structure-only preflight (code/preflight_inputs.py) on the pinned bytes, before any authorization:
# 18 sentinel cells (-99.99) in 'BIG LoPRIOR' of 25_Portfolios_ME_Prior_60_13, 1931-03 .. 1934-01. The leg starts after the
# last one; nothing is filled. Without this the parser would have refused AFTER the lock and consumed the study.
START_MONTHS = {"BIG_LTREV_60_13_Q1": {"startMonth": "193402",
                                       "startMonthReason": "vendor missing-value sentinels in 18 months 1931-03..1934-01 (structure preflight, no returns read)"}}

PRE_OUTCOME_REVISIONS = [
    {"id": "R1_EXACT_ARGV_AND_FIXED_PATHS", "defect": "v1 check_authorization compared a stored command string with nothing: the real argv, the output path and the raw directory were free, so one approval could be spent repeatedly by choosing a new output path",
     "fix": "argv must equal execution.argv exactly; script, result path, authorization path and input directory are fixed in the spec; cwd must be the repository root (code/exec_gate.py)"},
    {"id": "R2_DURABLE_ONE_SHOT", "defect": "v1 refused only when the chosen output file existed locally",
     "fix": "refuse when the result or FAILED_AFTER_LOCK exists locally, when the result directory appears anywhere in fetched history, or when any ref under the STUDY lock prefix exists on the remote; then the lock tag is pushed ABSENT-ONLY (--force-with-lease=<ref>: and porcelain flag '*') before any input byte is parsed: a plain non-force push of an existing tag at the same commit exits 0 ('up to date') and was found NOT to be a lock in the throwaway-repository test. The prefix belongs to the study, so a later spec version cannot reopen it"},
    {"id": "R3_ENVIRONMENT_AND_HISTORY", "defect": "v1 bound neither the interpreter nor the commit",
     "fix": "exact Python and numpy versions from the authorization; clean tree; the authorization is committed and is the ONLY change since the reviewed commit; the remote is this repository"},
    {"id": "R4_REGISTERED_DENOMINATOR", "defect": "v1 built Holm/BY families from the tests that happened to run, so an unmeasurable test silently shrank the denominator",
     "fix": "every registered key is created before any statistic (run_e1_horizon.test_keys); an unmeasured test keeps its slot with p = 1"},
    {"id": "R5_MEAN_TEST_OVERSIZED", "defect": "the per-horizon HAC t on OVERLAPPING window sums rejected a true null 12-25% of the time at a nominal 5% (synthetic calibration, n = 759)",
     "fix": "the mean is tested ONCE per leg and sample with a Newey-West t on the monthly differential (annualised log excess is horizon-invariant, so per-horizon tests repeat one hypothesis); per-horizon overlapping HAC SEs are descriptive"},
    {"id": "R6_VR_PERMUTATION_OVERSIZED_UNDER_VOLATILITY_CLUSTERING", "defect": "the permutation VR test destroys volatility clustering and rejected 10-14% of the time under a GARCH(1,1)-t5 null",
     "fix": "the primary VR test is the heteroskedasticity-robust Lo-MacKinlay (1988) z2; the permutation null is kept as a descriptive reading"},
    {"id": "R7_WIN_RATE_TEST_DROPPED", "defect": "the win-rate permutation test was oversized under volatility clustering (9-10.5%) and had near-nominal power against persistence and reversion",
     "fix": "win rate is descriptive with three references side by side: observed, Phi(sqrt(h) mu/sigma) (normal i.i.d.), and the permutation-expected win rate (i.i.d. with the empirical distribution)"},
    {"id": "R8_NOT_AN_EFFECTIVE_SAMPLE", "defect": "v1 reported floor(T/h) next to inference as if it were an effective sample size",
     "fix": "nonOverlappingWindows is a count; the HAC effective sample of the monthly mean and the serial-dependence diagnostics (skew, excess kurtosis, ACF of d and d^2) are reported per sample"},
    {"id": "R9_IDENTITY_VS_BOUNDARY", "defect": "v1 called the overlapping-window annualised log excess an identity",
     "fix": "the population identity is 12*mean(d); the overlapping-window mean differs from it by an edge effect, reported as boundaryEffect"},
    {"id": "R10_ECONOMIC_OUTPUTS", "defect": "v1 reported no investor-facing economics",
     "fix": "CAGR and its difference to the market, MDD, Sharpe, IR, CAPM beta and alpha, longest underperformance, worst 3/5/10-year windows, an annual-cost grid and break-even cost, the 2013+ window's percentile among rolling windows; E1B adds the large-cap restriction"},
]


REVIEW = "independent review https://github.com/jaehojung1879-netizen/Investment/pull/400#pullrequestreview-6205133085 at f536bd22 (no outcome existed)"
REVIEW_REVISIONS = [
    {"id": "R11_VR_ESTIMATOR_NAMED", "source": REVIEW,
     "defect": "the spec said 'Lo-MacKinlay z2' but the ratio is the overlapping-window sample-variance ratio, not their bias-corrected VR; the two differ at long horizons",
     "fix": "the calibrated estimator is kept and named in statistics.tests.VR.estimator and in every result (multiplicity.varianceRatioEstimator)"},
    {"id": "R12_INFERENCE_ONLY_WHERE_REGISTERED", "source": REVIEW,
     "defect": "analyse looped over every horizon (E2: H84 got bootstrap, permutation and z2 p-values outside its registered h <= 60) and published a mean-test p for ERA/RECENT samples that carry no registered test",
     "fix": "bootstrap, permutation and z2 run only for spec horizons in inference samples; unregistered samples report the NW mean and SE without p; a non-finite p is p = 1 in Holm and BY"},
    {"id": "R13_POST_LOCK_FAILURE_BOUNDARY", "source": REVIEW,
     "defect": "after the lock, directory creation, serialisation, the temp write and os.replace sat outside the block that records FAILED_AFTER_LOCK",
     "fix": "everything after the lock is one failure boundary; if the failure record itself cannot be written the remote lock alone marks the study consumed; refs are never deleted and the study is never re-run"},
]


def sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def canonical(obj) -> bytes:
    return (json.dumps(obj, indent=1, ensure_ascii=False) + "\n").encode()


class FreezeRefused(SystemExit):
    pass


def write_spec(path: pathlib.Path, obj: dict, authorization: pathlib.Path) -> bytes:
    data = canonical(obj)
    if path.exists() and path.read_bytes() != data:
        if authorization.exists():
            raise FreezeRefused(f"REFUSED: SPEC_FROZEN_BY_AUTHORIZATION {path.name}; write a new spec version")
        old = json.loads(path.read_bytes())
        new_pins = {i["file"]: i["sha256"] for i in obj["inputs"]}
        for i in old.get("inputs", []):
            if i["file"] in new_pins and new_pins[i["file"]] != i["sha256"]:
                raise FreezeRefused(f"REFUSED: PINNED_INPUT_DIGEST_WOULD_CHANGE {i['file']}; a new vendor vintage needs a new spec version")
    path.write_bytes(data)
    return data


def calibration_summary(files=None) -> dict:
    out = {}
    for rel in files or CALIBRATION:
        p = HERE / rel
        if not p.exists():
            raise FreezeRefused(f"REFUSED: CALIBRATION_MISSING {rel}; run code/calibrate_nulls.py first")
        c = json.loads(p.read_text())
        hz = c.get("horizons", [12, 60, 120])
        keep = ["MONTHLY|MEAN_NW_MONTHLY"] + [f"H{h}|{t}" for t in ("VR_LM_Z2", "VR_PERM", "WIN_PERM", "MEAN_NW") for h in hz]
        out[rel] = {"sha256": sha(p), "months": c["months"], "sims": c["sims"], "evidenceClass": c["evidenceClass"],
                    "rejectionRateAtNominal5pct": {d: {k: r[k]["rate"] for k in keep} for d, r in c["rejectionRates"].items()}}
    return out


def statistics_block(horizons=hs.HORIZONS, primary=hs.PRIMARY_HORIZONS, calibration=None) -> dict:
    return {
        "horizonsMonths": list(horizons), "primaryHorizons": list(primary),
        "minNonOverlappingWindows": 4, "bootstrapReps": 2000, "iidNullReps": 2000, "seedBase": 20261205,
        "tests": {
            "MEAN": {"what": "annualised log excess 12*mean(d), d = ln(1+R_leg) - ln(1+R_MKT)",
                     "test": "Newey-West t on the monthly series, Bartlett lag floor(4(T/100)^(2/9)), normal two-sided p; ONE test per leg and sample",
                     "perHorizonReadings": "overlapping-window HAC SEs are reported, labelled descriptive (measured oversized)"},
            "VR": {"what": "Var(sum_h d) / (h Var(d)), h > 1", "estimator": hs.VR_ESTIMATOR,
                   "test": "z = (VR - 1) / sqrt(theta(h)/T), theta(h) = Lo-MacKinlay (1988) heteroskedasticity-robust asymptotic variance; two-sided normal p",
                   "descriptive": ["stationary-bootstrap 95% interval", "permutation-null p (destroys volatility clustering)"]},
            "WINRATE": {"test": "NONE (descriptive)", "references": ["iidGaussianImpliedWinRate = Phi(sqrt(h) mu/sigma)",
                                                                      "permutationExpectedWinRate (i.i.d., empirical marginal)"]},
        },
        "intervals": "stationary bootstrap (Politis-Romano) of the paired monthly series, mean block max(h,12), percentile 95%; descriptive",
        "multiplicity": {"primary": "Holm within MEAN (one per leg, primary sample) and within VR (leg x primary horizons, primary sample)",
                         "secondary": "Benjamini-Yekutieli over every registered test: per leg x inference sample, 1 MEAN + one VR per horizon > 1",
                         "missingP": "every key exists before any statistic; an unmeasured test is p = 1, never dropped"},
        "calibration": calibration_summary(calibration),
    }


def economics_block() -> dict:
    return {"portfolioType": ec.PORTFOLIO_TYPE, "costBasis": "GROSS of costs and taxes; vendor returns include dividends",
            "outputs": ["cagrLeg", "cagrMarket", "cagrDifference", "volatility", "sharpe (vs RF)", "trackingError", "informationRatio",
                        "maxDrawdown and longest months below peak (leg, market, and leg/market relative wealth = underperformance)",
                        "CAPM beta, annual alpha with NW t, residual vol, appraisal ratio",
                        "worst 3/5/10-year holding windows (leg and excess, annualised)",
                        "CAGR difference after an assumed annual cost drag", "break-even annual cost",
                        "recentWindowRank: the 2013-01..2026-09 window's percentile among all rolling windows of that length"],
            "costGridAnnual": list(ec.COST_GRID_ANNUAL), "worstWindowsMonths": list(ec.WORST_WINDOWS_MONTHS),
            "neverMixed": "every leg is long-only and unlevered; long-short factors (HML, UMD, BAB, QMJ) and levered books are never "
                          "passed through these functions and never compared on the same line"}


def execution_block(study_key: str, spec_rel: str, prefix: str) -> dict:
    low = study_key.lower()
    return {"script": f"{ROOT_REL}/code/run_e1_horizon.py", "argv": ["--execute", "--study", study_key],
            "command": f"cd <repository root> && python -I {ROOT_REL}/code/run_e1_horizon.py --execute --study {study_key}",
            "specPath": spec_rel, "resultPath": f"{ROOT_REL}/results/{low}/{low}-result.json",
            "authorizationPath": f"{ROOT_REL}/approval/authorization-{low}.json", "inputDir": f"{ROOT_REL}/inputs/french",
            "inputDirCommitted": False, "codeFiles": CODE_FILES, "repository": REPOSITORY,
            "lockRef": f"{prefix}execution-lock", "lockRefPrefix": prefix, "oneShot": True,
            "afterLock": "any failure writes FAILED_AFTER_LOCK.json next to the result path and consumes the study; nothing deletes or moves a ref"}


def e1_spec(man: dict, v1_spec_sha: str) -> dict:
    base = v1.horizon_spec(man)
    base.pop("execution")
    base.update({
        "schema": "global-alpha-buffett-v1/prereg/horizon-structure/2", "specVersion": 2,
        "supersedes": {"file": "prereg/horizon-structure-v1.json", "sha256": v1_spec_sha,
                       "reason": "v1 had no exact argv, no fixed result path and no lock; its packet's code digests no longer match. v1 is unexecutable and kept unchanged"},
        "status": "PREREGISTERED_NOT_EXECUTED",
        "statistics": statistics_block(),
        "samples": {"fixed": {"COMMON": ["196307", "202609"], **v1.ERAS, "RECENT_2013_PLUS": ["201301", "202609"]},
                    "inferenceSamples": ["MAXIMAL", "COMMON"], "primary": "COMMON", "recentWindow": ["201301", "202609"],
                    "eraBoundariesFixedBeforeOutcome": True,
                    "note": "MAXIMAL is each leg's own first-to-last month; eras and RECENT_2013_PLUS get point estimates, economics and the NW mean reading, no registered test"},
        "economics": economics_block(),
        "execution": execution_block("E1", f"{ROOT_REL}/prereg/horizon-structure-v2.json", "refs/tags/global-alpha-buffett-v1-e1-"),
        "preOutcomeRevisions": PRE_OUTCOME_REVISIONS + REVIEW_REVISIONS,
    })
    base["estimands"].update({
        "annualisedLogExcessFullSampleIdentity": "12 mean(d): the population identity; horizon-invariant",
        "boundaryEffect": "overlapping-window mean minus the identity: first and last h-1 months are under-weighted",
        "permutationExpectedWinRate(h)": "win rate expected if the same monthly d were i.i.d. (empirical marginal)",
    })
    base["whatThisCannotAnswer"] = base["whatThisCannotAnswer"] + [
        "Economics are GROSS: no turnover is observed, so costs are an assumed annual drag and a break-even level, not a measured cost.",
        "A large-cap restriction is a separate study (E1B), never pooled with E1.",
    ]
    return base


def e1b_spec(man: dict) -> dict:
    files = sorted({x[2] for x in LARGECAP_LEGS} | {v1.BENCH_FILE})
    missing = [f for f in files if f not in man]
    if missing:
        raise FreezeRefused(f"REFUSED: NOT_IN_MANIFEST {missing}")
    e1_ids = {x[0] for x in v1.LEGS}
    for leg in LARGECAP_LEGS:
        assert leg[1] in e1_ids, leg
    return {
        "schema": "global-alpha-buffett-v1/prereg/horizon-structure/2", "specVersion": 1,
        "studyId": "global-alpha-buffett-v1-e1b-us-large-cap-long-only-horizon",
        "status": "PREREGISTERED_NOT_EXECUTED", "evidenceClass": "PUBLISHED_HISTORY_RECOMPUTATION_NOT_OUT_OF_SAMPLE",
        "question": "Do the E1 characteristics, restricted to the largest US stocks, keep their horizon pattern and investor economics "
                    "against the CRSP VW market? (A large-cap investor cannot hold most of an all-size decile.)",
        "relationToE1": "separate study with its own authorization, lock and multiplicity; each leg names its E1 counterpart; never pooled",
        "sizeGroups": {"TOP_QUINTILE_5x5": "BIG = top NYSE size quintile; characteristic quintile within it (independent 5x5 sort)",
                       "ABOVE_MEDIAN_2x3": "BIG = above NYSE median size; characteristic top/bottom 30% within it (independent 2x3 sort)",
                       "note": "the two size groups differ in breadth; legs from them are not compared with each other as if equal"},
        "whatThisCannotAnswer": [
            "Same limits as E1: published history, gross of costs, today's vendor vintage, single-stock buy-and-hold NOT_ESTIMABLE.",
            "A quintile inside the top size quintile is a different portfolio from E1's all-size decile; differences mix size and breadth.",
        ],
        "inputs": [{"file": f, "sha256": man[f]["sha256"], "bytes": man[f]["bytes"], "url": man[f]["url"],
                    "vendorVintage": man[f]["vendorVintage"], "rawCommitted": False,
                    "rights": "no licence stated; (c) Fama/French; re-capture with code/fetch_sources.py and verify the digest"} for f in files],
        "benchmark": {"file": v1.BENCH_FILE, "table": None, "construct": "MKT = (Mkt-RF) + RF, CRSP VW all NYSE/AMEX/NASDAQ, dividends included",
                      "riskFree": "RF (one-month T-bill) from the same table"},
        "legs": [{"legId": a, "e1Counterpart": b, "file": c, "table": d, "column": e, "sizeGroup": f, "economicDirection": g,
                  "construction": "value-weighted monthly returns incl. dividends, NYSE breakpoints, independent size x characteristic sort",
                  **START_MONTHS.get(a, {})}
                 for a, b, c, d, e, f, g in LARGECAP_LEGS],
        "estimands": e1_spec_estimands(),
        "statistics": statistics_block(),
        "samples": {"fixed": {"COMMON": ["196307", "202609"], **v1.ERAS, "RECENT_2013_PLUS": ["201301", "202609"]},
                    "inferenceSamples": ["MAXIMAL", "COMMON"], "primary": "COMMON", "recentWindow": ["201301", "202609"],
                    "eraBoundariesFixedBeforeOutcome": True},
        "economics": economics_block(),
        "decisionLanguage": v1.horizon_spec(man)["decisionLanguage"],
        "execution": execution_block("E1B", f"{ROOT_REL}/prereg/horizon-structure-largecap-v1.json", "refs/tags/global-alpha-buffett-v1-e1b-"),
        "preOutcomeRevisions": [{"id": "INHERITS_E1_V2_REVISIONS", "note": "written after R1-R10 of the E1 v2 spec; no E1B outcome exists"},
                                {"id": "B1_SENTINEL_START", "defect": "BIG LoPRIOR (Prior_60_13) carries vendor sentinels 1931-03..1934-01; the parser refuses a sentinel, which would have failed AFTER the lock",
                                 "fix": "the leg's startMonth is 193402, fixed from cell markers only; preflight_inputs.py must pass on the pinned bytes before authorization"},
                                *REVIEW_REVISIONS],
    }


def e1_spec_estimands() -> dict:
    est = dict(v1.horizon_spec({k: {"sha256": "", "bytes": 0, "url": "", "vendorVintage": ""} for k in
                                 {x[1] for x in v1.LEGS} | {v1.BENCH_FILE}})["estimands"])
    est.update({"annualisedLogExcessFullSampleIdentity": "12 mean(d)",
                "boundaryEffect": "overlapping-window mean minus the identity",
                "permutationExpectedWinRate(h)": "win rate expected if the same monthly d were i.i.d."})
    return est


E2_CODE_FILES = [f"{ROOT_REL}/code/{x}" for x in ("run_e2_jkp.py", "run_e1_horizon.py", "horizon_stats.py", "jkp_monthly.py",
                                                  "french_monthly.py", "economics.py", "exec_gate.py")]
E2_PF = "portfolios_[kor]_[all_factors]_[monthly]_[vw_cap].zip"
E2_FAC = "[kor]_[all_factors]_[monthly]_[vw_cap].zip"
E2_MKT = "[kor]_[mkt]_[monthly]_[vw_cap].zip"
# characteristic, vendor direction (from the factor file, read for its 'direction' column only), E1 analogue, literature
E2_LEGS = [
    ("KR_VALUE_BM_T3", "be_me", 1, "VALUE_BM_D10", "book-to-market"),
    ("KR_VALUE_EP_T3", "ni_me", 1, "VALUE_EP_D10", "earnings-to-price"),
    ("KR_VALUE_CFP_T3", "ocf_me", 1, "VALUE_CFP_D10", "operating cash flow-to-price"),
    ("KR_YIELD_DP_T3", "div12m_me", 1, "YIELD_DP_D10", "trailing 12-month dividend yield"),
    ("KR_PROFIT_OPE_T3", "ope_be", 1, "PROFIT_OP_D10", "operating profits to book equity"),
    ("KR_INVEST_CONS_T1", "at_gr1", -1, "INVEST_CONS_D1", "low asset growth"),
    ("KR_MOM_12_1_T3", "ret_12_1", 1, "MOM_12_2_D10", "past 12-1 month winners (E1 uses 12-2)"),
    ("KR_LTREV_60_12_T1", "ret_60_12", -1, "LTREV_60_13_D1", "long-term losers"),
    ("KR_LOWBETA_T1", "betabab_1260d", -1, "LOWBETA_D1", "low beta (Frazzini-Pedersen estimator), UNLEVERED"),
    ("KR_LOWVOL21_T1", "rvol_21d", -1, "LOWVAR_D1", "low 21-day return volatility"),
    ("KR_LOWIVOL_T1", "ivol_capm_252d", -1, "LOWRESVAR_D1", "low 252-day CAPM idiosyncratic volatility"),
    ("KR_LOWACCRUAL_T1", "oaccruals_at", -1, "LOWACCRUAL_D1", "low operating accruals"),
    ("KR_LOWISSUANCE_T1", "chcsho_12m", -1, "REPURCHASER_NI_NEG", "low 12-month share issuance (not the same as net repurchasers)"),
    ("KR_SMALL_T1", "market_equity", -1, "SMALL_ME_D1", "small market equity"),
]
KR_ERAS = {"ERA_KR_1988_1999": ["198807", "199912"], "ERA_KR_2000_2009": ["200001", "200912"],
           "ERA_KR_2010_2019": ["201001", "201912"], "ERA_KR_2020_2025": ["202001", "202512"]}


def addendum() -> dict:
    rows = [json.loads(x) for x in (HERE / "sources" / "source-manifest-addendum-e2.jsonl").read_text().splitlines()]
    return {r["localName"]: r for r in rows}


def e2_spec(man: dict) -> dict:
    add = addendum()
    allm = {**man, **{r["localName"]: r for r in (json.loads(x) for x in (HERE / "sources" / "source-manifest.jsonl").read_text().splitlines())}, **add}
    files = [E2_PF, E2_MKT, v1.BENCH_FILE]
    return {
        "schema": "global-alpha-buffett-v1/prereg/horizon-structure/2", "specVersion": 1,
        "studyId": "global-alpha-buffett-v1-e2-korea-jkp-long-only-horizon",
        "status": "PREREGISTERED_NOT_EXECUTED", "evidenceClass": "PUBLISHED_HISTORY_RECOMPUTATION_NOT_OUT_OF_SAMPLE",
        "question": "For Korean long-only tercile legs (JKP, capped value weight, non-micro breakpoints), how do win rate, dispersion "
                    "and annualised excess over the JKP Korean capped value-weighted market behave from 1 to 60 months, and what "
                    "were the investor economics?",
        "relationToE1": "independent study: own authorization, lock and multiplicity; terciles are NOT E1's deciles and are never pooled or ranked against them",
        "whatThisCannotAnswer": [
            "Published, vendor-reconstructed history (JKP vintage 2026-04-14); not out-of-sample.",
            "Terciles hold a third of non-micro stocks: far broader than a 3-5 name book.",
            "Gross of costs and Korean transaction tax; costs are an assumed annual drag and a break-even level.",
            "Levels are USD; relative performance d is FX-invariant, CAGR/Sharpe/drawdown are not KRW figures.",
            "The vendor winsorises Korean (Compustat-sourced) returns at 0.1/99.9%: extreme months are muted.",
            "H84 and H120 have fewer than 4 non-overlapping windows in every Korean sample: reported descriptively, never tested.",
        ],
        "inputs": [{"file": f, "sha256": allm[f]["sha256"], "bytes": allm[f]["bytes"], "url": allm[f]["url"],
                    "vendorVintage": allm[f]["vendorVintage"], "rawCommitted": False,
                    "rights": allm[f].get("license", "no licence stated; (c) Fama/French")} for f in files],
        "directionProvenance": {"file": E2_FAC, "sha256": allm[E2_FAC]["sha256"],
                                "rule": "long tercile = pf3 if the vendor direction is +1, pf1 if -1; the direction column is the vendor's sign from the original papers"},
        "sources": {"portfolios": E2_PF, "market": E2_MKT, "riskFree": v1.BENCH_FILE},
        "returnBasis": {"vendor": "USD monthly returns in EXCESS of the US 30-day T-bill (decimal)",
                        "evidence": "sources/jkp-return-basis-evidence.json",
                        "construction": "R_leg = ret_leg + RF; R_mkt = ret_mkt + RF; RF = French one-month bill (Ibbotson through 2024-05, ICE BofA US 1-Month Treasury Bill Index from 2024-06; percent/100), same month",
                        "fxInvariance": "for exact USD total returns converted at one exchange rate, ln(1+R_leg) - ln(1+R_mkt) equals the KRW log difference; R here is the vendor excess plus the French RF, an approximation of the vendor's USD total return, so the equivalence holds only up to that approximation",
                        "levels": "USD, approximate (vendor excess return plus an external bill)",
                        "knownApproximation": "JKP subtracted CRSP T30RET (French RF as fallback); the French RF added back differs by delta each month. delta enters leg and market identically, so it cancels exactly in R_leg - R_mkt and in the excess-return metrics (Sharpe, CAPM, IR use R - RF = the vendor excess). In d = ln(1+R_leg) - ln(1+R_mkt) its first derivative is 1/(1+R_leg) - 1/(1+R_mkt), generally non-zero, so d, the MEAN and VR tests, the CAGR difference and underperformance spells carry an approximation error that is not bounded here; levels shift with delta. delta cannot be measured from free inputs"},
        "benchmark": {"file": E2_MKT, "construct": "JKP Korea market, capped value weight (me winsorised at the NYSE 80th percentile), USD excess + RF",
                      "riskFree": "French RF"},
        "validity": {"minStocksPerMonth": 5, "minRunMonths": 240,
                     "rule": "a month is valid if the leg has n >= 5 stocks and market and RF exist; the leg keeps the longest run of "
                             "consecutive valid months ending at its last valid month; earlier months are excluded, never filled; a run "
                             "shorter than 240 months makes the leg NOT_EVALUABLE with its registered tests at p = 1"},
        "legs": [{"legId": a, "characteristic": b, "vendorDirection": c, "pf": "3.0" if c == 1 else "1.0", "e1Analogue": d,
                  "economicDirection": e, "construction": "JKP tercile, capped value weight, non-micro breakpoints, 1-month holding"}
                 for a, b, c, d, e in E2_LEGS],
        "estimands": e1_spec_estimands(),
        "statistics": statistics_block(horizons=(1, 3, 6, 12, 24, 36, 48, 60), primary=(12, 36, 60),
                                       calibration=["prereg/null-calibration-v1-n323.json"]),
        "samples": {"fixed": {"COMMON": ["199902", "202512"], **KR_ERAS, "RECENT_2013_PLUS": ["201301", "202512"]},
                    "inferenceSamples": ["MAXIMAL", "COMMON"], "primary": "COMMON", "recentWindow": ["201301", "202512"],
                    "eraBoundariesFixedBeforeOutcome": True,
                    "commonRationale": "COMMON starts at the latest valid-run start across legs (div12m_me, 1999-02) from the structure preflight (counts and months only); it begins after the 1997-98 crisis, which is therefore only in MAXIMAL"},
        "economics": economics_block(),
        "decisionLanguage": v1.horizon_spec(man)["decisionLanguage"],
        "execution": {**execution_block("E2", f"{ROOT_REL}/prereg/korea-jkp-horizon-v1.json", "refs/tags/global-alpha-buffett-v1-e2-"),
                      "script": f"{ROOT_REL}/code/run_e2_jkp.py", "inputDir": f"{ROOT_REL}/inputs/e2", "codeFiles": E2_CODE_FILES,
                      "command": f"cd <repository root> && python -I {ROOT_REL}/code/run_e2_jkp.py --execute --study E2"},
        "preOutcomeRevisions": [
            {"id": "K1_BENCHMARK_FOUND", "defect": "the phase-1 plan had no public Korean market series and proposed a characteristic-average proxy",
             "fix": "JKP publishes its own Korean capped value-weighted market series ([kor]_[mkt]); added to the manifest addendum and used as the benchmark"},
            {"id": "K2_RETURN_BASIS_VERIFIED", "defect": "whether JKP 'ret' was total or excess was unverified",
             "fix": "vendor code and documentation read before any outcome: USD excess over the US 30-day bill; RF added back to leg and market"},
            {"id": "K3_TESTED_HORIZONS", "defect": "with 323-450 months, H84/H120 have < 4 non-overlapping windows; registering them would pad the BY denominator with p = 1",
             "fix": "registered tests cover h <= 60 (primary 12/36/60); longer horizons are descriptive rows"},
            *REVIEW_REVISIONS,
            {"id": "K4_RF_DESCRIPTION_CORRECTED", "source": REVIEW,
             "defect": "the spec called the French RF the Ibbotson bill (ICE BofA from 2024-06) and claimed the log differential was FX-exact and only second-order affected",
             "fix": "returnBasis states the bill sources, the first-derivative of d with respect to delta, and which outputs are exact versus approximate"},
        ],
    }


E4_CODE_FILES = [f"{ROOT_REL}/code/{x}" for x in ("run_e4_buffett.py", "aqr_monthly.py", "french_monthly.py", "horizon_stats.py",
                                                  "exec_gate.py")]
FF3, FF5, MOM = "F-F_Research_Data_Factors_CSV.zip", "F-F_Research_Data_5_Factors_2x3_CSV.zip", "F-F_Momentum_Factor_CSV.zip"
BAB, QMJ = "Betting-Against-Beta-Equity-Factors-Monthly.xlsx", "Quality-Minus-Junk-Factors-Monthly.xlsx"
ANNUAL = "Annual Factors: January-December"


def e4_spec(v1_buffett_sha: str) -> dict:
    allm = {json.loads(x)["localName"]: json.loads(x) for x in (HERE / "sources" / "source-manifest.jsonl").read_text().splitlines()}
    brk = HERE / "buffett" / "berkshire-published-performance-1965-2025.csv"
    factors = [
        {"name": "Mkt-RF", "kind": "FRENCH_ANNUAL", "file": FF3, "table": ANNUAL, "column": "Mkt-RF"},
        {"name": "SMB", "kind": "FRENCH_ANNUAL", "file": FF3, "table": ANNUAL, "column": "SMB"},
        {"name": "HML", "kind": "FRENCH_ANNUAL", "file": FF3, "table": ANNUAL, "column": "HML"},
        {"name": "RF", "kind": "FRENCH_ANNUAL", "file": FF3, "table": ANNUAL, "column": "RF"},
        {"name": "FF5_Mkt-RF", "kind": "FRENCH_ANNUAL", "file": FF5, "table": ANNUAL, "column": "Mkt-RF"},
        {"name": "FF5_SMB", "kind": "FRENCH_ANNUAL", "file": FF5, "table": ANNUAL, "column": "SMB"},
        {"name": "FF5_HML", "kind": "FRENCH_ANNUAL", "file": FF5, "table": ANNUAL, "column": "HML"},
        {"name": "RMW", "kind": "FRENCH_ANNUAL", "file": FF5, "table": ANNUAL, "column": "RMW"},
        {"name": "CMA", "kind": "FRENCH_ANNUAL", "file": FF5, "table": ANNUAL, "column": "CMA"},
        {"name": "UMD", "kind": "FRENCH_ANNUAL", "file": MOM, "table": "January-December", "column": "Mom"},
        {"name": "BAB", "kind": "AQR_MONTHLY", "file": BAB, "sheet": "BAB Factors", "column": "USA"},
        {"name": "QMJ", "kind": "AQR_MONTHLY", "file": QMJ, "sheet": "QMJ Factors", "column": "USA"},
    ]
    files = sorted({f["file"] for f in factors})
    return {
        "schema": "global-alpha-buffett-v1/prereg/buffett-annual/2", "specVersion": 2,
        "studyId": "global-alpha-buffett-v1-e4-berkshire-annual-factor-regression",
        "supersedes": {"file": "prereg/buffett-replication-v1.json", "sha256": v1_buffett_sha, "part": "stageE4_annual",
                       "reason": "v1 was a design without exact inputs, tests, gate or lock; E5 (monthly) stays blocked by source admission"},
        "status": "PREREGISTERED_NOT_EXECUTED",
        "evidenceClass": "PUBLISHED_HISTORY_RECOMPUTATION_NOT_OUT_OF_SAMPLE (2017-2025 is post-sample for FKP 2018)",
        "question": "How much of Berkshire's annual stock return in excess of the bill is explained by market, size, value, momentum, "
                    "low-beta (BAB) and quality (QMJ) exposures, by period, and how did its investor economics compare with the S&P 500?",
        "whatThisCannotAnswer": [
            "Annual data: n is 9 to 58 years; the post-sample period has 9 observations and only the CAPM is estimable there.",
            "Berkshire is levered through insurance float (FKP estimate ~1.7x); the regressors are unlevered long-short factors, so loadings mix leverage and style.",
            "BAB and QMJ were built decades later: loadings describe what was held, not what was knowable at the time.",
            "Whole-company stock return, not the public stock portfolio and not the private businesses separately.",
            "A Berkshire-style construction is not an Investment model; nothing here is an investable rule.",
        ],
        "inputs": [{"file": f, "sha256": allm[f]["sha256"], "bytes": allm[f]["bytes"], "url": allm[f]["url"],
                    "vendorVintage": allm[f]["vendorVintage"], "rawCommitted": False,
                    "rights": allm[f].get("license", "no licence stated; (c) Fama/French")} for f in files],
        "committedInputs": [{"path": f"{ROOT_REL}/buffett/berkshire-published-performance-1965-2025.csv",
                             "sha256": sha(brk), "column": "berkshire_per_share_market_value_pct",
                             "benchmarkColumn": "sp500_with_dividends_pct",
                             "provenance": "transcribed from Berkshire's 2025 annual report, digest in the file header"}],
        "factors": factors,
        "models": {"M1": ["Mkt-RF"], "M2": ["Mkt-RF", "SMB", "HML", "UMD"], "M3": ["Mkt-RF", "SMB", "HML", "UMD", "BAB"],
                   "M4": ["Mkt-RF", "SMB", "HML", "UMD", "BAB", "QMJ"],
                   "M5": ["FF5_Mkt-RF", "FF5_SMB", "FF5_HML", "RMW", "CMA", "UMD"]},
        "samples": {"FKP_ORIGINAL_ANNUAL_APPROX": [1977, 2016], "POST_SAMPLE": [2017, 2025], "LAST_5": [2021, 2025],
                    "LAST_10": [2016, 2025], "LAST_20": [2006, 2025], "LAST_30": [1996, 2025], "FULL": [1968, 2025]},
        "estimation": {"method": "OLS, HC1 (White) SE, Student-t p with n-k df",
                       "estimableRule": "a (model, sample) pair is estimated and registered only if n - k >= 5, decided from year counts before any data are read",
                       "annualisation": "BAB and QMJ monthly USA series compounded January-December; a year is used only with all 12 months",
                       "dependent": "Berkshire per-share market value change minus French annual RF"},
        "primaryTests": ["M1|FULL", "M4|FULL", "M1|POST_SAMPLE"],
        "multiplicity": {"primary": "Holm over the 3 primary alphas", "secondary": "Benjamini-Yekutieli over every registered alpha",
                         "missingP": "a registered pair that cannot be estimated is p = 1"},
        "economics": {"what": "Berkshire vs S&P 500 (with dividends) from the published table: CAGR and difference, annual-path drawdown, "
                              "relative drawdown and longest spell behind the S&P, worst 3/5/10-year windows",
                      "portfolioType": "BERKSHIRE_WHOLE_COMPANY_STOCK_LEVERED_VIA_FLOAT_VS_UNLEVERED_LONG_SHORT_FACTORS",
                      "neverMixed": "factor regressors are long-short and unlevered; they are never reported as investable comparators"},
        "rights": {"aqr": "AQR terms of use forbid reproducing or publishing information from the site without consent. M3/M4 publish "
                          "regression statistics derived from BAB/QMJ; the owner's authorization must accept that explicitly "
                          "(field aqrDerivedStatisticsAccepted: true) or request a spec revision without M3/M4 BEFORE authorizing",
                   "french": "no licence stated; raw not committed"},
        "decisionLanguage": {"allowed": ["alpha estimate with CI and the MDE for its sample", "loading with SE", "consistent / not consistent with FKP"],
                             "forbidden": ["Buffett's alpha is explained / disproved", "investable", "out-of-sample replication of Investment"]},
        "execution": {**execution_block("E4", f"{ROOT_REL}/prereg/buffett-annual-v2.json", "refs/tags/global-alpha-buffett-v1-e4-"),
                      "script": f"{ROOT_REL}/code/run_e4_buffett.py", "inputDir": f"{ROOT_REL}/inputs/e4", "codeFiles": E4_CODE_FILES,
                      "command": f"cd <repository root> && python -I {ROOT_REL}/code/run_e4_buffett.py --execute --study E4",
                      "environmentKeys": ["python", "numpy", "scipy"],
                      "requiredAuthorizationFlags": ["aqrDerivedStatisticsAccepted"]},
    }


def registered_test_count(spec: dict) -> dict:
    if "models" in spec:
        n = 0
        for a, b in spec["samples"].values():
            n += sum(1 for regs in spec["models"].values() if (b - a + 1) - (len(regs) + 1) >= 5)
        return {"primary": len(spec["primaryTests"]), "allRegistered": n}
    nleg = len(spec["legs"])
    per = 1 + sum(1 for h in spec["statistics"]["horizonsMonths"] if h > 1)
    return {"primaryMEAN": nleg, "primaryVR": nleg * len(spec["statistics"]["primaryHorizons"]),
            "allRegistered": nleg * len(spec["samples"]["inferenceSamples"]) * per}


REVIEW_URL = "https://github.com/jaehojung1879-netizen/Investment/pull/400#pullrequestreview-6205133085"

# A hold is recorded in the packet and enforced by procedure, not by the gate: the gate needs an independent review record that
# names the spec, and none exists for a study the reviewer held. Holding E4 does not touch E1, E1B or E2.
EXECUTION_HOLDS = {
    "E4": {
        "status": "RIGHTS_BLOCKED", "source": REVIEW_URL, "independentOf": ["E1", "E1B", "E2"],
        "reason": "AQR terms of use require prior written consent to reproduce or publish information; no consent covering BAB/QMJ-derived "
                  "regression statistics was found, and M3/M4 (M4 FULL is a primary test) publish exactly those. The authorization flag "
                  "aqrDerivedStatisticsAccepted is the owner's acceptance, not AQR's permission, and cannot release this hold.",
        "releaseCondition": "written AQR consent covering the published statistics, OR a new E4 spec version without M3/M4 with its own "
                            "independent review. Until then no authorization-e4.json is committed and the study is not executed.",
        "specChanged": False,
    },
}

PRESERVATION_BY_RIGHTS = {
    "NONE_STATED": "owner's private custody; not committed to public Git (no explicit redistribution licence was found)",
    "CC-BY-NC-4.0": "owner's private custody by default; a public commit would need the owner's confirmation that the use is "
                    "non-commercial and attributed (CC BY-NC 4.0)",
    "AQR_TERMS_OF_USE": "personal-use copy in the owner's private custody only; no redistribution (AQR terms); study held, see executionHold",
}


def preservation(spec: dict) -> dict:
    """Where each pinned byte string may live. Raw vendor bytes are never in the public repository (rawCommitted is false)."""
    rows = []
    for i in spec["inputs"]:
        rights = "NONE_STATED" if i.get("rights", "").startswith("no licence stated") else i.get("rights")  # E1/E1B wording
        if i.get("rawCommitted") is not False or rights not in PRESERVATION_BY_RIGHTS:
            raise FreezeRefused(f"REFUSED: UNCLASSIFIED_INPUT_RIGHTS {i['file']}")
        rows.append({"file": i["file"], "sha256": i["sha256"], "rights": rights, "path": PRESERVATION_BY_RIGHTS[rights]})
    return {"rawInPublicGit": False, "verifyBeforeRun": "sha256 of every file equals the packet digest (the gate also checks this)",
            "ifTheVendorReissuesTheFile": "do not edit a digest; the old study cannot run on new bytes; write a new spec version",
            "inputs": rows}


def packet(study_key: str, spec_rel_here: str, spec_bytes: bytes) -> dict:
    spec = json.loads(spec_bytes)
    ex = spec["execution"]
    repo = HERE.parents[1]
    code = {f: sha(repo / f) for f in ex["codeFiles"]}
    spec_sha = hashlib.sha256(spec_bytes).hexdigest()
    inputs = {i["file"]: i["sha256"] for i in spec["inputs"]}
    env_keys = ex.get("environmentKeys", ["python", "numpy"])
    vintage = {"E2": "JKP files carry vendor vintage 2026-04-14 (Last-Modified 2026-08-04) and are replaced at the next JKP update; "
                     "the [kor]_[mkt] file is pinned in sources/source-manifest-addendum-e2.jsonl",
               "E4": "French files re-issue at each monthly update (Last-Modified 2026-10-27); AQR states it reconstructs the full history "
                     "at each update (Last-Modified 2026-11-27); keep a private copy of the pinned bytes or execute before the update"}
    return {
        "schema": "global-alpha-buffett-v1/approval-packet/2", "study": spec["studyId"], "studyKey": study_key,
        "historical_execution_authorized": False,
        "whatApprovalWouldAllow": f"exactly ONE execution: `{ex['command']}`, writing only {ex['resultPath']}",
        "specFile": spec_rel_here, "specSha256": spec_sha, "codeSha256": code, "inputs": spec["inputs"],
        "argv": ex["argv"], "script": ex["script"], "cwd": "repository root", "resultPath": ex["resultPath"],
        "authorizationPath": ex["authorizationPath"], "inputDir": ex["inputDir"], "lockRef": ex["lockRef"],
        "lockRefPrefix": ex["lockRefPrefix"], "registeredTests": registered_test_count(spec),
        "environmentTemplate": {**{k: "<exact version of the executing environment>" for k in env_keys},
                                "developmentEnvironment": "synthetic checks ran on Python 3.13.18 / numpy 2.3.1 / scipy 1.16.0; CI runs Python 3.11 (all pinned in requirements.txt)"},
        "authorizationTemplate": {
            "historicalExecutionAuthorized": True, "studyId": spec["studyId"], "specSha256": spec_sha, "argv": ex["argv"],
            "script": ex["script"], "resultPath": ex["resultPath"], "codeSha256": code, "inputSha256": inputs,
            "environment": {k: "<x.y.z>" for k in env_keys},
            **{flag: "<true only if the owner accepts it; see the spec>" for flag in ex.get("requiredAuthorizationFlags", [])},
            "reviewedCommit": "<full SHA of the reviewed commit; the authorization file must be the ONLY change after it>",
            "ownerApproval": {"approverGitHubLogin": ex["repository"].split("/")[0], "date": "<YYYY-MM-DD>"},
            "independentReview": {"reviewer": "<non-author reviewer identity (not the implementing agent)>",
                                  "reviewUrl": f"<https://github.com/{ex['repository']}/pull/400#... review record>",
                                  "reviewedCommit": "<the same full SHA as reviewedCommit>", "specSha256": spec_sha}},
        "identityVerificationBeforeRun": [
            f"gh api repos/{ex['repository']}/commits/<authorization commit> --jq '.author.login, .commit.verification.verified' "
            f"-> {ex['repository'].split('/')[0]}, true (the owner's own GitHub-verified commit; the agent's commits read 'claude')",
            "the review record at reviewUrl exists, is not authored by the implementing agent, and quotes reviewedCommit and specSha256",
            f"git diff --name-only <reviewedCommit> HEAD -> exactly {ex['authorizationPath']}"],
        "gateRefusesWhen": ["argv, script path or cwd differs", "spec, any code file or any input digest differs",
                            "authorization field differs or is a placeholder",
                            "approver is not the repository owner, reviewer is the implementing agent, or the review record names another commit or spec",
                            "a required environment key is missing, or a Python/numpy(/scipy) version differs",
                            "tree dirty, authorization uncommitted, or any other file changed since reviewedCommit",
                            "remote is not this repository", "result or FAILED_AFTER_LOCK exists, result directory in fetched history",
                            "any ref under the study lock prefix exists on the remote", "the non-force lock push is refused"],
        "inputsPreparation": f"place the exact zips in {ex['inputDir']} (gitignored). Re-capture with code/fetch_sources.py; a digest "
                             "mismatch means the vendor re-issued the file: do NOT edit the digest, write a new spec version",
        "vintageRisk": vintage.get(study_key, "French re-computes and re-issues every file at each monthly update (current vintage "
                       "Last-Modified 2026-10-27). After the next update the pinned bytes are no longer downloadable from the vendor; the owner "
                       "should keep a private copy of the pinned zips (not committed: no redistribution licence) or execute before the update"),
        "preflight": f"python -I {ROOT_REL}/code/preflight_inputs.py --study {study_key} <dir with the zips> (structure only: tables, columns, "
                     "months, sentinels; writes no return)",
        "syntheticCheck": f"python -I {ex['script']} --synthetic <scratch dir> (invented inputs, SYN/SYNTHETIC labels)",
        "committedInputs": spec.get("committedInputs", []),
        "preservation": preservation(spec),
        **({"executionHold": EXECUTION_HOLDS[study_key]} if study_key in EXECUTION_HOLDS else {}),
        "riskOfRunning": "none to production; public portfolio returns; result is PUBLISHED_HISTORY_RECOMPUTATION, not out-of-sample",
    }


def main() -> int:
    man = v1.manifest()
    v1_sha = sha(HERE / "prereg" / "horizon-structure-v1.json")
    out = {}
    for key, rel, build in (("E1", "prereg/horizon-structure-v2.json", lambda: e1_spec(man, v1_sha)),
                            ("E1B", "prereg/horizon-structure-largecap-v1.json", lambda: e1b_spec(man)),
                            ("E2", "prereg/korea-jkp-horizon-v1.json", lambda: e2_spec(man)),
                            ("E4", "prereg/buffett-annual-v2.json", lambda: e4_spec(sha(HERE / "prereg" / "buffett-replication-v1.json")))):
        spec_obj = build()
        auth = HERE.parents[1] / spec_obj["execution"]["authorizationPath"]
        data = write_spec(HERE / rel, spec_obj, auth)
        pk = packet(key, rel, data)
        pk_path = HERE / "approval" / f"approval-packet-{key.lower()}-{'v2' if key in ('E1', 'E4') else 'v1'}.json"
        if auth.exists() and pk_path.exists() and pk_path.read_bytes() != canonical(pk):
            raise FreezeRefused(f"REFUSED: PACKET_FROZEN_BY_AUTHORIZATION {pk_path.name}")
        pk_path.write_bytes(canonical(pk))
        out[key] = {"specSha256": pk["specSha256"], "registeredTests": pk["registeredTests"]}
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
