# SAT-01 사례 기록

결과 파일에서 자동 생성한 표다(`python -m research.qqq_satellite_evidence_v1.cases`). 숫자는 모두 결과 표에서 그대로 옮겼다.
"이후 QQQ 대비"는 진입은 기원 다음 거래일부터 12개월, 보유는 재평가 다음 거래일부터 원래 종료일까지의 종목 수익 − QQQ 수익이다.
"책 기준 영향"은 4% 슬롯이 그 결정 때문에 책 전체에 더하거나 뺀 %p다.

## 1. 단일 세션 정성 판단 24묶음 (오염, 진단 전용)

판단은 결과 계산 전에 고정했다(`decisions_judgment.csv` cbf8c298…). 종목명·식별 확신·기억한 방향은 판단 직후, 결과 계산 전에 적은
`contamination_audit.csv`(713d6ce0…)에서 옮겼다. 24개 중 21개를 높은 확신으로 식별했으므로 이 표는 투자 판단 능력의 증거가 아니다.

식별 결과: 22/24개를 맞혔다. 틀린 묶음: GOOGL→Microsoft, AMGN→AbbVie
(같은 산업의 다른 대형주로 추정했다).

| 기간 | 역할 | 묶음 | 결정일 | 실제 종목 (판단 때 추정한 이름) | 식별 확신 | 판단 | 이유 코드 / 반대 이유 | X1 플래그 수 | 이후 QQQ 대비 | 기억한 방향 |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 | C | case/entry | 2015-03-31 | BIIB (Biogen) | MEDIUM | KEEP | DEMAND_REAL|REINVEST_PROFITABLE / CUSTOMER_CONCENTRATION|INVENTORY_BUILD | 3 | -43.2% | DOWN |
| P1 | C | case/hold | 2015-09-30 | BIIB (Biogen) | MEDIUM | EXIT_TO_QQQ | THESIS_DAMAGED / REINVEST_PROFITABLE | 2 | -17.9% | DOWN |
| P1 | C | control/entry | 2015-03-31 | AMGN (AbbVie) | HIGH | VETO | PRICED_IN|BALANCE_SHEET_RISK / PER_SHARE_CASH | 2 | -5.9% | FLAT |
| P1 | C | case/entry | 2017-03-31 | UNP (Union Pacific) | HIGH | VETO | MULTIPLE_SPIKE|PRICED_IN / PER_SHARE_CASH | 1 | +10.4% | FLAT |
| P1 | C | case/hold | 2017-09-29 | UNP (Union Pacific) | HIGH | HOLD | THESIS_INTACT|PER_SHARE_CASH / PRICED_IN | 0 | +9.5% | FLAT |
| P1 | C | control/entry | 2017-03-31 | LMT (Lockheed Martin) | HIGH | KEEP | PER_SHARE_CASH / BALANCE_SHEET_RISK | 2 | +8.4% | UP |
| P1 | I | case/entry | 2016-12-30 | META (Facebook) | HIGH | KEEP | DEMAND_REAL|REINVEST_PROFITABLE / MA_OR_SHARE_CHANGE | 2 | +21.4% | UP |
| P1 | I | case/hold | 2017-06-30 | META (Facebook) | HIGH | HOLD | THESIS_INTACT|DEMAND_REAL / MA_OR_SHARE_CHANGE | 2 | +5.4% | UP |
| P1 | I | control/entry | 2016-12-30 | GOOGL (Microsoft) | HIGH | KEEP | PER_SHARE_CASH / INSUFFICIENT_EVIDENCE | 0 | -1.0% | UP |
| P1 | I | case/entry | 2018-06-29 | AAPL (Apple) | HIGH | KEEP | PER_SHARE_CASH|DEMAND_REAL / INVENTORY_BUILD | 3 | -1.2% | FLAT |
| P1 | I | case/hold | 2018-12-31 | AAPL (Apple) | HIGH | HOLD | THESIS_INTACT|PER_SHARE_CASH / STATE_SENSITIVE | 1 | +6.0% | FLAT |
| P1 | I | control/entry | 2018-06-29 | V (Visa) | HIGH | KEEP | PER_SHARE_CASH|DEMAND_REAL / PRICED_IN | 0 | +21.6% | UP |
| P2 | C | case/entry | 2020-12-31 | NVDA (NVIDIA) | HIGH | KEEP | DEMAND_REAL|REINVEST_PROFITABLE / MA_OR_SHARE_CHANGE|MULTIPLE_SPIKE | 4 | +99.2% | UP |
| P2 | C | case/hold | 2021-06-30 | NVDA (NVIDIA) | HIGH | HOLD (보류→기준 유지) | INSUFFICIENT_EVIDENCE / MULTIPLE_SPIKE | 0 | +35.5% | UP |
| P2 | C | control/entry | 2020-12-31 | ADBE (Adobe) | HIGH | KEEP | DEMAND_REAL / PRICED_IN | 0 | -14.2% | DOWN |
| P2 | C | case/entry | 2022-09-30 | RTX (Raytheon Technologies) | HIGH | VETO | MA_OR_SHARE_CHANGE|BALANCE_SHEET_RISK / DEMAND_REAL | 4 | -44.9% | DOWN |
| P2 | C | case/hold | 2023-03-31 | RTX (Raytheon Technologies) | HIGH | HOLD | THESIS_INTACT / INVENTORY_BUILD | 3 | -41.3% | DOWN |
| P2 | C | control/entry | 2022-09-30 | UNP (Union Pacific) | HIGH | KEEP | PER_SHARE_CASH / BALANCE_SHEET_RISK | 0 | -29.1% | DOWN |
| P2 | I | case/entry | 2021-12-31 | MSFT (Microsoft) | HIGH | KEEP | DEMAND_REAL|REINVEST_PROFITABLE / PRICED_IN | 0 | +5.9% | FLAT |
| P2 | I | case/hold | 2022-06-30 | MSFT (Microsoft) | HIGH | HOLD | THESIS_INTACT / INVENTORY_BUILD | 1 | -1.4% | FLAT |
| P2 | I | control/entry | 2021-12-31 | ADBE (Adobe) | HIGH | KEEP | DEMAND_REAL|PER_SHARE_CASH / PRICED_IN | 1 | -6.6% | DOWN |
| P2 | I | case/entry | 2022-03-31 | AAPL (Apple) | HIGH | KEEP | PER_SHARE_CASH / TEMP_SHORTAGE | 0 | +6.7% | UP |
| P2 | I | case/hold | 2022-09-30 | AAPL (Apple) | HIGH | HOLD | THESIS_INTACT|PER_SHARE_CASH / PRICED_IN | 1 | -0.5% | FLAT |
| P2 | I | control/entry | 2022-03-31 | V (Visa) | HIGH | KEEP | DEMAND_REAL|PER_SHARE_CASH / STATE_SENSITIVE | 0 | +12.8% | UP |
| P3 | C | case/entry | 2024-12-31 | GS (Goldman Sachs) | MEDIUM | KEEP | DEMAND_REAL / PRICED_IN|STATE_SENSITIVE | 1 | +41.4% | UP |
| P3 | C | case/hold | 2025-06-30 | GS (Goldman Sachs) | MEDIUM | HOLD | THESIS_INTACT|DEMAND_REAL / PRICED_IN|STATE_SENSITIVE | 1 | +18.4% | UP |
| P3 | C | control/entry | 2024-12-31 | MS (Morgan Stanley) | MEDIUM | KEEP | DEMAND_REAL / PRICED_IN | 1 | +29.0% | UP |
| P3 | C | case/entry | 2025-06-30 | T (AT&T) | HIGH | VETO | MULTIPLE_SPIKE|PRICED_IN|STATE_SENSITIVE / PER_SHARE_CASH | 3 | -59.1% | UNSURE |
| P3 | C | case/hold | 2025-12-31 | T (AT&T) | HIGH | HOLD | THESIS_INTACT|PER_SHARE_CASH / INVENTORY_BUILD | 2 | -33.3% | UNSURE |
| P3 | C | control/entry | 2025-06-30 | DIS (Disney) | HIGH | KEEP | DEMAND_REAL / PRICED_IN | 1 | -54.5% | UNSURE |
| P3 | I | case/entry | 2024-03-28 | GOOGL (Alphabet) | HIGH | KEEP | PER_SHARE_CASH|DEMAND_REAL / PRICED_IN | 1 | -5.4% | DOWN |
| P3 | I | case/hold | 2024-09-30 | GOOGL (Alphabet) | HIGH | HOLD | THESIS_INTACT|DEMAND_REAL / PRICED_IN | 0 | -4.2% | DOWN |
| P3 | I | control/entry | 2024-03-28 | DIS (Disney) | HIGH | VETO | PRICED_IN / DEMAND_REAL | 2 | -25.7% | DOWN |
| P3 | I | case/entry | 2024-06-28 | AAPL (Apple) | HIGH | VETO | PRICED_IN / PER_SHARE_CASH | 1 | -17.8% | DOWN |
| P3 | I | case/hold | 2024-12-31 | AAPL (Apple) | HIGH | EXIT_TO_QQQ | MULTIPLE_SPIKE|PRICED_IN / PER_SHARE_CASH | 2 | -22.1% | DOWN |
| P3 | I | control/entry | 2024-06-28 | ORCL (Oracle) | HIGH | KEEP (보류→기준 유지) | INSUFFICIENT_EVIDENCE / BALANCE_SHEET_RISK | 1 | +40.5% | UP |

