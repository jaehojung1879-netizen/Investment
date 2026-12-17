# 어떤 증거를 재사용했는가

[결론](REPORT-ko.md) · [기존 PR 36개의 조회 시점 head](prior_heads.csv) · [Evidence Registry](../next_alpha_program_v1/EVIDENCE-MAP-ko.md) · [#292](https://github.com/jaehojung1879-netizen/Investment/issues/292)

## 1. 기존 판단을 바꿀 만한 것

기준 main은 bd0902687f806d2e9265f012118085d3f8d59235다. 루트와 research 지침, [철학](../../docs/research-memory/RESEARCH-PHILOSOPHY.md), [지적 여정](../../docs/research-memory/INTELLECTUAL-JOURNAL.md), [현재 방향](../../docs/research-memory/CURRENT-DIRECTION.md) 및 PR 본문·관련 보고서·선별 코드를 대조했다. PR의 최신 head와 실제 실행에 사용한 버전은 다를 수 있다. 개별 과거 계산이나 비공개 결과를 전수 복원했다는 의미는 없다.

|연구|판단을 바꾼 증거|이번 사용 범위|
|---|---|---|
|#22·55·217|6~12개월 가치·품질 등 종합순위, 표본 외·비용 검증 실패, 한국 Atlas 탐색 종료|longterm.py와 historical_replay.py는 비교 배경이다. 가중치 변경이나 봉인 재실행 없음|
|#329·331·358·361·367|한국 상태별 전략 선택과 미국 거시 배분·취약성·위험 진입의 안정적 성과 부재. #331 자산 경로별 원천 및 정정 범위가 다름|상태를 종목의 매수 승인으로 쓰지 않는다. 원천 시계와 조건부 위험 구분만 재사용|
|#347·354·355|공시 지연이 복제 가능성을 제한한다. 수정 전 시총과 미국 ANNOUNCE 연결 문제는 별개다|[원천 연결 코드](../kr_us_earnings_expectations_v1/events.py)와 정정 범위를 대조했다. 기존 미국 Top-K·발표 연결 결과를 사용하지 않고 SEC 표지와 99항을 새로 확인했다|
|[Grand Synthesis](../grand_synthesis_v1/REPORT-B1-ko.md)·[IAR-ETF](../iar_etf_v1/README-ko.md)·#415|학술 K4의 연 +5.06%p는 거래 가능 순성과가 아니다. 미국 SPY·SPMO 고정 혼합의 개선과 조건부 타이밍 미지지를 구별한다. 한국 국면 실행의 잠금 후 실패는 소진됐다|IAR 공개 설계와 이후 공개 인계를 구별했다. 비공개 성과 파일은 미열람. 기존 월간 NAV를 새 가격에 합치지 않았다|
|#405·406·407|[귀속](../kr_alpha_attribution_v1/REPORT-ko.md)에서 OCF/P의 +4.61%p 중 업종·규모 +4.17, 노출 통제 뒤 −0.20. 업종 규칙 7개 중 0개 전 관문 통과|ETF뿐 아니라 근사 시총·업종·승자 집중도도 비교했다|
|#408·409|조선의 주가는 공개 이익보다 7개월 선행했고 전력기기는 Top120에서 초기 관측이 빈약했다. [고평가 제외](../expectation_gap_alpha_v1/REPORT-ko.md)는 산업 모멘텀 대비 연 로그 −7.04%p [−26.1,+2.2]|평균회귀를 구조적 상한으로 강제하지 않는다. 구간이 0을 포함해 반대 규칙도 지지하지 않는다|
|#410·411·413|[Phase 6B v1](../industry_supply_demand_v1/phase6b/REPORT-ko.md) 상태 변화 4/4 방향 일치, 동일 기준 4건 중 범위 축소와 포착 2건, 매수 0. NVIDIA EBIT 50.4억 달러 상단 대 실제 68억. [종결 검토](../fundamental_expectation_gap_v1/PHASE6B-CLOSEOUT-ko.md)는 무성장 10배와 이익 전환 75%의 제약을 지적했다|대리 수출과 실수요, 분기와 누적, 기업과 산업을 구분한다. 기존 6건을 신규 검정 건수에 넣지 않았다|
|#412·414·416~419|기억·보존, K4 구현, 검색 시험, 통합 및 자본배분 규칙은 각각 다른 작업이다|#419 정책은 비교 배경으로만 읽었다. 모델 포트폴리오와 실제 비중은 그대로다|
|#420~424|두 차례 경제 조사와 기존 후보 결합·선정은 의견을 바꿀 수 있지만 후속 수익 검증과 다르다. #421 SAR은 검정력 검토다|#424 apply_research_routes.py의 후보 판정과 자본 배분을 분리했다. 과거 후보 명단은 사용하지 않았다|
|#425·426|allocate.py와 신선도 수정은 평가일 가격, 자본배분 및 판단의 차이를 드러낸다. [최신 공개 인계](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7687697179)에서 48건 중 유효 44건, 비교 가능 20쌍, 반복 표본 보류|Astra STEP1/2 원본, 개별 G/K 답과 모의 장부 미열람. 가격 부담 탓에 제외가 많았다는 것은 사용자 전달 가설이다. 지식 효과·실행 변동성·수익 기여는 미판정|
|#427·[428](https://github.com/jaehojung1879-netizen/Investment/pull/428)|미국 223개월 금리곡선 신호의 침체 경고와 ETF 전환 경제성이 달랐다. ES 순복리 7.89%, SPY 10.10%|거시는 고객의 조달 여력·수요 지속기간에 연결한다. 위험경고를 자동 현금 전환으로 쓰지 않는다|
|[#429](https://github.com/jaehojung1879-netizen/Investment/pull/429)|실제 NAV, 부분 복제, 수량 변경 및 보유 기여의 추정량이 다르다|보고서와 study.py에서 관측 단위를 확인하고 동일한 초기 집단의 매도 후 대안만 새로 비교했다|

## 2. 선행연구에서 남은 질문

### 성장과 가격

[Chan, Karceski & Lakonishok](https://www.nber.org/papers/w8282)의 작업논문은 2003년 Journal of Finance에 게재됐다. 장기 고성장은 드물며 과거 이상 성장의 연속성과 I/B/E/S 장기 전망의 예측력은 약했다. [Verdad의 2022년 연장](https://verdadcap.com/archive/persistence-of-growth)과 [Predicting Growth](https://verdadcap.com/archive/predicting-growth)는 2022년 6월까지 EBITDA·EBIT·EBT 성장의 연속성이 우연에 가까웠다고 보고했다. 외부 실무자 연장이며 동료심사나 원자료 독립 재계산은 아니다. 매년 중앙값 이상이 독립일 때 5년 연속 확률은 1/32, 3.125%다. 평균 이상을 연속으로 유지하는 사건과 조건부 기대 성장률은 다르다.

**DOI 확인.** 제시된 10.1017/S0022109025000170은 DOI 해석기와 Crossref에서 404였다. [Cambridge 출판사 원문](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/valuation-and-longterm-growth-expectations/677A63FF27B758BBE12BD6C008B0A97C)에서 Angel Tengulov, Josef Zechner, Jeffrey Zwiebel, *Valuation and Long-Term Growth Expectations*, JFQA 60(5), 2121–2158, 온라인 2025-04-07, **[10.1017/S0022109024000425](https://doi.org/10.1017/S0022109024000425)**를 확인했다. 초록은 기업·산업·시장 특성으로 추정한 성장 정보가 가격에 온전히 반영되지 않고 고기대성장 기업에서 양의 비정상수익이 있다고 보고한다. 같은 성장률을 반복한다는 주장과 다르다. 원 모형의 독립 복제, 발표 후 실계좌 성과와 ETF 차감 수익은 미확인이다. 이번 P/F는 이 논문 재현이 아니다.

[Mauboussin·Rappaport](https://www.expectationsinvesting.com/)는 먼저 현재 가격을 지지하는 현금흐름을 구한 다음, 그것을 바꿀 영업 요인을 찾는다. 가치평가 절차이지 수익률 검증은 아니다. [Bordalo 외](https://www.nber.org/papers/w23863)는 최근 좋은 소식이 장기 전망에서 지나치게 대표적으로 취급될 수 있다고 설명한다. 단기 정보의 과소반응과 먼 미래 성장의 과대 외삽은 한 회사에서 동시에 가능하다. 가격에 내재한 위험 프리미엄과 외부 전망의 편향도 분리해야 한다.

### 승자의 분포와 매도

- [Bessembinder의 미국 연구](https://wpcarey.asu.edu/department-finance/faculty-research/do-stocks-outperform-treasury-bills)는 소수 기업에 순부 창출이 집중되고 다수 종목의 생애 복리수익은 단기 국채에 못 미침을 보였다. [글로벌 후속 연구](https://rpc.cfainstitute.org/research/financial-analysts-journal/2023/long-term-shareholder-returns-evidence-from-64000-global-stocks)는 1990~2020년 6.4만여 종목의 순부 창출 75.7조 달러를 상위 2.4%가 설명했다고 보고했다. 미국 55.2%, 미국 외 57.4%는 미 단기 국채에 뒤졌다. 시가총액과 자금 유입을 반영한 부 창출 비중을 개인의 승자 선정 확률로 바꿀 수 없다.
- [Extreme Stock Market Performers](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3657604)는 작업논문이다. 사후 최상위 100개 종목·10년 구간도 해당 기간 평균 하락 폭 32.5%, 지속 10개월을 겪었다. 미래 승자의 낙폭을 미리 아는 규칙은 아니다. [BCU의 멀티배거 연구](https://www.open-access.bcu.ac.uk/16180/)는 2009~24년 10배 이상 오른 464개 기업을 골라 특성을 찾았다. 같은 시점 탈락·파산 기업을 포함한 분류기의 정밀도는 그 표본만으로 알 수 없다.
- [Odean의 처분효과 연구](https://doi.org/10.1111/0022-1082.00072)는 개인이 이익을 더 빨리 실현하는 경향을 보고했다. 근거가 훼손된 매도와 심리적 이익 실현을 같은 행위로 취급하지 않는다. Ptak의 동결 모의와 FCNTX 실증은 [본문 4절](REPORT-ko.md)에 나란히 놓았다.

### 경제적 경쟁력과 정보 전달

[Novy-Marx의 매출총이익/자산](https://www.nber.org/papers/w15940)은 비용 처리된 무형투자가 순이익을 낮춰도 제품 단계 수익성에 정보가 남을 수 있음을 보여 준다. [QMJ](https://doi.org/10.1007/s11142-018-9470-2)는 수익성·안전성·성장에 대한 국가 간 증거를 제공하지만 장단기 차익 포트폴리오다. 수익성 수준이 높은 기업이 새 자본에도 같은 수익률을 번다는 가정과 다르다. R&D를 자산화한다면 비용을 되돌린 뒤 상각하고 투자자본에도 누적분을 넣어야 한다. 가격결정력은 가격 인상 후 유료 수량·유지율·단위 원가를 함께 확인해야 한다. 자사주 매입은 발행·주식보상과 조달비용을 뺀 주당 효과로 본다.

[실적 모멘텀 작업논문](https://www.nber.org/papers/w20984), Bernard·Thomas의 PEAD, Stickel 및 [Gleason·Lee](https://doi.org/10.2308/accr.2003.78.1.193)의 전망 수정은 표준화된 서프라이즈·새로운 전망·단순 가격 반응을 각각 구별한다. [기존 문헌 대조](../kr_us_earnings_expectations_v1/LITERATURE-ko.md)를 재사용했다. [산업 모멘텀](https://doi.org/10.1111/0022-1082.00146)과 [고객 정보 전달](https://pages.stern.nyu.edu/~afrazzin/pdf/Economic%20Links%20and%20Predictable%20Returns%20-%20Cohen%20and%20Frazzini.pdf)의 핵심 반론은 공통 산업 충격과 대형 고객의 기존 가격 추세다. 고객 비중 공시와 당시 연결 시점이 없으면 전이 효과를 측정할 수 없다.

[Titman·Wei·Xie](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/abs/capital-investments-and-stock-returns/2C5E2AD6BEBB31D61A126FC4AB6FBFA2)는 투자 확대 후 낮은 수익을 보고했다. 증설은 수요 확인이면서 미래 가격 하락의 원인일 수 있다. 발주일과 상업 가동일, 총설비와 고객 인증 설비를 구분해야 한다. [McLean·Pontiff](https://doi.org/10.1111/jofi.12365)의 97개 예측변수 연구가 보여 준 발표 후 약화도 고려했다. 후속 실증이나 연구자 데이터셋이 있다는 사실만으로 최근 매수 전용 ETF 우위를 부여하지 않았다. 이 절의 원문·초록, 기존 저장소의 2차 검토와 실제 펀드 공시는 증거 수준이 서로 다르다.

## 3. 투자자에게서 복제 가능한 부분

아래의 가격 해석·위험 조건은 연구자 해석이다. 내부 매입 규칙과 미공개 요구수익률은 알 수 없다. 사후 서한의 회상은 당시 공개 신호로 채점하지 않았다.

|투자자와 자료|당시 논점과 실제 수익 경로|한계·개인이 확인할 항목|
|---|---|---|
|Warren Buffett [2007](https://www.berkshirehathaway.com/letters/2007ltr.pdf)·[2022](https://www.berkshirehathaway.com/letters/2022ltr.pdf) 서한|See’s는 추가 유형자본을 적게 들이고 가격을 올려 다른 사업에 쓸 현금을 만들었다. Coca-Cola는 시간이 지나면서 배당이 커졌다|[Buffett’s Alpha](https://www.aqr.com/Insights/Research/Journal-Article/Buffetts-Alpha)는 질·안전·저평가와 레버리지를 함께 지적했다. 개인의 조달비용이 다르다. [2008년 서한](https://www.berkshirehathaway.com/letters/2008ltr.pdf)의 ConocoPhillips는 고유가 매입 실패다|
|Peter Lynch [PBS 인터뷰](https://www.pbs.org/wgbh/pages/frontline/shows/betting/pros/lynch.html)|Hanes L’eggs의 시험 판매로 유통 확대 가능성을 포착했다. 개인 관찰이 전사 이익으로 연결되는 규모가 관건이다|한 매장의 인기를 전국 반복구매와 혼동하면 실패한다. 품목별 매출 비중과 경쟁품을 본다|
|Will Danoff [2022](https://www.sec.gov/Archives/edgar/data/24238/000002423823000010/filing5675.htm)·[2023](https://www.sec.gov/Archives/edgar/data/24238/000002423824000011/filing7303.htm) Contrafund 연차보고서|같은 Meta 초과 보유가 2022년 최대 상대 손실 요인에서 2023년 최대 기여로 바뀌었다. 이익 회복과 집중 노출이 함께 작용했다|보유를 유지한 내부 이유·수량 경로는 귀속에서 역산할 수 없다. 업종과 개별 초과 보유를 나눠 본다|
|Stanley Druckenmiller [2024-10-16 Bloomberg 인터뷰](https://www.bloomberg.com/news/videos/2024-10-16/druckenmiller-says-selling-nvidia-was-a-big-mistake)|NVIDIA를 너무 일찍 매도했다는 회고다. 가격 부담보다 이익 증가가 더 컸을 가능성을 보여 준다|검색 발췌·동일 인터뷰 보도만 확인했다. 전체 위험과 다른 포지션은 미확인이다. 매도 뒤 같은 기간 대체 수익을 기록한다|
|Bill Ackman [2022-04-20 서한](https://assets.pershingsquareholdings.com/2022/04/20184527/Letter-to-Shareholders-4.20.2022.pdf)|Netflix의 영업레버리지가 가입자 둔화에 반대로 작동했다. 광고와 공유 계정 전환의 예측 분산이 커져 전량 매각했고 연초 이후 펀드 수익 약 4%p를 잃었다|위험을 줄이는 판단과 사후 반등을 놓친 손실은 동시에 성립한다. 집중도가 허용하는 추정 오차를 먼저 정한다|
|Bill Nygren과 [Oakmark Select 2Q22 서한](https://oakmark.com/news-insights/oakmark-select-fund-second-quarter-2022/)|같은 Netflix의 가치 추정을 내렸지만 가격 하락이 더 컸고 이듬해 GAAP 이익 대비 S&P 500보다 싸졌다고 설명했다. 광고·공유 계정 유료화와 장기 마진을 봤다|Ackman보다 늦은 자료다. 두 운용자의 동시 체결 비교는 불가하다. 고객 이탈과 순증 수익으로 반증한다|
|Howard Marks [Selling Out](https://www.oaktreecapital.com/insights/memo/selling-out)|Amazon의 큰 중간 하락 사례로 수익 실현과 향후 기대수익 변화를 구분했다|본인의 실제 Amazon 매매로 볼 수 없다. 같은 현금을 어디에 재투자할지 묻는다|
|Joel Greenblatt [Host Marriott 사례 재서술](https://edison-dividends.com/articles/financial-analysis/greenblatt-spinoff-plays-host-marriott-strattec/)|분할 뒤 강제 매도 가능성과 부동산·운영사 분리, 잔존사 부채 때문에 지분의 손익이 크게 움직이는 구조다|2차 자료다. 거래가격·펀드 수익은 미검증이다. 부채 만기·담보·이자보상을 확인하지 않으면 저평가 결론을 낼 수 없다|
|Terry Smith [Fundsmith 2021년 서한](https://www.fundsmith.co.uk/media/3wcngjie/2021-fef-annual-letter-to-shareholders-web.pdf)|승자 보유의 예외로 PayPal을 지적했다. 슈퍼앱 확장과 Pinterest 인수 관심이 자본배분 위험으로 부상했다|고ROIC 과거 실적보다 새 투자처와 가격이 중요하다. 확장 유지비와 거래당 이익을 점검한다|

**공통 판단**은 사업의 지속성, 가격이 요구하는 지속성, 그 판단을 틀리게 만들 증거를 분리하는 것이다. 대가의 수익률에서 개인의 사전 선택 능력이나 동일 조달 조건을 추정하지 않는다.
