# 한정 독립 검토 요청 v3 — 감사 6205133085 필수 수정의 확인과 E4 보류 표식

- **이 문서를 커밋한 커밋이 새 검토 대상 커밋(reviewedCommit)이다.** 정확한 SHA는 이 변경을 담은 PR의 head에서 확인한다.
- 이전 요청서 v1·v2는 검토받은 기록이므로 수정하지 않았다. 바뀌지 않은 내용(명령, 잠금 태그, 신원 확인 절차, 소유자 PC 보존 명령)은 v1 2·4·7절이 유효하다.
- `AUTHOR_VALIDATION_ONLY`. 독립 승인이 아니다. 승인 파일·결과 파일·잠금 태그 없음. 새 역사적 수익률·회귀·NAV 계산 0건.
- 새 연구·새 인프라·사양 변경 없음.

## 1. 이번 변경이 한 일

| 구분 | 내용 |
|---|---|
| 필수 수정 R11(분산비 추정량 명시)·R12(미등록 추론 제거)·R13(잠금 후 저장 실패 경계)·K4(E2 RF 설명)·E4 사전점검 키 전용 | 직전 커밋 `b582e9a`에서 반영됨. 이번에 코드를 다시 읽어 각 항목을 독립 확인(3절) |
| E4 `RIGHTS_BLOCKED` 보류 표식 | 승인 패킷 생성기(`build_prereg_v2.py`)에 `executionHold` 추가. E4 패킷에만 존재. 사양·코드 해시는 바뀌지 않음 |
| 원천별 보존 경로 | 모든 패킷에 `preservation` 추가(입력 파일별 권리 분류와 보존 경로, 원본 공개 Git 커밋 없음) |
| 회귀 테스트 2건 | 보류 표식, 보존 경로·원본 미커밋 |

변경 파일: `code/build_prereg_v2.py`, 승인 패킷 4개, `tests/test_global_alpha_buffett_v1.py`, 이 문서. 사양 4개와 실행 코드 9종은 바이트 동일.

## 2. 해시

### 2.1 사양 (변경 없음, 감사가 본 값과 `b582e9a`의 값이 같다)
| 연구 | SHA-256 |
|---|---|
| E1 `prereg/horizon-structure-v2.json` | `40092a6d639204a6729ddb30f9429134cd9007f762fd8e107d52b09811a4d682` |
| E1B `prereg/horizon-structure-largecap-v1.json` | `d4e2a45c46aac4a20b5961d69323878ab73cec96fc3fdbc7d30237d3e521f6d4` |
| E2 `prereg/korea-jkp-horizon-v1.json` | `c3f120ca999d410e839ce2bc91823a60b8d4e512fd487345422ab4401e52b018` |
| E4 `prereg/buffett-annual-v2.json` | `a200cb752e2a5734dbfeae805e3afbed62691842a3563a381a2a5d00e9a5545e` (감사가 본 값과 동일) |

### 2.2 코드 (변경 없음)
| 파일 | SHA-256 |
|---|---|
| `exec_gate.py` | `ba84da4c25cb35f443ed53a3ea416c4ee4ab8636ca3700ace9409126e0bdf992` |
| `run_e1_horizon.py` | `2f2a3a80f005aa6763bc28fe8c048beea6ef6593b97d26d00da10a78433f2dfc` |
| `horizon_stats.py` | `2094a1d2111f361f8ef5aea0e3938d390ac74f7465d37e4e3dafe97ff71a6b5a` |
| `aqr_monthly.py` | `ee38e8436545af23d2e3dc18c1523f1aa6931f4999d03d540a3a08a9fae639b5` |
| `french_monthly.py` | `b875f209147d77b5152f5ff134da567ff6d74b1af9ae321e4bf93cd87ef5c36b` |
| `economics.py` | `8306d49e74a1b5f3c6dbfc111b29edd802949039cfa53071a4de2c20117c0a89` |
| `run_e2_jkp.py` | `4d3e277556f177584f0a15fa84b6cde69a1a3d480bd6fb7364f6e7406a593672` |
| `jkp_monthly.py` | `84c451f6c683eb37f03dfa240847c12f482b3f9cf0c5926e30e1bd2a39cf60a9` |
| `run_e4_buffett.py` | `a89959eea89dc289f2930e7359a233fec699f8786db141793c231a50f2926063` |

