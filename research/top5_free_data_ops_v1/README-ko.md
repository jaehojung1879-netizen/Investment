# 교정 Top 5 무료 자료 운용 코드

모의투자 전용이다. production 경로는 이 폴더를 읽지 않으며 주문 기능이 없다.
- 재현 검증: [REPORT-ko.md](REPORT-ko.md)
- 운용 시스템, 시총 분모 교정, 최종 판정: [REPORT-ENGINE-01-ko.md](REPORT-ENGINE-01-ko.md)

## 매달 하는 일
예약된 클라우드 세션이 아래 한 줄을 실행한다. SEC가 GitHub Actions를 막으므로 Actions로는 돌리지 않는다.
```bash
pip install "pandas==2.3.0" "numpy==2.3.1" pyarrow
python research/top5_free_data_ops_v1/ops/scheduled.py --work work
```
- **기록 구간:** 월말 거래일 21:30 UTC부터 다음 거래일 13:30 UTC 전까지다. 다른 시각에는 `NOT_DUE`로 끝나고 아무것도 바꾸지 않는다.
- **중복 방지:** 원격 원장에 그 달 영수증이 있으면 `ALREADY_RECORDED`로 끝난다.
- **재시도:** 실패하면 빈 폴더에서 다시 시도한다. 구간이 지나면 그 달은 빈칸으로 남으며 소급하지 않는다.
- **결과 확인:** 원장 위치의 `status/<월>.json`에 성공 여부, 원장 저장, 충족률, 누락 기업, 두 시총 기준의 명단, 시도 내역이 남는다.

| 종료 코드 | 뜻 |
|---|---|
| 0 | 기록됐거나 할 일이 없음 |
| 7 | 재무자료 확보율 90% 미만. 종목 없이 '막힌 달'로 기록 |
| 1 | 실패. 출력의 `retryUntil` 전까지 다시 실행 |

`scheduled.py --rehearse`는 실제 기록 없이 자료 접근과 저장 권한만 확인한다. `monthly.py preview`는 명단만, `monthly.py evaluate`는 성과와 화면 자료만 갱신한다.

## 원장 보존과 복원
- **원본 위치:** `signal-history` 브랜치의 `ledger/research-strategies/top5-free-data-v1`. 설정은 `ops/data/store.json`에 있다.
- 2026-12-27에 이 폴더의 `paper/`에서 옮겼다. `paper/`는 이전 당시의 보존본이며 `MOVED.json`이 있어 더 기록되지 않는다.
- 새 원장이 원격 원장의 뒤에 덧붙인 형태일 때만 저장한다. 강제 푸시는 하지 않는다.
- `store.json`의 `pins`에 적힌 기록이 원장에 없으면 모든 작업이 멈춘다. 브랜치 이력을 통째로 고쳐 써도 유실을 알 수 있다.
```bash
python ops/store.py restore --folder store   # 복원과 무결성 확인
python ops/store.py verify                   # 과거 모든 커밋에서 기록이 사라진 적이 없는지 확인
```

## 구성
| 파일 | 역할 |
|---|---|
| `ops/scheduled.py` | 예약 실행기. 구간 판정, 재시도, 중복 방지, 월별 상태 파일 |
| `ops/monthly.py` | 월 1회 계산과 기록 |
| `ops/collect.py` | 가격, SEC 재무, 일별 가격, 업종 분류 자료 수집 |
| `ops/facts_sec.py`, `facts_foreign.py`, `facts_finnhub.py` | 자료원을 같은 형식(계정·기간·공시일·접수번호)으로 변환 |
| `ops/signals.py`, `rules.py` | 13개 신호와 교정 E 규칙. 이번 작업에서 바꾸지 않았다 |
| `ops/run_month.py` | 유니버스, 두 시총 경로의 점수, 월별 명단 |
| `ops/compare_basis.py`, `audit_engine.py` | 시총 분모 비교표와 입력 점검표 |
| `ops/events.py` | 점수에 쓴 공시 이후의 SEC 공시 확인 |
| `ops/paper.py`, `store.py` | 아홉 장부의 추가 전용 원장, 저장·복원·이력 검증 |
| `ops/site_payload.py` | 사이트 자료 |
| `paper/` | 이전 당시의 원장 보존본. 현재 원장은 `signal-history`에 있다 |
| `workflow-templates/*.yml` | Actions 템플릿. 설치하지 않았다 |

## AI-EDGE-01
2026-12-27 05:57:37 UTC에 승인되고 06:02:18 UTC에 등록됐다. 진입은 2026-12-28 종가, 평가 종료일은 2027-03-29, 2027-06-28, 2027-12-28이다. AI 5개, 기존 정량 5개, ETF 4개가 같은 날 진입한다. 60개 예측의 원본은 저장소 소유자가 보관하고 원장에는 해시만 있다. 예측 채점에는 그 원본이 필요하다.

## 새 연구를 사이트에 연결하는 방법
원장 위치의 `extensions/<이름>.json`을 추가하면 화면의 '추가 연구 연결'에 표시된다. `affectsScore`가 `false`가 아니면 실행이 멈춘다.
```json
{"id": "NEW-STUDY-01", "title": "새 연구", "status": "정보 표시 전용", "affectsScore": false, "asOf": "2027-01-05",
 "items": [{"ticker": "ADBE", "text": "표시할 설명"}]}
```

## Actions를 설치하지 않은 이유
저장소의 봉인 검사는 `.github/workflows`에 새 파일이 생기면 실패한다. 검사를 바꾸지 않았다. SEC도 Actions를 막으므로 설치만으로는 해결되지 않는다.

## 공급자 항목별 실측(설치 불필요)
Actions → Probes → Run workflow에서 브랜치를 `claude/nifty-hamilton-b9go48`, `probe`를 `us-pit-fundamentals`, `args`를 `--capabilities`로 두고 실행한다. 약 5분 걸린다. 값과 키는 출력하지 않는다.
