# Investment Lab — 지적 여정 (Intellectual Journal)

초판 2026-12-07 KST · 2026년 7월~12월 7일의 회고적 재구성. 연구 승인/봉인/증거 원장을 대체하지 않는다. **어떤 문제에서 출발했고 왜 생각이 바뀌었는가**를 보존한다. U=사용자 발언 요지, R=저장소 보고 결과(새 독립 재현 아님), H=AI의 해석/가설, Q=미해결 질문. 인용부호 없는 U는 원문 그대로가 아니다.

## 조사 범위 및 제한

- 기준 main 27922322bd64e755d96c403c95135275259ff780. README, AGENTS, CLAUDE, research/AGENTS, [Evidence Registry](../../research/next_alpha_program_v1/EVIDENCE-MAP-ko.md), [10월 로드맵](../research-program/README.md), 7~9월 PR 검색, 대표 PR 본문, #404~411 PR 설명, [#292](https://github.com/jaehojung1879-netizen/Investment/issues/292) 본문 및 댓글 311건 조회(최신·관련 키워드 중심 판독).
- 대화: 프로젝트 지침, 현재 제공된 프로젝트/계정 대화 발췌와 사용자 메모리, 과거 맥락 검색 2회(7~11월 및 12월). 10/12 로드맵 및 11/22·27·29 인수인계 파일의 검색 요약도 참고. 모든 원문·제목·URL이 제공된 것은 아니며 전수 열람을 주장하지 않는다. 대화 검색의 날짜는 UTC 기준이며 KST에서 다음 날일 수 있다. 대화 제목이 확인된 경우만 기재.
- 공개 저장소이므로 개인 사생활, 비공개 Cloud 원자료 및 공개 권리 미확인 파생 수익률 표는 게시하지 않는다. IAR 실행은 공개 인계로 확인하고 성과 수치는 소유자용 보고서 참조. 원천별 권리·시점·정정·봉인 상태는 원 기록 우선.

## 7월 — 예측의 한계에서 포트폴리오까지

