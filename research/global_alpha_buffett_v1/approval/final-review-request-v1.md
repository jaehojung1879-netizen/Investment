# 독립 검토 요청 — Global Alpha & Buffett v1 (E1·E1B·E2·E4)

- **이 문서를 커밋한 커밋이 검토 대상 커밋(reviewedCommit)이다.** 정확한 SHA는 PR #400의 head에서 확인한다.
- 이 문서와 같은 커밋 이후에 바뀐 코드·사양은 검토 대상이 아니다.
- 검토 요청자: 구현 에이전트(Claude). 이 문서는 `AUTHOR_VALIDATION_ONLY`이며 독립 검토나 소유자 승인이 아니다.
- 새로운 역사적 수익률·회귀·NAV 계산: **0건**. 승인 파일·결과 파일·잠금 태그: 없음(2026-12-05 원격 `refs/tags/global-alpha-buffett-v1-*` 0개).

## 1. 승인 대상 SHA-256

네 연구는 서로 독립이다. 각 연구는 자기 사양·코드·입력·잠금 접두사만 쓴다.

| 연구 | 사양 파일 | 사양 SHA-256 | 등록 검정(주/전체) |
|---|---|---|---|
| E1 | `prereg/horizon-structure-v2.json` | `5b15eb63cc8c6f882d6b0ecb6ae25fb14b1b797571bf5c735e852df269f15d40` | MEAN 14 + VR 42 / 280 |
| E1B | `prereg/horizon-structure-largecap-v1.json` | `9d95c5fca236ab2395fb3eaf7fc9eb4888c82b177acac7573ca4326dcf22d4d1` | MEAN 13 + VR 39 / 260 |
| E2 | `prereg/korea-jkp-horizon-v1.json` | `2ffbaf547f6b408511a2785d46e46ee917b934631500c8f64af62a894ecc07f1` | MEAN 14 + VR 42 / 224 |
| E4 | `prereg/buffett-annual-v2.json` | `a200cb752e2a5734dbfeae805e3afbed62691842a3563a381a2a5d00e9a5545e` | 3 / 23 |

코드 파일 SHA-256 (`research/global_alpha_buffett_v1/code/`):

| 파일 | SHA-256 | E1 | E1B | E2 | E4 |
|---|---|---|---|---|---|
| `exec_gate.py` | `ed17e22a45f404b452994385ea19ae8b6fdf31405f089fef9672ee302cc05f97` | ✓ | ✓ | ✓ | ✓ |
| `run_e1_horizon.py` | `5f95d086a601bcc197282d08b3bb660fdeed5607996afd771c367cce393db7b9` | ✓ | ✓ | ✓ | |
| `horizon_stats.py` | `9043d6a3a664fec37f1c582e24cb069f909031d86ac1d32372b8525854b9b56c` | ✓ | ✓ | ✓ | ✓ |
| `french_monthly.py` | `b875f209147d77b5152f5ff134da567ff6d74b1af9ae321e4bf93cd87ef5c36b` | ✓ | ✓ | ✓ | ✓ |
| `economics.py` | `8306d49e74a1b5f3c6dbfc111b29edd802949039cfa53071a4de2c20117c0a89` | ✓ | ✓ | ✓ | |
| `run_e2_jkp.py` | `4d3e277556f177584f0a15fa84b6cde69a1a3d480bd6fb7364f6e7406a593672` | | | ✓ | |
| `jkp_monthly.py` | `84c451f6c683eb37f03dfa240847c12f482b3f9cf0c5926e30e1bd2a39cf60a9` | | | ✓ | |
| `run_e4_buffett.py` | `a89959eea89dc289f2930e7359a233fec699f8786db141793c231a50f2926063` | | | | ✓ |
| `aqr_monthly.py` | `ff23db4798ef51e91caea275c2ab080e218dd023f5baa5f2728fb7ed26914985` | | | | ✓ |

- 입력 다이제스트는 각 사양의 `inputs`와 승인 패킷(`approval/approval-packet-{e1-v2,e1b-v1,e2-v1,e4-v2}.json`)의 `authorizationTemplate.inputSha256`에 있다.
- E1 15개, E1B 14개, E2 3개, E4 5개이고, E4에는 커밋된 버크셔 표 1개가 추가된다.
- 승인 패킷의 `codeSha256`는 위 표와 같다. 패킷 파일 자체는 게이트가 고정하지 않는 참고 문서다.

