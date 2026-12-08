# Investment Lab — 현재 연구 방향 (Current Direction)

2026-12-08 KST · 사용자와 GPT의 최신 전략 논의 및 확인된 GitHub 인계에 근거한 연구용 스냅샷. 새 실행·병합·운용 승인이 아니다. 작업 전 [Control Tower #292](https://github.com/jaehojung1879-netizen/Investment/issues/292)와 해당 PR의 최신 HEAD를 확인한다. [철학](RESEARCH-PHILOSOPHY.md) / [지적 여정](INTELLECTUAL-JOURNAL.md) / [Evidence Registry](../../research/next_alpha_program_v1/EVIDENCE-MAP-ko.md). [정리 전 전체 방향·상태 기록](https://github.com/jaehojung1879-netizen/Investment/blob/683a6d86bc0a7b9934f1ce22f4397d24def42e71/docs/research-memory/CURRENT-DIRECTION.md)은 정확한 커밋에 보존되어 있다.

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

- **#416 Active Alpha:** [현재 단면 보고](https://github.com/jaehojung1879-netizen/Investment/blob/683a6d86bc0a7b9934f1ce22f4397d24def42e71/research/active_alpha_portfolio_v1/REPORT-ko.md)의 한국 MULTI_EVIDENCE 29종목, K4 전체 165종목, 미국 100종목, Nasdaq Momentum 30을 보존. 이는 백테스트가 아니다. 미국 시총 상한이 사실상 동일가중을 만들었으며, 교집합·기업 분석의 사후 설명·ETF 고정 배분을 최종 정책으로 간주하지 않는다.
- **Claude:** 서로 다른 정량 후보 경로와 기업별 경제적 분석을 통합하여 실제 종목·비중·반증·교체 정책을 개선한다. 기존 지식을 활용하며 새로운 대규모 팩터 탐색은 하지 않는다.
- **Codex:** [독립 기업 분석 인계](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7514481423)와 기존 자료를 재사용. 후보 중심 미국 재무상태표 누락·가격·회계·기업 논거 검증 및 PIT 역사 자료 적격성 확인. 비공개 상세 자료는 접근 가능한 환경에서만 활용.
- **GPT:** 경제적 투자 논거와 자본배분의 일관성, 증거 수준, 기존 연구와의 연결을 검토한다.
- **하네스 개선 #417:** [별도 파일럿](https://github.com/jaehojung1879-netizen/Investment/pull/417). 기존 투자 연구를 중단하거나 대체하지 않는다. 설치·실행·Hook의 상태와 승인 여부는 해당 PR과 #292를 확인한다.

완료 기준: 양국 실제 기업 후보와 비교 대안, 투자 논거에 맞는 목표 비중·실행 가능 수량·기간·위험·반증 조건, 실제 정보 변화에 따른 매수/유지/축소/교체/재진입 판단, 증거 수준과 핵심 불확실성. 종목 수나 ETF 비중 자체는 완료 기준이 아니다.

## 4. 재개·승인 경계

#415의 실행 결과와 실패 표식을 보존한다. IAR·GAB·GS-B1 및 다른 봉인 연구를 반복 실행하지 않는다. 한국 역사 모집단·재무·공식 총수익의 시점 정합성, 미국 PIT 구성원/회계자료 등 적격성이 먼저다. 기존 KODEX 200 분배금 이중 반영 정정 및 그 영향 범위는 [기준선 감사](../weekly-decision/kodex200-benchmark-audit.md)와 Evidence Registry에서 확인한다.

기존 승인 대기 패킷은 자동 실행하지 않는다. 신규 역사 검증·전향 원장 등록·실제 매매·운용 비중·production·main 병합은 기존 사용자 승인 경계를 유지한다. 종결/차단/미실행 연구의 상태는 원본 및 #292에서 확인한다.

이 문서는 누적 보고서가 아니다. 상태가 바뀌면 해당 항목을 교체하고, 사고의 중요한 변화만 Journal에 추가한다.
