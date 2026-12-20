# qqq_satellite_evidence_v1 (SAT-01, Claude 담당)

질문: QQQ를 더 사는 대신 특정 기업에 4%씩 더 배분한 것이 나았는가. 공시 수치·경제 상태·AI 정성 판단이 그 결정을 개선했는가.
보고서는 [REPORT-ko.md](REPORT-ko.md), 사전 고정은 [LOCK-ko.md](LOCK-ko.md)와 `LOCK-SHA256`, 사례는 [cases-ko.md](cases-ko.md).

## 재현

```bash
python -m research.qqq_satellite_evidence_v1.run --decide
```

- `--decide`는 결정 파일을 다시 만들고, LOCK §9에 적은 결과 전 해시와 다르면 멈춘다. 이후 결과·장부·표·`decisions.csv`·`cases-ko.md`를 쓴다. 약 2분 20초.
- 필요 자료: `origin/signal-history`(replay-v16 봉인 가격 manifest `f0781292…`, Finnhub PIT 공시 17개 파일), #352 `candidate-support.csv.gz`(커밋 e950496e, sha256 `d21c68f2…`), #435 `states_realtime.csv`·`states_flags_realtime.csv`. 해시는 `results/inputs.json`.
- 가격 캐시 기본 위치는 `--cache`(세션 임시 폴더). 같은 입력으로 두 번 실행해 `results/` 전체가 바이트 단위로 같았다.

```bash
python -m research.qqq_satellite_evidence_v1.merge_check --synthetic
python -m research.qqq_satellite_evidence_v1.merge_check --codex /path/to/codex_file.csv
python -m pytest -q tests/test_qqq_satellite_evidence_v1.py
```

## 파일

입력(결정 전 정보만)과 결과는 다른 파일이다. 입력 파일에는 미래 수익 열이 없다(`merge_check`가 검사한다).

| 구분 | 파일 | 내용 |
|---|---|---|
| 입력 | `results/candidates.csv` | 공통 키당 한 행. ticker, sector, available_at, cap_rank, prior_rank_12m, mom_12_1, baseline_slot, candidate_role, state_month, eligible, missing_reason |
| 입력 | `results/candidate_slots.csv` | 후보 키 × 규칙 슬롯 연결표(한 종목이 여러 규칙에 걸린 경우) |
| 입력 | `results/evidence.csv` | 결정일에 볼 수 있던 최신 공시(접수 시각 `availableFrom`)의 수치, 8개 플래그, 결측 입력 |
| 입력 | `results/controls.csv` | 같은 산업·규모·모멘텀 대응통제 |
| 판단 | `results/decisions_rule.csv` | X0·X1·X3m·MECH 기계 규칙 결정(결과 전 고정, ab73d45a…) |
| 판단 | `results/decisions_judgment.csv`, `contamination_audit.csv`, `review_packets.md`, `review_sample.csv` | 단일 세션 정성 판단 24묶음과 오염 기록(결과 전 고정) |
| 인계 | `results/decisions.csv` | 위 두 판단 파일을 Codex 스키마로 합친 파생본(키 4개 + packet_id … slot_id, judgment_type) |
| 인계 | `results/codex_synthetic_example.csv`, `merge_check_synthetic.json` | 결함 3종(중복 키, 공개 시각 위반, 티커만 같은 다른 발행인)을 심은 합성 Codex 예시와 검사 결과 |
| 결과 | `results/outcomes.csv` | 슬롯별 12개월·잔여기간·6/36/60개월 수익과 QQQ·SPY 대비 |
| 결과 | `results/tables/*.csv`, `results/results.json` | 판정, 기회비용, 손익분기, 장부, 민감도, 오류·누락 |

주요 결과 표: `verdicts.csv`(주 검정 6개 + 보조 9개), `opportunity_cost.csv`·`wrongly_removed_winners.csv`·`big_winners_by_rule.csv`(기회비용), `breakeven.csv`(손익분기 적중률), `information_stages.csv`(정보 단계별 QQQ 대비), `ledger_krw.csv`·`ledger_krw_no_cgt.csv`·`ledger_krw_separate_lot.csv`·`ledger_risk.csv`·`ledger_paths_monthly_krw.csv`(원화 세후 장부), `hold_vs_new_candidate.csv`, `judgment_contamination.csv`·`judgment_scores.csv`, `decision_values.csv`(슬롯별 결정과 값), `errors_missing.csv`, `decision_input_diff.csv`, `sensitivity_discrepancy.csv`, `weekly_reproduction.csv.gz`.

## Codex와 결합하는 법

- 공통 키: `decision_date`(미국 장 날짜), `issuer_id`(10자리 CIK 문자열, 미해결은 `NO_CIK`이고 결합하지 않는다), `security_id`(가격 티커), `universe_version`(`SAT01-claude-pilot-352proxy-v1`).
- `decisions.csv`의 행 키는 공통 키 + `arm, task, baseline_rule, slot_id, model_version`이다. hold의 `decision_date`는 재평가일이고 `origin_date`가 최초 판단일이다.
- 팔 이름: `X0`(규칙 그대로), `X1`(공시 수치 규칙), `X3m`(X1 + #435 상태), `MECH`(규칙 재선정 교체), `X2s`/`X3s`(단일 세션 정성 판단, `SINGLE_SESSION_CONTAMINATED`). 확신도 가중은 없다.
- Codex 후보가 다른 `universe_version`이면 같은 표본처럼 합치지 않는다. 키가 맞는 행만 비교하고 일치율을 함께 보고한다(`merge_check`가 계산한다).
- 결과(`outcomes.csv`, `tables/decision_values.csv`)는 `origin_date, baseline_rule, slot_id`로 판단과 이어진다.
