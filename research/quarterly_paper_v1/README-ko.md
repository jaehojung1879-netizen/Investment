# 분기 모의 투자안 운용 엔진 (quarterly-paper-v1)

시가총액 상위 5개사에 70%(각 14%), 재무점수 상위 5개사에 30%(각 6%)를 두는 모의 명단을 분기마다 한 번 기록한다. 같은 기업이 두 묶음에 있으면 20%로 합친다. 실제 계좌를 읽지 않고 주문 기능이 없다.

## 과거 백테스트와 다른 버전이다

| | 과거 연구 | 이 운용 버전 |
|---|---|---|
| 규칙 버전 | `cap70-e30-v1` | `cap70-e30-ops-v1` |
| 시총 기준 | `SAT01-352-e950496-Q-v1`. 분기 직전 주의 S&P 500 비중 근사치, 2026년 8월 21일에 끊김 | `SP500-ISSUER-CAP-ops-v1`. 매일 계산하는 발행사 전체 시총, SEC 신고 주식 수로 검산 |
| 재무점수 | #441 월말 원장 | 같음 |
| 성과 | 과거 연구의 결과 | 없음. 과거 성과를 이 명단에 옮겨 적지 않는다 |

## 언제, 어디서 도는가

새 예약이나 워크플로는 없다. 매일 도는 `ledger.yml`이 `scripts/update_ledger.py`를 부르고, 그 끝에서 두 단계가 이어진다.

1. `scripts/build_desk_feed.py`가 그날의 시총 상위 20개와 검산을 `investment-desk-v1/caps.jsonl`에 덧붙인다.
2. `python -m research.quarterly_paper_v1.run <ledger 폴더>`가 분기 자료 세 파일을 만든다.

워크플로가 결과를 `signal-history`에 올리면 사이트는 새로 열 때 바로 읽는다. 사이트를 다시 배포할 필요가 없다. 예약 시각은 00:10 UTC지만 GitHub의 실제 시작은 2026년 12월 기준 05:29~06:32 UTC였다.

| 시점 | 상태 |
|---|---|
| 분기 마지막 거래일 21:30 UTC 전 | `WAITING` |
| 그때부터 다음 거래일 13:30 UTC 전까지 | 월말 재무점수 기록이 아직 없으면 `PREVIEW`, 자료가 검증을 통과하지 못하면 `BLOCKED`나 `STALE`, 둘 다 통과하면 `RECORDED` |
| 그 뒤 | 기록이 없으면 `MISSED`. 소급해 채우지 않는다 |

2026년 4분기의 기록 구간은 2026-12-31 21:30부터 2027-01-04 13:30 UTC까지다. 연휴와 주말이 끼어 1월 1일부터 4일까지 네 번 시도할 수 있다. 분기 말이 주중이면 기회가 한 번뿐이다. 2027년 1분기가 그렇다(3월 31일 수요일 → 4월 1일 목요일 개장 전).

## 게시하는 세 파일

`signal-history`의 `ledger/research-strategies/quarterly-paper-v1/site/`에 둔다. 형식은 `schema/site.json`이다.

| 파일 | 내용 |
|---|---|
| `latest.json` | 이번 분기의 상태. 확정된 분기만 종목과 비중이 있다 |
| `history.json` | `receipts`: 확정 기록과 요약값을 앞 기록에 이은 사슬. 한 번에 한 건만 늘어난다 |
| `publication-status.json` | 두 파일의 SHA-256, 기록 수, 마지막 요약값, 마지막 시도 |

쓰기 전에 직전 게시본 전체를 다시 검증한다. 해시, 사슬, 비중, 변경 내역 중 하나라도 어긋나면 아무것도 쓰지 않고 멈춘다. 확정된 분기는 다시 쓰지 않는다.

## 확정을 막는 조건

- 시총: 분기 마지막 거래일의 자료가 없음, SEC 주식 수와 5% 넘게 다름, 주식 수 기준일이 200일을 넘음, 이미 게시한 시총 기록이 바뀜
- 재무점수: 월말 원장·상태·명단이 서로 다름, 규칙 코드가 바뀜, 자료 확보율 90% 미만, 상위 20개사 중 분기 마지막 거래일 당일에 낸 공시를 반영한 곳이 있음(장 마감 전인지 확인할 수 없음)
- 두 묶음에 같은 회사가 서로 다른 주식 종류로 들어옴

## Codex 구현에서 바꾼 것

| 부분 | 처리 |
|---|---|
| 월말 원장 검증(`sources.financial`), 비중·변경 계산(`model.py`), 영수증 사슬, 세 파일 형식 | 그대로 유지 |
| 시총 입력(`sources.capital`) | #352 주간 파일과 수동 검토표 대신 `caps.jsonl`을 읽는다. 규칙 버전 이름을 바꿨다 |
| 로컬 저장소와 스냅숏(`local.py`) | 원장 체크아웃에 바로 쓰는 `run.py`로 바꿨다. 기준은 항상 이미 게시된 커밋이다 |
| `jsonschema` | `requirements.txt`가 봉인된 연구에 고정돼 있어 추가하지 못한다. `shape.py`가 같은 형식 파일을 검사하고, 시험에서 `jsonschema`와 판정이 같은지 비교한다 |

## 실행

```sh
python -m research.quarterly_paper_v1.run <signal-history 체크아웃의 ledger 폴더>
python -m research.quarterly_paper_v1.demo      # 합성 예제 다시 만들기
python -m pytest -q tests/test_quarterly_paper.py
node --test tests/investment_desk.test.cjs      # 화면이 같은 예제를 읽는지
```
