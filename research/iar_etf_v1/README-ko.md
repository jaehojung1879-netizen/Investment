# IAR-ETF-v1 Stage B 최소 실행 패킷 (미실행)

**결론:** 사양·러너·합성 검증 완료, 실제 성과 계산 0. 실행은 (1) Codex Stage A 영수증과 (2) 소유자 단일 승인 이후. 영수증은 작성 시점에 아직 없음(Stage A CLAIM 7446323552만 게시, 브랜치 `codex/iar-etf-v1-sources` 미생성).

## 구성
| 파일 | 역할 |
| --- | --- |
| `prereg/iar-etf-v1.json` | 사전등록: 표본·결측 규칙·통제·추정량·기간·검정·비용/세금 시나리오·판정 규칙 |
| `iar_etf_v1.py` | 러너. `--execute` + 승인 파일 없으면 거부. 월 NAV-TR만 입력 |
| `tests/test_iar_etf_v1.py` | 합성 세계 11개(게이트, ETF별 독립 결측, SHA 불일치, 비운용 월, 계획된 우위/손실, 비용 단조) |

## 설계 요점
- 추정량: ETF 대비 주 벤치마크의 월 로그 부(富)비 평균. NAV-TR의 펀드 보수 재차감 없음. 시장가 체결비용(ETF 초과 편도 bps), 배당세, 말기 양도세는 시나리오 격자.
- KR 2 / US 3 Holm(지역 내), 보조 5개 Holm(공통기간). NW(Bartlett)·이동블록 부트스트랩(6개월, 5000, 시드 고정), MDE80, 점근 p임을 명시.
- 6/12/24/36/48/60개월 롤링·비중첩 승률, IR, 상대 MDD, 최장 열위, 최악 3/5년, 손익분기 bps, 80/20 보조 슬리브(월말 재조정·회전 비용).
- 판정: KEEP_FOR_PROSPECTIVE / INCONCLUSIVE / REJECT / SOURCE_BLOCKED, 모든 후보에 동일 적용. p>0.05는 경제적 무효가 아님.
- 숫자 상태: 최소 운용 36개월, 기준 5bps/고비용 25bps, 사전분포 sd는 `AUTHOR_PROPOSAL_PENDING_OWNER`/플레이스홀더. 위험 한도·MEC는 고정하지 않음. 세율은 `AUTHOR_KNOWLEDGE_TO_VERIFY`.
- GAB 사전분포는 평균 0만 기본. 구현 충실도는 선택 입력이 있을 때만(보조).
- 공통기간 = 지역 내 적격 ETF 교집합. 한 ETF 결측이 나머지를 막지 않음(테스트됨).

## 입력 슬롯(Codex Stage A가 채움)
`research/iar_etf_v1/inputs/<ID>.csv`(비공개, 원본 비게시): `month_end,nav_tr[,px_tr,div_yield,fx,operated]` + `MANIFEST.json{ID:{sha256,receiptPath}}`. 필요 영수증: 공식 상품·상장/변경일(방법론 구간), 분배 ex/지급/금액/통화, 분할·합병, 일별 NAV/종가/공식 TR, 보수·스프레드. 사전 백필·지수 시뮬레이션 월은 `operated=0`이며 러너가 거부한다.

## 승인·실행
- 별도 ID `iar-etf-v1`, 잠금 `refs/tags/iar-etf-v1-execution-lock*`. GAB 승인 JSON·잠금·request.json 미사용(#402 원칙: 소유자 서명 커밋, 존재 조건부 태그, 아티팩트 우선 저장만 재사용 예정; 워크플로는 이 패킷에서 신규 작성하지 않음).
- 승인 파일 `approval/approval.json`: `{"studyId":"iar-etf-v1","specSha256":..., "manifestSha256":...}` — 러너가 디스크 해시와 대조.
- 명령:
```bash
python -I research/iar_etf_v1/iar_etf_v1.py --execute --spec research/iar_etf_v1/prereg/iar-etf-v1.json --inputs research/iar_etf_v1/inputs --approval research/iar_etf_v1/approval/approval.json --out OUT.json
```
- 검토: 비저자 exact-head 1회 + CI, 소유자 승인 1회(KR+US 한 패킷). 변경분만 재검토.

## 한계
탐색적(과거 노출·지정 표본), 생존편향 미해결, NAV-TR 월 시리즈 가정, 세금·계좌 조건 미검증, 러너는 실제 데이터에서 미실행.
