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


def calibration_summary() -> dict:
    out = {}
    for rel in CALIBRATION:
        p = HERE / rel
        if not p.exists():
            raise FreezeRefused(f"REFUSED: CALIBRATION_MISSING {rel}; run code/calibrate_nulls.py first")
        c = json.loads(p.read_text())
        keep = ("MONTHLY|MEAN_NW_MONTHLY", "H12|VR_LM_Z2", "H60|VR_LM_Z2", "H120|VR_LM_Z2", "H12|VR_PERM", "H60|VR_PERM",
                "H120|VR_PERM", "H12|WIN_PERM", "H120|WIN_PERM", "H12|MEAN_NW", "H120|MEAN_NW")
        out[rel] = {"sha256": sha(p), "months": c["months"], "sims": c["sims"], "evidenceClass": c["evidenceClass"],
                    "rejectionRateAtNominal5pct": {d: {k: r[k]["rate"] for k in keep} for d, r in c["rejectionRates"].items()}}
    return out


def statistics_block() -> dict:
    return {
        "horizonsMonths": list(hs.HORIZONS), "primaryHorizons": list(hs.PRIMARY_HORIZONS),
        "minNonOverlappingWindows": 4, "bootstrapReps": 2000, "iidNullReps": 2000, "seedBase": 20261205,
        "tests": {
            "MEAN": {"what": "annualised log excess 12*mean(d), d = ln(1+R_leg) - ln(1+R_MKT)",
                     "test": "Newey-West t on the monthly series, Bartlett lag floor(4(T/100)^(2/9)), normal two-sided p; ONE test per leg and sample",
                     "perHorizonReadings": "overlapping-window HAC SEs are reported, labelled descriptive (measured oversized)"},
            "VR": {"what": "Var(sum_h d) / (h Var(d)), h > 1", "test": "Lo-MacKinlay (1988) heteroskedasticity-robust z2, two-sided",
                   "descriptive": ["stationary-bootstrap 95% interval", "permutation-null p (destroys volatility clustering)"]},
            "WINRATE": {"test": "NONE (descriptive)", "references": ["iidGaussianImpliedWinRate = Phi(sqrt(h) mu/sigma)",
                                                                      "permutationExpectedWinRate (i.i.d., empirical marginal)"]},
        },
        "intervals": "stationary bootstrap (Politis-Romano) of the paired monthly series, mean block max(h,12), percentile 95%; descriptive",
        "multiplicity": {"primary": "Holm within MEAN (one per leg, primary sample) and within VR (leg x primary horizons, primary sample)",
                         "secondary": "Benjamini-Yekutieli over every registered test: per leg x inference sample, 1 MEAN + one VR per horizon > 1",
                         "missingP": "every key exists before any statistic; an unmeasured test is p = 1, never dropped"},
        "calibration": calibration_summary(),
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
        "preOutcomeRevisions": PRE_OUTCOME_REVISIONS,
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
                                 "fix": "the leg's startMonth is 193402, fixed from cell markers only; preflight_inputs.py must pass on the pinned bytes before authorization"}],
    }


def e1_spec_estimands() -> dict:
    est = dict(v1.horizon_spec({k: {"sha256": "", "bytes": 0, "url": "", "vendorVintage": ""} for k in
                                 {x[1] for x in v1.LEGS} | {v1.BENCH_FILE}})["estimands"])
    est.update({"annualisedLogExcessFullSampleIdentity": "12 mean(d)",
                "boundaryEffect": "overlapping-window mean minus the identity",
                "permutationExpectedWinRate(h)": "win rate expected if the same monthly d were i.i.d."})
    return est


def registered_test_count(spec: dict) -> dict:
    nleg = len(spec["legs"])
    per = 1 + sum(1 for h in spec["statistics"]["horizonsMonths"] if h > 1)
    return {"primaryMEAN": nleg, "primaryVR": nleg * len(spec["statistics"]["primaryHorizons"]),
            "allRegistered": nleg * len(spec["samples"]["inferenceSamples"]) * per}


