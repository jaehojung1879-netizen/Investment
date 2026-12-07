# 독립 검토 요청 v2 — Codex 감사(리뷰 6205133085) 반영분

- **이 문서를 커밋한 커밋이 새 검토 대상 커밋(reviewedCommit)이다.** 정확한 SHA는 PR #400의 head에서 확인한다.
- v1 요청서(`final-review-request-v1.md`, 검토 커밋 `f536bd22`)는 리뷰받은 기록이므로 수정하지 않았다.
- 이 문서는 v1 이후 바뀐 부분만 다룬다. 바뀌지 않은 내용(명령, 잠금 태그, 입력 다이제스트, 보존 경로, 신원 확인 절차)은 v1 2·4·7절이 그대로 유효하다.
- 작성: 구현 에이전트(Claude). `AUTHOR_VALIDATION_ONLY`이며 독립 승인이 아니다.
- 새로운 역사적 수익률·회귀·NAV 계산: 0건. 승인 파일·결과 파일·잠금 태그: 없음.

## 1. 리뷰 판정과 대응

| 연구 | 리뷰 판정 (f536bd22) | 대응 | 새 사양 SHA-256 |
|---|---|---|---|
| E1 | REVISE_MINIMAL | R11–R13 | `40092a6d639204a6729ddb30f9429134cd9007f762fd8e107d52b09811a4d682` |
| E1B | REVISE_MINIMAL | R11–R13 | `d4e2a45c46aac4a20b5961d69323878ab73cec96fc3fdbc7d30237d3e521f6d4` |
| E2 | REVISE_MINIMAL | R11–R13, K4 | `c3f120ca999d410e839ce2bc91823a60b8d4e512fd487345422ab4401e52b018` |
| E4 | RIGHTS_BLOCKED | 사양 변경 없음. 공통 게이트 수정(R13)과 사전점검 수정만 코드로 반영. AQR 권한 확인 전까지 HOLD 유지 | `a200cb752e2a5734dbfeae805e3afbed62691842a3563a381a2a5d00e9a5545e` (변경 없음) |

### 필수 수정별 조치

| 리뷰 지적 | 확인 결과 | 조치 | 회귀 테스트 |
|---|---|---|---|
| VR 분자가 Lo–MacKinlay의 편의 보정 VR이 아님 | 맞음: 창 평균 중심의 중첩 창 표본분산 비율 | 보정한 추정량은 그대로 두고 이름을 명시. `horizon_stats.VR_ESTIMATOR`를 사양 `statistics.tests.VR.estimator`와 결과 `multiplicity.varianceRatioEstimator`에 넣음(R11). 이 짝의 크기는 기존 합성 보정이 측정한 값임(759/H120 2.4%, 리뷰가 147/147 재현). 원 논문 방식의 6.1%는 리뷰 측정치로만 인용 | E2 합성 결과에 추정량 문자열 존재 |
| E2가 등록 지평 밖 H84에서 p·CI를 냄 | 맞음: `analyse`가 전역 지평을 순회함 | 부트스트랩·순열·z2를 사양 지평과 추론 표본에서만 실행. 그 밖의 행에는 `inference: NOT_REPORTED_HORIZON_NOT_REGISTERED` 표시(R12) | E2 합성: H84 행이 4창 이상이어도 추론 필드 없음 |
| ERA/RECENT에 `meanTest.p` 노출 | 맞음 | 등록되지 않은 표본은 평균·NW SE만 내고 p는 `None`(R12) | 같은 테스트 |
| 비유한 p 정규화 | 개선 사항 | Holm·BY가 `None`과 비유한 p를 모두 1로 처리(R12) | `test_holm_and_by_treat_non_finite_p_as_one` |
| 잠금 후 저장 단계가 실패 경계 밖에 있음 | 맞음: 디렉터리 생성·직렬화·임시 쓰기·`os.replace`가 `try` 밖에 있었음 | 잠금 이후 전 과정을 하나의 실패 경계로 묶음. 실패 기록조차 쓸 수 없으면 원격 잠금만으로 소진으로 판정. 태그 삭제·재실행 없음(R13) | `test_failure_after_lock_covers_the_result_write`: `os.replace` 실패 → `FAILED_AFTER_LOCK` 기록, 이후 실행은 `RESULT_ALREADY_EXISTS`로 거부되고, 그 파일이 없어도 `STUDY_ALREADY_LOCKED`로 거부됨 |
| E2 RF 설명 정정 | 맞음: French RF는 2024-05까지 Ibbotson, 2024-06부터 ICE BofA 1개월 T-bill(French 페이지 원문 확인). d의 δ 1차 도함수는 1/(1+R_leg) − 1/(1+R_mkt)로 일반적으로 0이 아님 | 사양 `returnBasis`에 bill 출처를 적고, 정확한 지표(단순 차이, Sharpe·CAPM·IR)와 근사인 지표(d, MEAN·VR 검정, CAGR 차이, 열위 구간, 수준)를 구분함. FX 동등성은 근사 범위 안에서만 성립한다고 명시(K4). `sources/jkp-return-basis-evidence.json`에는 원 기록을 유지하고 정정 항목을 추가 | — |
| E4 사전점검이 AQR 월수익률을 복리 집계함 | 맞음: `calendar_years`가 메모리에서 연도별 복리 계산 | 사전점검은 `aqr_monthly.complete_years`로 월 키만 셈 | `test_e4_preflight_reads_calendar_keys_only`: `calendar_years` 호출 시 실패 |

