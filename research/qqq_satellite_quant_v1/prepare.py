"""Prepare only the read-only source subset. Use a clean directory."""

from pathlib import Path
import subprocess as sp, sys
import requests

D = Path(__file__).resolve().parent
repo = sys.argv[1]
revs = dict(x.split() for x in (D / "revisions.txt").read_text().splitlines())


def git(n, path, dest):
    file = Path(dest)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(sp.check_output(["git", "-C", repo, "show", revs[n] + ":" + path]))


for n, name, li in [
    (
        "344",
        "us_topk_market_cap_v1",
        ["fixed-holding-performance.csv", "nav-segments.json", "concentration.json"],
    ),
    (
        "351",
        "kr_us_exposure_preserving_v1",
        [f"US/cohorts-{h}.csv.gz" for h in (126, 252)],
    ),
    (
        "352",
        "kr_us_replica_filter_v1",
        ["US/candidate-support.csv.gz"]
        + [f"US/full-contribution-{h}.csv.gz" for h in (126, 252)],
    ),
    ("434", "etf_conditions", ["monthly.csv", "ledger.csv.gz"]),
    (
        "435",
        "us_conditional_opportunity_v1",
        ["tables/states_flags_realtime.csv", "tables/states_realtime.csv"],
    ),
]:
    for f in li:
        git("p" + n, "research/" + name + "/results/" + f, n + "/results/" + f)
git(
    "p340",
    "research/us_historical_market_recovery_v1/results/security-lineage.json",
    "lineage.json",
)
git(
    "main",
    "data/research/us-capital-allocation-alpha-v1/sp500-snapshot-sectors.json.gz",
    "snap.gz",
)
for f, u in {
    "test3": "https://www.sec.gov/files/company_tickers.json",
    "fed": "https://www.federalreserve.gov/releases/h10/hist/dat00_ko.htm",
    "sub": "https://data.sec.gov/submissions/CIK0000075677.json",
    "pkg": "https://www.sec.gov/Archives/edgar/data/75677/000095017023016955/pkg-20230331.htm",
}.items():
    if not Path(f).exists():
        r = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=45)
        r.raise_for_status()
        Path(f).write_bytes(r.content)
