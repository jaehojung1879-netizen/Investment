# 동태적 경제 추론과 투자 판단

12월 12일 판단일의 기존 #425 공통 장부를 사용했다. FOMC·시장 가격을 예측하는 별도 정책은 추정하지 않았다. 비교한 것은 여덟 기업과 네 ETF에서 **같은 가상 가격 변화**를 적용하고, 기준 기업가치 경로를 유지했을 때와 사건의 영향을 함께 반영했을 때의 차이다. 인과 추정이나 실제 투자성과는 이 연구의 산출물이 아니다.

## 현재 구현이 결정에 전달하는 정보

| 확인한 코드 | 인과 경로와 한계 |
|---|---|
| `manifest-integrated-20261212.json` → `decide.py` → `analyze.py` | 12월 9일 FOMC 목표금리 범위가 공통 사실 패킷으로 들어간다. 데이터 기준일 필터가 있고 기업별 적용 방향은 분석자의 판단이다. 금리 듀레이션·차환 시계·환율·자금조달·금융기관의 신용 손실이 계산 입력으로 바뀌는 연결은 없었다. |
| `discovery.py` · 정보 원장 · 연구 역할 지도 | 날짜·종목·출처가 붙은 산업 공급, 이익 변화, 고객 연결, 자본환원 사건은 독립 발견·검토 우선순위를 바꾼다. 사건 자체는 수익률 신호나 자동 매수 조건이 아니다. 기존 수요·공급 대리지표와 고객 모멘텀의 실패는 이 역할의 한계를 정한다. |
| `decide.py` · 분석 기록 | 기업별 검증 사실의 새 해시, 공시 시각 또는 기존 반증 항목의 변경은 해당 논거를 재검토하게 한다. 공통 시장 문맥만 바뀌면 관련 기업·ETF를 자동 식별하거나 기존 이익 경로를 고치지는 않는다. |
| `compare.py` | 같은 날짜·기간·비용·세금으로 기준 이익 또는 주주 현금, 멀티플과 분배를 비교한다. 가격만 바꾸면 현금흐름은 보존된다. 동일 기간이고 동일한 거시 충격이라는 보장은 별도 가정이 필요하다. |
| `allocate.py` · `policy-v3.json` | SPMO 20%, 종목 5%, 전체 직접 20%, 군집 10%는 시험 중인 위험 가정이다. 증거 등급은 5%와 2.5% 목표에 연결되고, 배수 의존성 감액과 정수주 집행이 있다. 유망성·한계세율·현금여유·공동위험이 특정 비중을 최적으로 만든다는 증거는 없다. ETF 구성 투시는 알려진 비중과 위험 분류에 제한된다. |

경제사건 전망, 영향 추론, 가격에 반영된 기대, 지금 집행할 상대 선택은 서로 다른 판단이다. 이번 입력의 가격 움직임은 조건으로 설정했다. 정책 뉴스 이후 주가가 움직인 이유를 관측 수익률만으로 알아낼 수는 없다.

## 기존 증거가 바꾸는 판단

