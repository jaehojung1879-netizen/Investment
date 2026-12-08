# Investment Lab — 현재 연구 방향 (Current Direction)

2026-12-07 KST · 의사결정 스냅샷, 새 연구·실행·병합·운용 승인이 아니다. 최신 상태는 [Control Tower #292](https://github.com/jaehojung1879-netizen/Investment/issues/292)와 해당 PR의 정확 HEAD를 다시 확인한다. [철학](RESEARCH-PHILOSOPHY.md), [지적 여정](INTELLECTUAL-JOURNAL.md), [Evidence Registry](../../research/next_alpha_program_v1/EVIDENCE-MAP-ko.md)가 함께 읽는 문서다.

## 현재 판단

입증된 신규 투자 정책은 없다. 기본 대안은 KR KODEX 200, US SPY(보조 QQQ), 기존 운영 정책 불변. 6~12개월 및 24~60개월의 조건부 투자 가능성을 연구한다. 목표는 기업 이익 예측 점수 향상이 아니라 실제 경제적 정보의 가격 반영 차이를 비용·세금·위험 후 순수익으로 전환하는 것이다. 단일 팩터·단순 PER·과거 대리지표 반복보다 선행연구와 실제 경제정보를 활용한다.

## 확인된 연구 상태

| 연구 / 담당 | 결과와 상태 | 다음 결정 |
|---|---|---|
| IAR-ETF-v1 / Codex·Claude | [12/6 승인 단회 실행](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7451090802), 결과는 접근제어 Cloud 보존. SPMO의 SPY 대비 우호적 관측은 QQQ 대비/추론상 확증이 아니다. | 재실행 금지. 소유자용 결과 활용, 시장 노출·구성·국면별 조건 분리. |
| Mission 01~05 / Codex | [Mission 02](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7453458418) 국면·집중도; [04](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7455665585) Nasdaq-100 위험조정 선택의 구현 민감성; [05](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7456776185) 최신 PIT 구성·클래스·정산 자료 부족 종료. | 추가 모멘텀 이식은 새 적격 데이터 없으면 STOP. |
| #404~407 / Claude | 국면 탐색, 구성·노출 귀속·산업 배분. 넓은 시총가중 가설 탐색에도 초대형주/지주사/시기 의존. 7개 산업 규칙 중 전 관문 통과 0. | 과거 동일 정보 재가중 중단. 노출 통제 없이는 선택력 주장 금지. |
| [#408](https://github.com/jaehojung1879-netizen/Investment/pull/408)~[409](https://github.com/jaehojung1879-netizen/Investment/pull/409) / Claude | 산업 가격이 공개 실적 선행. 정상 이익 기반 기대 필터 부진. 숏 후보 홀드아웃 미확증·스퀴즈 위험. | 롱 실패를 역전하지 말 것. 구조 변화·직접 정보 필요. |
| [#410](https://github.com/jaehojung1879-netizen/Investment/pull/410)~[411](https://github.com/jaehojung1879-netizen/Investment/pull/411) Phase 6B / Claude | 대리 수출/CAPEX 약세판정 반대 성과. 실제 경제 정보 6사례 중 상태 변화 4건 실현 방향 일치, 범위 축소+실현 포함 2건, 롱 0건. 알려진 사례, 코드 결함 2건·동일 단위 문제 공개. | 기존 [v1 요청](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7467514762)만 마무리. v0/v1 보존, 동일 기간/기업/회계 단위 대조와 결함 영향 분리. 새 수익 연구 아님. |
| Mission 06·07 및 Phase 6B / Codex | 공시·고객 CAPEX·계약·가이던스·출하·기대 분해 및 공개 26건 입력 [인계](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7467488335). 동일 단위 비교 미확립. | Claude 요청의 적격 공개 사실만 보강. 실현치는 채점 전용. |
| [academic-industry-alpha-transfer-v1](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7467786615) / Codex | 일곱 선행연구와 OSAP 검산, 직접 고객 수익 전이 우선 후보. 발표 후 감쇠, 상위 롱·SPY 경제성 불명확, 상위 10/20% 구현 및 2025 의존성. COMPL 과거 자료 1977~2016, 최신 링크/권리 미확인. | 최우선 신규 연구 후보: 고객 연결의 정보 가치 및 일반 산업/기업 모멘텀 대비 순증분. 아래 관문. |
| 기타 기존 연구 / 양측 | #391 ER-G1 M2 STOP, #392 NI-P1 v2 승인/실행 경계 별도(전향 결과 미확인), #395 reasoning cards 정정 및 단위 연결 도구, #382 prospective ops 기본 OFF, #398 KRX collector main 병합. | 실제 승인·활성·만기 상태는 #292 최신 확인. 지적 여정 보존, 연구 우선순위와 기존 운영 책임을 혼동하지 않는다. |

(12/7 갱신) #413(#405~411 포함)·#403·#404·#400은 이 문서와 함께 통합 PR [#414](https://github.com/jaehojung1879-netizen/Investment/pull/414)로 정확한 검토 HEAD 그대로 main에 반영된다. 닫는 PR의 원본 SHA는 [PR 보존 색인](PR-ARCHIVE-INDEX-ko.md)에 있다. #403 공개 PR 제목/본문과 단회 실행은 별도 인계에서 확인한다. 비공개 IAR/Cloud 수치를 새로 복제하지 않았다. 최신 Claude·Codex 인계 이후의 작업은 미확인.

## 2026-12-07 갱신 (Claude, #292 기준)

| 항목 | 상태 | 다음 결정 |
|---|---|---|
| Phase 7 structural-v2 ([#413](https://github.com/jaehojung1879-netizen/Investment/pull/413)) | **연구 완료, 투자 우위 미입증.** Mission 08 `SOURCE_BLOCKED`, Mission 09 완료. SK하이닉스·삼성중공업 추가 가치평가·모형·수집은 하지 않는다. 재사용 지식 7개는 [7471380706 §2](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7471380706)에 있다 | 종료 |
| KODEX 200 기준선 | replay-v16 069500은 분배금이 이중 반영되어 공식 총수익보다 연 약 2.2~2.7%p 높다([감사](../weekly-decision/kodex200-benchmark-audit.md)). 2026-12-07 영향 검토 결과: 정정해도 과거에 폐기된 전략 중 비용 후 경제적 우위를 회복하는 것은 없다. 통합 D는 같은 구간 공식 대비 15.01% 대 17.51%다. #406(kr-alpha-attribution-v1)은 이미 두 기준을 함께 보고했다 | 재실행 없음. 학습 라벨 수준 편향은 새 replay 세대가 필요하므로 별도 승인 사안이다 |
| 미국 모멘텀 ETF(SPMO) | IAR: SPY 대비 우호적, QQQ 대비 열위, 통계적으로 미확증. 수치는 비공개 Cloud에만 있다 | SPY·QQQ·SPMO와 80:20 두 혼합의 동일 기간 단회 비교 설계(#292). 비공개 자료에 접근하지 못하면 HOLD |
| 연구 운영 | 투자 철학(가치·퀄리티·모멘텀·패시브 혼합)을 미리 배제하지 않는다. 연구 기본 수명은 2~3회다. 한 회차 지시에 목적·금지·종료 조건·승인 경계를 모두 담는다 | [철학 §7](RESEARCH-PHILOSOPHY.md) |

## 최우선 과제 (2026-12-07, GPT 7473092161 및 소유자 지시 기준)

이전 P1(고객-공급사 정보 전이)·P2(다년 요구 이익 가치평가)·P3(조건부 방어)와 "바로 다음 행동" 원문은 [지적 여정 12월 7일 둘째 항목](INTELLECTUAL-JOURNAL.md)에 그대로 보존했다. 최신 방향은 다음과 같다.

| 순서 | 과제 | 상태 | 경계 |
|---|---|---|---|
| 1 | **국면 조건부 투자정책** ([설계·승인 패킷](../research-program/regime-policy-v1-ko.md)) — 예측이 아닌 하락 이후 대응, #289 고정 규칙(FAST2 전량 이탈, FAST1+직전 20 종가 최고 돌파 시 빠른 재진입)의 C0·C1 2×2, 같은 시계의 현금·사전 고정 방어 ETF·보유 비교, 위성 고정/조건부 혼합 분리 | `PREREGISTERED_NOT_AUTHORIZED`. 합성 검증만, 역사 수익률 미계산 | 소유자 승인 후 시장별 1회 실행하고 성과표를 낸다. 문턱 탐색·국면별 최선 ETF 사후 선택·봉인 C0/C1·IAR 재실행 금지 |
| 2 | **Investment Grand Synthesis** ([통합 보고·패킷](../../research/grand_synthesis_v1/SYNTHESIS-ko.md)). 원리별 외부·내부 결과 통합. 일괄 실증 GS-B1: 조인트 정렬 대 혼합, 원리 간 상관, 해외 복제, 한국 혼합, 발표 후 롱온리 감쇠 | 1회차 완료(새 계산 0). GS-B1 `PREREGISTERED_NOT_AUTHORIZED`, 입력 49개 digest 일치 | 3회차 이내 종료. 소유자 직접 댓글 승인 후 단회 실행. IAR·E1/E1B/E2 재실행, SPMO 단독 분해, 실패 정보 재가중 금지 |
| 3 | #399·#391 및 운영 PR 정리 | 소유자 재승인 대기 | 투자 연구와 분리 |

- **중단:** 새 기업가치평가 연구, 범용 엔진 개발, 팩터 최적화, 무관한 투자상품 탐색.
- **불변:** 봉인, 운영 원장, production, 실제 투자 비중.

## 최소 갱신

새로운 연구 대화/결정이 생기면 Journal 한 항목, 이 문서에서 바뀐 상태·다음 행동만 업데이트. 장기 목적 변화가 있을 때만 철학 수정. Evidence Registry는 실증·봉인, #292는 승인·작업 인계의 권위 원본이다. 이 세 문서는 복제 원장이 아니다.

## 2026-12-08 갱신 (Claude, 전체 연구 통합)

근거: [통합 정책 보고](../../research/grand_synthesis_v1/INTEGRATED-POLICY-ko.md). 기존 항목은 바꾸지 않았다.

| 항목 | 판단 | 다음 결정 |
|---|---|---|
| 미국 BIG_VALUE_BM_Q5 2020~26.9 CAGR 25.83% | French 5×5 BIG HiBM(9~16종목) 재현. 2025~26과 2026-04 한 달(초과 로그 29%)이 결정. 넓은 정의는 +2~3%p | 가치 기대치로 쓰지 않는다. 종목 귀속은 CRSP 보유 비공개로 불가 |
| 미국 모멘텀 크기 격차 | 2013년 이후 소형 모멘텀 −6.8%p, 전종목 상위 10% 시총가중 +3.9~4.3%p. 최근 우위는 대형 승자의 선별 강도·시총 집중 | SPMO 20% 고정 위성 유지(확증 아님) |
| 한국 JKP OCF 대 Top120 실패 | 폭(극단 10분위 대 터셜)과 업종 배분 차이. #406 업종 +3.35%p, 기업 선택 −0.20%p | 넓은 터셜·시총가중, 업종 내 선별 금지 |
| B5 대 K4 | B5는 실효 4종목·반도체 59%·SK스퀘어 의존. K4는 학술 레시피 그대로 실효 52종목 | 한국 위성 후보는 K4(모의 기록 먼저). B5_CAP10은 #406 전향 관측 후보로만 |
| 매수·보유·매도 | 일괄 매수, 매월 갱신, 다리 이탈 시 매도, 완충 없음. 종목 추세 진입·이탈은 검증 연구 없음 | 시장 타이밍은 위험관리 선택지로만 |
| 남은 비교 | K4 압축(10/20/30)·시장노출 유지형·혼합 대 통합·금융/지주사·한국 사건표 재집계 | 단일 승인 패킷 `integrated-research-closure-batch-v1`(미실행, 소유자 직접 승인 필요) |

## 2026-12-08 갱신 2 (Claude, Active Alpha Portfolio v1)

근거: [Active Alpha Portfolio v1](../../research/active_alpha_portfolio_v1/REPORT-ko.md). 현재 시점 구성물이며 백테스트가 아니다. 기존 항목은 바꾸지 않았다.

| 항목 | 판단 | 다음 결정 |
|---|---|---|
| 한국 주 규칙 MULTI_EVIDENCE | K4 세 가족 중 2개 이상, 금융·지주 VALUE 보류, 상한시총×가족 수, 10% 상한, SK스퀘어–SK하이닉스 공동 상한(R1). 29종목, 실효 18.6 | 모의 기록 승인 대기. 1억 원 이상은 K4_FULL이 증거에 더 가깝다 |
| 압축의 근거 | 검증 안 됨. #406(업종 +3.35%p, 선택 −0.20%p)은 압축에 불리 | 승인 시 단일 사양으로 검증(보고서 8장) |
| 미국 | 같은 규칙이 100종목 균등에 가깝다. 직접 팩터 t≈1.05, 교체마다 양도세 실현 | SPY 80/SPMO 20 유지. ALL_THREE 12종목은 관찰 목록 |
| 자료 공백 | 미국 2026년 2분기·3분기 공시 대부분에 재무상태표 없음 | 수집 공백 확인 필요(별도 작업) |