### 2.3 실행 승인 패킷 (이번에 `executionHold`·`preservation` 추가로 재생성)
| 패킷 | SHA-256 | 상태 |
|---|---|---|
| `approval-packet-e1-v2.json` | `3534430d70dddb0610e08dc7efe09803544adfc9304c4453e8262285b34e7132` | 승인 대기(독립 검토 후) |
| `approval-packet-e1b-v1.json` | `3ec21fcb69b95886b6ab4f58e2b12899081b41167e712a012804f12440bfa992` | 승인 대기 |
| `approval-packet-e2-v1.json` | `d09ed7fc9017a3e1e1ed9189aba884e2675326a58663955a0b16158e5a8ff035` | 승인 대기 |
| `approval-packet-e4-v2.json` | `46bef67634165f51a0d1865209ad3ce46c0f13e60ea8bae09aca7736adf1f1ac` | **`RIGHTS_BLOCKED` 보류, 승인 불가** |

패킷은 승인이 아니다. 모든 패킷의 `historical_execution_authorized`는 `false`이고 승인 파일은 없다.

## 3. 필수 수정의 독립 확인 (코드를 직접 읽음)

| 항목 | 확인 |
|---|---|
| R11 VR 추정량 | `horizon_stats.VR_ESTIMATOR`가 창 평균 중심 표본분산 비율이며 Lo–MacKinlay 편의 보정이 아님을 명시. 사양 `statistics.tests.VR.estimator`와 결과 `multiplicity.varianceRatioEstimator`에 동일 문자열. 보정한 추정량은 바뀌지 않음 |
| R12 미등록 추론 | `analyse`가 `registered_h`와 `infer`가 모두 참일 때만 부트스트랩·순열·z2를 실행. 미등록 표본의 `meanTest.p`는 `None`. 등록 지평 밖 행은 `NOT_REPORTED_HORIZON_NOT_REGISTERED`. Holm·BY는 `None`과 비유한 p를 1로 처리 |
| R13 잠금 후 저장 | 디렉터리 생성·계산·직렬화·임시 쓰기·`os.replace`가 모두 한 `try` 안. 실패 기록을 쓸 수 없어도 예외를 삼키지 않고 재전파, 원격 잠금이 소진을 판정. 태그 삭제·재실행 경로 없음 |
| K4 E2 RF | 사양 `returnBasis`가 French RF를 Ibbotson(~2024-05), ICE BofA 1개월 T-bill(2024-06~)로 기술. δ는 단순 차이·Sharpe·CAPM·IR에서는 소거되고, `d = ln(1+R_leg) − ln(1+R_mkt)`에서는 1차 도함수 `1/(1+R_leg) − 1/(1+R_mkt)`가 일반적으로 0이 아니라고 명시. d·MEAN·VR·CAGR 차이·열위 구간은 근사로 분류. δ는 무료 입력으로 측정 불가라고 명시 |
| E4 사전점검 | `aqr_monthly.complete_years`가 월 키만 계산. 회귀 테스트가 `calendar_years` 호출 시 실패하도록 고정 |

## 4. 테스트와 합성 실행

고정 환경(Python 3.13.18, numpy 2.3.1, scipy 1.16.0, pandas 2.3.0, openpyxl 차단)에서 실행.

| 항목 | 결과 |
|---|---|
| `tests/test_global_alpha_buffett_v1.py` | **61 passed** (이전 59 + 신규 2) |
| `ruff check .` | All checks passed |
| 합성 실행 E1·E2·E4 | 정상 종료, `SYNTHETIC_FIXTURE_NOT_EVIDENCE` |
| E2 구조 사전점검(2026-12-06 재수집 바이트: French Factors, JKP 2종, 방향 근거 1종) | OK (구조만, 수익률 미산출) |

최신 CI 결과는 이 문서를 담은 커밋의 `Tests` 작업을 PR 본문 댓글에 기록한다(이 파일에 쓰면 검토 대상 커밋이 바뀌기 때문).

## 5. E4 독립 보류

