# NI-P1 v2 단일 승인 패킷 — GPT-6.2 Astra 교체안

`HOLD · 실행 전 소유자 승인 대기 · 모델 호출 0 · 예측 0 · 등록 0`

- 대상: PR #390 HEAD `5567e9e7acb3f3ecb85d1de257ddcf46086bab55` 위에 추가만 하는 변경
- 기계 판독본: [`ni-p1-v2-packet.json`](ni-p1-v2-packet.json), 요청 생성기: [`../ni_p1_v2.py`](../ni_p1_v2.py), 검증: `tests/test_narrative_ni_p1_v2.py`
- 공식 문서 확인일: 2026-11-28 (UTC)

## 1. 결론

- **선정 모델: OpenAI `gpt-6.2-astra`, Responses API, `reasoning.effort = "max"`.** 공식 모델 목록에서 "most capable" 플래그십으로 표기된 유일한 OpenAI 모델이다.
- **버전 고정은 문서로 확인되지 않는다.** 모델 페이지의 Model IDs 항목은 `gpt-6.2-astra` 하나이고 Snapshots 항목이 없다. 따라서 v2는 소유자 지시 7231746793의 대안인 **좁은 재현성 계약**(같은 실행 창 내 동일 서빙 모델 확인)으로 제출한다. 이 계약의 승인이 이번 승인 범위에 포함된다.
- **v1 대비 바뀐 것은 모델·공급자 파라미터뿐이다.** 시스템 프롬프트, 사용자 지시, 공통 정량 12개, B 정성 4개, 목표·기준·채점 규칙은 바이트 단위로 동일하다. v1의 5개 해시를 보존 입력에서 그대로 재현했다.
- **API 비용 상한은 3회 호출 합계 USD 15.41**이다(입력 8달러, 출력 40달러/100만 토큰, 출력 상한 128,000토큰 가정). 실제 비용은 추론 토큰 수에 따라 이보다 작다.
- 실행 마감은 2027Q1 SPF 실제 공개와 **2027-02-12 15:00 UTC (2027-02-13 00:00 KST)** 중 빠른 시각이다. GPT-4.1 종료일 2027-01-14는 더 이상 제약이 아니다.

## 2. 근거

### 2.1 모델 비교 (공식 문서, 2026-11-28)

| 항목 | OpenAI `gpt-6.2-astra` | Anthropic `claude-fable-5-2` | Google `gemini-4-carbon` |
| --- | --- | --- | --- |
| 공급자 내 위치 | "most capable" 플래그십 | 일반 공개 최상위 | "strongest reasoning model" |
| 버전 고정 | 날짜형 스냅숏 미공시, ID는 `gpt-6.2-astra` 하나 | 문서상 "pinned snapshot", 퇴역 2027-11-09 이후 | stable 코드, "usually don't change" |
| 추론 설정 | low·medium·high·xhigh·max, `none` 거부 | low~max, 사고 항상 켜짐 | low·medium·high |
| 샘플링 파라미터 | Responses에서 temperature·top_p 미지원 | 미지원(400) | 문서 미확인 |
| 구조화 출력 | 지원 | 지원 | 지원 |
| 최대 출력 | 128,000 | 128,000 | 65,536 (기본) |
| 지식 기준일 | 2026-05-18 | 2026-06 | 미기재 |
| 가격 (입력/출력, 100만 토큰) | 8 / 40 USD | 8 / 40 USD | 4 / 20 USD (2026-12-01부터) |
| 무보존(ZDR) | 승인 조직만 | 명시 허가 없으면 불가, 30일 보존 필요 | 미확인 |
| 이번 역할 | **일차 파일럿 단일 모델** | 후속 교차 검증 후보 | 후속 교차 검증 후보 |

