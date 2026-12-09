# 통합 판단 도구 출력 (2026-12-09)

신호일: KR 2026-12-01, US 2026-12-07. RESEARCH_DECISIONS_NOT_TARGET_WEIGHTS_NOT_A_BACKTEST.

| 수준 | 종목 수 |
|---|---:|
| 1 | 0 |
| 2 | 12 |
| 3 | 30 |
| 4 | 16 |
| 5 | 6 |

## 직접 보유 판정 (수준 1~2)

| 시장 | 종목 | 수준 | 행동 | 그룹 경로 | 군집 | 조건 |
|---|---|---:|---|---|---|---|
| KR | 기아 (000270.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP |  | 4Q26 자동차 부문 순현금과 2027 주주환원 계획; 관세 후 영업이익률 8% 이상 |
| KR | SK하이닉스 (000660.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | AI_MEMORY | HBM 장기계약의 가격 조건(고정/연동·최소구매) 공시 또는 확인; 2027 1Q DRAM 계약가 방향 |
| KR | SK텔레콤 (017670.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | KR_TELECOM | 2026년 FCF(설비투자·리스원금 차감)가 배당총액 약 7,130억원 이상; 해킹 관련 추가 충당금 1,000억원 미만 |
| KR | 신한지주 (055550.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | KR_BANKS | CET1 13.1% 이상 유지와 2027 환원 계획 |
| KR | LG전자 (066570.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | AI_INFRA_POWER_COOLING | 2026 지배주주 순이익 2.0조원 이상 확인(사업보고서); AIDC 수주의 2027 매출 인식 일정 공시 |
| KR | KB금융 (105560.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | KR_BANKS | 연말 CET1 확정치 13% 이상과 2027 1차 환원 규모 |
| KR | HD현대일렉트릭 (267260.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | POWER_EQUIPMENT | 4Q26 수주와 증설 후 마진 |
| KR | 오리온 (271560.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | 독립 |  | 순현금·해외 성장의 공시 원문 확인 |
| US | AbbVie (ABBV) | 2 | OBSERVE_UNTIL_CONDITIONS | US_MOMENTUM_ETF | US_PHARMA | 2027 가이던스 매출 성장 고한 자릿수 이상 |
| US | Booking (BKNG) | 2 | OBSERVE_UNTIL_CONDITIONS | 독립 |  | 운전자본 제외 정상 FCF $80억 이상, AI 예약 채널 참여 |
| US | EOG Resources (EOG) | 2 | OBSERVE_UNTIL_CONDITIONS | US_MOMENTUM_ETF | US_ENERGY | 2027 계획 FCF가 WTI $60 가정에서 $5bn 이상; 4Q 자사주 매입 $1bn 이상 |
| US | Micron Technology (MU) | 2 | OBSERVE_UNTIL_CONDITIONS | US_MOMENTUM_ETF | AI_MEMORY | SEC 자본 분모 정정 확인과 HBM 가이던스; AI 메모리 군집 중복 |

## 군집 중복(수준 1~2)

- AI_MEMORY: 000660.KS, MU
- KR_BANKS: 055550.KS, 105560.KS

## 검토 대기열

- KR: 한국콜마(161890.KS), 팬오션(028670.KS), F&F(383220.KS), GS건설(006360.KS), 미스토홀딩스(081660.KS), 한화비전(489790.KS), 대한조선(439260.KS), 금호타이어(073240.KS), HD현대마린엔진(071970.KS), IPARK현대산업개발(294870.KS), LX인터내셔널(001120.KS), CJ CGV(079160.KS), HS효성첨단소재(298050.KS), SK(034730.KS), 삼성바이오로직스(207940.KS)
- US: PM(PM), Amgen(AMGN), DELL(DELL), Texas Instruments(TXN), CRWD(CRWD), GILD(GILD), MRNA(MRNA), ConocoPhillips(COP), Union Pacific Corporation(UNP), Phillips 66(PSX), DE(DE), MO(MO), CB(CB), Target Corporation(TGT), Pfizer(PFE)

## 이전 판정 대비 변경

| 종목 | 이전 | 현재 | 사유 |
|---|---:|---:|---|
| 기아 (000270.KS) | 3 | 2 | #424는 12-1 음수(#408)와 #409를 일괄 적용해 관찰로 낮췄다. GPT 교정: 가격 방향은 상한이 아니라 반대 근거 속성, #409는 그룹 제외 규칙의 반증 |
| 대한항공 (003490.KS) | None | 3 | 관찰 |
| S-Oil (010950.KS) | None | 4 | 현재 가격 매력 부족 |
| HMM (011200.KS) | None | 3 | 관찰 |
| SK텔레콤 (017670.KS) | None | 2 | 조건부: 2026년 FCF(설비투자·리스원금 차감)가 배당총액 약 7,130억원 이상; 해킹 관련 추가 충당금 1,000억원 미만 |
| 코웨이 (021240.KS) | None | 3 | 관찰 |
| 삼성E&A (028050.KS) | None | 3 | 관찰 |
| 한국가스공사 (036460.KS) | None | 4 | 현재 가격 매력 부족 |
| 한미반도체 (042700.KS) | None | 4 | 현재 가격 매력 부족 |
| 포스코인터내셔널 (047050.KS) | None | 3 | 관찰 |
| 신한지주 (055550.KS) | 3 | 2 | #424는 가치 다리의 금융 회계 부적합을 종목 전체 제약처럼 적용해 관찰로 내렸다. GPT 교정: 회계 부적합은 해당 다리만 차단, 은행 독립 논거는 경쟁 가능 |
| LG씨엔에스 (064400.KS) | None | 3 | 관찰 |
| LG전자 (066570.KS) | None | 2 | 조건부: 2026 지배주주 순이익 2.0조원 이상 확인(사업보고서); AIDC 수주의 2027 매출 인식 일정 공시 |
| 코스맥스 (192820.KS) | None | 3 | 자료 부족(UNKNOWN): 판정 보류 |
| HD현대일렉트릭 (267260.KS) | 3 | 2 | #424 관찰(12-1 −45%) → 가격 방향 상한 제거 |
| 오리온 (271560.KS) | 3 | 2 | #424 독립 가설 상한(관찰) 제거. 증거 충분성으로만 판정 |
| BGF리테일 (282330.KS) | None | 3 | 관찰 |
| 효성티앤씨 (298020.KS) | None | 3 | 자료 부족(UNKNOWN): 판정 보류 |
| 효성중공업 (298040.KS) | 5 | 4 | 현재 가격 매력 부족 |
| 대덕전자 (353200.KS) | None | 3 | 관찰 |
| AbbVie (ABBV) | None | 2 | 조건부: 2027 가이던스 매출 성장 고한 자릿수 이상 |
| Advanced Micro Devices (AMD) | None | 5 | 2026-12-09 Codex 검토: 공개된 3Q 재고 증가율 35.37%가 AMD-F1(>25%)을 이미 충족. 작성 시 서술에 약 35%를 적고도 관측값을 비워 둔 작성 오류. 임계값을 고치지 않고 반증을 적용(수준 5, 직접 장부만; SPMO 그룹 구성은 불변). 재고 증가 원인(MI450 출하 대비 여부)과 완제품·재공품 구성은 미확인 |
| Booking (BKNG) | 3 | 2 | #424 관찰(독립 가설 상한) → 조건부 |
| Comcast (CMCSA) | 5 | 4 | 현재 가격 매력 부족 |
| Chevron Corporation (CVX) | None | 3 | 관찰 |
| EOG Resources (EOG) | None | 2 | 조건부: 2027 계획 FCF가 WTI $60 가정에서 $5bn 이상; 4Q 자사주 매입 $1bn 이상 |
| Comfort Systems USA (FIX) | 5 | 4 | 현재 가격 매력 부족 |
| Johnson & Johnson (JNJ) | None | 4 | 현재 가격 매력 부족 |
| Coca-Cola Company (The) (KO) | None | 4 | 현재 가격 매력 부족 |
| Linde (LIN) | None | 3 | 관찰 |
| Merck (MRK) | None | 3 | 관찰 |
| Palo Alto Networks (PANW) | None | 4 | 현재 가격 매력 부족 |
| PayPal (PYPL) | 5 | 4 | 현재 가격 매력 부족 |
| Visa Inc. (V) | None | 3 | 관찰 |
| Western Digital (WDC) | 5 | 4 | 현재 가격 매력 부족 |
| ExxonMobil (XOM) | None | 3 | 관찰 |
