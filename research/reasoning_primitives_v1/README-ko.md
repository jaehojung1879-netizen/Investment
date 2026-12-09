# Investment · 최소 경제 추론 원장 (v2 갱신)

2026-11-29 · `AUTHOR_VALIDATION_ONLY` · 아래 v1 본문은 그대로 보존한다.

## v2에서 바뀐 것

| 산출물 | 내용 |
|---|---|
| [`ledger-v2.json`](ledger-v2.json) | 26카드(v1 감사 15 + 근거 확인 신규 11). 유형 A–I, 입력·출력 변수의 단위·실체 수준·주기, 지평(일), 성립/불성립 조건, 관측 효과(미확인은 null), 원천·계보·자료 계보, 반대 증거, 의존·차단 관계, 허용/금지 추론, 감사 이력 |
| [`reasoning.py`](reasoning.py) | 결정론적 탐색·연결 검사·제약 차단·계보 중복 제거·항등식/시나리오 계산·UNKNOWN/HOLD·판단 추적. 종합 점수·가중치·확률 곱셈 없음 |
| [`AUDIT-ko.md`](AUDIT-ko.md) | 카드별 원 보고서 대조, 정정 6건, 조사·미조사 자료 목록, 기존 연구 A–I 재분류 |
| [`SEMICONDUCTOR-ELIGIBILITY-ko.md`](SEMICONDUCTOR-ELIGIBILITY-ko.md) | 반도체 7개 연결의 원천 적격성, ECOS 분해 재현, 합성 시연 |
| [`LITERATURE-ko.md`](LITERATURE-ko.md) | 투자자 원문·논문 접근 수준, 미검증 메커니즘, 생존편향·반대 증거, 우선순위 |
| [`PROTOCOL-ABC-ko.md`](PROTOCOL-ABC-ko.md) | A/B/C 비교 설계(미등록), 실제 예측 개시 최소 승인 조건 |

## 사용법

```bash
python -m pytest -q tests/test_reasoning_primitives_v1.py
```

```bash
git fetch origin claude/cool-einstein-dx3ref
```

```bash
python -m research.reasoning_primitives_v1.semiconductor_source_only
```

```python
from research.reasoning_primitives_v1 import reasoning as R
L = R.Ledger.load()
R.plan(L, {"target": "firm.operating_income", "givens": ["semis.export_value_kr"], "market": "KR", "industry": "semiconductor"})["status"]  # 'HOLD'
```

판정 의미: `COMPUTABLE_EXACT`(항등식, 입력 전부 주어짐) · `COMPUTABLE_SCENARIO`(명시 가정 필요) · `HYPOTHESIS_ONLY`(후보 관계 포함, 수치 전이 금지) · `HOLD`(제약 차단 또는 원천 차단) · `UNKNOWN`(도달 카드 없음). 계산 가능성은 논리적 판정일 뿐이다. `sourceAdmission`은 항상 `UNVERIFIED`이며(원장은 원천을 적격화하지 않음), `knownGivenSourceGaps`는 알려진 원천 공백이 있는 입력을 나열한다. 시장·산업·universe가 지정되지 않으면 카드 적용을 인정하지 않는다(`scope_check`).

현재 운영에 쓸 수 있는 새 알파는 0개다. 실제 전망 생성·등록, 시장수익률 결합, 봉인 연구 재실행은 하지 않았다.

---

# Investment · 최소 경제 추론 원장 v1

2026-11-29 · AUTHOR_SYNTHESIS_ONLY · 신규 원장, 기존 연구 결과 재계산 없음.

## 목적
기업/산업/경제의 작은 관계를 검증하고 합성하여 미래 실적과 가격 기대의 차이를 연구한다. 개별 실적 예측력, 가격 증분, 거래비용 후 위험조정 ETF 성과는 서로 다른 관문이다. 버핏·막스 철학은 가설의 동기이지 증거가 아니다. 6–12개월 투자 목표와 3–5년 이상 기업가치 분석은 분리한다.

## 실제 초기 데이터
`registry.json`에는 15개 카드가 있다. main의 공식 증거 원장 및 원 보고서를 읽고 #390/#391 미병합 결과는 정확한 HEAD에 고정하여 작성자 검증 상태로만 인용했다. 공개된 기존 요약 및 선행연구 출판사 설명을 읽은 것이며 원본 재실행·비작성자 감사가 아니다. 기존 Evidence Registry 판정, 정정·격리·승인·봉인은 우선한다. 현재 운영에 쓸 수 있는 새 알파는 0개.

| 사용 등급 | 허용 범위 |
|---|---|
| CONTEXT_ONLY | 측정·서술·외부 연구 배경. 새로운 미래 수치의 보정계수 아님 |
| CANDIDATE_ONLY | 별도 연구 설계 및 원천 적격성 확인. 예측·실행 승인 아님 |
| CONSTRAINT_ONLY | 부정/정지/격리 근거. 긍정적 추론 경로를 차단 |

카드는 입력→출력·범위·지평·측정·조건·한계·금지·다음 시험·원천·lineage를 보유한다. causalVerified/liveAuthorized 모두 false. 동일 lineage의 카드를 독립 증거로 합산하거나 상관계수·서술 효과를 전이계수로 쓰지 않는다. #391은 공개 역사 기술 분석 및 작성자 자체 검증; #354 US ANNOUNCE 격리와 Holm 가족 오염을 그대로 유지. #355 US 시총/분할·업종 한계 유지. 기존 분류가 업데이트되면 원장 재판독 후 별도 버전으로 수정한다.

## 합성 방법
1. 기업의 실제 단위/목표/시점을 정한다. 회계 항등식과 경험적 가설을 분리한다.
2. 입력과 출력, 방향, 단위, 시차, 조건, 예외가 모두 맞는 후보 카드만 찾는다. 증거가 불충분하면 UNKNOWN/HOLD. 실패 카드는 제약으로 사용한다.
3. 공통 데이터/사건/연구 계보를 묶고 종속성을 표현한다. 같은 원인에서 나온 신호를 두 번 세지 않는다. 경쟁 설명 및 반례를 병기한다.
4. 정량적 전이계수 또는 조건부 분포가 검증되지 않았으면 AI가 만들어내거나 독립 확률을 곱하지 않는다. 회계 항등식으로 계산 가능한 부분과 가정 기반 시나리오를 분리한다.
5. 미래 실적 예측 정확성(단순 계절·현재 정보 기준), 시장 기대 대비 증분, 비용 후 ETF 경제성을 단계별 검증한다. 동일 역사 재실행 금지. 새 연구/실제 예측 등록은 소유자의 별도 승인 및 #292 작업권 필요.

## 작업 분리
기존 #390/#391/#392 narrative(기대/AI 통제 실험)와 #382/#386/#393 ops는 수정하지 않는다. 이 원장은 상위 공통 연구 계층이며 #390 결과도 소비하지만 그 병합을 전제로 하지 않는다. #392 API 정식 실험 준비는 보존; 별도 활성화 없음. 새 환경 하나에서 원장 검증 → 기존 결과 재분류 → 소규모 실제 사례의 source-only 적격성 → 승인 요청 순으로 진행한다. 외부 문헌의 대규모 수집, 새 실행 엔진, 스케줄러는 우선순위 아님.

`synthetic_case.md`는 실제 투자 대상이나 예측 없이 합성 논리를 설명한다. 정량 결합이 불가능한 상태를 명시하는 것이 이 단계의 성공이다.
