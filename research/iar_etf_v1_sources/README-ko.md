# IAR-ETF-v1 Stage A · 고정 원천 영수증

2026-12-06 KST 확보. 관측 결과 확인 없이 마지막 완결 월인 2026-11-30으로 입력 기간을 고정했다. **실제 상장 운용 자료 5/5 NAV·현금 분배, 2/5 시장종가·현금 분배**다. 발행사 NAV/시장종가와 현금 분배 자료를 확보했다. 총수익률·성과표·순위 계산은 0건이다.

| 후보 | 기준 ETF | 일별 NAV / 시장종가 / 현금 행 | 첫 공통 월말 → 마지막 월말 | 월 구간 | 6/12/24/36/48/60개월 비중첩 최대 |
|---|---|---:|---|---:|---|
| PLUS 고배당주 161510 | 069500 | 3,499 / 3,499 / 45 | 2012-08-31 → 2026-11-30 | 171 | 28/14/7/4/3/2 |
| KODEX 고배당주 279530 | 069500 | 2,238 / 2,238 / 43 | 2017-10-31 → 2026-11-30 | 109 | 18/9/4/3/2/1 |
| MTUM | SPY | 3,426 / 0 / 54 | 2013-04-30 → 2026-11-30 | 163 | 27/13/6/4/3/2 |
| SPMO | SPY | 2,538 / 0 / 39 | 2016-10-31 → 2026-11-30 | 121 | 20/10/5/3/2/2 |
| XMMO | SPY | 1,870 / 0 / 30 | 2019-06-28 → 2026-11-30 | 89 | 14/7/3/2/1/1 |

