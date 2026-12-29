# 투자 철학·선행연구 통합 · 검증하지 않은 경제 메커니즘

2026-11-29 · `LITERATURE_REVIEW_NOT_REPLICATION` · 로컬 재현은 산술 1건(버핏 2007 증분 수익률)뿐이다.

## 1. 확인한 원천과 접근 수준

| 원천 | 접근 | 확인한 내용 | 원장 |
|---|---|---|---|
| Buffett, Berkshire 2007 Letter "The Great, the Good and the Gruesome" | **원문 전문**(PDF SHA-256 `8288aa8a…cfa`) | 해자가 높은 투하자본 수익을 보호. 빠르고 지속적으로 변하는 산업은 제외. See's: 1972 이후 추가 자본 3,200만 달러, 세전이익 합계 13.5억 달러. FlightSafety: 세전 1.11억 → 2.70억 달러, 증분 투자 5.09억 달러 | RP-019, RP-020 |
| Marks, "The Most Important Thing"(2003), "Risk Revisited"(2014) | **원문 전문** | "The most important thing … is the relationship between price and value." 투자자가 두려워하는 것은 변동성이 아니라 영구 손실 가능성 | RP-024 |
| Damodaran, Investment Valuation 2판 11장 | **원문 전문** | 안정 ROC 시나리오에서 Expected Growth EBIT = Reinvestment Rate × Return on Capital. ROC가 변하면 추가 항 필요 | RP-021 |
| Frazzini·Kabiller·Pedersen, Buffett's Alpha(FAJ 2018) | 출판사 요약 | 약 1.6배 레버리지, Sharpe 0.76, 안전주 레버리지가 성과를 상당 부분 설명 | RP-013 |
| Asness·Frazzini·Pedersen, Quality Minus Junk(RAST) | 워킹페이퍼 요약 | 품질 = 수익성·성장·좋은 경영. 품질 가격은 시기마다 다르며, 품질이 쌀 때 이후 QMJ 수익이 높다 | RP-020 반대 조건 |
| Coibion·Gorodnichenko(AER 2015) | 초록 | 정보 경직성과 일치하는 광범위한 증거. 수정 → 오차 회귀식은 초록에 없음 | RP-014 |
| Bordalo·Gennaioli·Ma·Shleifer(AER 2020) | 초록 | 개인은 과잉반응, 컨센서스는 과소반응 | RP-014 |
| Greenwood·Hanson, Waves in Ship Prices and Investment(NBER 19246) | 초록 | 이익 평균회귀 대비 선박 가격 과변동, 높은 현재 이익 → 낮은 미래 수익, 과잉 외삽·경쟁사 투자 반응 무시 | RP-005 메커니즘 맥락 |
| Hou·Xue·Zhang, Replicating Anomalies(NBER 23394) | 초록 | 447개 중 286개(64%) 5% 수준 비유의, t>3 기준 380개(85%) | 다중검정 경계 |
| Berk·Green(NBER 9275 / JPE 2004) | 초록 | 자금 경쟁과 규모 수익 체감으로 액티브 펀드가 수동 벤치마크를 넘지 못함 | 기관 규모 제약 |
| Mauboussin·Rappaport, Expectations Investing | 출판사 홈페이지 | 현재 주가에 내재한 현금흐름 기대를 시장 자체의 가격 모형으로 읽는다 | RP-015 |
| Hoberg·Phillips(JF 2010), McLean·Pontiff(JF 2016), Bessembinder(JFE 2018), Martineau(CFR 2022), Fama·French(JFE 2015) | **접근 실패**(403·리다이렉트) | 수치 인용 없음 | 기존 Registry 인용만 유지 |

## 2. 기존 Investment 연구가 충분히 검증하지 않은 메커니즘