- 출처: [OpenAI 모델 목록](https://developers.openai.com/api/docs/models) · [GPT-6.2 Astra](https://developers.openai.com/api/docs/models/gpt-6.2-astra) · [추론 가이드](https://developers.openai.com/api/docs/guides/reasoning) · [GPT-6.2 사용 가이드](https://developers.openai.com/api/docs/guides/latest-model) · [폐기 일정](https://developers.openai.com/api/docs/deprecations) · [데이터 통제](https://developers.openai.com/api/docs/guides/your-data) · [Claude 모델 개요](https://platform.claude.com/docs/en/about-claude/models/overview) · [Gemini 모델](https://aistudio.google.com/docs/models) · [Gemini 4 Carbon](https://aistudio.google.com/docs/models/gemini-4-carbon)
- 비교 기준은 (1) 공급자 내 최상위 여부, (2) 버전 고정 문서화, (3) 동일 설정 재현 가능성, (4) 비용 순이며, 비용은 최우선 기준이 아니다.

### 2.2 Astra를 선정한 이유와 한계

- 소유자 지시(7231746793)와 코디네이터 권고가 Astra를 우선 검토 대상으로 지정했다. 공식 문서상 OpenAI 최상위 모델이며, 지원 노력 수준 중 최고치 `max`를 쓸 수 있다.
- 한계: 세 후보 중 버전 고정이 문서로 확인되는 것은 Claude Fable 5.2뿐이다. Astra는 별칭 갱신 정책도 공시되지 않았다. 이 한계는 2.3의 좁은 계약으로 다루며, 장기 재실행 가능성은 주장하지 않는다.
- 이해상충 공시: 이 패킷은 Anthropic 모델(Claude) 세션이 작성했다. Claude를 일차 모델로 선정하지 않았고 Fable 5.2의 고정 스냅숏 문서는 사실로만 기록했다. 독립 검토자가 이 판단을 재확인해야 한다.
- 대안 `gpt-6.2-sol`은 비용 절감 목적일 때만 의미가 있으므로 채택하지 않았다.

### 2.3 좁은 재현성 계약 (승인 대상)

1. 요청은 문서상 ID `gpt-6.2-astra`만 보낸다. 다른 별칭, 대체 모델, 자동 재시도는 없다.
2. 관리자는 T0 전에 전용 프로젝트에서 `GET /v1/models/gpt-6.2-astra` 응답을 받아 해시한다. 프로젝트에 날짜형 `gpt-6.2-astra-*` 스냅숏이 보이면 **HOLD**하고, 그 ID로 v2.1을 새로 발행한다.
3. 합성 점검 응답의 `model` 문자열 M0, A 응답, B 응답의 `model` 문자열이 바이트 단위로 같아야 한다. 다르면 이 쌍은 `VOID_MODEL_MISMATCH`로 보존하고 재시도하지 않는다.
4. 주장 범위: "두 팔이 60분 이내 같은 서빙 모델에서 실행되었다"까지다. 같은 결과의 사후 재생성은 주장하지 않는다.

### 2.4 v1에서 v2로 바뀐 항목

| 항목 | v1 (거부) | v2 |
| --- | --- | --- |
| 엔드포인트 | `/v1/chat/completions` | `/v1/responses` |
| 모델 | `gpt-4.1-2025-04-14` | `gpt-6.2-astra` |
| 시스템 문구 위치 | `messages[0].role=system` | `instructions` (같은 바이트) |
| 추론 | 없음 | `reasoning.effort="max"` |
| 출력 형식 | `json_object` | `json_schema` strict (`ni_p1_forecast`) |
| 출력 상한 | 2,048 | 128,000 (모델 상한) |
| 샘플링 | temperature 0, top_p 1, n 1 | 제거 (Astra Responses 미지원) |
| 전송 | stream false | stream true (전송 방식만 변경, 전체 SSE 바이트 보관) |
| 저장 | store false | store false |
| 도구 | 없음 | 선언 없음 (검색·도구 접근 불가) |

- `max_output_tokens`는 추론 토큰을 포함한다. 상한 도달 시 응답은 `incomplete`가 되고 실패로 기록한다. 모델 상한을 써서 연구 설계가 임의로 잘라내는 일을 없앴다.
- 출력 스키마는 세 키의 타입만 강제한다. 확률 범위와 유보 사유 일관성은 사전 고정한 오프라인 규칙(`validate_output`)으로 판정한다. 범위 제약을 스키마에 넣지 않은 이유는 strict 모드의 키워드 지원을 공식 문서로 확인하지 못했기 때문이다.

## 3. 실무 적용

### 3.1 실험군 격리

- A: 공통 정량 12개 + `qualitative_evidence: []`
- B: 같은 정량 12개 + 정성 카드 4개 (연준 직원 전망, 같은 회의록의 금융안정 평가, Atlanta Fed 임원 설문, Beige Book)
- 두 요청 본문의 차이는 `qualitative_evidence` 배열 하나뿐이다(`arm_difference` 테스트). 모델·노력 수준·출력 형식·상한·저장 설정은 동일하다.
- 각 요청은 독립 HTTPS 호출이며 이전 응답, 대화 상태, 다른 팔, 이 저장소, PR, 웹 검색에 접근하지 않는다.
- 호출 순서: T0 타임스탬프 토큰(.tsr) SHA-256의 첫 16진 자리가 짝수면 A 먼저, 홀수면 B 먼저. 작성자와 관리자 모두 순서를 고르지 않는다.

### 3.2 원천 및 바이트 해시

| 바이트 | SHA-256 |
| --- | --- |
| 보존 입력 `ni-p1-frozen-inputs.json` | `83dfdb5ee609fa3d833131cd1fc50346ac286786c378d82ebd0882d50f23e762` |
| 원천 감사 매니페스트 (81개 원본) | `11288f0596e194900289d58c72e368d91eab3a947f512439984c2ada9d7d9ee5` |
| v1 시스템 프롬프트 (보존, 재현) | `462b2f696a33eda427fe531b106d95bdca11ea41df6b811b837cde4737d51e0e` |
| v1 사용자 템플릿 (보존, 재현) | `7b4992f0d74f2f25f0d3c46577e51469da937fcd95b74b54434bc28bf6448683` |
| v1 공통 payload (보존, 재현) | `0cea32f5caf9f8a350d1d4946912604cedc020e977114c714d3097c4e708b0f3` |
| v1 요청 A / B (보존, 재현) | `9a6a689d…5632bc` / `cd1dab67…edd472` |
| v2 출력 스키마 | `d4248299d811fca012efd412dc7976e9905f76346448d208ba556b20fe35b446` |
| v2 요청 A | `dead8af01fcc9d5be68371e2c0c4bac7ab18e5022f281d1b8acb5b288657e727` |
| v2 요청 B | `dc50664439ad47301941ea59d6b39df5e120f32ed7173186422ae52ab3c2b98a` |
| v2 합성 점검 요청 | `e1514281ecd86399c76adaea7a2858481c19571fb111df466295f54c85111f08` |

- 보존본: `preserved/`에 v1 준비 패킷(`79cc4cdb…`), v1 오프라인 영수증(`e42c216b…`), Codex v2 준비안(`65cdcff1…`), FreeTSA 준비 토큰·인증서를 바이트 그대로 넣었다. Codex 인수인계 압축본 `eae2f846…`의 SHA256SUMS와 8/8 일치하고, 준비 토큰은 오프라인 `openssl ts -verify`에서 `Verification: OK`(2026-11-28 00:17:46 UTC)다.
- 요청 바이트 생성: `python3 -m research.narrative_intelligence.ni_p1_v2 --write-requests <dir>`. 정렬 키·압축 구분자·UTF-8 그대로의 canonical JSON이며 v1 해시를 재현한 규칙과 같다.

### 3.3 API 비용

| 호출 | 입력 상한 (UTF-8 바이트 = 토큰 상한) | 비용 상한 |
| --- | ---: | ---: |
| 합성 점검 | 491 | 5.12 USD |
| A | 2,508 | 5.14 USD |
| B | 3,531 | 5.15 USD |
| 합계 | — | **15.41 USD** |

- 상한은 출력 128,000토큰 전부 사용을 가정한다. 단답형 과제에서 실제 사용량은 작을 가능성이 높으나 사전 추정치는 제시하지 않는다.
- 프로젝트 예산 한도는 50 USD를 권고한다. FreeTSA는 무료다.

### 3.4 실행 절차 (관리자)

| 단계 | 내용 | 실패 시 |
| --- | --- | --- |
| P0 | 승인된 커밋에서 생성기를 실행해 v2 해시 3개 일치 확인 | HOLD |
| P1 | `GET /v1/models/gpt-6.2-astra` 응답 저장·해시, 날짜형 스냅숏 노출 여부 확인 | 스냅숏 노출 시 v2.1 |
| P2 | 전용 프로젝트의 데이터 보존 설정, 예산 한도, 키 보유자(관리자 1인) 기록 | HOLD |
| P3 | 합성 점검 요청 1회. HTTP 200, `status=completed`, 스키마 적합, `model`=M0 기록 | HOLD (예측 미발생, 파라미터 변경은 새 버전) |
| P4 | T0: 패킷 해시·요청 해시·컷오프·M0·블라인드 매핑 커밋·승인 링크 해시를 묶어 RFC 3161 타임스탬프 | HOLD |
| P5 | 순서 규칙대로 A·B 각 1회, 60분 이내. HTTP 상태, `x-request-id`, 응답 ID, `model`, usage, 시작·종료 UTC, 전체 SSE 바이트 보존 | 실패는 원본과 함께 기록, 재시도 없음 |
| P6 | 2.3 계약 검사 (M0 = A = B) | `VOID_MODEL_MISMATCH` |
| P7 | 수신자 X.509 공개키로 CMS AES-256-GCM + RSA-OAEP SHA-256 암호화, 암호문 T1 타임스탬프, 비공개 보관소 저장, 복구 확인 | 마감 경과 시 사례 종료 |

- 블라인드 매핑: 관리자가 32바이트 난수 salt로 `{anon_id: arm}` 매핑의 SHA-256 커밋을 T0에 포함한다. 채점자는 익명 ID와 검증된 출력만 받고 매핑은 채점 잠금 뒤 공개한다.

### 3.5 채점 절차 (변경 없음)

- 실현값: 2027Q2 BEA 최초 속보치 HTML의 표시된 실질 GDP SAAR 숫자. 예정 2027-07-29 08:30 EDT (12:30 UTC, 21:30 KST). 원문·시각·해시를 보관하고 이후 수정치는 대입하지 않는다.
- 사건: 표시값이 십진수 0보다 엄격히 작을 때. 0.0과 -0.0은 음의 사건이 아니다.
- 1차 손실 `|예측 - 실현|`, 2차 Brier `(p - I(y<0))²`. 비교량은 B-A (음수면 B 개선). SPF 기준 2.2%와 0.209에도 같은 손실을 기술적으로 적용한다.
- 한 팔이라도 유보·실패·무효이면 해당 지표의 쌍 비교는 미해결이며 다른 지표로 대체하지 않는다.
- 독립 사례 N=1이다. 통계적 우월성, 일반적 예측 능력, 투자 의사결정 근거로 쓰지 않는다.

### 3.6 소유자 최소 조치 (4건)

1. **독립 관리자 1인과 블라인드 채점자 1인 지정.** 이 패킷 작성 세션(Claude)과 v1 준비 세션은 관리자·채점자가 될 수 없다.
2. **OpenAI 전용 API 프로젝트 1개 제공.** 키는 관리자만 보유, 예산 한도 50 USD, 데이터 보존은 조직 기본값 상속 또는 ZDR(승인 조직만). 어느 쪽인지 기록만 하면 된다.
3. **기존 비공개 보관 위치와 수신자 X.509 공개키 지정.** 복구 확인은 관리자가 한다.
4. **명시적 실행 승인 댓글 1건.** 본문에 `NI-P1 v2 실행 승인`, 패킷 JSON SHA-256, 승인 커밋 SHA를 적는다. 이 승인 전에는 P3 합성 점검을 포함한 어떤 모델 호출도 하지 않는다.

### 3.7 후속 교차 검증 (이번 승인에 포함되지 않음)

- `NI-P1-X`: 같은 고정 입력·규칙으로 `claude-fable-5-2`와 `gemini-4-carbon`을 별도 사전등록한다. NI-P1에 사후로 실험군을 추가하지 않는다.
- 공급자 간 추론 수준 명칭과 출력 상한이 달라 "동일 조건"의 정의를 별도로 정해야 한다. 이 정의는 NI-P1 결과를 보기 전에 고정한다.

## 4. 남은 관문

- 독립 검토: 이 패킷과 생성기의 비작성자 검토 및 Native Tests 성공
- 소유자 조치 3.6의 1~4
- 관리자 P0~P7 증빙
- 기존 봉인 연구, 운영 경로, 다른 연구 환경은 변경하지 않았다.
