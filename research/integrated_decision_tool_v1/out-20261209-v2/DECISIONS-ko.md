# 통합 판단 도구 출력 (2026-12-09)

신호일: KR 2026-12-01, US 2026-12-07. RESEARCH_DECISIONS_NOT_TARGET_WEIGHTS_NOT_A_BACKTEST.

| 수준 | 종목 수 |
|---|---:|
| 1 | 1 |
| 2 | 16 |
| 3 | 29 |
| 4 | 16 |
| 5 | 5 |

## 직접 보유 판정 (수준 1~2)

| 시장 | 종목 | 수준 | 행동 | 그룹 경로 | 군집 | 조건 |
|---|---|---:|---|---|---|---|
| KR | SK하이닉스 (000660.KS) | 1 | BUY_ADD | KR_K4_GROUP | AI_MEMORY | LTA 가격 범위의 하한·상한 값은 영업비밀이라 공개되지 않을 가능성이 높다. 그래서 이를 승격 조건에서 빼고 F3(커버리지)과 F1(실측 계약가)로 대신 점검한다.; 1Q27 실제 계약가가 0% 이상인지 확인한다(현재 TrendForce 전망은 +3~8%).; 2027년 주주환원 정책이 공시되면 shareholderCash를 다시 계산한다.; 그룹 장부는 #409에 따라 이 판단과 무관하게 FOLLOW_GROUP_REBALANCE를 유지한다. 이 판단은 직접 장부(direct book)에만 적용한다. |
| KR | 기아 (000270.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP |  | 4Q26 실적: 보증비 평가·환율 환입 등 일회성을 뺀 경상 영업이익률 5% 이상(이전 조건 ‘관세 후 8% 이상’은 3Q 5.8%, 9M 7.1%로 미충족이며, 1년 내 8%는 bull 가정으로 하향 조정); 4Q26말 연결 순현금 18조원 이상 유지(IR 원문으로 확인); FY2026 DPS 6,800원 이상 및 2027 자사주 매입·소각 계획 공시; 2027 영업이익 가이던스 7조원 이상 |
| KR | 삼성전자 (005930.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | AI_MEMORY | 2027년 1월 이사회의 잔여 2026 환원이 55조원 이상이고, 보통주 기준 현금배당 또는 보통주 소각 규모가 확인될 것(F3); 4Q26 확정실적에서 DS 영업이익이 90조원 이상이고, 2027년 HBM 완판·합의가격이 유지될 것(F2, F5); 2027년 시설투자 계획이 FCF 환원 기준액을 크게 깎지 않는 수준일 것(F4); 직접 장부 비중은 그룹 장부(5.46%)와 KODEX 200 내 삼성 비중을 합산한 총 노출로 관리하고, 시장 타이밍 판단으로 정당화하지 않을 것(#415) |
| KR | SK텔레콤 (017670.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | KR_TELECOM | 2026년 FCF(설비투자·리스 원금·SK하이퍼 출자 차감)가 배당총액 약 7,130억원 이상(4Q26 실적·사업보고서로 확인); 해킹 관련 소송 충당금·우발부채 1,000억원 미만(2026 사업보고서 주석으로 확인); 1Q27 주주환원 정책이 연 DPS 3,320원 이상을 유지하고, 앤트로픽 매각 대금의 환원 원칙을 제시; 직접 장부 편입은 위 세 조건 충족 후에만 판단. 그룹 장부는 FOLLOW_GROUP_REBALANCE 유지(#409) |
| KR | 신한지주 (055550.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | KR_BANKS | 2026년말 CET1 13.1% 이상(롯데손보 인수 반영 후) — 2027-02 공시로 확인; 2027년 총주주환원율 50% 이상과 DPS +10% 이상 계획 확인(결산배당 증액 여부 포함); 4Q26·FY26 이익을 일회성(사옥 매각익, 채권 평가) 제외 기준으로 확인해 경상 ROE 9% 이상; 핵심 수치(CET1, 이익, 환원액)를 신한지주 IR·DART 원문으로 재확인(이번에는 IR 페이지 접속 실패로 보도·트랜스크립트에 의존) |
| KR | LG전자 (066570.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | AI_INFRA_POWER_COOLING | 2026 지배주주 순이익 2.0조원 이상 확인(2026 사업보고서, 2027-03). 1Q 약 0.82조, 2Q 0.668조(증권사 인용)에 3Q 순이익 0.708조(지배 구분 미확인)를 더하면 누적 2조 부근이며, 4Q 손익에 따라 결정됨; AIDC 수주의 2027 매출 인식 확인: 회사가 리드타임 6~9개월과 2027 매출 1조원 조기 달성을 언급했다(컨콜, 2차 출처). 이제 1Q27 ES 매출에서 실제 인식을 확인해야 함; 4Q26 잠정실적이 LGE-F3를 넘는 경우 원인 분해: 계절성·이노텍·일회성 비용이면 유지, HS·VS 본업 마진 훼손이면 하향 |
| KR | KODEX 200 (069500.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | 독립 | KR_MEMORY_SEMICONDUCTOR | [FUTURE_EVENT] 메모리 하강이 2028년 이전에 시작되는지 여부(계약가 하락 전환, 재고일수 상승). 하방 시나리오와 비중 판단의 재료이며 매수를 막는 조건이 아니다. (by 2027-12-31); [FUTURE_EVENT] 삼성전자·SK하이닉스 4Q26 실적과 2027 가이던스. (by 2027-01-31) |
| KR | KB금융 (105560.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | KR_BANKS | 2026년 연말 CET1 확정치 13% 이상(가능하면 13.5% 이상). 9월 말 잠정치 13.80%이고, 과징금과 예보료 영향은 약 −15~20bp로 추정; 2027년 1차 환원 규모 2조원 이상, 공식 기반 환원 프레임 유지(신임 회장 체제에서 재확인); 2026 결산 보통주 ROE(신종자본 배당 차감) 11% 이상. 3분기 일회성(이연법인세 환급)을 제외한 기준 |
| KR | HD현대일렉트릭 (267260.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | KR_K4_GROUP | POWER_EQUIPMENT | 4Q26 신규 수주 0.8억달러가 아니라 8억달러 이상, 수주잔고 85억달러 이상 유지(F1/F2); 울산 증설 가동 후 4Q26·1Q27 영업이익률 22% 이상(F3); LTA B·C·D 체결 공시 또는 회사 IR에서 진척 확인(F4); DART 원문으로 3Q26 실적, 배당 총액, 순현금을 primary로 확인 |
| KR | 오리온 (271560.KS) | 2 | OBSERVE_UNTIL_CONDITIONS | 독립 |  | Confirm 2026-09 consolidated cash, short-term financial assets, borrowings and lease liabilities from the DART 3Q26 report (the secondary aggregator shows ₩1.0661tn and zero borrowings).; Confirm 3Q26 and 9M26 regional sales and OP and controlling-shareholder net income from Orion's own earnings release.; Confirm from filings whether the extra LigaChem Bio investment (reported ₩125bn) was made, its amount, and the equity-method loss. |
| US | AbbVie (ABBV) | 2 | OBSERVE_UNTIL_CONDITIONS | US_MOMENTUM_ETF | US_PHARMA | 4Q26 실적에서 2027 매출 성장 가이던스가 고한 자릿수 이상이고(F2 미달 아님), 조정 EPS 중간값(IPR&D 제외)이 $15.5 이상일 것(F3).; 2027-02-01 CMS IPAY 2029 목록에서 Rinvoq 선정 여부를 확인할 것. 선정되면 2029년 이후 Rinvoq 미국 순가격 가정을 다시 계산한다(F4).; 순부채가 $75bn을 넘지 않을 것. 추가 대형 인수를 부채로 조달하는지 점검한다(F5).; 직접 북 편입 여부는 그룹 북 3.4% 노출과 겹친다는 점을 고려해 판단한다. 그룹 북 비중은 이 판단과 무관하게 리밸런스 규칙을 따른다. |
| US | Advanced Micro Devices (AMD) | 2 | REVIEW_BEFORE_BUY | US_MOMENTUM_ETF | AI_COMPUTE | 4Q26 실적(2027년 2월)에서 매출이 $16.49bn(가이던스 하단) 이상이고 재고일수가 3Q보다 낮을 것(AMD-F2, AMD-F3 미발동); 2027 매출 성장 가이던스 60% 이상 유지(AMD-F4 미발동)와 워런트 반영 희석 주식 수 1.76bn주 이하(AMD-F6 미발동); 핵심 고객의 배치 지연·축소를 AMD가 공시하지 않을 것(AMD-F5 미발동); 위 조건을 확인하기 전에는 직접 장부에 매수하지 않는다. 그룹 장부는 그룹 리밸런싱을 따른다(#409) |
| US | Booking (BKNG) | 2 | REVIEW_BEFORE_BUY | 독립 |  | FY2026 운전자본 제외 정상 FCF(OCF − 운전자본 변동 − capex) $80억 이상이 10-K로 확인될 것(현재 TTM 추정 약 $80~82억으로 경계선, 9M 기준으로는 전년보다 감소); 2027 가이던스에서 4Q26 둔화가 일시적임이 확인될 것(room nights 성장 회복, 조정 EPS 성장 10% 이상); AI 예약 채널 참여: ChatGPT 앱, OpenTable–OpenAI 연동, Agoda–Muse로 참여는 확인됨. 승격하려면 AI 경유 예약의 규모나 경제성 공시, 또는 직접 유입 60% 이상 유지가 필요; FTC 합의 총액이 $20억 이하이고 영업 관행 제한이 없을 것 |
| US | EOG Resources (EOG) | 2 | OBSERVE_UNTIL_CONDITIONS | US_MOMENTUM_ETF | US_ENERGY | 2027 계획 FCF가 WTI $60 가정(또는 회사 민감도로 환산한 값)에서 $5bn 이상; 4Q26 자사주 매입 $1bn 이상, 2026 연간 환원이 FCF의 70% 이상; 2027 설비투자 가이던스 중간값 $7.2bn 이하(Janus 포함) |
| US | Micron Technology (MU) | 2 | OBSERVE_UNTIL_CONDITIONS | US_MOMENTUM_ETF | AI_MEMORY | 2026-12-17 FQ1'27 실적: 매출 600억달러 이상, 그리고 FQ2 가이던스 QoQ 증가(MU-F1, F2); SCA 하한 가격 밴드와 고객 예치금 수치를 1차 원천(10-K 또는 prepared remarks 원문)으로 확인; HBM 수치 공개 또는 HBM4/4E 출하 비중 확인(HBM 가이던스 조건 승계); AI 메모리 군집(그룹 장부 + NDX 모멘텀 + 한국 메모리)의 합산 노출 한도 안에서만 직접 장부 추가 |
| US | Invesco S&P 500 Momentum ETF (SPMO) | 2 | OBSERVE_UNTIL_CONDITIONS | 독립 |  | [FACT_VERIFICATION] Invesco 원문(펀드 페이지 또는 팩트시트)에서 forward P/E 17.91, P/E 18.52, 상위 보유 비중(2026-12-07 기준)을 직접 확인. 이번 분석에서는 검색 요약과 stockanalysis 2차 출처로만 확인했고, Invesco 페이지는 본문 파싱에 실패함 (by 2026-12-16); [FACT_VERIFICATION] FactSet Earnings Insight 2026-12-04 원문에서 S&P 500 forward P/E 17.5와 CY2027 EPS 427.70 USD를 확인. PDF 파싱에 실패해 검색 요약으로만 확인함 (by 2026-12-16); [FACT_VERIFICATION] S&P DJI 지수 방법론에서 개별 종목 상한(약 9%)과 모멘텀 산출 기준일을 확인. 지수 페이지 접근이 403으로 거부됨 (by 2027-01-31); [FUTURE_EVENT] 2027-03-19 재구성에서 메모리군 비중이 어떻게 바뀌는지는 약세 시나리오와 비중 판단의 재료이며, 매수를 막는 조건은 아님 (by 2027-03-22) |
| US | SPDR S&P 500 ETF Trust (SPY) | 2 | OBSERVE_UNTIL_CONDITIONS | 독립 |  | [FUTURE_EVENT] NVIDIA가 연장 기한(2026-12-09)까지 3분기 10-Q를 제출하는지, 이후 8-K Item 4.02(과거 재무제표 비신뢰)가 나오는지. 나오면 SPY 판정은 유지하되 bear 비중 판단과 AI 공급망 집중 노출을 재검토한다. (by 2026-12-31); [FUTURE_EVENT] 2027년 1~2월 4분기 실적 시즌의 하이퍼스케일러 2027년 설비투자 가이던스와 CY2027 바텀업 EPS 변화(F1). (by 2027-02-28); [FACT_VERIFICATION] 지수 forward EPS·CY2026/CY2027 EPS 수치를 S&P Dow Jones Indices 공식 지수 이익 자료(1차 원천)로 대조한다. 이번 분석은 FactSet 집계(2차)와 State Street 공시(1차, FY1 P/E 18.82)를 함께 썼다. (by 2027-01-15) |

## 군집 중복(수준 1~2)

- AI_MEMORY: 000660.KS, 005930.KS, MU
- KR_BANKS: 055550.KS, 105560.KS

## 검토 대기열

- KR: 한국콜마(161890.KS), 팬오션(028670.KS), F&F(383220.KS), GS건설(006360.KS), 미스토홀딩스(081660.KS), 한화비전(489790.KS), 대한조선(439260.KS), 금호타이어(073240.KS), HD현대마린엔진(071970.KS), IPARK현대산업개발(294870.KS), LX인터내셔널(001120.KS), CJ CGV(079160.KS), HS효성첨단소재(298050.KS), SK(034730.KS), 삼성바이오로직스(207940.KS)
- US: PM(PM), Amgen(AMGN), DELL(DELL), Texas Instruments(TXN), CRWD(CRWD), GILD(GILD), MRNA(MRNA), ConocoPhillips(COP), Union Pacific Corporation(UNP), Phillips 66(PSX), DE(DE), MO(MO), CB(CB), Target Corporation(TGT), Pfizer(PFE)

## 이전 판정 대비 변경

| 종목 | 이전 | 현재 | 사유 |
|---|---:|---:|---|
| 기아 (000270.KS) | 3 | 2 | 조건부: 4Q26 실적: 보증비 평가·환율 환입 등 일회성을 뺀 경상 영업이익률 5% 이상(이전 조건 ‘관세 후 8% 이상’은 3Q 5.8%, 9M 7.1%로 미충족이며, 1년 내 8%는 bull 가정으로 하향 조정); 4Q26말 연결 순현금 18조원 이상 유지(IR 원문으로 확인); FY2026 DPS 6,800원 이상 및 2027 자사주 매입·소각 계획 공시; 2027 영업이익 가이던스 7조원 이상 |
| SK하이닉스 (000660.KS) | 2 | 1 | 논거·증거 충분 |
| 대한항공 (003490.KS) | None | 3 | 관찰 |
| 삼성전자 (005930.KS) | 3 | 2 | 조건부: 2027년 1월 이사회의 잔여 2026 환원이 55조원 이상이고, 보통주 기준 현금배당 또는 보통주 소각 규모가 확인될 것(F3); 4Q26 확정실적에서 DS 영업이익이 90조원 이상이고, 2027년 HBM 완판·합의가격이 유지될 것(F2, F5); 2027년 시설투자 계획이 FCF 환원 기준액을 크게 깎지 않는 수준일 것(F4); 직접 장부 비중은 그룹 장부(5.46%)와 KODEX 200 내 삼성 비중을 합산한 총 노출로 관리하고, 시장 타이밍 판단으로 정당화하지 않을 것(#415) |
| S-Oil (010950.KS) | None | 4 | 현재 가격 매력 부족 |
| HMM (011200.KS) | None | 3 | 관찰 |
| SK텔레콤 (017670.KS) | None | 2 | 조건부: 2026년 FCF(설비투자·리스 원금·SK하이퍼 출자 차감)가 배당총액 약 7,130억원 이상(4Q26 실적·사업보고서로 확인); 해킹 관련 소송 충당금·우발부채 1,000억원 미만(2026 사업보고서 주석으로 확인); 1Q27 주주환원 정책이 연 DPS 3,320원 이상을 유지하고, 앤트로픽 매각 대금의 환원 원칙을 제시; 직접 장부 편입은 위 세 조건 충족 후에만 판단. 그룹 장부는 FOLLOW_GROUP_REBALANCE 유지(#409) |
| 코웨이 (021240.KS) | None | 3 | 관찰 |
| 삼성E&A (028050.KS) | None | 3 | 관찰 |
| 한국가스공사 (036460.KS) | None | 4 | 현재 가격 매력 부족 |
| 한미반도체 (042700.KS) | None | 4 | 현재 가격 매력 부족 |
| 포스코인터내셔널 (047050.KS) | None | 3 | 관찰 |
| 신한지주 (055550.KS) | 3 | 2 | 조건부: 2026년말 CET1 13.1% 이상(롯데손보 인수 반영 후) — 2027-02 공시로 확인; 2027년 총주주환원율 50% 이상과 DPS +10% 이상 계획 확인(결산배당 증액 여부 포함); 4Q26·FY26 이익을 일회성(사옥 매각익, 채권 평가) 제외 기준으로 확인해 경상 ROE 9% 이상; 핵심 수치(CET1, 이익, 환원액)를 신한지주 IR·DART 원문으로 재확인(이번에는 IR 페이지 접속 실패로 보도·트랜스크립트에 의존) |
| LG씨엔에스 (064400.KS) | None | 3 | 관찰 |
| LG전자 (066570.KS) | None | 2 | 조건부: 2026 지배주주 순이익 2.0조원 이상 확인(2026 사업보고서, 2027-03). 1Q 약 0.82조, 2Q 0.668조(증권사 인용)에 3Q 순이익 0.708조(지배 구분 미확인)를 더하면 누적 2조 부근이며, 4Q 손익에 따라 결정됨; AIDC 수주의 2027 매출 인식 확인: 회사가 리드타임 6~9개월과 2027 매출 1조원 조기 달성을 언급했다(컨콜, 2차 출처). 이제 1Q27 ES 매출에서 실제 인식을 확인해야 함; 4Q26 잠정실적이 LGE-F3를 넘는 경우 원인 분해: 계절성·이노텍·일회성 비용이면 유지, HS·VS 본업 마진 훼손이면 하향 |
| 코스맥스 (192820.KS) | None | 3 | 자료 부족(UNKNOWN): 판정 보류 |
| HD현대일렉트릭 (267260.KS) | 3 | 2 | 조건부: 4Q26 신규 수주 0.8억달러가 아니라 8억달러 이상, 수주잔고 85억달러 이상 유지(F1/F2); 울산 증설 가동 후 4Q26·1Q27 영업이익률 22% 이상(F3); LTA B·C·D 체결 공시 또는 회사 IR에서 진척 확인(F4); DART 원문으로 3Q26 실적, 배당 총액, 순현금을 primary로 확인 |
| 오리온 (271560.KS) | 3 | 2 | 조건부: Confirm 2026-09 consolidated cash, short-term financial assets, borrowings and lease liabilities from the DART 3Q26 report (the secondary aggregator shows ₩1.0661tn and zero borrowings).; Confirm 3Q26 and 9M26 regional sales and OP and controlling-shareholder net income from Orion's own earnings release.; Confirm from filings whether the extra LigaChem Bio investment (reported ₩125bn) was made, its amount, and the equity-method loss. |
| BGF리테일 (282330.KS) | None | 3 | 관찰 |
| 효성티앤씨 (298020.KS) | None | 3 | 자료 부족(UNKNOWN): 판정 보류 |
| 효성중공업 (298040.KS) | 5 | 4 | 현재 가격 매력 부족 |
| 대덕전자 (353200.KS) | None | 3 | 관찰 |
| AbbVie (ABBV) | None | 2 | 조건부: 4Q26 실적에서 2027 매출 성장 가이던스가 고한 자릿수 이상이고(F2 미달 아님), 조정 EPS 중간값(IPR&D 제외)이 $15.5 이상일 것(F3).; 2027-02-01 CMS IPAY 2029 목록에서 Rinvoq 선정 여부를 확인할 것. 선정되면 2029년 이후 Rinvoq 미국 순가격 가정을 다시 계산한다(F4).; 순부채가 $75bn을 넘지 않을 것. 추가 대형 인수를 부채로 조달하는지 점검한다(F5).; 직접 북 편입 여부는 그룹 북 3.4% 노출과 겹친다는 점을 고려해 판단한다. 그룹 북 비중은 이 판단과 무관하게 리밸런스 규칙을 따른다. |
| Advanced Micro Devices (AMD) | None | 2 | 재분석 필요(분석자 임계 초과): 조건부: 4Q26 실적(2027년 2월)에서 매출이 $16.49bn(가이던스 하단) 이상이고 재고일수가 3Q보다 낮을 것(AMD-F2, AMD-F3 미발동); 2027 매출 성장 가이던스 60% 이상 유지(AMD-F4 미발동)와 워런트 반영 희석 주식 수 1.76bn주 이하(AMD-F6 미발동); 핵심 고객의 배치 지연·축소를 AMD가 공시하지 않을 것(AMD-F5 미발동); 위 조건을 확인하기 전에는 직접 장부에 매수하지 않는다. 그룹 장부는 그룹 리밸런싱을 따른다(#409) |
| Booking (BKNG) | 3 | 2 | 재분석 필요(분석자 임계 초과): 조건부: FY2026 운전자본 제외 정상 FCF(OCF − 운전자본 변동 − capex) $80억 이상이 10-K로 확인될 것(현재 TTM 추정 약 $80~82억으로 경계선, 9M 기준으로는 전년보다 감소); 2027 가이던스에서 4Q26 둔화가 일시적임이 확인될 것(room nights 성장 회복, 조정 EPS 성장 10% 이상); AI 예약 채널 참여: ChatGPT 앱, OpenTable–OpenAI 연동, Agoda–Muse로 참여는 확인됨. 승격하려면 AI 경유 예약의 규모나 경제성 공시, 또는 직접 유입 60% 이상 유지가 필요; FTC 합의 총액이 $20억 이하이고 영업 관행 제한이 없을 것 |
| Comcast (CMCSA) | 5 | 4 | 현재 가격 매력 부족 |
| Chevron Corporation (CVX) | None | 3 | 관찰 |
| EOG Resources (EOG) | None | 2 | 조건부: 2027 계획 FCF가 WTI $60 가정(또는 회사 민감도로 환산한 값)에서 $5bn 이상; 4Q26 자사주 매입 $1bn 이상, 2026 연간 환원이 FCF의 70% 이상; 2027 설비투자 가이던스 중간값 $7.2bn 이하(Janus 포함) |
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
| KODEX 200 (069500.KS) | None | 2 | 논거는 지지하나 원문 확인 전(증거 충분성 미달) |
| Invesco S&P 500 Momentum ETF (SPMO) | None | 2 | 조건부: [FACT_VERIFICATION] Invesco 원문(펀드 페이지 또는 팩트시트)에서 forward P/E 17.91, P/E 18.52, 상위 보유 비중(2026-12-07 기준)을 직접 확인. 이번 분석에서는 검색 요약과 stockanalysis 2차 출처로만 확인했고, Invesco 페이지는 본문 파싱에 실패함 (by 2026-12-16); [FACT_VERIFICATION] FactSet Earnings Insight 2026-12-04 원문에서 S&P 500 forward P/E 17.5와 CY2027 EPS 427.70 USD를 확인. PDF 파싱에 실패해 검색 요약으로만 확인함 (by 2026-12-16); [FACT_VERIFICATION] S&P DJI 지수 방법론에서 개별 종목 상한(약 9%)과 모멘텀 산출 기준일을 확인. 지수 페이지 접근이 403으로 거부됨 (by 2027-01-31); [FUTURE_EVENT] 2027-03-19 재구성에서 메모리군 비중이 어떻게 바뀌는지는 약세 시나리오와 비중 판단의 재료이며, 매수를 막는 조건은 아님 (by 2027-03-22) |
| SPDR S&P 500 ETF Trust (SPY) | None | 2 | 논거는 지지하나 원문 확인 전(증거 충분성 미달) |