**U (7/15 UTC):** 주식이 통계적으로 설명하기 어려워도 경기 사이클·정성적 경제상황을 이용해 +알파를 얻을 수 있는가? 옵션 수학과 방향 예측의 차이를 탐구했다. **H:** 변동성이나 제한적 모멘텀의 예측 가능성은 미래 주가의 확정 예측과 다르다. Black–Scholes도 무차익 가격결정이지 주가 방향 공식이 아니다.
**R:** [#16](https://github.com/jaehojung1879-netizen/Investment/pull/16) 만기 미도래를 DOWN으로 잘못 라벨링하는 문제, purged walk-forward 수정. [#22, 7/16](https://github.com/jaehojung1879-netizen/Investment/pull/22)은 단기 10일 예측의 약점을 명시하고 6~12개월 상대 랭킹(모멘텀·가치·퀄리티·저변동)으로 전환. 재무 PIT 이력 부재 명시.
**U (7/19):** 하이닉스 급락을 계기로 추정 로직, 전문가 견해, 매크로 방향 보완 요구. **H:** 장기 전망과 지금 매수할지의 진입 상태를 분리해야 한다.
**U (7/27):** Kelly 적용점과 비판, 여러 추천주를 실제 포트폴리오로 구성하는 방법 질문. **H:** Kelly는 선택이 아닌 사이징이고 보정된 기대수익·위험·상관관계가 필요하다. 역변동성과 fractional Kelly의 초기 결합은 제안이지 실증이 아니다.
**Q:** 경기·기업 정보를 결합한 장기 기대수익이 실제로 보정 가능한가? 정확한 비중이 약한 신호를 구할 수 있는가?

## 8월 — 추천을 믿을 근거: 검증과 확률 보정

**U (8/2, 8/10~16):** 불명확한 UX·추천 편향·안정주 편향·기회 포착 부족·Kelly 실측 이력 부재를 지적. 새 데이터만 기다리지 말고 과거 blind/walk-forward로 검증하자. 거시·개별주 분포와 백테스트가 부실하면 Kelly 자체가 깨진다는 문제 제기. 13F·국민연금·CPI/PPI·기업 기본정보 보강 요구도 있었다.
**R:** [#31](https://github.com/jaehojung1879-netizen/Investment/pull/31) 지역 active Kelly, 8/9 3~5종목 집중, 8/11 PIT replay. [#44](https://github.com/jaehojung1879-netizen/Investment/pull/44) 모집단 carry와 순위 선택 분해(합성 사례는 검증 장치 테스트). [#55, 8/27](https://github.com/jaehojung1879-netizen/Investment/pull/55) 무작위 대비 구별 실패, 미국 IC 음수, PIT 재무/역사 모집단/거시 빈티지 관문 닫힘.
**U (8/27):** 모델이 실제로 작동하는지와 null 검정의 방법론을 상세히 이해하고자 했다. **H:** 정상 동작하는 코드와 예측력 있는 모델은 다르다. 추천 수·최적화 정교함은 알파의 대체재가 아니다.
**Q:** 역사 모집단과 가용 재무를 복구하면 신호가 살아나는가?

## 9월 — 비용, 선택력, 정보의 수명

**R:** DART·SEC·KRX·FX·기업행동과 고정 평가 달력, 재현성 개선으로 replay v7~v16 구축([#88](https://github.com/jaehojung1879-netizen/Investment/pull/88), [README](../../README.md)). benchmark-relative-alpha-v1의 기존 challenger gross +0.340%p/년은 순 −1.046%p, 분기형 회전 절감도 순 −1.488%p였다. selection-value-decomposition-v1에서 gross +0.340은 산술 선택 +0.040과 복리 +0.300으로 분리. 무작위보다 정보가 있어도 ETF에 뒤질 수 있다. 당시 넓게 보유하는 사다리도 집중 책에 졌다.
regional-switch-hurdle-v1은 자체 대조군 대비 +2.757%p(CI [+0.122,+5.732])였으나 노출 역사·다중비교 미보정이며 개선은 주로 비용 아닌 산술 선택. signal-persistence-v1에서는 보유 종목 및 과거 점수 평균의 방향이 우호적이나 CI는 0 포함. [#145](https://github.com/jaehojung1879-netizen/Investment/pull/145) 네 슬리브 H126 Holm 통과 0.
**U (9/30 「PR 머지 검토」):** 최근 2주 연구와 대화의 흐름을 보고 지금 무엇을 하는지 설명하라고 요청. 다음 PR보다 전체 연구 방향이 중요했다.
**H:** 신호의 가치와 투자 구현이 별개다. 단기 랭킹 변화가 정보보다 노이즈일 수 있으며, 회전 절감만으로 해결된다는 보장도 없다. 기존 breadth 반증은 12월의 시총×점수·넓은 선별·반기형 구현 전체의 반증은 아니다.
**Q:** 정보 부족인가, 포트폴리오에서 정보가 소실됐는가?

## 10월 — ETF라는 대안, 한국 역사 탐색 종료, 층별 연구

**R:** [#212](https://github.com/jaehojung1879-netizen/Investment/pull/212) Phase B PIT Top120 714주·85,680 member-dates, 등록 106개 특징 중 76 계산 열. 수급·공매도 원천 차단. [#213](https://github.com/jaehojung1879-netizen/Investment/pull/213) 마지막 개발 연구, [#217](https://github.com/jaehojung1879-netizen/Investment/pull/217) Phase D는 동일 KR 정보의 역사 탐색 종료(지명 0). 10/11 KODEX 분배금 중복 반영 감사로 기존 benchmark 수치의 용도 제한. weekly-passive-first-v1은 KR/US 각각 증거 없으면 지역 ETF 100%.
**U (10/10, 10/25):** 한국 0~5종목, 미국 SPY/QQQ 비교, 시장·산업·종목을 결합한 6~12개월 위험조정 포트폴리오를 지향. 신호 없으면 D 확장은 보류.
**R:** [#277](https://github.com/jaehojung1879-netizen/Investment/pull/277)·[#278](https://github.com/jaehojung1879-netizen/Investment/pull/278) 전향 선택 비교, [#283](https://github.com/jaehojung1879-netizen/Investment/pull/283) N=0~10+ 비활성 설계(종목 수가 결과), [#289](https://github.com/jaehojung1879-netizen/Investment/pull/289) 비대칭 철수·빠른 재진입, [#290](https://github.com/jaehojung1879-netizen/Investment/pull/290) 독립 산업 연구, #292 Control Tower.
**H:** 지수 기본값은 연구 포기가 아니라 기회비용 기준이다. 시장 노출 조절과 종목 선택은 별개 문제. 위험 감소가 상승 참여 손실을 상쇄하는지 검증해야 한다.
**Q:** 기존 팩터에 없는 정보는 무엇인가? 산업 연결·공시·실물 자료가 도움이 되는가?

## 11월 초~26일 — 경제적 메커니즘의 발견과 가격 반영의 구별

**R:** [#310](https://github.com/jaehojung1879-netizen/Investment/pull/310) 조기 동업종 잠정실적은 매출 OOS R² 0.348→0.369(H1 KEEP)이나 개선의 89%는 금융, 영업이익 개선 없음, 목표기업 공시까지 중앙 9세션. H2 수익은 미측정. #343~369의 산업 배분·종목 선택·ETF 혼합·기관 공시·내부자 매수·실적·CAPEX·시장 타이밍은 승격된 알파 없음. #353 시총/CTVA 정정으로 미국 U1 판독 약화, #354/#355 미국 ANNOUNCE 연결 격리. #376은 정정·봉인 계보를 통합했다.
**U (11/5):** 7~11월 모든 논의와 방향을 종합 점검 요청. **U (11/23):** PER 하나가 아니라 선행연구와 기관 방법론, 금리·물가·고용 등 경제변수를 종합하고 정교한 가설을 검증하자. **R:** #358 밸류·매크로 overlay, #361 인과 전달의 주가 예측·타이밍 가설 모두 미지지. #360 산업 최초공표·실물정보 주 가설 미지지. #367 조기경보는 독립 사건 부족, 기저율 초과 없음.
**H:** 더 많은 변수를 넣는 것이 아니라 충격→이익·할인율→기대 수정→투자수익의 각 연결을 분리한다. 당시 기대 빈티지와 실현값을 구별하며 펀더멘털 예측에 성공해도 투자 예측이 되는 것은 아니다.
**Q:** 시장이 아직 반영하지 않은 경제정보는 어디에 있는가? 당시 컨센서스와 실제 산업 공급 자료 부족을 어떻게 해결할까?

## 11월 27~12월 5일 — 미래 예측의 한계, AI 추론과 연구 효율

**U (11/27):** 리만가설·미래예측·내재가치·옵션시장 및 시대 변화의 포착에 관한 회고. 정해진 모형을 과거에 맞추는 것보다 변화하는 경제 구조에 관한 질문을 제기했다. **H:** 경제 네트워크, 자본 제약/제도적 거래, 인간·AI 기대 오류, 시스템 식별의 S1~S4, 옵션시장 S5를 별도 가설로 검토.
**R:** [#391](https://github.com/jaehojung1879-netizen/Investment/pull/391) ER-G1 합성 변화 M2 STOP; [#392](https://github.com/jaehojung1879-netizen/Investment/pull/392) NI-P1 v2 별도 모델 승인/실행 경계, 결과 없음. [#395](https://github.com/jaehojung1879-netizen/Investment/pull/395) reasoning primitives: 15개 카드 중 6개 정정, 단위·실체·기간·계보를 연결하고 반도체 체인은 제품량/ASP 부족으로 HOLD.
**U (11/29):** 여러 채팅방 연구 인수인계와 실제 결과 검토. **H:** 잘못된 예측을 막는 체계는 가치 있지만 실제 기업·경제 추론을 개선해야 한다.
**U (12/5~6 KST, 「증시 경제 논리 설명」 관련):** 최상위 목적은 지식 축적 자체가 아닌 비용·위험 고려 실제 수익. 초단기 전략에서도 여러 가상 트레이더보다 시장 검증된 하나의 방법 우선. 검증된 방법이 없으면 억지로 만들지 않는다.
**R:** 11/30~12/6 협업 시험, #398 KRX 무결성 복구, #400 GAB 이론·공개 원천, #403 IAR 실행. 운영 시험과 경제 연구 성과는 별개다.
**Q:** AI가 실제 경제정보로 추론을 개선하고 기존 문헌과 결합할 수 있는가? 관리에 쓰는 비용을 줄일 방법은?

## 12월 6일 — SPMO라는 교훈과 국면별 투자

**U (「투자 연구 총결산 start」, 「Investment 연구 인수인계」 등):** 이미 존재하는 시장 성공 사례와 연구를 더 깊게 활용하자. SPMO를 뒤늦게 발견한 과정이 아쉽다. QQQ 모집단으로 모멘텀 방식을 확장하고, 한국 고배당의 방어 효과와 반도체 집중을 구분하며 하락·횡보·상승·재진입에 유용한 조건부 정책을 탐구하자. ETF 연구 자체로 끝내지 말고 기업 특성과 개별주로 연결하자.
**R:** [IAR 실행 인계](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7451090802): 12/6 12:18 KST 단회 실행, 검토 SHA 43235e1a, 승인 4c860bec, 잠금 iar-etf-v1-execution-lock, 결과 해시 502242b3… . 공개 인계는 실행·보존을 확인하며 숫자는 소유자용 Cloud 보고 범위. 소유자 보고 요지상 SPMO는 SPY 대비 우호적이지만 QQQ와 비교하면 열위이고 통계적 확증은 없었다.
**H:** 실운용 상품의 넓은 선별, 위험조정 모멘텀, 시총×점수, 낮은 갱신 빈도는 기존 Top5 월간 랭킹과 다른 구현 가설을 낳았다. 그러나 ETF 성과 자체가 위험조정 모멘텀의 독립 기여를 증명하지 않는다.
**R:** [Mission 04](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7455665585) 동일가중 위험조정 선별 개선, 공시 비중/종목 식별에 따라 결과 역전. [Mission 05](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7456776185) Nasdaq-100 효력일별 구성·클래스·정산 자료 미확보로 개별주 이전 종료.
**R:** #404 국면 탐색, #405 구성 사다리(동일가중 열세, B5 반도체 평균 59%), #406 귀속(OCF/P 노출 통제 후 −0.20%p, CI 0 포함, 업종 배분 기여), #407 산업 배분/지주사 대조(7개 중 전 관문 통과 0, 시작월 민감).
**Q:** 국면별 방어·재진입과 구조적 기회를 구별할 수 있는가? 노출 맞춘 후에도 신호가 남는가?

## 12월 6~7일 — 진짜 경제정보, 기대 괴리, 음의 예측력

**R:** [#408](https://github.com/jaehojung1879-netizen/Investment/pull/408) 가격은 공개 영업이익을 3~7개월 선행, 미반영 실적변곡 사건은 12개월 KODEX 대비 평균 −15.3%(n=30, CI [−26.0,−4.2]). 산업 모멘텀 추가 가치 0/6 조건. **H:** 눈에 보이는 실적 변곡이 뒤늦은 정보일 수 있다.
**R:** [#409](https://github.com/jaehojung1879-netizen/Investment/pull/409) 과거 정상 이익 기반 요구이익 필터는 모멘텀 대비 −7.04%p(구간 0 포함). 방산은 높은 기대에도 상승, 석유화학은 싼 PER에도 장기 하락. 숏 별도 실증 N1/N2는 홀드아웃 overlay CI 0 포함, N3 반대 방향; 최악 pair drawdown −58.5%, 대차비용 가정, 숏 해석 PC1 정정. **H:** 실패한 롱의 단순 부호 반전은 알파가 아니다. 회피·축소와 실현 가능한 숏을 별개로 검증한다.
**R:** [#410](https://github.com/jaehojung1879-netizen/Investment/pull/410) 수출액·설비투자 대리지표 기반 약세 8건은 12m +5.6%, 24m +35.5% 초과(예상 반대); 국내 CAPEX 내생성, 수출 금액의 가격 효과, 과거 마진 범위의 구조 변화 누락. [#411](https://github.com/jaehojung1879-netizen/Investment/pull/411) 실제 공시 6사례 대조, 경제 상태가 바뀐 4건 방향 일치, 2건 범위 축소+실현 포함, 반도체 2건 실현 상단 돌파, 롱 0. 사후 선택 사례이고 두 코드 결함 및 단위 문제 남음.
**R:** Codex [Mission 06](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7457837253) 고객 CAPEX·채택 제품·출하·다년 구매 의무와 가격 조건을 구분. [Phase 6B 인계](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7467488335) 26개 공개자료, 동일 단위 이익 비교 미확립. [Claude v1 요청](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7467514762)은 정보일 이전 입력 확충. 실현값은 채점 전용.
**U (12/6~7):** AI의 가치란 광대한 기존 학술/투자 지식의 접근·이해·연결·검증이다. 새로운 경제 원리를 발명할 필요는 없다. 기존 결과 못지않게 대화의 사고 변화가 중요하다.
**R:** [Academic Industry Alpha Transfer](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7467786615) 일곱 원문과 OSAP 검산. Cohen–Frazzini 고객 수익률 전이의 원문형 발표 후 성과 감쇠에도 방향성, 상위 롱·SPY 대비 경제성은 미확립. 산업 간 대리 네트워크 신호는 약함. 최신 PIT 링크·실제 비용·노출 통제 필요.
**H:** 직접 경제 연결(고객→공급사)과 시장 가격 정보의 전이, 계약·물량·가격에서 이익으로의 전달을 결합할 가치가 있다. 1년 이익에 고정 PER을 적용하는 단순 요구이익은 다년 구조적 성장과 할인율을 잘못 다룰 수 있다. 예측 가능한 경제 상태의 존재, 시장 기대와 차이, 실제 자본 배분의 순성과를 별도로 입증해야 한다.
**Q:** 고객 수익의 선행성이 일반 산업/기업 모멘텀을 통제해도 남는가? 공개 당시 공급망·실적 전망·실현 자료로 이를 재현할 수 있는가? 명확한 구조적 호황/공급과잉의 경우에만 투자 기회가 존재하는가? 어떤 경우는 아예 판단을 유보해야 하는가?

## 갱신 방식

새로운 경제적 통찰·반증·소유자 방향 전환이 있을 때 날짜/대화 제목(확인 시)/U/R/H/Q/원 연구 링크를 한 항목 추가한다. 기존 해석은 삭제하지 않고 정정과 이유를 덧붙인다. 일일 PR 상태 복제는 하지 않는다. [현재 방향](CURRENT-DIRECTION.md)은 최신 의사결정용, [철학](RESEARCH-PHILOSOPHY.md)은 장기 목적용이다.