def packet(study_key: str, spec_rel_here: str, spec_bytes: bytes) -> dict:
    spec = json.loads(spec_bytes)
    ex = spec["execution"]
    repo = HERE.parents[1]
    code = {f: sha(repo / f) for f in ex["codeFiles"]}
    spec_sha = hashlib.sha256(spec_bytes).hexdigest()
    inputs = {i["file"]: i["sha256"] for i in spec["inputs"]}
    return {
        "schema": "global-alpha-buffett-v1/approval-packet/2", "study": spec["studyId"], "studyKey": study_key,
        "historical_execution_authorized": False,
        "whatApprovalWouldAllow": f"exactly ONE execution: `{ex['command']}`, writing only {ex['resultPath']}",
        "specFile": spec_rel_here, "specSha256": spec_sha, "codeSha256": code, "inputs": spec["inputs"],
        "argv": ex["argv"], "script": ex["script"], "cwd": "repository root", "resultPath": ex["resultPath"],
        "authorizationPath": ex["authorizationPath"], "inputDir": ex["inputDir"], "lockRef": ex["lockRef"],
        "lockRefPrefix": ex["lockRefPrefix"], "registeredTests": registered_test_count(spec),
        "environmentTemplate": {"python": "<exact x.y.z of the executing interpreter>", "numpy": "<exact numpy version>",
                                "developmentEnvironment": "synthetic checks ran on Python 3.13.18 / numpy 2.3.1; CI runs Python 3.11"},
        "authorizationTemplate": {
            "historicalExecutionAuthorized": True, "studyId": spec["studyId"], "specSha256": spec_sha, "argv": ex["argv"],
            "script": ex["script"], "resultPath": ex["resultPath"], "codeSha256": code, "inputSha256": inputs,
            "environment": {"python": "<x.y.z>", "numpy": "<x.y.z>"},
            "reviewedCommit": "<full SHA of the reviewed commit; the authorization file must be the ONLY change after it>",
            "ownerApproval": "<owner name and date>", "independentReview": "<reviewer and review link>"},
        "gateRefusesWhen": ["argv, script path or cwd differs", "spec, any code file or any input digest differs",
                            "authorization field differs or is a placeholder", "Python/numpy version differs",
                            "tree dirty, authorization uncommitted, or any other file changed since reviewedCommit",
                            "remote is not this repository", "result or FAILED_AFTER_LOCK exists, result directory in fetched history",
                            "any ref under the study lock prefix exists on the remote", "the non-force lock push is refused"],
        "inputsPreparation": f"place the exact zips in {ex['inputDir']} (gitignored). Re-capture with code/fetch_sources.py; a digest "
                             "mismatch means the vendor re-issued the file: do NOT edit the digest, write a new spec version",
        "vintageRisk": "French re-computes and re-issues every file at each monthly update (current vintage Last-Modified 2026-10-27). "
                       "After the next update the pinned bytes are no longer downloadable from the vendor; the owner should keep a private "
                       "copy of the pinned zips (not committed: no redistribution licence) or execute before the update",
        "preflight": f"python -I {ROOT_REL}/code/preflight_inputs.py --study {study_key} <dir with the zips> (structure only: tables, columns, "
                     "months, sentinels; writes no return)",
        "syntheticCheck": f"python -I {ROOT_REL}/code/run_e1_horizon.py --synthetic <scratch dir> (invented series, SYN_* labels)",
        "riskOfRunning": "none to production; public portfolio returns; result is PUBLISHED_HISTORY_RECOMPUTATION, not out-of-sample",
    }


def main() -> int:
    man = v1.manifest()
    v1_sha = sha(HERE / "prereg" / "horizon-structure-v1.json")
    out = {}
    for key, rel, build in (("E1", "prereg/horizon-structure-v2.json", lambda: e1_spec(man, v1_sha)),
                            ("E1B", "prereg/horizon-structure-largecap-v1.json", lambda: e1b_spec(man))):
        spec_obj = build()
        auth = HERE.parents[1] / spec_obj["execution"]["authorizationPath"]
        data = write_spec(HERE / rel, spec_obj, auth)
        pk = packet(key, rel, data)
        pk_path = HERE / "approval" / f"approval-packet-{key.lower()}-{'v2' if key == 'E1' else 'v1'}.json"
        if auth.exists() and pk_path.exists() and pk_path.read_bytes() != canonical(pk):
            raise FreezeRefused(f"REFUSED: PACKET_FROZEN_BY_AUTHORIZATION {pk_path.name}")
        pk_path.write_bytes(canonical(pk))
        out[key] = {"specSha256": pk["specSha256"], "registeredTests": pk["registeredTests"]}
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