## 2. 정확한 명령 (저장소 루트, 연구별 1회)

| 연구 | 명령 | 결과 경로 | 승인 파일 | 잠금 태그 |
|---|---|---|---|---|
| E1 | `python -I research/global_alpha_buffett_v1/code/run_e1_horizon.py --execute --study E1` | `results/e1/e1-result.json` | `approval/authorization-e1.json` | `refs/tags/global-alpha-buffett-v1-e1-execution-lock` |
| E1B | `python -I research/global_alpha_buffett_v1/code/run_e1_horizon.py --execute --study E1B` | `results/e1b/e1b-result.json` | `approval/authorization-e1b.json` | `refs/tags/global-alpha-buffett-v1-e1b-execution-lock` |
| E2 | `python -I research/global_alpha_buffett_v1/code/run_e2_jkp.py --execute --study E2` | `results/e2/e2-result.json` | `approval/authorization-e2.json` | `refs/tags/global-alpha-buffett-v1-e2-execution-lock` |
| E4 | `python -I research/global_alpha_buffett_v1/code/run_e4_buffett.py --execute --study E4` | `results/e4/e4-result.json` | `approval/authorization-e4.json` | `refs/tags/global-alpha-buffett-v1-e4-execution-lock` |

(경로는 `research/global_alpha_buffett_v1/` 기준. 입력 디렉터리: E1·E1B `inputs/french`, E2 `inputs/e2`, E4 `inputs/e4`. 모두 gitignore.)

**연구 간 순차 의존이 없다.** 게이트는 검토 커밋 이후의 변경이 *그 연구의* 승인 파일 하나뿐이기를 요구한다. 따라서 연구마다 `reviewedCommit`에서 별도 실행 브랜치를 만들고, 그 연구의 승인 파일만 커밋해 실행한다. 이렇게 하면 다른 연구의 승인·결과가 끼어들지 않는다. 같은 브랜치에서 연달아 실행하면 두 번째 연구는 실행 전에 거부된다. 잠금이 걸리기 전에 거부되므로 연구가 소진되지는 않는다.

## 3. 최종 점검 7항목 (2026-12-05)

| # | 항목 | 결과 |
|---|---|---|
| 1 | CI·합성 검산 | `e2eafa18` CI pytest success(06:29 UTC). 이번 커밋의 신규 테스트 56건 통과(openpyxl 차단 상태). 네 실행기의 `--synthetic` 모두 정상 종료하고 `SYNTHETIC_FIXTURE_NOT_EVIDENCE`로 표시됨. 로컬 전체 pytest의 실패 34건·오류 44건은 이 PR이 건드리지 않은 파일에서만 나며, 얕은 클론 등 환경 요인이다 |
| 2 | 실행 환경 필수 항목 | **결함 발견·수정.** 게이트는 승인 파일에 적힌 버전 키만 비교하므로, numpy를 빼고 적으면 numpy를 비교하지 않고 통과했다. 이제 사양의 `environmentKeys`(기본 python·numpy, E4는 scipy 추가)가 하나라도 없으면 `ENVIRONMENT_KEYS_MISSING`으로 거부한다. 코드가 import하는 외부 패키지는 numpy(전 연구)와 scipy(E4)뿐이며 모두 바인딩된다. 엑셀은 표준 라이브러리로 읽는다 |
| 3 | 승인자·검토자 신원과 해시 | **결함 발견·수정.** 기존에는 `ownerApproval`·`independentReview`가 비어 있지 않은 문자열이면 통과했다. 이제 다음을 확인하며, 하나라도 어긋나면 거부한다. ① `ownerApproval.approverGitHubLogin`이 저장소 소유자(`jaehojung1879-netizen`)일 것 ② `independentReview.reviewer`에 구현 에이전트(claude)가 아닐 것 ③ `reviewUrl`이 이 저장소의 GitHub 주소일 것 ④ 검토 기록의 `reviewedCommit`·`specSha256`가 승인 파일·사양과 일치할 것. 실제 신원은 자기 신고 필드로 증명할 수 없으므로 아래 4절의 GitHub API 확인을 실행 전에 수행한다 |
| 4 | E2 RF 복원 | 5절 |
| 5 | E4 AQR 권한 | 6절 |
| 6 | 원천 바이트 재확보 | 09:52 UTC 재다운로드에서 E1 15/15, E1B 14/14, E2 3/3(+방향 근거 파일 1/1), E4 5/5 모두 고정 다이제스트와 동일. 같은 바이트로 네 구조 사전점검 모두 OK(수익률 미산출). 보존 경로는 7절 |
| 7 | 승인 패킷·명령 | 1·2절. 패킷의 승인 템플릿을 새 신원 구조로 갱신함 |

