# IAR-ETF-v1 Stage B 최소 실행 패킷 (미실행)

**결론:** 사양·러너·합성 검증 완료, 실제 성과 계산 0. 실행은 (1) Codex Stage A 영수증과 (2) 소유자 단일 승인 이후. 영수증은 작성 시점에 아직 없음(Stage A CLAIM 7446323552만 게시, 브랜치 `codex/iar-etf-v1-sources` 미생성).

## 구성
| 파일 | 역할 |
| --- | --- |
| `prereg/iar-etf-v1.json` | 사전등록: 표본·결측 규칙·통제·추정량·기간·검정·비용/세금 시나리오·판정 규칙 |
| `iar_etf_v1.py` | 러너. `--execute` + 승인 파일 없으면 거부. 월 NAV-TR만 입력 |
| `tests/test_iar_etf_v1.py` | 합성 세계 21개(게이트, ETF별 독립 결측, SHA 불일치, 비운용 월, 계획된 우위/손실, 비용 단조) |

## 설계 요점
- 추정량: ETF 대비 주 벤치마크의 월 로그 부(富)비 평균. NAV-TR의 펀드 보수 재차감 없음. 시장가 체결비용(ETF 초과 편도 bps), 배당세, 말기 양도세는 시나리오 격자.
- KR 2 / US 3 Holm(지역 내), 보조 5개 Holm(공통기간). NW(Bartlett)·이동블록 부트스트랩(6개월, 5000, 시드 고정), MDE80, 점근 p임을 명시.
- 6/12/24/36/48/60개월 롤링·비중첩 승률, IR, 상대 MDD, 최장 열위, 최악 3/5년, 손익분기 bps, 80/20 보조 슬리브(월말 재조정·회전 비용).
- 판정: KEEP_FOR_PROSPECTIVE / INCONCLUSIVE / REJECT / SOURCE_BLOCKED, 모든 후보에 동일 적용. p>0.05는 경제적 무효가 아님.
- 숫자 상태: 최소 운용 36개월, 기준 5bps/고비용 25bps, 사전분포 sd는 `AUTHOR_PROPOSAL_PENDING_OWNER`/플레이스홀더. 위험 한도·MEC는 고정하지 않음. 세율은 `AUTHOR_KNOWLEDGE_TO_VERIFY`.
- GAB 사전분포는 평균 0만 기본. 구현 충실도는 선택 입력이 있을 때만(보조).
- 공통기간 = 지역 내 적격 ETF 교집합. 한 ETF 결측이 나머지를 막지 않음(테스트됨).

## 입력(Stage A 연결, 2026-12-06 갱신)
- Codex 고정 원천: 커밋 `2479f869`의 `research/iar_etf_v1_sources/source-manifest.json`(SHA-256 `89461214…946df`)과 `prepare_daily_sources.py`. 일별 정규 파일 `<ID>-levels.csv`(session, nav_ex_cash, market_close)·`<ID>-cash.csv`는 비공개 Cloud 경로이며 manifest의 펀드별 SHA-256과 대조한다.
- **게이트 순서 수정:** 승인 전에는 spec·일별 manifest·변환 코드 해시만 검증하고 수익률은 계산하지 않는다. 월별 파생(분배금을 ex일 NAV로 재투자한 NAV-TR)은 승인 통과 후 같은 실행에서 만든다. 승인 파일 = `{studyId, specSha256, sourceManifestSha256, codeSha256{러너, prepare_daily_sources.py}}`.
- **월말 정렬:** 양측이 모두 가진 실제 마지막 세션만 월말로 쓴다. 한쪽의 월 마지막 세션과 다르면 그 월은 제외하고 `sessionMismatchMonths`로 센다(재날짜 부여 없음).
- **증거 범위:** KR(161510·279530)은 시장종가 경로를 NAV 경로 옆에 별도 표시하고 NAV−가격 차이를 진단으로 낸다. US(MTUM·SPMO·XMMO)는 시장종가·역사 체결비용 차단으로 **NAV-TR 증거만**이며 체결비용은 관측이 아닌 시나리오 격자다.
- **방법 구간:** 구간 전환을 가로지르는 월은 어느 쪽에도 귀속하지 않고, 마지막 전환 이후만 `currentMethod`로 보고한다. KEEP은 `currentMethod` 순평균 > 0도 요구한다(미충족 시 최대 INCONCLUSIVE).
- 승인 실행기가 다른 환경이면 허용된 비공개 전달 또는 공식 다운로드 후 SHA-256 일치가 필요하다(Codex 노트).