| 메커니즘 | 원천 | 로컬 상태 | 왜 공백인가 | 최소 검증 |
|---|---|---|---|---|
| 재투자 수익률·증분 ROIC의 지속성 | 버핏 2007, Damodaran 11장 | 미검증. KR ROIC/FCF 의미 `DEFERRED_SOURCE_OR_SEMANTICS` | 기존 연구는 수익성 **수준**만 팩터로 썼고 증분 자본 대비 이익 증분은 측정하지 않음 | 다음 연도 ROIC·이익 성장을 산업 평균회귀 기준과 비교(가격 미사용) |
| 경쟁우위 지속 기간 | 버핏 2007, Mauboussin | 미검증 | 해자 측정 정의 없음 | ROIC 초과분의 반감기를 산업별로 측정 |
| 가격 내재 기대와 실현의 차이 | Mauboussin·Rappaport, Marks(가격-가치) | 설계만(RP-015) | 당시 컨센서스 차단, 역DCF는 가정 격자 | 격자 폭이 좁은 기업만 대상으로 실현 FCF와 비교 |
| 경쟁 공급 반응 | Greenwood·Hanson | #355 보조 방향성만 | 당시 업종·경쟁사 공급 원천 없음 | 제품 단위 공급 자료 확보 후 |
| 정보 반영 경직성(집계 수준별) | CG 2015, BGMS 2020 | ER-G1 STOP, M0/M1 미실행 | 실현치 미결합 | M0 vs M1 사전등록(별도 승인) |
| 기관 규모·유동성 제약 | Berk·Green | 미검증 | 소형주 PIT 유니버스 없음(Registry D) | 중형주 원천 구축 후 |

## 3. 생존편향과 반대 증거

- 성공한 투자자만 연구하면 같은 원칙을 따르고 실패한 투자자가 표본에서 빠진다. 버핏·막스 원칙은 이 원장에서 `EXTERNAL_HYPOTHESIS` 또는 `CONTEXT_ONLY`이며 성과 증거로 쓰지 않는다.
- Buffett's Alpha 요약 자체가 성과의 상당 부분을 저렴·안전·품질 노출과 저비용 레버리지로 설명한다. 즉 "철학"의 일부는 이미 체계적 요인으로 환원되며, 이 저장소의 4개 팩터 슬리브 연구(v2.19–v2.21)가 부호 불안정으로 닫혔다.
- QMJ 요약: 품질의 가격이 높을 때는 품질 수익이 낮다. 품질 = 초과수익 직접 연결은 금지(RP-020 `prohibitedInference`).
- Hou·Xue·Zhang: 발표된 이상현상의 64%가 미세 조정 없이 재현되지 않는다. 문헌 가설을 로컬에서 재검증하지 않고 수치로 쓰지 않는다.
- 버핏 원문 자체의 적용 범위: 빠르게 변하는 산업 제외. 메모리 반도체에 해자 가설을 자동 적용하지 않는다(도구 판정 `SCOPE_MISMATCH`).
- Berk·Green: 기량이 있어도 규모가 커지면 초과수익이 사라진다. 개인 투자자의 자유도는 이 제약이 약하다는 가설이지 검증된 우위가 아니다.

## 4. 연구 우선순위(비용 대비 경제적 증분 순)

1. **증분 ROIC 지속성의 실적 예측력**(RP-019/020/021): 가격 없이 실적 관문만으로 검증 가능. 선행 조건은 KR capex·투하자본 의미 검증. 미국은 SEC XBRL로 먼저 가능.
2. **반도체 세그먼트 물량·ASP 원천 적격성**: 체인의 유일한 기업 단위 차단점. DART 원문 파싱은 무료.
3. **전망 수정 M0 vs M1**: 프로토콜 초안이 있다(ER `forecast_protocol_m012.json`). 별도 승인 필요.
4. **역DCF 격자 폭 측정**: 기업별 가정 민감도만 측정하고 실현 비교는 별도 승인.

같은 KR 가격·재무·거래량 정보의 재조합은 Registry A범주로 닫혀 있어 우선순위에 넣지 않았다.
