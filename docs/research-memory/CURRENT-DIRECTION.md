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

## 최우선 경제 가설 (제안)

### P1 — 경제적 연결의 정보 전이

고객 기업에 공개된 경제 정보가 공급사의 미래 이익에 영향을 주더라도 두 기업 가격에 동시에 반영되지 않을 수 있다. 문헌상 고객 수익률 전이(Cohen–Frazzini)는 이를 관찰하는 한 경로다. 그러나 고객 주가 모멘텀은 실제 수요·계약 증거가 아니며 단순 산업/시장 모멘텀, 대형주 노출의 대리일 수 있다.

- 최소 시작: Codex가 찾은 원 논문·저자 데이터·OSAP 코드의 정의, 발표 이후 성과, 최신 PIT 직접 링크의 권리·공표일·고객 매출 비중·식별 가능성 확인. 실제 회전율·비용과 적격 분모 확인. 링크 부족이면 SOURCE_BLOCKED/STOP, 추가 모형·대리 네트워크 무한 확장 금지.
- 적격이면 별도 사전등록 제안: 같은 날짜·모집단·산업·규모에서 고객 수익, 공급사 자체 모멘텀, 일반 산업 모멘텀, 시총가중 대조를 비교. 문헌형 1개월과 투자 가능한 순복리 장부를 구별하고 장기 보유를 별도 가설로 다룬다. 상위 20% 원문형을 기준으로 10% 비교는 고정된 보조 가설. 이미 본 결과는 탐색으로만 사용한다.
- 성공 기준은 노출 통제 후 증분 정보뿐 아니라 순비용 후 상위 롱/ETF 혼합의 SPY 대비 경제성, 기간 강건성, 극단기 집중 제거. 수치 문턱은 새 등록 전에 정한다. 양호한 롱숏 수익이 롱온리 수익을 보장하지 않는다.

### P2 — 산업 실제 수요·공급에서 다년 요구 이익으로

Phase 6B의 소수 사례에서 경제 방향이 개선됐어도 롱 판단은 0이었다. 1년 이익 대비 시총/10 같은 기계적 valuation은 다년 수요·마진 경로를 설명하지 못할 수 있다. 반대로 높은 성장 가정으로 어떤 고평가도 정당화할 위험이 있다.

기존 v1 자료 인계부터 종료한다. 그 다음 신규 연구는 문헌 및 실제 장기 투자자의 가치평가(성장·자본수익률·재투자·경쟁·할인율)를 검토하고, 당시 정보만으로 1~5년의 이익/FCF 범위와 가격의 요구 가정을 대조하는 경제적 판단을 설계한다. 우선 실제 기업 소수의 현재/전향 사례에서 점검하고 성공·실패·판단 보류를 함께 기록한다. 기존 알려진 6사례에서 문턱을 다시 맞추지 않는다. 실적/현금흐름/가격 채점과 자본배분은 구별한다.

### P3 — 조건부 방어·회피·재진입

시장의 가격과 신용·실물 상태, 산업별 수요/공급, 기업별 기대 괴리에 따라 상대적으로 나쁜 기회를 피하는 정책. P1/P2 정보가 먼저 입증되어야 한다. 음의 예측력은 회피/비중 축소와 상대 숏 각각으로 경제성을 비교하며 실제 대차·공매도 제약을 반영한다. 과거 C1·위험·레짐 봉인 연구를 재개하지 않는다. 모든 시기에 작동하는 모델만 목표로 하지 않되 사후 국면 선택도 금지.

## 바로 다음 행동 (제안, 미승인)

1. **Codex:** Academic Industry Alpha Transfer의 고객-공급사 직접 연결 최신 PIT 적격성·권리·검증 가능한 경제적 대조를 단일 제한된 과제로 확인한다. 기존 6B v1 요청을 끝내고 별도 신규 실행 승인 없이 source/admission 결과만 인계한다.
2. **Claude:** #411의 v0/v1과 두 코드 결함의 영향, 동일 단위·기간 대조를 마무리하고 실제 정보가 이익 판단을 바꾼 이유와 가격 판단 실패를 분리한다. 기존 사후 사례를 재최적화하지 않는다.
3. **GPT:** 원문/반증/실운용 사례를 경제 가설과 연결하고 두 과제의 결과를 종합한다. 고객 정보 전이에서 실제 수익으로 이어지는 가장 작은 검증을 제안하고, 불가능하면 STOP. 다년 가치평가 연구의 독립 자료·전향 방식은 이후 별도 합의한다.

새 연구를 여러 트랙으로 동시에 크게 열지 않는다. 현 운영 변경·실제 투자 비중·역사 단회 실행은 별도 승인이다. 7일 협업 시험은 종료 평가와 운영 변경을 구별하고 최신 소유자 결정을 #292에서 확인한다.

## 최소 갱신

새로운 연구 대화/결정이 생기면 Journal 한 항목, 이 문서에서 바뀐 상태·다음 행동만 업데이트. 장기 목적 변화가 있을 때만 철학 수정. Evidence Registry는 실증·봉인, #292는 승인·작업 인계의 권위 원본이다. 이 세 문서는 복제 원장이 아니다.