- 월 구간은 두 월말 사이의 달력 슬롯이다. 지역 공통구간은 KR 2017-10-31~2026-11-30(109), US 2019-06-28~2026-11-30(89). 비중첩 수는 통계적 독립성과 검정력의 상한을 검토하는 자료다. 최초 5개 지명 표본을 유지했다. PLUS 자사주매입고배당주(0098N0)와 XSMO는 각각 다른 전략과 규모다. 전체 출시·폐지 ETF 모집단은 미검증이다. [PLUS 상품 비교](https://plusetf.co.kr/insight/report/detail?n=1243) · [NYSE Arca의 XSMO/XMMO 변경 문서](https://www.nyse.com/publicdocs/nyse/markets/nyse-arca/rule-interpretations/2019/NYSE%20Arca%20Equities%20RB-19-095.pdf)
- 한국 069500 가격·NAV는 3,663일, 분배 47건이다. 기존 삼성 발행사 대사에서 3,612일의 달력과 분배락 46건을 재사용했다. 동일한 KRX T+2 달력으로 두 후보의 권리일을 확인했다. 161510은 FunETF의 현금·분배락 45건과 KSD 기반 지급일·금액을 모두 대조했다. 279530은 삼성 현재 XLS 39건과 KSD 기반 지급 기록이 일치했고, 누락된 2018~2021년 4건의 기준일·금액을 보관 팩트시트 3종에서 복구했다. 069500의 과거 보정 총수익 열에 분배 현금을 더하면 중복된다. [기존 069500 대사](https://github.com/jaehojung1879-netizen/Investment/blob/27922322bd64e755d96c403c95135275259ff780/docs/audits/kr-alpha-atlas-phase-c-integrity/benchmark-reconciliation-corrected.json) · [삼성 자료](https://www.samsungfund.com/etf/product/view.do?id=2ETF96) · [PLUS 데이터](https://www.funetf.co.kr/product/etf/view/KR7161510003) · [KSD 기반 279530 지급 기록](https://www.stock-tracker.co.kr/dividends/etf/279530)
- 미국 SPY는 SSGA 공식 NAV와 지급표, 시장가격은 기존 SPY·QQQ 원장에 있는 관측 종료분을 사용했다. MTUM은 BlackRock 공식 다운로드의 Historical과 Distributions가 분배락·총 현금 54/54건에서 일치했다. SPMO/XMMO는 Invesco의 실제 운용 NAV와 ex/record/pay/cash를 확보했고 기존 SPY 가격 원장의 거래일로 휴장 NAV를 제외했다. XMMO와 MDY의 동일 S&P MidCap 400 모시장 대조도 89개 월 구간이다. IWB는 대형·중형 Russell 1000 보조 대조다. MTUM의 정확한 MSCI USA 대조는 미확정이다. QQQ는 나스닥100 보조이며 2025-12-22 구조 변경을 표시했다. [iShares MTUM](https://www.ishares.com/us/products/251614/MTUM) · [Invesco SPMO](https://www.invesco.com/us/en/financial-products/etfs/invesco-sp-500-momentum-etf.html) · [Invesco XMMO](https://www.invesco.com/us/en/financial-products/etfs/invesco-sp-midcap-momentum-etf.html) · [SSGA 지급 원장](https://www.ssga.com/us/en/intermediary/resources/documents/etf-dividend-distributions)
- XMMO는 2019-06-24 PXMG의 Russell Midcap Pure Growth에서 S&P MidCap 400 Momentum으로 전환했다. 이전 구간을 현행 모멘텀 입력에서 제외했다. SPMO의 일별 NAV 채택기간은 출시(2015-10-09)보다 약 1년 짧다. MTUM은 2020-11-23 SR Variant 전환 및 2024년 2월 분기 리밸런싱·회전 상한 변경을 기록했다. 2024-02-29 기준 현행 MTUM의 월 구간은 33개다. 279530은 2026-05-27 기준 재편으로 현행 규칙 구간은 6개다. 전체 실제 펀드 운용 구간과 현행 방법 구간을 함께 표시한다. [XMMO 거래소 원문](https://www.nyse.com/publicdocs/nyse/markets/nyse-arca/rule-interpretations/2019/NYSE%20Arca%20Equities%20RB-19-095.pdf) · [MTUM 2020 발효](https://www.sec.gov/Archives/edgar/data/1419828/000156459020054954/gs-424b2.htm) · [MTUM 2024 개정](https://www.sec.gov/Archives/edgar/data/1100663/000119312524030136/d704824d497.htm) · [한국 지수 개정 공지](https://www.samsungfund.com/etf/lounge/notice-view.do?no=75473)
- 현행 표시 보수는 PLUS 0.23%, KODEX 고배당주 0.30%, MTUM 0.15%, SPMO 0.13%, XMMO 0.34%다. NAV에 반영된 펀드 비용에 해당한다. Invesco의 2026-12-04자 최근 30일 호가 스프레드 중간값은 SPMO 2bp, XMMO 10bp다. 역사적 일별 체결비용 자료와 구분한다. 3개 미국 후보의 장기 실제 종가·역사 호가 원장은 현재 차단 상태다. Nasdaq.com 종가 응답은 이용약관 때문에 채택하지 않았다. Invesco 프리미엄/디스카운트 자료는 2025년과 2026년 일부이며 실제 거래소 종가를 대체하기에는 부족하다. 전 기간 분할·합병 독립 원장은 미확정이다. [Nasdaq 약관](https://www.nasdaq.com/legal) · [Invesco 약관](https://www.invesco.com/us/en/resources/terms-of-use.html) · [BlackRock 약관](https://www.blackrock.com/corporate/compliance/terms-and-conditions)

## 데이터와 #403 인계

**source-manifest.json**에 원천 25파일의 URL·바이트·SHA-256, 10개 상품의 관측 집계와 방법 변경일, 대조 상품과 월말 교집합, 각 정규 일별 파일 SHA-256을 기록했다. 다운로드 원문과 정규 원천은 접근 제한된 Cloud 디렉터리에 있다. 공개 브랜치에는 자료 행을 올리지 않았다. 다른 Cloud 실행 환경으로 옮길 때는 제공자의 이용 범위에 맞는 비공개 입력 전달이나 공식 다운로드 후 해시 일치가 필요하다. 공급자가 파일을 갱신해 바이트가 변하면 기존 원천 해시와 대조한다.

~~~bash
umask 077
python research/iar_etf_v1_sources/prepare_daily_sources.py \
  --manifest research/iar_etf_v1_sources/source-manifest.json \
  --source-dir /workspace/work/iar-etf-v1/private/admitted \
  --out /workspace/work/iar-etf-v1/private/prepared
~~~

검증은 일별 NAV·원시장종가·현금·기준일·분배락·지급일로 끝난다. Python 3.12, lxml 6.1.1, xlrd 2.0.1, openpyxl 3.1.5, Poppler pdftotext로 재현했다. 승인에 넣을 입력 해시는 이 고정 **일별 manifest 및 변환 코드**를 기준으로 하고, 월 파일과 그 해시는 승인 게이트 통과 뒤 1회 실행에서 생성한다. 현재 #403 b4f1d661은 이미 계산된 nav_tr CSV와 그 해시를 승인 전에 요구한다. 승인 전 수익률 계산 금지와 맞추려면 게이트 순서 수정이 필요하다.

현재 #403 align()은 날짜를 YYYY-MM으로 줄여 실제 같은 세션을 확인할 수 없고 px_tr은 로드까지만 한다. 일치한 실제 월말 날짜와 결측을 확인하고, 한국 시장종가 경로와 미국 NAV·현금 경로의 증거 범위를 각각 표시해야 한다. [#403 Stage B](https://github.com/jaehojung1879-netizen/Investment/pull/403)