- 판정 출처: 감사 6205133085 `RIGHTS_BLOCKED`. AQR 약관은 정보의 복제·배포·게시에 사전 서면 동의를 요구하고, 파생 회귀 통계(M3/M4, M4 FULL은 주 검정)의 공개를 포괄하는 허가가 없다.
- 패킷의 `executionHold`: `status RIGHTS_BLOCKED`, `independentOf [E1, E1B, E2]`, 해제 조건(AQR 서면 동의, 또는 M3/M4를 뺀 새 E4 사양과 별도 독립 검토).
- `aqrDerivedStatisticsAccepted`는 소유자의 수락이지 AQR의 허가가 아니므로 보류를 해제하지 못한다.
- 보류는 게이트 코드로 강제하지 않는다(게이트 해시가 모든 연구 패킷에 들어가 있어 변경하면 E1·E1B·E2의 재검토가 필요하기 때문). 절차로 강제한다: 독립 검토 기록이 E4 사양을 승인하지 않았으므로 E4의 승인 파일을 커밋할 수 없고, 현재 `authorization-e4.json`은 없다(테스트로 고정).
- E1·E1B·E2는 E4와 독립이며 E4 때문에 지연되지 않는다.
- 이 점검에서도 AQR 파일의 본문은 내려받지 않았고 헤더(크기 2,507,412바이트, Last-Modified 2026-11-27)만 확인했다.

## 6. 원천 빈티지와 보존

2026-12-06(UTC)에 French 3종(Research Data Factors, Momentum, 5 Factors 2x3)과 JKP 3종을 다시 내려받아 고정 다이제스트와 비교했다.

| 원천 | 결과 | 서버 Last-Modified |
|---|---|---|
| French Research Data Factors / Momentum / 5 Factors 2x3 | 다이제스트 3/3 동일 | 2026-10-27 |
| JKP `[kor]_[all_factors]`(포트폴리오), `[kor]_[mkt]`, 방향 근거 파일 | 다이제스트 3/3 동일 | 2026-08-04 |
| AQR BAB | 본문 미수신, 크기 동일 | 2026-11-27 |

French의 나머지 12종(E1·E1B 포트폴리오 파일), AQR QMJ는 이번에 다시 받지 않았고 v2의 09:52 UTC 재수집 결과가 마지막 확인이다.

보존 경로는 권리에 맞춰 고정한다.

| 원천 | 권리 | 공개 저장소 | 보존 경로 |
|---|---|---|---|
| French | 라이선스 표기 없음 | 원본 커밋 불가 | 소유자 개인 보관 |
| JKP | CC BY-NC 4.0 | 원본 커밋 없음(소유자가 비영리·출처 표시를 확인하기 전에는 불가) | 소유자 개인 보관 |
| AQR | 약관상 재배포 금지 | 불가 | 개인 이용 사본만, E4 보류 |

- 이 환경의 사본은 임시다. French는 다음 월간 갱신 때 고정 바이트가 사라질 수 있다. v1 7절의 보존 명령을 소유자 PC에서 갱신 전에 실행해야 한다. 이 환경은 소유자 PC의 보관 상태를 확인할 수 없다.
- 패킷의 `preservation`은 이 표를 입력 파일별로 담았고, 테스트가 입력 집합과 다이제스트의 일치, 원본 비커밋, 추적 파일에 `.zip`·`.xlsx`가 없음을 확인한다.
- 다이제스트가 어긋나면 다이제스트를 고치지 않고 새 사양 버전을 만든다(기존 규칙 유지).

## 7. 재검토 요청 범위 (한정)

1. R11–R13, K4, E4 사전점검이 감사의 필수 수정을 충족하는가(3절).
2. E4 보류 표식과 보존 경로가 감사의 권리 지적에 부합하는가(5·6절).
3. 사양 4개와 실행 코드 9종이 바이트 동일한가(2절).

재검토 기록에는 새 검토 대상 커밋 SHA, 연구별 판정과 사양 SHA-256, 검토자 신원을 포함한다. 승인 파일은 소유자가 별도로 커밋하며, 그 커밋은 검토 대상 커밋 이후의 유일한 변경이어야 한다(`exec_gate.py`).

## 8. 소유자 승인 뒤 실제 실행까지 남은 것

`v1` 문서 2·4절의 순서가 그대로 유효하다. 소유자가 보존 명령으로 입력 사본 확보 → 연구별 독립 검토 기록 확인 → 연구별 승인 파일만 커밋 → 승인 패킷의 명령을 1회 실행. 이 변경은 아무 단계도 실행하지 않았다.