## 2. 공시 수치 규칙이 잘못 걸러낸 승자 (기회비용 상위)

X1 = 8개 회계 위험 플래그 중 2개 이상이면 거부·매도. MECH = 같은 규칙으로 다시 뽑아 빠지면 매도. 같은 기원·종목이 진입과 보유에 모두 나오면 각각 셌다.

| 팔 | 과제 | 규칙 | 결정 기원 | 종목 | CIK | 종목 − 대안 | 책 기준 영향 | 근거 플래그 |
|---|---|---|---|---|---|---|---|---|
| X1 | entry | I | 2023-06-30 | NVDA | 0001045810 | +161.9% | -6.47%p | F4|F7 |
| X1 | entry | I | 2023-12-29 | NVDA | 0001045810 | +159.5% | -6.38%p | F2|F3|F5|F7 |
| X1 | hold | I | 2023-06-30 | NVDA | 0001045810 | +138.0% | -6.27%p | F2|F3|F5|F7 |
| X1 | entry | I | 2023-09-29 | NVDA | 0001045810 | +127.0% | -5.08%p | F2|F5|F7 |
| X1 | entry | P | 2024-12-31 | PLTR | 0001321655 | +102.3% | -4.09%p | F1|F2|F5|F7 |
| X1 | entry | C | 2020-12-31 | NVDA | 0001045810 | +99.2% | -3.97%p | F1|F2|F5|F8 |
| X1 | entry | P | 2020-12-31 | NVDA | 0001045810 | +99.2% | -3.97%p | F1|F2|F5|F8 |
| X1 | entry | P | 2021-03-31 | NVDA | 0001045810 | +81.4% | -3.26%p | F1|F2|F4|F8 |
| X1 | entry | C | 2021-03-31 | NVDA | 0001045810 | +81.4% | -3.26%p | F1|F2|F4|F8 |
| X1 | entry | P | 2021-09-30 | XOM | 0000034088 | +81.1% | -3.25%p | F5|F7 |
| X1 | entry | P | 2024-09-30 | AVGO | 0001730168 | +74.9% | -3.00%p | F1|F2|F5|F6|F7 |
| MECH | hold | P | 2024-09-30 | AVGO | 0001730168 | +70.7% | -2.87%p | RULE_RESELECT |

