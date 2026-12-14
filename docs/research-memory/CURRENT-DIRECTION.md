# Investment Lab — 현재 연구 방향 (Current Direction)

2026-12-12 KST · 사용자와 GPT의 최신 전략 논의 및 확인된 GitHub 인계에 근거한 연구용 스냅샷. 새 실행·병합·운용 승인이 아니다. 작업 전 [Control Tower #292](https://github.com/jaehojung1879-netizen/Investment/issues/292)와 해당 PR의 최신 HEAD를 확인한다. [철학](RESEARCH-PHILOSOPHY.md) / [지적 여정](INTELLECTUAL-JOURNAL.md) / [Evidence Registry](../../research/next_alpha_program_v1/EVIDENCE-MAP-ko.md). [정리 전 전체 방향·상태 기록](https://github.com/jaehojung1879-netizen/Investment/blob/683a6d86bc0a7b9934f1ce22f4397d24def42e71/docs/research-memory/CURRENT-DIRECTION.md)은 정확한 커밋에 보존되어 있다.

## 1. 현재 목표

한국·미국 개별주 중심의 능동형 투자정책 완성(Active Alpha Portfolio v1). 시장 ETF를 고정 코어로 전제하지 않는다. 가치·모멘텀·성장·수익성·산업 변화 등의 서로 다른 수익원을 실제 종목 선택, 투자 논거, 비중, 보유·교체·매도로 연결한다. KODEX 200·SPY는 시장 비교 기준, QQQ·SPMO 등은 경쟁 대안이다. 우위가 부족하면 ETF를 선택할 수 있다.

신규 직접 포트폴리오의 순초과수익은 아직 입증되지 않았다. 현재 단계는 기존 지식을 적용한 실제 시점 모의 후보와 결정 정책의 완성이다. 실제 운용 정책·비중은 불변이다.

## 2. 이번 연구에서 바로 사용할 지식

| 질문 | 핵심 발견 및 한계 | 활용 |
|---|---|---|
| 미국 모멘텀 | 최근 상위 모멘텀의 시총가중 성과가 동일가중·소형보다 유리했던 관측. SPMO 실운용 우위는 SPY 대비 우호적이나 확증 아님; QQQ와 별개 비교. | 승자 선별·가중·회전 구조 보존. Nasdaq 적용은 별도 미검증 후보. |
| 가치와 수익성 | GS-B1의 학술 K4 혼합과 실제 #416 구현은 다른 대상. #406 OCF/P 우위는 주로 산업 배분에서 발생. 금융·지주회계 및 집중 민감성. | 산업에 맞는 가치평가, 독립 레그 보존. 교집합 압축을 검증된 개선으로 주장하지 않음. |
| 집중과 분산 | 미국 대형 가치의 최근 초과는 특정 소수 기업·시기에 집중; 한국 B5는 반도체·SK스퀘어 의존. | 집중의 경제적 원인과 중복 위험을 확인. 사후 우승 산업을 사전 식별 능력으로 해석하지 않음. |
| 기업 경제성 | #408~413: 공개 실적보다 가격이 앞설 수 있으며 이익 개선과 초과수익은 다름. | 정상화 이익·성장 지속·가격 기대·반증 조건을 선택과 비중에 반영. |
| 보유·위험 | 기존 회전 비용과 교체 허들, #415 미국 방어는 위험·수익 상충. 한국 국면 실행 및 GS-B1 OSAP E는 미완료. | 기계적 교체 금지. 위험관리와 알파 구분. 미실행/미검증을 부정적 결과로 처리하지 않음. |

근거: [#400](https://github.com/jaehojung1879-netizen/Investment/pull/400), [#403](https://github.com/jaehojung1879-netizen/Investment/pull/403), [#406](https://github.com/jaehojung1879-netizen/Investment/pull/406), [#413](https://github.com/jaehojung1879-netizen/Investment/pull/413), [#415](https://github.com/jaehojung1879-netizen/Investment/pull/415), [#416 통합 보고](https://github.com/jaehojung1879-netizen/Investment/blob/683a6d86bc0a7b9934f1ce22f4397d24def42e71/research/grand_synthesis_v1/INTEGRATED-POLICY-ko.md), [Codex 통합 인계](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7512139228). 수치·표본·정의·정정은 원문에서 필요한 범위만 확인한다.

## 3. 현재 작업

- **#425 통합 투자 판단:** [공통 manifest와 실행](../../research/integrated_decision_tool_v1/INTEGRATED-V1-FINAL-ko.md)을 사용한다. 적격 한국 282개·미국 518개, 공동 공시 사실 원장, 두 분석자의 이견, 같은 기간 세후 대안, 정수주 및 교체 비용이 연결됐다. 보존된 별도 구현 결과는 원 커밋에서 조회한다.
- **투자 판단:** KB금융의 보통주 ROE·대손·환원 여력과 Alphabet의 AI 투자 후 주주 현금이 우선이다. 삼성전자·SK하이닉스는 KODEX 200 내 공통 이익 원천과 미래 정상화 경로를 함께 검토한다. Booking의 배수·현금정의, Charter의 부채상환·현금화, Uber의 보험 충당부채를 같은 사실 위에서 재평가했다. 두 연구 상한은 비교용이다.
- **배분 효율성:** [12월 12일 같은 시세 대조](../../research/integrated_decision_tool_v1/ECONOMIC-EFFICIENCY-20261212-ko.md)에서 800개 전수 중 동일 기간 가격 비교는 84개였다. 기준 시나리오 통과 20개 중 증거·판정 통과는 7개다. F&F 기존 독립 판단과 Deckers 신규 사례를 공통 장부에 연결했다. 신규·보유·증액은 서로 다른 비용과 증거를 요구한다. 얇은 ETF 또는 개별주의 기준 격차를 안전한 교체 이익으로 취급하지 않는다.
- **실제 사건의 경제적 전달:** [AI 조달·냉각 인수 같은 종가 대조](../../research/integrated_decision_tool_v1/DEEP-ECONOMIC-INFERENCE-ko.md)는 조달 쿠폰·희석 완화비·설비 수익을 분리하고 냉각·배전·연결의 수주에서 반복 현금까지 연결했다. 독립 발견으로 추가한 Credo의 신자금 편입은 작은 기준 우위와 큰 하방에 의존했고, 기존 장부 교체의 증거는 부족했다. 다음 공시에서 고객 집중·현금 전환·계약 종결을 대조한다. [가상 충격](../../research/integrated_decision_tool_v1/DYNAMIC-ECONOMIC-REASONING-ko.md)은 계산 경로 확인으로 보존한다.
- **연구 지식의 증분:** [네 사례의 논리적 대조](../../research/integrated_decision_tool_v1/KNOWLEDGE-INCREMENT-ko.md)에서 공통 메모리·고객 노출과 CAPEX의 현금 회수 조건을 명시했다. KB금융 대조에는 추가 정보가 없었다. 같은 사실의 새 분석 패킷·공시 관측 13개가 준비됐으며 모델 인과효과는 미검증이다. 추가 개발보다 실제 공시의 오차 판독과 승인 후 전향 측정을 우선한다.
- **STEP 2 Q/G/K 판단 체계(Claude, 2026-12-13):** 정량 Q·일반 AI G·연구 지식 AI K를 기존 분석 엔진으로 비교한다. G와 K 모두 이전 Investment 결론을 받지 않으며, 둘의 입력 차이는 연구 카드뿐이다. [공통 가치평가 기준](../../research/integrated_decision_tool_v1/valuation-basis-20261212.json)은 공시 원문 성분에서 다시 계산한 TTM 이익과 순현금이고, 오늘 배수는 코드가 계산한다. NVDA 시험의 G·K 기준 격차 15.7%p는 같은 기준에서 5.4%p로 줄었다. 삼성전자 기준 시나리오 +40%의 절반가량은 ex-cash 배수 4.7배에서 6배로의 재평가다. 연구 기여는 해당 카드의 경로(이익·배수·하방·사실)가 실제로 움직였을 때만 후보로 인정하고, 실행 변동성을 측정하기 전까지는 확정하지 않는다. 정식 실행은 Codex의 최신 정량 후보·고정 혼합 비중을 받은 뒤 한다. 지식 효과 비교에는 같은 기준일·사실·프롬프트·모델·예산·가격으로 두 경로가 모두 유효하게 실행된 쌍만 넣는다. 12-13 점검 쌍은 모델 미기록으로 제외된다. DATA_BLOCKED는 경제적 제외가 아닌 데이터 보류이고, 편입 검토는 지지·사실 확인 완료·공통 기준 비교 가능일 때만 연구용 편입이 된다.
- **STEP 2 정식 G/K 실행(Claude, 2026-12-14):** Codex 정량 후보(KR 145·US 130, D 선정 KR 11·US 29)로 24종목 × G/K 48건을 실행했다. 유효 44건, 비교 가능 쌍 20쌍. AI가 새로 편입한 종목은 없다. G는 9종목, K는 1종목을 가격 부담으로 제외했다. 반복 표본은 사용 한도와 경제성을 고려해 보류했고, 지식 효과는 실행 변동성 미측정 상태다. 고정 혼합(ETF 80%·직접 20%)에서는 삼성전자·SK하이닉스를 직접 편입해도 시장보다 합계 약 7.7%p 적게 보유한다. 미국 1주 가격이 종목당 배정액을 넘는 종목은 정수주로 체결되지 않으며, 경제적 제외와 구분한다. 한도 소모의 주 원인은 검증 수정 호출(48건 중 43건)과 웹 원문 조사(분석당 출처 약 14개)다. 앞으로는 전체 심층 분석을 반복하지 않는다. 기존 분석과 원문을 재사용하고, 가격 변동은 코드로 재계산하며, 새 정보가 논거를 실질적으로 바꿀 때만 AI 심층 분석을 한다. 종목별 결과는 비공개 경로에 보존한다.
- **같은 날 E·E−K(Claude):** [12-12 판단 보고](../../research/integrated_decision_tool_v1/INVESTMENT-DECISION-20261212-ko.md). 신규 심층 24개(대조 표본 포함)와 지식 제외 20개를 같은 사실로 분석해 두 장부를 만들었다. 미국 신규 지지는 Netflix·UnitedHealth, 한국 조건부는 LG유플러스·크래프톤·LG생활건강·코오롱인더이며 모두 DART 원문 확인 대기다. Codex 정본과의 이견(Netflix·UnitedHealth·Deckers·F&F)과 산식 해석에 민감한 기업은 정본 통합 때 조정한다. 공개 경로 허들은 ETF 재가격(KR 9.46%, US 12.20%)을 반영해야 한다.
- **반복 갱신:** 새 공시·정정 또는 반증을 받은 기업만 재분석하고 가격 변경은 재가격한다. 인덱스 산술에 같은 기간과 단위를 적용해 커버리지 손실을 명시한다. 이미 획득한 공시 자료를 다시 수집할 필요가 없다.
- **전향 모의 전환:** [최종 정본과 공통 첫 체결 세션](../../research/integrated_decision_tool_v1/FINAL-FORWARD-TRANSITION-ko.md)을 준비했다. 동결 20쌍의 별도 비교와 통합 E를 분리한다. D는 재가격 참고용이다. 다음 단계는 명시적 시작 승인과 최초 공통 거래일 종가 대사다.

## 4. 재개·승인 경계

#415의 실행 결과와 실패 표식을 보존한다. IAR·GAB·GS-B1 및 다른 봉인 연구를 반복 실행하지 않는다. 한국 역사 모집단·재무·공식 총수익의 시점 정합성, 미국 PIT 구성원/회계자료 등 적격성이 먼저다. 기존 KODEX 200 분배금 이중 반영 정정 및 그 영향 범위는 [기준선 감사](../weekly-decision/kodex200-benchmark-audit.md)와 Evidence Registry에서 확인한다.

기존 승인 대기 패킷은 자동 실행하지 않는다. 신규 역사 검증·전향 원장 등록·실제 매매·운용 비중·production·main 병합은 기존 사용자 승인 경계를 유지한다. 종결/차단/미실행 연구의 상태는 원본 및 #292에서 확인한다.

이 문서는 누적 보고서가 아니다. 상태가 바뀌면 해당 항목을 교체하고, 사고의 중요한 변화만 Journal에 추가한다.