## 4. 신원 확인 절차 (실행 전, 승인 파일 커밋 후)

```
gh api repos/jaehojung1879-netizen/Investment/commits/<승인 파일 커밋 SHA> \
  --jq '.author.login, .commit.verification.verified'
# 기대값: jaehojung1879-netizen, true  (구현 에이전트 커밋은 'claude'로 표시된다)

git diff --name-only <reviewedCommit> HEAD
# 기대값: research/global_alpha_buffett_v1/approval/authorization-<key>.json 한 줄

# reviewUrl의 검토 기록: 작성자가 구현 에이전트가 아니고, 본문에 reviewedCommit과 해당 사양 SHA-256이 있어야 한다.
```

## 5. E2 — JKP 무위험수익률 복원 기준과 외부 RF 근사

- **공급자 기준(실시간 문서·코드로 확인).**
  - JKP `ret`는 USD 수익률에서 CRSP `T30RET`(미국 30일 T-bill)를 뺀 초과수익이다. T30RET가 없으면 RF를 쓴다.
  - 시장 `mkt_vw_exc`도 같은 기준이다.
- **복원.** 다리와 시장에 같은 French `RF`(Ibbotson 1개월 bill)를 같은 달에 더한다.
- **오차.** δ = RF_French − T30RET라 하면, 복원값 = 실제 USD 총수익 + δ다. δ는 다리와 시장에 똑같이 들어간다.

| 산출물 | δ의 영향 |
|---|---|
| Sharpe, CAPM 베타·알파·t, IR | **없음(정확)**. `economics.py`가 같은 French RF를 다시 빼므로 공급자 초과수익이 그대로 복원된다 |
| 단순 상대수익 R_leg − R_mkt | 없음(정확) |
| 주 검정 d = ln(1+R_leg) − ln(1+R_mkt) (MEAN·VR) | 2차 항만 남음: ≈ δ·(R_mkt − R_leg)/((1+R_leg)(1+R_mkt)) |
| CAGR 차이, 시장 대비 열위 기간 | 1차 상쇄, 2차 항만 남음 |
| 수준 지표(다리·시장 각각의 CAGR, MDD, 최악 3/5/10년, 손익분기 비용) | δ만큼 같은 방향으로 이동 |

- **측정 불가.** T30RET는 CRSP 유료 자료라서 δ의 크기를 무료 자료로 측정할 수 없다. 크기를 추정해 보정하지 않고 결과에 공시한다.
- **사양 변경 없음.** 수준 지표는 USD 기준이며 원화 환산은 등록하지 않았다.

## 6. E4 — AQR 파생 통계의 이용·공개 권한

- AQR 이용약관을 2026-12-05에 원문으로 다시 확인했다. "AQR의 명시적 사전 서면 동의 없이 이 웹사이트에서 얻은 어떤 정보도 복제·배포·게시할 수 없다." 데이터셋 페이지(BAB·QMJ)에는 별도 라이선스가 없다.
- **저장소가 공개 상태다.** E4 결과 파일을 커밋하면 BAB·QMJ로 추정한 M3·M4 통계가 공개된다. 주 검정 3개 중 `M4|FULL`이 AQR 요인을 쓴다.
- 게이트는 `aqrDerivedStatisticsAccepted: true`가 없으면 거부한다. 이 플래그는 권리를 대신하지 않는다. 승인 전 선택지는 다음과 같다.
  - (a) AQR에서 서면 동의를 받는다.
  - (b) M3·M4를 뺀 새 사양 버전을 만든다. 주 검정 가족이 바뀌므로 재검토가 필요하다.
  - (c) E4를 보류한다.
- 구현 측 권고: 동의 없이 플래그를 켜는 것은 권하지 않는다. E4는 E1·E1B·E2와 독립이므로 보류해도 다른 연구에 영향이 없다.

## 7. 고정 빈티지 보존 경로

