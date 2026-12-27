# 교정 Top 5 무료 자료 운용 코드

모의투자 전용이다. 결과와 한계는 [보고서](REPORT-ko.md)를 먼저 본다. production 경로는 이 폴더를 읽지 않는다.

## 구성
| 파일 | 역할 |
|---|---|
| `ops/collect.py` | 가격(공개), SEC 재무(공개), Finnhub 부족분(기존 저장소 수집기 호출), 일별 가격 수집 |
| `ops/facts_sec.py`, `facts_foreign.py`, `facts_finnhub.py` | 세 자료원을 같은 형식(계정·기간·공시일·접수번호)으로 변환 |
| `ops/signals.py` | 13개 신호 계산. 정의를 정한 뒤 고정했고, 저장소 린트에 맞춘 것 외에는 바꾸지 않았다 |
| `ops/rules.py`, `run_month.py` | 유니버스, 교정 E 규칙, 월별 Top 5·10·20 |
| `ops/sector.py` | 연 1회 36개월 상관 업종 분류 |
| `ops/paper.py` | 추가만 가능한 모의투자 영수증과 평가 |
| `ops/site_payload.py`, `schedule.py`, `gap.py` | 사이트용 JSON, 월말 판정, 부족 종목 계산 |
| `ops/repair.py` | 26개사 수집과 결손 재무상태표 재조회·대조 |
| `workflow-templates/*.yml` | Actions 템플릿. **설치하지 않았다** |

## Actions를 설치하지 않은 이유
저장소의 봉인 검사는 `.github/workflows`에 새 파일이 생기면 실패한다. 검사를 바꾸지 않았으므로 Actions 실행 버튼은 생기지 않는다. 설치하려면 워크플로 목록 문서와 해당 검사를 어떻게 바꿀지 먼저 승인받아야 한다.

## 직접 실행
`pandas`, `numpy`와 함께 `pyarrow`가 필요하다. 저장소 공용 `requirements.txt`에는 `pyarrow`가 없으므로 따로 설치한다.
```bash
pip install "pandas>=2.2,<3" "numpy>=1.26" pyarrow
cd research/top5_free_data_ops_v1
python ops/collect.py prices --out work/prices
python ops/collect.py sec --out work/cf
python ops/facts_sec.py work/cf work/facts
python ops/facts_foreign.py work/cf work/facts ops/data/foreign_ciks.txt
python ops/run_month.py --prices work/prices --facts work/facts --month 202612 --asof 2026-12-31 --out out
python ops/paper.py --list out/list_202612.json --ledger out/paper-ledger.jsonl
```

## 지켜야 할 것
- 영수증은 월말 마감(21:30 UTC) 뒤, 다음 거래일 개장(13:30 UTC) 전에만 기록된다. 지난 달을 나중에 채울 수 없다.
- 후보 종목 중 신호 8개 이상인 비율이 90%에 못 미치면 `BLOCKED_LOW_COVERAGE`가 되고 종목을 내지 않는다.
- 규칙·신호를 바꾸면 `RULE_VERSION`을 올리고 이전 기록과 섞지 않는다.
- 모의투자 원장(`paper-ledger.jsonl`)은 실행한 곳에만 남는다. 어디에 영구 보관할지는 정하지 않았다.
- 2027년 1월 업종 분류는 프렌치 12월 자료가 늦으면 11월까지 35개월로 임시 분류하고 파일명에 `provisional`을 남긴다.

## 기존 Probes로 지금 바로 할 수 있는 실측(설치 불필요)
Actions → Probes → Run workflow → `us-pit-fundamentals`, `args`에 아래 한 줄을 넣는다.
```text
--vendors finnhub,polygon,simfin,fmp --living FCNCA,BSY,PINS,MANH,LOGI,MSFT --skip-sec
```
