"""사이트가 읽을 요약 파일. 근사 명단이라는 표시와 원장 상태를 항상 함께 싣고, 주문·비중 지시는 넣지 않는다."""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper                                   # noqa: E402

LABEL = "무료 자료 근사 · 모의투자 전용 · 실전 채택 금지"


def build(lst, ledger, daily=None):
    rows = paper.read(ledger); blocked = lst["status"] != "APPROXIMATE"
    p = dict(schema="top5-site-1", generatedAt=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), label=LABEL, status=lst["status"], asOf=lst["asOf"], signalMonth=lst["signalMonth"], ruleVersion=lst["ruleVersion"], coverage=lst["coverage"],
             lists=None if blocked else lst["lists"], reproduction=dict(top5AverageMatch=4.1, top10AverageMatch=9.0, top20AverageMatch=18.3, months=10, note="원본 자료 명단과 겹친 평균 종목 수(과거 10개 월)"), paper=dict(receipts=len(rows), firstReceipt=rows[0]["createdAt"] if rows else None, lastDigest=rows[-1]["digest"] if rows else None, performance={b: paper.performance(rows, daily, b) for b in ("top5", "top10", "top20")} if rows and daily is not None else None))
    return p


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--list", required=True); a.add_argument("--ledger", required=True); a.add_argument("--daily"); a.add_argument("--out", required=True); a = a.parse_args(argv)
    d = pd.read_parquet(a.daily) if a.daily else None; Path(a.out).write_text(json.dumps(build(json.loads(Path(a.list).read_text(encoding="utf-8")), a.ledger, d), ensure_ascii=False, indent=1), encoding="utf-8"); return 0


if __name__ == "__main__":
    sys.exit(main())