## 실행 환경과 승인 진입점 (Codex 7449133487·7449162279, GPT 7448993832 반영)
- 입력은 접근 제한 Codex Cloud에만 있으므로 승인 실행기도 같은 Cloud. 새 워크플로·아티팩트·로컬 PC 없음. 결과는 비공개 `--out`에만 쓰고, 제공자 약관이 파생 공개를 허용하는지 확인 전에는 공개하지 않는다.
- **사전 점검(승인 불필요):** `--preflight`가 20개 입력 전부를 읽고 SHA-256을 대조하고, 영수증 대비 월말 일정·수익월 수(KR 109/US 89 포함)와 `cutoff` 필드 일치를 확인하며 런타임 버전을 출력한다(수준에서 파생한 통계·일별 변동 진단 없음; 입력 진단은 잠금 후 결과에만 기록, 임계값 없음). 수익률은 계산하지 않는다(테스트로 강제).
- **승인 파일(고정 경로 `research/iar_etf_v1/approval/approval.json`):** `{studyId, specSha256, sourceManifestSha256, codeSha256{러너, prepare_daily_sources.py}, runtime{python,numpy}(preflight 출력값), reviewedSha}`.
- **`--execute` 순서:** 결과 부재 → 고정 경로·해시·런타임 핀 → HEAD가 소유자 서명 커밋·부모=`reviewedSha`·변경 파일=`approval.json` 단독 **그리고 읽은 승인 바이트 = 그 커밋의 바이트**(저장소·경로 코드에 고정) → 전 입력 preflight(실패 시 잠금 전 중단) → **단일 study-wide ref `refs/tags/iar-etf-v1-execution-lock` 부재 조건부 생성(POST 1회)** → 계산. 잠금 이후 실패는 `OUT.failure.json`에 보존되며 연구를 소진한다.
- 산출: 5개 ETF 각각 + 보조 대조(MTUM: IWB 대형·중형 프록시·QQQ, SPMO: QQQ, XMMO: MDY·QQQ)에 대해 ETF·벤치마크 절대 CAGR·연변동성·절대 MDD, IR, 상대 MDD, 롤링 6/12/24/36/48/60(총·창별 비용 반영 승률), 비중첩 개수, 전체/지역 공통/방법 구간별(짧은 구간도 서술). 샤프는 무위험 시계열 없어 `UNAVAILABLE`. 이름 있는 구간 전환 월은 어느 쪽에도 미귀속.
- 라벨: 배당세 = ex일 수익률 근사 haircut, 양도세 = 각 경로 자체 이익에 가상 정률(한국 거주자 세금 계산 아님), 현금 재투자 = ex일 수준 기준(지급일 경로 아님), 경로 통계 = 비용 전, 80/20 = 고정 정책·월말 재조정·회전×편도 bps(최적화 없음). 주 추론 p값은 사전 지정 기준 비용(5bp) 차감 후 시나리오에서 읽고(비용 전 검정은 보조), Holm 분모는 등록값 KR 2 / US 3 / 보조 5(미측정은 p=1, `UNMEASURED_P1`).
- 증거 구분: `KEEP_FOR_PROSPECTIVE`(통계적 지지) / `INCONCLUSIVE` 중 `ECONOMICALLY_POSITIVE_UNCERTAIN_LIMITED_PROSPECTIVE_OBSERVATION`(경제적으로 양이나 불확실) / `NOT_POSITIVE_UNCERTAIN` / `REJECT`. p>0.05는 중단·승격 근거가 아니다.
- 열린 한계: 069500/SPY NAV 기준·분할 단위·공급자 조정, 공식 발행사 TR 대사는 이 코드가 확인하지 못한다(잠금 후 결과의 입력 진단과 Codex 원천 영수증에 의존). 합법적으로 가능한 곳에서만 사후 대사.
- 합성 검증: `python -m pytest -q tests/test_iar_etf_v1.py`(실제 manifest 구조 복제 픽스처 포함). GAB 승인·잠금·request.json 미사용.

## 한계
탐색적(과거 노출·지정 표본), 생존편향 미해결, NAV-TR 월 시리즈 가정, 세금·계좌 조건 미검증, 러너는 실제 데이터에서 미실행.

원천 폴더 `research/iar_etf_v1_sources/`는 고정 커밋 `2479f869`에서 바이트 그대로 포함했다(테스트가 manifest SHA-256과 대조).