**E4 사전점검의 범위 위반은 작성자도 저질렀다.** 이 작업 세션은 2026-12-05에 같은 E4 사전점검을 실제 AQR 파일로 적어도 세 번 실행했다. 출력에는 연도와 상태만 있었고, 복리 수치는 메모리에서만 계산되었으며 표시·저장·게시되지 않았다. 사전점검 문서의 "수익률 미산출"이라는 설명은 E4에 대해서는 사실이 아니었다. 수정 후 E4 사전점검을 다시 돌렸고 OK였다(키만 사용).

## 2. 재검산

- 새 연구 테스트: 59건 통과(openpyxl 차단 상태).
- `ruff check .`: 통과.
- 구조 사전점검: 2026-12-05 재수집 바이트(고정 다이제스트와 동일)로 E1·E1B·E2·E4 모두 OK. E4는 이제 키만 사용한다.
- 네 연구의 합성 실행: 정상 종료, `SYNTHETIC_FIXTURE_NOT_EVIDENCE`.

## 3. 새 승인 대상 SHA-256 (코드)

| 파일 | SHA-256 | 변경 |
|---|---|---|
| `exec_gate.py` | `ba84da4c25cb35f443ed53a3ea416c4ee4ab8636ca3700ace9409126e0bdf992` | R13 |
| `run_e1_horizon.py` | `2f2a3a80f005aa6763bc28fe8c048beea6ef6593b97d26d00da10a78433f2dfc` | R12 |
| `horizon_stats.py` | `2094a1d2111f361f8ef5aea0e3938d390ac74f7465d37e4e3dafe97ff71a6b5a` | R11, R12 |
| `aqr_monthly.py` | `ee38e8436545af23d2e3dc18c1523f1aa6931f4999d03d540a3a08a9fae639b5` | `complete_years` 추가 |
| `french_monthly.py` | `b875f209147d77b5152f5ff134da567ff6d74b1af9ae321e4bf93cd87ef5c36b` | 없음 |
| `economics.py` | `8306d49e74a1b5f3c6dbfc111b29edd802949039cfa53071a4de2c20117c0a89` | 없음 |
| `run_e2_jkp.py` | `4d3e277556f177584f0a15fa84b6cde69a1a3d480bd6fb7364f6e7406a593672` | 없음 |
| `jkp_monthly.py` | `84c451f6c683eb37f03dfa240847c12f482b3f9cf0c5926e30e1bd2a39cf60a9` | 없음 |
| `run_e4_buffett.py` | `a89959eea89dc289f2930e7359a233fec699f8786db141793c231a50f2926063` | 없음 |

연구별 코드 묶음은 v1과 같다. 승인 패킷(`approval/approval-packet-{e1-v2,e1b-v1,e2-v1,e4-v2}.json`)은 새 해시로 다시 생성했다.

## 4. 재검토 요청 범위

1. R11–R13과 K4가 리뷰의 필수 수정을 충족하는가.
2. 수정 과정에서 등록 가족(E1 14/42/280, E1B 13/39/260, E2 14/42/224)이나 등록 표본·지평이 바뀌지 않았는가(`test_registered_family_sizes_match_preregistration`).
3. E4는 권한 문제로 HOLD를 유지하는 것이 맞는가.

재검토 기록에는 다음 세 가지를 포함한다.
- 새 검토 대상 커밋 SHA
- 연구별 판정과 새 사양 SHA-256
- 검토자 신원
