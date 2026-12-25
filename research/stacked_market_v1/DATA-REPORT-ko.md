# 자료 보고서

받은 날 2026-12-25. 모두 무료 공개 자료다. 원본은 용량과 재배포 조건 때문에 커밋하지 않고 `data/manifest.json`에 파일별 SHA-256을 남겼다(162개). 오늘 시점의 자료라 과거 당시 공개된 값과 다를 수 있다.

## 1. 자산 자료

| 항목 | 원천 | 확인 결과 |
|---|---|---|
| S&P500 | Yahoo ^GSPC + Shiller 배당, 1988년부터 ^SP500TR | 겹치는 438개월에서 공식 지수와 연 -0.08%, 상관 0.9999 |
| 현금 | French 1개월 국채, 이후 FRED TB3MS | 정상 |
| 금 | 프랑크푸르트(1979-01까지), 런던 고시가(2017-04까지), 이후 선물 GC=F | 수준 차이 0.2% 이내. 이음새는 수익률로 연결 |
| 국채 | FRED DGS10으로 만든 10년물 | 실제 지수가 아니라 계산값 |
| 원자재 | AQR 장기 원자재, 2025-05까지 | 이후는 막힘. 그 뒤 추세는 다섯 자산 |
| 일본 주식 | Yahoo ^N225 가격수익 | 배당과 엔 금리가 상쇄된다고 가정 |
| 외환 | BIS 월말 환율 + FRED 단기금리 | 마르크·유로와 엔 |
| 원화 | FRED DEXKOUS(1981-04~), 이전 BIS | 1980년 전은 정부 고시 환율에 가깝다 |
| 해외 장기 | JST R6 연간, French 국가별 월간 | JST는 2020년까지 |

## 2. 추세 펀드 자료

- 명단은 성과를 보기 전에 커밋 `2ae50b5`로 고정했다. 58개 시리즈이며 27개가 사라진 펀드다.
- 2019-07~2026-06 수익은 SEC N-PORT 공시의 공개 사본(HF `trader298/sec-nport`)에서 얻었다. 달마다 중앙값 26.5개다. 오류로 버린 월은 없다.
- Yahoo와 겹치는 펀드의 월수익 상관은 중앙값 0.998이다.
- **예외는 KMLM이다.** 상관이 0.354에 그친다. 공시의 월 순서나 값이 어긋난 것으로 보이나 원인을 밝히지 못했다. Yahoo 값으로 바꿔도 3번 조건 값은 +0.043에서 +0.039%p로 거의 같다.
- 명단의 네 펀드(S000029564, S000038355, S000039100, S000064047)는 폐쇄가 아니라 신탁을 옮기며 번호만 바뀐 것으로 보인다. 규약대로 폐쇄로 셌고, 생존으로 센 값은 `results/c_criterion3_fragility.csv`에 있다.
- 2010-02~2019-06은 Yahoo에 남은 15개 펀드뿐이다. 2010년에는 평균 2.4개라 초기 값은 특히 불안하다. 폐쇄 펀드 누락은 연 1.40%p를 빼서 보정했다.

## 3. DATA_BLOCKED

| 자료 | 상태 | 결과에 미치는 영향 |
|---|---|---|
| 2010~2019년 폐쇄 공모펀드 월수익 | 구하지 못함. 명단만 있는 14개와 Yahoo에서 사라진 종목 | 3번 조건의 가장 큰 약점 |
| sec.gov 원문 | 자동 접근 거부(403) | 공개 사본으로 대체 |
| 웹 보관소의 SEC 과거 명단 | 연결이 끊김. 재시도하지 않음 | 2019년 이전 명단이 불완전 |
| Yahoo ^BCOM | 404 | 2025-06 이후 원자재 추세 없음 |
| Morningstar 2015년 보고서 원문 | 서버 오류 522 | 분류 평균은 검색 요약의 숫자로만 대조. 판정에 쓰지 않음 |
| 예비 결과의 코드와 자산 목록 | 제공되지 않음 | A의 차이 원인은 추정 |
| wisdomtree.com 원문 | 자동 접근 거부(403) | GDE·NTSX 보수는 검색 요약으로 확인 |

## 4. 웹에서 확인한 사실의 출처

- RSST, RSSB 보수·분배: <https://www.returnstackedetfs.com/rsst-return-stacked-us-stocks-managed-futures/>, <https://www.returnstackedetfs.com/rssb-return-stacked-global-stocks-bonds/>
- GDE, NTSX 보수: <https://www.wisdomtree.com/investments/etfs/capital-efficient/gde>, <https://www.wisdomtree.com/investments/etfs/capital-efficient/NTSX>
- 금 ETF 보수: <https://finance.yahoo.com/markets/commodities/articles/spdr-gold-shares-vs-ishares-133502853.html>
- 추세 ETF 보수: <https://www.etfcentral.com/compare-etfs/CTA-vs-DBMF>, <https://koalagains.com/etfs/NYSEARCA/KMLM/competition>
- 해외 레버리지 상품 사전교육: <https://securities.koreainvestment.com/main/customer/notice/Notice.jsp?cmd=TF04ga000002&num=45727>
- 단일종목 레버리지 예탁금: <https://fsc.go.kr/po010105/87403?curPage=2>
- Morningstar 분류 평균(원문 미확인): <http://advisor.morningstar.com/uploaded/pdf/AIO_Quarterly_Q12015_FINAL.pdf>
- 분배율과 수익률은 Yahoo Finance의 조정종가와 분배 기록으로 계산했다.
