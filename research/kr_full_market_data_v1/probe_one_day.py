"""1단계: 2024-01-02 코스닥 하루만 조회한다.

인증 헤더, 요청 주소, 오류 해석은 기존 수집기의 `call`을 그대로 쓴다. 저장소와
Actions 로그가 공개이므로 시세 행은 출력하지 않고 건수와 열 이름만 남긴다.
키는 어떤 경로로도 출력하지 않는다.

종료 코드: 0 = 정상 응답, 2 = 키 없음, 4 = 거절 또는 읽을 수 없는 응답.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from pipeline import krx_universe as KU  # noqa: E402
from collect_krx_universe_snapshots import (DEFAULT_BASE, Refused, call,  # noqa: E402
                                            malformed_rows, row_dates)

ENDPOINT = "sto/ksq_bydd_trd"
DAY = "2024-01-02"


def probe(auth_key: str, *, fetch=call, log=print) -> int:
    log(f"조회: {ENDPOINT} basDd={DAY} (1콜)")
    try:
        payload = fetch(DEFAULT_BASE, ENDPOINT, {"basDd": DAY.replace("-", "")}, auth_key)
    except Refused as exc:
        log(f"결과: 거절 — {exc}")
        return 4
    issues, error = KU.parse_issues(payload)
    if error or not issues or row_dates(payload) != {DAY}:
        log(f"결과: 사용할 수 없는 응답 — 오류 {error} · 종목 {len(issues)} · "
            f"날짜 {sorted(map(str, row_dates(payload)))}")
        return 4
    key = next(k for k in KU.ROWS_KEYS if k in payload)
    columns = sorted({c for row in payload[key] for c in row})
    log(f"결과: 정상 — {len(issues)}종목 · 읽을 수 없는 행 {malformed_rows(payload)}")
    log(f"열: {' '.join(columns)}")
    return 0


def main() -> int:
    auth_key = (os.environ.get("KRX_API_KEY") or "").strip()
    if not auth_key:
        print("KRX_API_KEY가 없습니다. 중단합니다.")
        return 2
    return probe(auth_key)


if __name__ == "__main__":
    raise SystemExit(main())
