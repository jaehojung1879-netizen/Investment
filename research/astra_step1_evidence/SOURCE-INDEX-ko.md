# Astra STEP 1 · 원본 색인

GitHub 링크는 보존 SHA 또는 원 연구 PR에 고정했다. ID는 핵심 문서와 소유자 TSV에서 공통으로 사용한다. 별도 권한 자료의 원본 및 경로는 소유자용 배포본에 있다.

## S00

**연구 전체 계보** · 정정과 격리 행을 먼저 읽는다. 장기 Atlas·이전 Missions는 소유자 색인.

[Evidence Registry](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/next_alpha_program_v1/EVIDENCE-MAP-ko.md) · [#316 총괄](https://github.com/jaehojung1879-netizen/Investment/pull/316) · [#376 전체 감사](https://github.com/jaehojung1879-netizen/Investment/pull/376) · [보존 PR 색인](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/research-memory/PR-ARCHIVE-INDEX-ko.md) · [실제 데이터 가용성](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/research-program/02-data-availability-matrix-ko.md)

## S01

**French/CRSP 원천** · 원천 ZIP과 승인 빈티지 및 체크섬. BIG HiBM은 5×5 월 VW 마지막 열.

[French 라이브러리](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) · [GAB E1B SOURCES](https://github.com/jaehojung1879-netizen/Investment/blob/f0b4b8ef10ce20f2e6ab9c4a5d3a935d2173194b/research/global_alpha_buffett_v1/results/e1b/SOURCES.md)

## S02

**JKP 원천과 RF** · 종목 수준과 월 포트폴리오 파일을 구별. 사용 조건과 RF·절단·시총 상한은 보존 감사도 확인.

[JKP](https://jkpfactors.com/) · [포트폴리오 생성 portfolios.R](https://github.com/bkelly-lab/ReplicationCrisis/blob/master/GlobalFactors/portfolios.R) · [GAB E2 SOURCES](https://github.com/jaehojung1879-netizen/Investment/blob/cef30236d4bc3a09ebfe8503caceafa24762aca0/research/global_alpha_buffett_v1/results/e2/SOURCES.md)

## S03

**OSAP 버전·정의·코드** · 소유자 자료에 버전·parquet·신호 교차표. 학술 공개 자료의 이용 조건과 가입 데이터의 조건이 다르다.

[공식 데이터](https://www.openassetpricing.com/data/) · [CrossSection v2.1.0](https://github.com/OpenSourceAP/CrossSection/releases/tag/v2.1.0) · [GS E 실패](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/grand_synthesis_v1/REPORT-B1-ko.md)

## S04

**가격·재무·모집단 원장** · KRX 및 미국 Finnhub·원천 경로는 소유자 TSV. signal-history HEAD와 replay-v16 입력 SHA 구별.

[signal-history ledger](https://github.com/jaehojung1879-netizen/Investment/tree/40bf890ef48e5c71e6a99381584f33924c50e56c/ledger) · [고정 미국 입력 사양](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/kr_us_strategy_batch_v1/US-INPUTS-ko.md) · [KR 모집단](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/kr-universe-history-source.md) · [형질 원천 상태](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/codex-execution-readiness-20261210-ko.md)

## S05

**산업과 이벤트** · 상장/거래종료 효력, 코드와 청구권, 사건 공표/효력/정산을 구별.

[KR 산업 v4 자료](https://github.com/jaehojung1879-netizen/Investment/tree/f12ca838b75d33db1f601c076a99608572cd4d37/data/kr-industry-membership-foundation-v4) · [종결대가 원장](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/data/kr-terminal-corporate-actions.json) · [기업행동 원장](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/data/replay-corporate-actions.json) · [종결 재구성](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/kr-terminal-action-reconstruction-v2.md)

## S06

**미국 가격/공시 적격성** · 미국 보존 Close에서 거래 시점 시총을 간단히 역산하지 않는다. 공급자 캐시 재입수는 새 빈티지.

[원천 사양](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/kr_us_strategy_batch_v1/US-INPUTS-ko.md) · [시총·분할·공시 시각 정정](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/next_alpha_program_v1/EVIDENCE-MAP-ko.md) · [미국 이탈 자료](https://github.com/jaehojung1879-netizen/Investment/tree/f12ca838b75d33db1f601c076a99608572cd4d37/research/us_historical_market_recovery_v1)

## S07

**ETF 원천** · 수익 NAV·종가·현금 분배는 소유자 전용 소스 IDs S07A/S07B. 공개 KODEX 감사에서 기준 차이를 확인.

[IAR 원 절차](https://github.com/jaehojung1879-netizen/Investment/pull/403) · [KODEX 벤치마크 감사](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/weekly-decision/kodex200-benchmark-audit.md)

## S08

**거시·신용** · 금리 기록과 실제 그 시점에 알려진 빈티지는 별개.

[ALFRED 관측·동결](https://github.com/jaehojung1879-netizen/Investment/tree/f12ca838b75d33db1f601c076a99608572cd4d37/research/market_valuation_macro_overlay_v1/data) · [위험 연구 자료](https://github.com/jaehojung1879-netizen/Investment/tree/f12ca838b75d33db1f601c076a99608572cd4d37/research/market_risk_discovery_v1/data) · [BOK](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/data/bok-policy-rates.json)

## S09

**현재 스냅숏과 스키마** · 집계/스키마 및 소유자 S09 경로만 사용.

[discovery_snapshot.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/discovery_snapshot.py) · [discovery.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/discovery.py)

## R01

**GAB 및 장기 미국·한국 보존 성과** · legs.*.samples 및 multiplicity. 60/120개월·BIG HiBM 시기 관련 숫자는 소유자 R01A 및 R01B.

[E1](https://github.com/jaehojung1879-netizen/Investment/blob/9aac581c1dac3ebd7135ed4377e97e6dc6be87c8/research/global_alpha_buffett_v1/results/e1/e1-result.json) · [E1B](https://github.com/jaehojung1879-netizen/Investment/blob/f0b4b8ef10ce20f2e6ab9c4a5d3a935d2173194b/research/global_alpha_buffett_v1/results/e1b/e1b-result.json) · [E2](https://github.com/jaehojung1879-netizen/Investment/blob/cef30236d4bc3a09ebfe8503caceafa24762aca0/research/global_alpha_buffett_v1/results/e2/e2-result.json)

## R02

**GS-B1 학술 결합·상관·방향** · 보고서 §1~6에 확증 가족/비용 전 CAGR/위험/최근기간/상관/국제 재현. A·B·C·D와 E 실패 구별.

[REPORT-B1](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/grand_synthesis_v1/REPORT-B1-ko.md) · [결과 JSON](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/grand_synthesis_v1/results/grand-synthesis-batch-v1-result.json) · [등록](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/grand_synthesis_v1/protocol.json)

## R05

**IAR 실제 상품 실행** · 소유자 R05 exact JSON/보고서 및 receipt. 전체/공통/현행 기간과 비용 시나리오.

[IAR 승인·수정·공개 인계](https://github.com/jaehojung1879-netizen/Investment/pull/403)

## R06

**#405 구성 대조** · OCF/P 10/30%, B5, 비용·회전·95% CI.

[REPORT](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/kr_investable_alpha_construction_v1/REPORT-ko.md) · [TABLES](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/kr_investable_alpha_construction_v1/TABLES-ko.md)

## R07

**#406/#407 구성·산업·규모 귀속** · SM/XM의 비교 선과 공식 ETF 대조를 유지.

[산업·규모·기업 귀속](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/kr_alpha_attribution_v1/REPORT-ko.md) · [산업·시점 변형](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/kr_industry_economic_alpha_v1/REPORT-ko.md)

## R08

**#416과 #425의 K4 정의·격차·실행 한계** · 첫 파일 §1과 합성 검증만 참조. 이후 현재 포트폴리오 섹션은 초기 설계에 제외.

[회계·기간·상한 표](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/codex-k4-information-20261210-ko.md#1-k4가-실패한-원인과-확인된-증거) · [2회차 보존 결과](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/out-20261210/backtest-result-v1-attempt2.json) · [실행·원천 정정](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/codex-execution-readiness-20261210-ko.md) · [#416 원법](https://github.com/jaehojung1879-netizen/Investment/pull/416)

## R09

**126D Rank IC·성장/가속** · Primary output, 표본/하위 PIT/위험, horizon, 결측.

[4슬리브 순위 IC](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/results/four-factor-signal-attribution-audit-report.md) · [재무 가속 결과](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/results/fundamental-acceleration-discovery-report.md)

## R10

**실적 뉴스와 미래 실적/수익** · KR/US SUE 결과. 미국 표는 R11의 정정과 격리를 적용.

[E-A/E-H1 등](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/kr_us_earnings_expectations_v1/REPORT-ko.md) · [정의·관측수](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/kr_us_earnings_expectations_v1/DATA-ko.md)

## R11

**SUE·CAPEX·발표 대기·축소의 정정** · STRICT_FILING과 ANNOUNCE의 적격성이 분리.

[US v3](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/investment_decision_alpha_v1/AUDIT-ko.md) · [S2/S3 시행 정정](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/investment_decision_alpha_v1/CORRECTIONS-2026-11-22-ko.md) · [US 발표 제한](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/next_alpha_program_v1/EVIDENCE-MAP-ko.md)

## R12

**가격의 이익 선행·초기 실적** · 가격·이익·수익 결과/유효 분모.

[장기 저널의 결과와 원본 링크](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/research-memory/INTELLECTUAL-JOURNAL.md) · [#310](https://github.com/jaehojung1879-netizen/Investment/pull/310) · [#408](https://github.com/jaehojung1879-netizen/Investment/pull/408)

## R13

**거시 가격·신용의 위험 예측** · H1/H2, 칸 수/독립 사건, Brier, MDD/비용 정정.

[MVMA #358](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/market_valuation_macro_overlay_v1/REPORT-PHASE2-ko.md) · [감사 #359](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/market_valuation_macro_overlay_v1/AUDIT-358-TARGETED-ko.md) · [시장위험 #367](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/market_risk_discovery_v1/REPORT-EXP1-ko.md)

## R14

**실제 국면 정책** · SPY/C1, 세금 모형, 80:20 arm, 등록된 실패.

[US 보존 보고](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/research-program/results/regime-policy-v1/US-report-ko.md) · [US 원 JSON](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/research-program/results/regime-policy-v1/US-result.json) · [KR 실패](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/research-program/results/regime-policy-v1/KR-failure.json)

## R15

**학술/실제 국면 귀속** · Mission 02와 별도 승인 US-core는 소유자 R15A/B.

[Track A](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/regime_conditional_alpha_v1/results/track_a.json) · [Track 분류 사양](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/regime_conditional_alpha_v1/protocol.json) · [#404](https://github.com/jaehojung1879-netizen/Investment/pull/404)

## R16

**사업·산업, 가설 실패 및 재사용 한계** · 과거 실패의 데이터·신호·체결을 재분리.

[투자 의사결정 S1–S3](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/investment_decision_alpha_v1/REPORT-ko.md) · [Evidence Registry](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/next_alpha_program_v1/EVIDENCE-MAP-ko.md)

## R17

**상품·운용 방법과 실전 성과 색인** · 소유자 R17은 공식 상품별 출처/시점/증거, 66개 집계 경로와 방법론 교차표.

[공개 비교 결과](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7487786775) · [한국 공식 비교](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7509664510)

## R18

**경제적 사건·산업·네트워크** · Mission 06–09·Phase 6B의 보고서와 행별 사실, 공개일·확정 여부·원천 링크는 소유자 목록.

[#409](https://github.com/jaehojung1879-netizen/Investment/pull/409) · [#411](https://github.com/jaehojung1879-netizen/Investment/pull/411) · [#413](https://github.com/jaehojung1879-netizen/Investment/pull/413) · [Cohen–Frazzini 원 논문](https://pages.stern.nyu.edu/~afrazzin/pdf/Economic%20Links%20and%20Predictable%20Returns%20-%20Cohen%20and%20Frazzini.pdf) · [BEA I/O](https://www.bea.gov/data/industries/input-output-accounts-data) · [OECD ICIO](https://www.oecd.org/en/data/datasets/inter-country-input-output-tables.html)

## R19

**모멘텀 설계 이전·자료 장애** · 소유자 별도 Mission 03/04/05 자료. 가격·위험조정, 동일/기본/점수 가중, 회차 제외, PIT 승인.

[IAR](https://github.com/jaehojung1879-netizen/Investment/pull/403) · [#404](https://github.com/jaehojung1879-netizen/Investment/pull/404) · [Evidence Registry](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/next_alpha_program_v1/EVIDENCE-MAP-ko.md)

## R20

**보유·회전·선정·교체** · 경제적 허들·동일 하네스 대조·기간별 정보와 회계 비용.

[선정 가치](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/results/selection-value-report.md) · [벤치 알파](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/results/benchmark-alpha-report.md) · [교체 허들](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/results/switch-hurdle-report.md) · [신호 지속](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/results/signal-persistence-report.md) · [#345 보유기간](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/selection_effect_followup_v1/REPORT-ko.md)

## C01

**학술 및 국면 계산 함수** · 함수 정의·리더·집계만. 보존 실행 명령은 재실행 대상이 아님.

[GS-B1 run_batch.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/grand_synthesis_v1/run_batch.py) · [#404 track_a.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/regime_conditional_alpha_v1/track_a.py) · [#404 track_b.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/regime_conditional_alpha_v1/track_b.py)

## C02

**Top120의 선정, 가중·비용·귀속** · signal_frame/top/weights/tilt/book/buffered/staggered, simulate/sell_tax_bps/metrics/block_bootstrap_excess.

[strategies.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/kr_investable_alpha_construction_v1/strategies.py) · [engine.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/kr_investable_alpha_construction_v1/engine.py) · [attrib.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/kr_alpha_attribution_v1/attrib.py)

## C03

**정수주와 비중 공식** · 매수표를 열지 않고 가중 산식과 구현 경로만 확인.

[#416 build.py](https://github.com/jaehojung1879-netizen/Investment/blob/77aff580a6f780a7a1eb3d15c56fa7b51c470626/research/kr_vmp_model_portfolio_v1/build.py) · [#425 K4 비교](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/codex_k4_evidence.py) · [정수주](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/k4_compact.py)

## C04

**선택/복리 및 교체 함수** · decompose_edge와 회전율 비교.

[selection_value.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/pipeline/selection_value.py) · [교체 설계·동일 비교](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/docs/results/switch-hurdle-report.md)

## C05

**통합 엔진 함수와 시점 정합성** · code-only 참조. 결과/manifest가 실제 종목 비중을 내포할 수 있는 경우 후독 부록을 사용한다.

[compare.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/compare.py) · [allocate.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/allocate.py) · [decide.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/decide.py) · [shadow_paths.py](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/shadow_paths.py) · [replay](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/codex_stateful_replay.py) · [cache](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/codex_replay_cache.py) · [backtest spec](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/research/integrated_decision_tool_v1/BACKTEST-PREREG-ko.md) · [TR](https://github.com/jaehojung1879-netizen/Investment/blob/f12ca838b75d33db1f601c076a99608572cd4d37/pipeline/price_adjustment.py)
