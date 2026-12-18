# 출처, 사용 범위와 누락

## 선행연구

NBER 다섯 원문 페이지에서 저자·발표일·연구자가 쓴 초록을 대조했다. 공식 PDF 요청은 HTTP 403으로 본문·부록 전체를 대조하지 못했다. 아래 추정은 논문 수치를 복제한 것이 아니다.

* [Harvey, Mazzoleni, Melone, w33554](https://www.nber.org/papers/w33554) (2025-03-10). 주식 초과 비중 때 매도와 익일 주식수익 17bp 하락을 보고한다. 매수 효과의 크기나 방향은 여기서 따로 검정했다. 익일 움직임을 익일 종가 매수자에게 귀속하지 않는다.
* [Fang, Goldstein, w34509](https://www.nber.org/papers/w34509) (2025-11-24). 목표배분 펀드의 코로나19 기간 채권펀드 590억 달러 매도와 유사 규모 주식펀드 매수, 다른 채권 투자자의 유출 증폭을 다룬다. w33554와 저자가 다르다. SPY·AGG 가상 배분으로 실제 펀드 주문을 알 수 없다.
* [Campbell, Grossman, Wang, w4193](https://www.nber.org/papers/w4193) (1992-10). 거래량에 따른 수익 자기상관 변화와 유동성 공급 보상 모형이다. [Coval, Stafford, w11357](https://www.nber.org/papers/w11357) (2005-05). 자금 유출입과 펀드 보유를 연결해 매매 압력을 살폈다. 이번에는 거래대금만 있어 강제매매 주체를 식별할 수 없다.
* [Baker 외, w28687](https://www.nber.org/papers/w28687) (2021-04). 다음 날 신문으로 급변 원인을 분류하므로 당일 판단에 쓰지 않았다.
* [Morgan Stanley 대담 원문](https://www.morganstanley.com/insights/videos/hard-lessons/duquesne-stan-druckenmiller-iliana-bouzali). 드러켄밀러가 동료 정보를 모아 AI 기업에 대한 판단을 형성하고 일찍 매도한 사례를 설명한다. 판단을 바꾸는 문제와 가격 경로를 분리하는 참고 사례로만 썼다.

## 데이터

2026-12-18 수집. [URL과 원본 SHA-256](results/sources.csv), [관측수와 가격 점검](results/coverage.csv)을 보존했다. 기존 연구가 쓰던 Yahoo 첫 요청에서 429가 발생했고 공개 chart 응답을 받은 query2 URL로 고정했다. 배당락일 분배금과 분할 반영 종가를 사용했다. 조정종가와 재구성 일수익의 최대 절대 차이는 주식 ETF별 약 0.71~2.52bp다. 배당락일 종가 재투자는 실제 지급일까지의 공백과 재투자 수수료를 생략한다. 가격 사후 수정, 펀드 비용 내재, 상품 생존 및 선택 편향이 있다. 미국 정규장 가격이며 재투자·가상 거래는 소수점 단위다. SPY 1993-02-01, QQQ 1999-03-10, SPMO 2015-10-12, AGG 2003-09-29부터다. 모두 2026-11-30까지 XNYS 세션 누락 0건을 확인했다.

* 지수는 ^GSPC (1990년부터), 200일선 진단과 월말 신호는 SPY, 채권은 AGG다. SPY와 AGG의 전월 말부터 종가 t까지 배당 포함 배수를 사용한다. 거래소 달력은 exchange-calendars 4.13.4로 재구성했다. 2012년 10월 말 허리케인 샌디 때는 계획상 29·30일을 포함해 25일 신호, 26일 매수, 31일 평가를 적용했다. 단축장도 한 세션이다. 다른 모든 월의 당시 공지 이력을 독립 검증한 달력은 아니다.
* FRED T10Y3M, VIXCLS, DTB3, BAMLH0A0HYM2는 관측일 +4일, 원 관측 후 14일까지 허용한다. 금리는 직전 장 마감 기준 DTB3 할인율을 일수/360으로 단순 근사했다. 실제 브로커 예탁금과 다를 수 있다. C1 원 설계의 동결 DGS10−DGS3MO와 달리 공개 T10Y3M 현재본을 썼다. VIX는 1990년 이후 주말 누적 중간순위, 최소 156개다. 실시간 빈티지나 공표 시각까지 검증하지 못했다.
* [ICE BofA 하이일드 OAS](https://fred.stlouisfed.org/series/BAMLH0A0HYM2)는 확보한 현재본이 2023-12-18부터여서 21세션 차를 쓸 수 있는 신호는 35건이다. 공개시점 검증을 통과한 전기간 표본과 신용 층화는 미확인이다. 당시 공개된 전망치 수정 패널도 없어 이익 안정성을 추정하지 않았다.
* 실제 계좌의 원가·현금 금리·거래명세·원화환전·거주자 과세·연간 손익통산과 공제는 미확인이다. USD 가정에는 환전비 0, 실현 양익 22%, 이자와 분배 15%가 들어간다. 평균 원가에 수수료와 세후 재투자금을 더하고 매도 비용을 뺀다. 연간 손실 상계 없이 즉시 과세해 잦은 매도에 불리하다. 초기 원가는 시장가와 같다고 두었다. 한국 실계좌 세후 추정치로 사용할 수 없다.

## 중복과 출처 경계

[기존 증거 지도](../next_alpha_program_v1/EVIDENCE-MAP-ko.md)와 [연구 철학](../../docs/research-memory/RESEARCH-PHILOSOPHY.md), [연구 일지](../../docs/research-memory/INTELLECTUAL-JOURNAL.md), [현재 방향](../../docs/research-memory/CURRENT-DIRECTION.md), [#292 최신 인계](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7822685138)를 확인했다. 자료 판독을 위한 기록이다.

* [#368](https://github.com/jaehojung1879-netizen/Investment/pull/368)·[#369](https://github.com/jaehojung1879-netizen/Investment/pull/369)와 [후속 감사](../track_b_pilot/ATLAS-FOLLOWUP-ko.md)는 신용·안정화 해석이 약세장, 체류일 가중과 사후 시점에 민감하다고 보였다. [공표일 정정](../track_b_pilot/CORRECTIONS-v2-ko.md)도 확인했다. [#404](https://github.com/jaehojung1879-netizen/Investment/pull/404)의 팩터 국면 지도는 독립 검증 표본으로 세지 않았다.
* [#415](https://github.com/jaehojung1879-netizen/Investment/pull/415) [설계](../../docs/research-program/regime-policy-v1-ko.md)와 [미국 결과](../../docs/research-program/results/regime-policy-v1/US-report-ko.md), overlay_rule·episode_pnl·rebound_cost는 정의 및 대조용이다. 기존 결과에 일별 체결 수량이 없어 [앞선 C1 보존 파일](../../docs/research-program/results/rp1-c1-us-exposure-formal-20261024/)의 첫 경보 목록과만 대조했다. 등록된 실험 재실행이나 봉인 변경은 없다.
* [#428](https://github.com/jaehojung1879-netizen/Investment/pull/428)의 거시예측과 순성과 분리, [#430](https://github.com/jaehojung1879-netizen/Investment/pull/430)의 ETF 보유 대비 교체 비용을 참고했다. PR 본문·기록 및 월말·재진입·rebalancing 검색 범위에서는 같은 감축분에 같은 현금을 부여한 본 비교와 동일한 후속 연구를 찾지 못했다. 비공개 자료와 모든 미병합 브랜치를 전수 대조한 것은 아니다.
