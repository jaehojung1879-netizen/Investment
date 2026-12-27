"""오늘이 월말 거래일 마감 뒤인지 판정해 실행 여부와 신호월·기준일을 key=value로 낸다."""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper                                   # noqa: E402


def resolve(month, now):
    if month:
        return "yes", int(month)
    m = now.year * 100 + now.month
    for k in (m, m - 1 if m % 100 > 1 else m - 89):
        a, b = paper.window(k)
        if a <= now < b:
            return "yes", k
    return "no", m


if __name__ == "__main__":
    run, m = resolve((sys.argv[1] if len(sys.argv) > 1 else "").strip(), datetime.now(timezone.utc))
    print(f"run={run}\nmonth={m}\nasof={paper.last_session(m)}")
