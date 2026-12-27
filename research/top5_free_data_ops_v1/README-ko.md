# 교정 Top 5 무료 자료 운용 코드

모의투자 전용이다. production 경로는 이 폴더를 읽지 않으며 주문 기능이 없다.
- 재현 검증: [REPORT-ko.md](REPORT-ko.md)
- 운용 시스템, 시총 분모 교정, 최종 판정: [REPORT-ENGINE-01-ko.md](REPORT-ENGINE-01-ko.md)

## 매달 할 일
SEC에 접속되는 환경에서 아래 한 줄을 실행한다. GitHub Actions에서는 SEC가 막혀 `facts` 단계에서 멈춘다(2026-12-27 확인).
```bash
pip install "pandas==2.3.0" "numpy==2.3.1" pyarrow
python research/top5_free_data_ops_v1/ops/monthly.py record --work work --store store
```
- 월말 거래일 21:30 UTC부터 다음 거래일 13:30 UTC 전까지만 기록된다. 다른 시각에는 멈춘다. 지난 달을 나중에 채우는 방법은 없다.
- 첫 기록 구간은 한국시간 2027-01-01 06:30부터 2027-01-04 22:30까지다.
- `preview`는 원장을 바꾸지 않고 명단만 만든다. `evaluate`는 성과와 사이트 자료만 갱신한다.

| 종료 코드 | 뜻 |
|---|---|
| 0 | 기록 또는 계산 성공 |
| 7 | 재무자료 확보율 90% 미만. 종목 없이 '막힌 달'로 기록 |
| 1 | 실패. 어느 단계인지 `work/run.json`에 남음 |

## 원장 보존과 복원
- 원본은 원격 git 브랜치의 커밋이다. 위치는 `ops/data/store.json`에 있다. 실행 환경과 Actions 캐시는 원본이 아니다.
- 새 원장이 원격 원장의 뒤에 덧붙인 형태일 때만 저장한다. 강제 푸시는 하지 않는다.
```bash
python ops/store.py restore --folder store   # 복원과 무결성 확인
python ops/store.py verify                   # 과거 모든 커밋에서 기록이 사라진 적이 없는지 확인
```
**주의:** 지금 저장 위치는 초안 PR 브랜치다. 병합 뒤 브랜치를 지우면 저장 위치도 사라지므로, 먼저 `store.json`을 상시 위치로 바꾼다.

## 구성
| 파일 | 역할 |
|---|---|
| `ops/monthly.py` | 월 1회 실행기 |
| `ops/collect.py` | 가격, SEC 재무, 일별 가격, 업종 분류 자료 수집 |
| `ops/facts_sec.py`, `facts_foreign.py`, `facts_finnhub.py` | 자료원을 같은 형식(계정·기간·공시일·접수번호)으로 변환 |
| `ops/signals.py`, `rules.py` | 13개 신호와 교정 E 규칙. 이번 작업에서 바꾸지 않았다 |
| `ops/run_month.py` | 유니버스, 두 시총 경로의 점수, 월별 명단 |
| `ops/compare_basis.py`, `audit_engine.py` | 시총 분모 비교표와 입력 점검표 |
| `ops/events.py` | 점수에 쓴 공시 이후의 SEC 공시 확인 |
| `ops/paper.py`, `store.py` | 아홉 장부의 추가 전용 원장, 저장·복원·이력 검증 |
| `ops/site_payload.py` | 사이트 자료 |
| `paper/` | 원장, 월별 실행 묶음, 사이트 자료(실제 저장 위치) |
| `workflow-templates/*.yml` | Actions 템플릿. 설치하지 않았다 |

## AI-EDGE-01 확정 승인
승인 전에는 진입하지 않는다. 원본 60개 예측은 사용자가 가진 ZIP에 있고 원장에는 해시만 있다. 승인하면 그 뒤 처음 열리는 거래일의 종가로 진입하고, 비교 상대인 기존 정량 5개도 같은 날 진입한 것으로 따로 계산한다.
```bash
python ops/paper.py --ledger store/ledger.jsonl --approve-ai "승인자"
python ops/store.py publish --folder store
```

## 새 연구를 사이트에 연결하는 방법
`paper/extensions/<이름>.json`을 추가하면 화면의 '추가 연구 연결'에 표시된다. `affectsScore`가 `false`가 아니면 실행이 멈춘다.
```json
{"id": "EXPECTATIONS-01", "title": "기대이익 변화·모멘텀 연구", "status": "CANDIDATE", "affectsScore": false, "asOf": "2027-01-05",
 "items": [{"ticker": "ADBE", "text": "표시할 설명"}]}
```

## Actions를 설치하지 않은 이유
저장소의 봉인 검사는 `.github/workflows`에 새 파일이 생기면 실패한다. 검사를 바꾸지 않았다. SEC도 Actions를 막으므로 설치만으로는 해결되지 않는다.

## 공급자 항목별 실측(설치 불필요)
Actions → Probes → Run workflow에서 브랜치를 `claude/nifty-hamilton-b9go48`, `probe`를 `us-pit-fundamentals`, `args`를 `--capabilities`로 두고 실행한다. 약 5분 걸린다. 값과 키는 출력하지 않는다.