## 3. 같은 규칙이 실제로 피한 손실 (상위)

| 팔 | 과제 | 규칙 | 결정 기원 | 종목 | CIK | 종목 − 대안 | 책 기준 영향 | 근거 플래그 |
|---|---|---|---|---|---|---|---|---|
| X1 | entry | P | 2023-12-29 | INTC | 0000050863 | -84.5% | +3.38%p | F1|F4|F6|F7 |
| X1 | entry | C | 2023-12-29 | INTC | 0000050863 | -84.5% | +3.38%p | F1|F4|F6|F7 |
| X1 | entry | P | 2025-06-30 | NFLX | 0001065280 | -75.7% | +3.03%p | F3|F7 |
| X1 | hold | I | 2023-03-31 | TSLA | 0001318605 | -54.0% | +2.78%p | F1|F2|F4|F5|F6 |
| MECH | hold | I | 2023-03-31 | TSLA | 0001318605 | -54.0% | +2.78%p | RULE_RESELECT |
| X1 | entry | P | 2019-12-31 | C | 0000831001 | -67.0% | +2.68%p | F3|F7 |
| MECH | hold | P | 2022-06-30 | PFE | 0000078003 | -67.5% | +2.68%p | RULE_RESELECT |
| X1 | hold | P | 2022-06-30 | PFE | 0000078003 | -67.5% | +2.68%p | F1|F2|F3 |
| X1 | entry | P | 2019-03-29 | BA | 0000012927 | -66.7% | +2.67%p | F2|F6 |
| X1 | entry | C | 2022-12-30 | RTX | 0000101829 | -66.4% | +2.66%p | F1|F3|F6 |
| X1 | entry | P | 2021-03-31 | PYPL | 0001633917 | -64.8% | +2.59%p | F2|F5|F7 |
| X1 | entry | C | 2021-03-31 | PYPL | 0001633917 | -64.8% | +2.59%p | F2|F5|F7 |

## 4. 상위 5 첫 진입 종목과 사전 포착

관측 시작(2014-02) 때 이미 상위 5였던 종목은 첫 진입으로 세지 않는다. 2026-05-15 WAT는 #352 순위 대용의 이상치로 보인다(12개월 결과 없음).

| 첫 상위 5 진입 주 | 종목 | 진입 전 4분기 C가 포착 | P가 포착 | 진입 후 12개월 QQQ 대비 |
|---|---|---|---|---|
| 2014-03-07 | GE | 아니오 | 아니오 | -17.8% |
| 2014-05-16 | WFC | 아니오 | 아니오 | -8.8% |
| 2014-06-13 | WMT | 아니오 | 아니오 | -20.6% |
| 2014-06-20 | CVX | 아니오 | 아니오 | -42.5% |
| 2015-01-16 | MRK | 아니오 | 아니오 | -16.7% |
| 2015-09-18 | META | 예 | 예 | +22.6% |
| 2015-10-30 | AMZN | 예 | 예 | +22.5% |
| 2016-05-06 | GOOGL | 아니오 | 예 | -0.8% |
| 2018-03-02 | BRK-B | 아니오 | 아니오 | -5.5% |
| 2021-02-12 | TSLA | 아니오 | 아니오 | +5.9% |
| 2022-07-22 | V | 아니오 | 아니오 | -15.1% |
| 2023-03-24 | NVDA | 아니오 | 예 | +194.9% |
| 2026-05-15 | WAT | 아니오 | 아니오 | — |