| 원천 | 권리(2026-12-05 확인) | 공개 저장소 커밋 | 보존 경로 |
|---|---|---|---|
| French(E1·E1B·E2 RF·E4) | 라이선스 표기 없음 | 불가 | 소유자 개인 보관 |
| JKP(E2) | 사이트 표기 "Data is licensed under CC BY-NC 4.0" | 비영리·출처 표시 조건이면 라이선스상 가능. 이 저장소의 용도가 비영리인지는 소유자 판단 | 기본은 소유자 개인 보관 |
| AQR(E4) | 약관상 재배포 금지 | 불가 | 소유자 개인 보관(개인 이용) |

- **위험.** French 파일의 Last-Modified는 2026-10-27(데이터 기준 2026-09)이다. 다음 월간 갱신 때 모든 파일이 다시 발행되면 고정 바이트를 공급자에서 더 받을 수 없다.
- **확인하지 못한 경로.** 이 작업 환경은 web.archive.org에 접속할 수 없어 Wayback 보관본은 확인하지 못했다.
- **이 작업 환경 안의 사본은 임시라서 보존 수단이 아니다.**
- **소유자 PC에서 지금 실행할 보존 명령**(저장소 루트에서 실행. 받은 파일의 다이제스트를 사양과 비교하고 불일치를 출력한다):

```
python - <<'EOF'
import hashlib, json, pathlib, urllib.parse, urllib.request
root = pathlib.Path("research/global_alpha_buffett_v1")
out = pathlib.Path.home() / "gab-v1-pinned-inputs"
for key, spec in {"french": "horizon-structure-v2", "french_b": "horizon-structure-largecap-v1",
                  "e2": "korea-jkp-horizon-v1", "e4": "buffett-annual-v2"}.items():
    s = json.loads((root / "prereg" / f"{spec}.json").read_text())
    items = s["inputs"] + ([s["directionProvenance"] | {"url": "https://data.jkpfactors.com/public/%5Bkor%5D_%5Ball_factors%5D_%5Bmonthly%5D_%5Bvw_cap%5D.zip"}]
                           if "directionProvenance" in s else [])
    for i in items:
        p = urllib.parse.urlsplit(i["url"])
        url = urllib.parse.urlunsplit(p._replace(path=urllib.parse.quote(urllib.parse.unquote(p.path))))
        d = out / spec; d.mkdir(parents=True, exist_ok=True)
        b = urllib.request.urlopen(url, timeout=600).read()
        (d / i["file"]).write_bytes(b)
        print("OK " if hashlib.sha256(b).hexdigest() == i["sha256"] else "MISMATCH ", spec, i["file"])
EOF
```

## 8. 검토자에게 요청하는 확인 사항

1. 게이트가 잠금 전에 모든 거부를 끝내고, 잠금 뒤 실패는 `FAILED_AFTER_LOCK`으로 연구를 소진시키는가(`exec_gate.execute_study`).
2. 등록 검정 키가 통계 계산 전에 만들어지고, 측정하지 못한 검정이 p=1로 남는가(`run_e1_horizon.test_keys`, `analyse`).
3. 월별 NW 평균 검정과 Lo–MacKinlay z2를 주 검정으로 바꾼 것이 합성 보정(`prereg/null-calibration-v1-n{759,1203,323}.json`)과 맞는가. 그리고 이것이 결과를 보기 전의 수정인가(`preOutcomeRevisions` R1–R10, K1–K3).
4. E2: 5절의 RF 근사 처리, 유효 구간 규칙(종목 5개 이상, 240개월 이상), 공통 표본 1999-02~2025-12.
5. E1B: 시작월 고정(B1, `BIG_LTREV_60_13_Q1` 1934-02 시작), 크기 그룹의 정의 차이(5×5 상위 5분위 / 2×3 big half).
6. E4: 23개 등록 쌍(n−k ≥ 5), HC1, 6절의 권한 판단.
7. 경제 지표가 롱온리·무레버리지 다리에만 적용되고, 롱숏·레버리지 성과와 섞이지 않는가(`economics.py`).

검토 결과는 이 PR(#400)의 리뷰나 코멘트로 남긴다. 기록에는 다음 세 가지를 포함한다.
- 검토 대상 커밋 SHA
- 연구별 판정과 사양 SHA-256
- 검토자 신원