- **관계가 변할 수 있다.** Lo는 경쟁·적응에 따라 기회가 생성·소멸하는 관점을 제공한다. Lucas의 비판은 정책이 바뀔 때 과거 축약계수가 유지된다는 전제를 경계한다. Soros의 반사성은 가격·조달·투자의 피드백을 가설로 넣을 이유다. McLean–Pontiff의 97개 변수에서 표본 외 성과는 26%, 발표 후는 58% 낮았다. 이를 기존 Investment 프리미엄에 일률적으로 차감할 수 없다. #415 역시 조건부 SPMO 배분을 지지하지 않았다. [Lo](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=602222) · [Lucas](https://ideas.repec.org/a/eee/crcspp/v1y1976ip19-46.html) · [Soros](https://doi.org/10.1080/1350178X.2013.859415) · [McLean–Pontiff](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2156623)
- **기대 변화는 발표와 다르다.** Campbell–Shiller·Campbell의 뉴스 분해를 이익 및 할인율을 함께 확인하는 회계 틀로 썼다. 단일 사건 일간 주가를 인과적으로 귀속하지 않는다. Andersen 등은 실시간 발표에서 컨센서스 대비 서프라이즈와 시장·상태에 따른 반응을 분석했다. Gürkaynak 등은 연준의 현재 금리와 미래 정책 경로 뉴스를 구분했다. #408은 가격의 실적 선행 가능성을 보였고, #409의 과거 정상 이익 필터는 추가 가치를 입증하지 못했다. [Campbell–Shiller](https://ideas.repec.org/p/nbr/nberwo/2100.html) · [Campbell](https://ideas.repec.org/p/nbr/nberwo/3246.html) · [Andersen 등](https://ideas.repec.org/p/nbr/nberwo/11312.html) · [연준 정책경로 논문](https://www.federalreserve.gov/pubs/feds/2004/200466/200466abs.html) · [#409](../expectation_gap_alpha_v1/REPORT-ko.md)
- **가격 왜곡과 시정 비용을 먼저 검증한다.** Shleifer–Vishny는 투자자 자금 회수로 차익거래가 제약되는 이유를, Brunnermeier–Pedersen은 마진·담보와 시장 깊이의 상호 증폭을 설명한다. Nagel의 단기 반전은 유동성 공급 보상의 한 증거다. 장기 현금흐름이 유지됐다는 증거, 지금의 거래비용, 매도·차환 필요와 별개다. Amiti 등의 2018년 관세 전가는 당시 미국 수입 가격의 관측이며 미래 기업별 최종 소비자 전가율이 아니다. [Shleifer–Vishny](https://shleifer.scholars.harvard.edu/publications/limits-arbitrage) · [Brunnermeier–Pedersen](https://markus.scholar.princeton.edu/publications/market-liquidity-and-funding-liquidity) · [Nagel](https://ideas.repec.org/p/nbr/nberwo/17653.html) · [Amiti 등](https://www.aeaweb.org/articles?id=10.1257/jep.33.4.187)
- **내부 실증의 경계.** #358의 미국 거시 밸류 타이밍은 저평가 및 순수 타이밍 모두 미지지였다. #415 장기 미국 국면 방어는 MDD 약 −55%→−38~−40%와 순CAGR 약 0.8~1.0%p 희생을 교환했다. SPMO 20% 고정은 평가기간 SPY 대비 연 +0.88%p였으나 비중의 최적성이나 상태별 조절을 보여주지 않는다. #410 수출·국내 설비투자 프록시는 실패했다. Phase 6B에서 실제 수주·공급·인도 정보를 써서 이익 추정을 좁힌 사례가 있었으나 투자수익은 확증되지 않았다. 고객·공급사 연결의 주가 전략은 Source Blocked이고, 실제 용량이 고객 주문 또는 공급사 현금으로 이전되는 계약은 여전히 투자 논거에 쓸 수 있다. [#358](../market_valuation_macro_overlay_v1/REPORT-PHASE2-ko.md) · [#415/GS-B1](../grand_synthesis_v1/REPORT-B1-ko.md) · [Phase 6B](../industry_supply_demand_v1/phase6b/REPORT-ko.md)

## 가상 사건의 해석

| 사건 | 당시 기대 대비 가정과 전파 | 재검토할 결정 |
|---|---|---|
| A 관세 | 해당 품목 예상보다 +10%p. 예외·시점·단가·전가·수요·재고, 상대국 대응, 물가와 성장의 정책 경로. F&F의 중국 내수와 Amazon의 유통 마진은 동일한 수입세율이 아니다. | F&F 기업 현금의 충격 범위보다 가상 가격이 더 떨어진 경우만 KODEX 200 일부와 비교할 기회가 생겼다. |
| B 장기 실질금리 | +100bp 및 차환 스프레드 확대. 은행은 예금 베타·대손·자본이 동시에 움직인다. 장기 성장에는 할인과 투자 채산성의 경로가 함께 있다. | 중앙 이익이 덜 약해질 수 있는 KB금융의 방향은 확정되지 않는다. 한국 모형의 삼성전자 추가는 작고 메모리 중복을 늘린다. |
| C AI 투자 확대 | 기대보다 투자 계획 +20%. 칩 공급·가격·믹스 증가와 플랫폼의 자본 선지출 및 회수가 비대칭이다. 자금 수요가 늘면서 회사채 공급·은행·투자자의 자금 재배분 및 공급사 지급도 함께 일어난다. | 한국의 가격 단독 소비재 제안이 반도체 소액 비교로 바뀌었다. 하이닉스 주문은 기존 계약 가격·물량과 기대 반영의 불확실성으로 별도 관찰한다. |
| D AI 투자 축소 | 계획 −25%. 취소·설비 과잉은 HBM·메모리 고정비의 악화이고, 일부 대형 소비 플랫폼에는 투자비 감소와 AI 사용 매출 둔화가 동시에 작용한다. | 삼성전자·하이닉스 가상 가격 하락보다 가치 훼손 범위가 컸다. 가격만 쓴 삼성전자 추가를 제거하고, 독립 이익 경로의 F&F와 기존 메모리 위험 축소를 비교했다. |
| E 이익 훼손 미확인 급락 | 사전 가격 하락을 입력하고, 공급·고객·이익·신용 확인이 가능한 회사와 불가능한 곳을 구분했다. 일시 유동성은 매도 주문·호가·마진·스프레드에 대한 자료가 있어야 식별된다. | F&F·Alphabet 현금 유지라는 조건에서는 가격 괴리가 생겼다. SK하이닉스·Amazon은 명시 불확실로 재심사한다. ETF도 구성 이익과 할인율을 함께 검토한다. |

상세 민감도는 [가상 사건 입력](economic-stress-20261212.json)에 있다. 각 사건에서 기존 주당 이익 또는 주주 현금, 배수, 분배금에 별도 범위를 적용했다. 배수 변화는 할인·위험·성장기간의 합성 민감도다. 기업별 금리 베타나 관측된 차익거래는 추정하지 않았다. 현금 지급시점과 적용 세율은 기존 코드와 같다. FX는 각 회사 현금흐름의 경로에서 평가하며 계좌 원화·달러의 공통통화 변환은 상수로 유지한다. ETF 충격은 공통 시나리오의 상향식 완전 합계가 아니므로 보유 투시와 미분석 구성원의 민감도를 동반한다.

보존 2020년 동시 가격·유동성 충격과 2022년 긴축에서는 회복과 산업 노출이 달랐다. 2025년 4월 관세 발표도 같은 시기 실적 전망·할인·정책변경이 겹친 사례다. 이 자료에서 사건 원인을 확인하되 이미 알려진 수익률로 과거 결정을 재구성해 검증 성과로 세지 않았다. [연준 2020년 금융안정 보고](https://www.federalreserve.gov/publications/2020-may-financial-stability-report-overview.htm) · [미국 2025년 관세 행정명령](https://www.federalregister.gov/documents/2025/04/07/2025-06063/regulating-imports-with-a-reciprocal-tariff-to-rectify-trade-practices-that-contribute-to-large-and)

## 기존 엔진에서 실행 및 인계

```bash
python -m research.integrated_decision_tool_v1.allocate \
  --manifest research/integrated_decision_tool_v1/manifest-integrated-20261212.json \
  --economic-stress research/integrated_decision_tool_v1/economic-stress-20261212.json \
  --stress-output /tmp/idt-economic-stress.json
```

만든 적 없는 결과 경로와 적격 공통 manifest의 비교 산출물을 사용한다. 같은 기업·가격에서 가격만 반영한 대조와 공동 충격을 실행한다. 기존 고정 수익 요구치에서 현금흐름의 현금등가 진입가 변화와, **새** 경쟁 ETF의 기준 IRR에 맞춘 조건부 진입가를 각각 출력한다. 미확인 회사에는 재검토 표시를 붙인다. 공동 약세·기준·강세 전부에서 비용 후 개선하는 순손익을 제시할 수 있을 때만 새 주문 비교가 남는다. 기존 상한은 비교에만 사용한다. 매도대금·보유 현금·신규 입금·정수주·비용·세금의 기존 엔진을 썼다.

Claude의 #292 인계에 따라 12/12 공식 [공통 사실 원장](common-facts-20261212.json)을 canonical manifest에 연결했다. 기존 공개 57개에 공시 17개가 추가됐고 Amazon 조건의 연결도 보존했다. [37개 판단의 공개 요약과 원본 해시](codex-judgments-20261212-public.json)는 경제 판단을 재사용할 수 있으나 정량 오버레이의 대체 파일로 쓰지 않는다. Codex의 830개 종가는 기존 823개 장부 종목 전부와 7개 대조 증권이다. Claude 가격 파일의 바이트 또는 개별 가격 값은 접근하지 못했다. 같은 세션/분모를 확인했고 일치로 간주하지 않았다.

Claude가 원천 권한을 공유하는 Cloud에서 저장소와 같은 상대 경로에 네 비공개 입력을 연결하면 같은 canonical manifest를 실행할 수 있다. `prices`, `commonValuations`, 두 원본 thesisOverlays는 원본 해시 검증 대상으로 두며 전체 모집단 스냅숏 해시 제약도 유지한다. 공개 원장만으로는 결정 장부 재현을 완료했다고 볼 수 없다. 진행 중인 Claude의 E/E−K를 다시 실행하지 않았다. 새 공시·시장 사건은 E와 E−K에 동일한 사실 컷·같은 경제 사건 입력을 사용해야 지식 효과와 분리된다. [Claude 최신 인계](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7650031411)

전향 검증은 다음 실제 사건의 이벤트 시각, 당시 기대 범위, 가격 기록, 영향받는 요소, 반증을 갱신하기 전에 고정한다. 동일 가격의 대조군은 기존 가치 재가격이고 실험군은 바뀐 전제를 반영한다. 같은 현금·세율·ETF 대안으로 준비 완료 시점의 실행 가능한 가격을 비교한다. 6·12·24개월 순복리 초과, 하방 및 거래비용과 실제 이익 경로의 오차를 함께 기록한다. 여러 종목이 노출된 같은 뉴스는 독립 표본 하나다. 운용등록과 역사 재실행에는 기존 승인 경계를 적용한다.

동일 입력 확인용 SHA-256은 다음과 같다. 승인된 환경에서 파일을 받은 뒤 확인한다.

| canonical 입력 | SHA-256 |
|---|---|
| `../outputs/investment-efficiency/prices.json` | `8374ca658d8a821fe8561d1c7452f20c7ea3023199a97463e50878abe3038dd9` |
| `../outputs/investment-efficiency/valuations.json` | `35c3694007ce2fd8fce0e84227423d0cc6788f8cf42b7b60707799c3feb9147f` |
| `../outputs/integrated-decision-v1/candidate-theses.json` | `3072c7139835220eafafaefa7d16bbb41f191f749ab952a23e2427b3a058d644` |
| `../outputs/investment-efficiency/candidate-theses.json` | `59748cb1960438a5bfc37a0297c4b84d462ef981cf22ad6ee02e405f732119de` |
| `../outputs/codex-discovery-v4/snapshot.json` | `6882905fe6b15a08d3b8783852881d3a44d986fafb97e1004adc8a0d2a9b14dc` |
