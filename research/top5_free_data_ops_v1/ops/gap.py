"""SEC가 막힌 환경에서 그 달 상위 1,000종목 중 저장소에 없는 종목만 Finnhub로 채운다. 이미 채운 종목은 최근 창만 갱신한다."""
import argparse
import gzip
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect                                 # noqa: E402
import run_month                               # noqa: E402


def tickers(folder):
    return {json.loads(x)["ticker"] for f in Path(folder).glob("finnhub-*.jsonl.gz") for x in gzip.open(f)}


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--prices", required=True); a.add_argument("--store", required=True); a.add_argument("--state", required=True); a.add_argument("--through", required=True); a.add_argument("--repo", default="."); a.add_argument("--plan", action="store_true"); a = a.parse_args(argv)
    m = int(a.through[:4]) * 100 + int(a.through[5:7]); u = run_month.universe(pd.read_parquet(Path(a.prices) / "px.parquet"), pd.read_csv(Path(run_month.HERE) / "data/universe_map.csv", dtype={"sic": str}), m)
    have, held = tickers(a.store), tickers(a.state); need = sorted(set(u.index[(u.foreign_convert == 0) & u.cik.notna()]) - have); new = [t for t in need if t not in held]; old = [t for t in need if t in held]
    print(f"상위 1,000종목 중 저장소 보유 {len(set(u.index) & have)}, 부족 {len(need)} (신규 {len(new)}, 갱신 {len(old)}), 예상 호출 {len(new) * 10 + len(old) * 2}회")
    if a.plan:
        return 0
    s = "OK"
    if new:
        s = collect.finnhub_gap(a.repo, a.state, new, a.through, 2020, 5200, 200)
    if old and s == "OK":
        s = collect.finnhub_gap(a.repo, a.state, old, a.through, int(a.through[:4]) - (int(a.through[5:7]) < 4), 2200, 60)
    print("Finnhub", s); return 0 if s == "OK" else 4


if __name__ == "__main__":
    sys.exit(main())
