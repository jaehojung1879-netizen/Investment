# us-conditional-opportunity-v1 — 재현 안내

경제환경(실시간 거시 공통요인·국면 확률)과 조건부 투자기회를 한 번의 통합 실행으로 검증한 연구다. 보고서는 [REPORT-ko.md](REPORT-ko.md), 사전 고정 설계는 [LOCK-ko.md](LOCK-ko.md)(해시 `LOCK-SHA256`), 선행연구 검토는 [LITERATURE-ko.md](LITERATURE-ko.md)다.

## 재현

```bash
cd research/us_conditional_opportunity_v1
python3 fetch.py /path/to/raw
python3 run.py /path/to/raw
```

- 원천 파일은 배포 조건 때문에 커밋하지 않았다. 실행에 쓴 파일의 SHA-256은 `results/results.json`의 `source_sha256`에 있다.
- FRED 직접 내려받기가 실행 당시 거부되어 BAA·GS10·DEXKOUS는 저장소 캐시를 복사한다. DTB3가 실패하면 `us-regime-attention-v1`에서 쓴 같은 파일을 넣는다.
- 실행 시간은 약 12분이다(327개 vintage마다 공통요인과 국면 모형을 다시 추정).
- 테스트: `python3 -m pytest -q tests/test_us_conditional_opportunity_v1.py`(합성자료만 사용).

## 모듈

| 파일 | 내용 |
|---|---|
| `io_data.py` | 원천 파서(French, FRED-MD vintage, RTDSM, 저장소 ETF) |
| `states.py` | vintage별 8개 영역 공통요인(EM 주성분), 수준·방향, 마르코프 전환 필터 확률 |
| `h1.py` | 하락 사건, 실시간 원인 분류, 이후 수익, 방어 정책 P1 |
| `h2.py` | 조건부 민감도 산업 릿지(M2), 산업 모멘텀(M1), 국면 평균(M3) |
| `h3.py` | 상대위험 관리 위성 |
| `atlas.py` | 상태별 전략 성과 서술표 |
| `ledger.py`, `clocks.py` | 원화 세후 N자산 원장(현금 포함), 실행 시계 |
| `stats.py` | NW 표준오차, 순열 검정, 블록 부트스트랩, BY |
| `run.py` | 1회 통합 실행 |

## 공개 파생자료 (`results/tables/`)

| 파일 | 내용 |
|---|---|
| `states_realtime.csv` | 결정월별 vintage, 8개 영역 수준(L_)·방향(D_), 국면 수, 침체 확률, 고물가 표시 |
| `states_flags_realtime.csv` | 서술 지도용 상태 표시(성장·물가·신용·금리·침체 확률) |
| `factors_revised_2026_11.csv` | 2026-11 vintage(개정값) 월별 공통요인과 필터 침체 확률 |
| `h1_episodes.csv`, `h1_class_summary.csv`, `h1_tests.csv` | 하락 사건, 원인 분류, 이후 수익, 검정 |
| `h1_policy_weights.csv`, `h1_policy_returns.csv`, `h1_policies.csv` | 정책 비중·월수익·성과 |
| `h2_forecasts.csv`, `h2_portfolios.csv`, `h2_tests.csv`, `h2_performance.csv` | 산업별 예측값, 상위 5 선택, 검정 |
| `h3_results.csv`, `h3_monthly_*.csv` | 위성 관리 결과와 월별 비중·수익 |
| `atlas.csv` | 상태별 전략 성과(실시간 2000~2026, 개정값 1961~1999) |
| `ledgers.csv` | 원화 세후 원장 요약(ETF 2011~2026, 대용 1990~2026) |
| `ledger_paths_annual_tax.csv.gz` | 정책별 실행일 원화 평가액·납입액·실현 비중(연 납부 기준) |
| `verdict.csv` | 가설별 판정 |
