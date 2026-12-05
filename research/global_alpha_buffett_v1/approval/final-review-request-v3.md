# 독립 검토 요청 v3 — Codex 재검토(리뷰 6205304230, 검토 커밋 b582e9a9) 반영분

- **이 문서를 커밋한 커밋이 E2의 새 검토 대상 커밋(reviewedCommit)이다.** 정확한 SHA는 PR #400의 head에서 확인한다.
- v1·v2 요청서는 검토받은 기록이므로 수정하지 않았다. 이 문서는 v2 이후 바뀐 부분만 다룬다.
- 작성: 구현 에이전트(Claude). `AUTHOR_VALIDATION_ONLY`이며 독립 승인이 아니다.
- 새로운 역사적 수익률·회귀·NAV 계산: 0건. 승인 파일·결과 파일·잠금 태그: 없음.

## 1. 재검토 판정과 대응

| 연구 | 재검토 판정 (b582e9a9) | 대응 | 사양 SHA-256 |
|---|---|---|---|
| E1 | ACCEPT_FOR_OWNER_APPROVAL | 없음. 사양·코드·패킷 바이트 불변 | `40092a6d639204a6729ddb30f9429134cd9007f762fd8e107d52b09811a4d682` (불변) |
| E1B | ACCEPT_FOR_OWNER_APPROVAL | 없음. 사양·코드·패킷 바이트 불변 | `d4e2a45c46aac4a20b5961d69323878ab73cec96fc3fdbc7d30237d3e521f6d4` (불변) |
| E2 | REVISE_MINIMAL | K5 (아래) | `3a2170e48dd102d393de6e540ecce2252b1e5f059e8c186b7f8a73310cc16e2f` (신규) |
| E4 | RIGHTS_BLOCKED | 없음. AQR 권한 확인 전까지 HOLD | `a200cb752e2a5734dbfeae805e3afbed62691842a3563a381a2a5d00e9a5545e` (불변) |

E1·E1B는 b582e9a9에서 받은 판정을 그대로 쓸 수 있다. 공유 실행기 `run_e1_horizon.py`(`2f2a3a80…`)를 고치지 않고 E2 전용 파일만 고쳤기 때문이다.

### K5 — 재검토의 두 가지 요청

| 지적 | 조치 | 회귀 테스트 |
|---|---|---|
| 공유 함수가 전역 지평을 순회해 E2에 H84/H120 기술행이 남음 | `run_e2_jkp.compute`가 각 표본의 지평 행을 사양 `statistics.horizonsMonths`(최대 60개월)로 제한. 별도로 등록된 10년 최악창 경제 기술 블록은 그대로 유지 | E2 합성: 모든 표본의 지평 행 집합이 사양 지평의 부분집합이고, MAXIMAL의 행 집합은 사양 지평과 같음 |
| 실행기 안내문에 "d가 KRW에서 정확히 같다"는 문장이 남음 | `run_e2_jkp.py` 안내문을 사양 `returnBasis`(K4)와 맞춤: French RF는 2024-05까지 Ibbotson, 2024-06부터 ICE BofA 1개월 T-bill. 정확한 지표는 단순 차이와 Sharpe·CAPM·IR이고, d·CAGR 차이·열위 구간은 1차 근사 오차를 가지며, 수준은 근사 USD | — |

등록 추론의 계산과 가족 크기(E2 14/42/224)는 바뀌지 않았다(`test_registered_family_sizes_match_preregistration`).

## 2. 재검산

- 연구 테스트 59건 통과, `ruff check .` 통과, `compileall` 통과, 시드 생성·`pipeline.validate --allow-seed` 통과.
- `build_prereg_v2.py` 재실행 결과 E1·E1B·E4 사양 SHA와 E1·E1B·E4 승인 패킷은 바이트가 그대로다. 바뀐 파일은 E2 사양과 E2 패킷뿐이다.

## 3. E2 승인 대상 SHA-256 (코드)

| 파일 | SHA-256 | 변경 |
|---|---|---|
| `run_e2_jkp.py` | `aa390b09735be493af0753b871a67105a128aee4709eeac98939474e1cbd5cc9` | K5 |
| 나머지 E2 코드 묶음 | v2 3절과 같음 | 없음 |

## 4. 재검토 요청 범위 (E2만)

1. K5가 두 요청을 충족하는가.
2. 등록 추론·가족 크기·10년 경제 기술창이 바뀌지 않았는가.

재검토 기록에는 E2의 새 검토 대상 커밋 SHA, 판정과 사양 SHA-256(`3a2170e4…`), 검토자 신원을 포함한다.
