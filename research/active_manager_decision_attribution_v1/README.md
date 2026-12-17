# active-manager-decision-attribution-v1

[한국어 보고서](REPORT-ko.md) · [결과 전 규약](PROTOCOL.md) · [SEC 접수 이력](receipt.csv)

연구 전용 증거 기록. main bd09026, [#292](https://github.com/jaehojung1879-netizen/Investment/issues/292), [지침](../../docs/research-memory/CURRENT-DIRECTION.md), [증거 지도](../next_alpha_program_v1/EVIDENCE-MAP-ko.md)의 #347 [기존 액티브 공시 연구](../active_fund_disclosure_v1/REPORT-ko.md) 후속이다. 기존 GCAP 추출의 Long EC와 시리즈 구분, OpenFIGI 매핑, 미국 비용·업종 자료를 활용했다. 기존 과다보유 신호를 재실행하지 않았다. 새로운 관측은 실제 분기별 수량, 클래스 수익, 월별 흐름과 공시 지연이다. 탐색·사후 노출 역사, 전향 검증 없음. 기존 확정 원장은 건드리지 않았다.

## 원천 입고와 시점

- [SEC bulk 목록](https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets)을 확인했다. [CIK 제출 목록](https://data.sec.gov/submissions/CIK0000024238.json)과 제출별 원문 XML로 대체해 같은 신고를 이중 계상하지 않았다. 접수번호에서 하이픈을 뺀 값을 사용한다. 예를 들어 [2026-03 XML](https://www.sec.gov/Archives/edgar/data/24238/000003540226003312/primary_doc.xml)이다. CIK 24238의 NPORT-P 계열 127건을 확인해 S000006037, C000016601 포함 29건을 남겼다. 해당 시리즈 수정 신고는 발견되지 않았다. K6·VIP·13F를 쓰지 않고 같은 펀드의 다른 클래스 자산을 더하지 않았다.
- 최초 접수 UTC, filingDate, 보고일과 다음 거래일을 보존한다. 두 날짜 중 늦은 날짜보다 엄격히 뒤의 SPY 첫 세션 종가를 사용했다. 29건 모두 접수 UTC 날짜와 신고일이 같았다. 실제 배포 서버의 최초 노출 초 단위 기록은 DATA_BLOCKED다. 접수시각을 실제 열람 시각으로 인증하지 않았다. 신고 당일 장중 매수는 없다. 수정 전 가격 빈티지도 보장하지 않는다.
- 사용자 대조 [2024-09](https://www.sec.gov/Archives/edgar/data/24238/000175272424266665/QTLY_22_20240930.htm) · [2025-03](https://www.sec.gov/Archives/edgar/data/24238/000175272425121849/QTLY_22_20250331.htm) · [2025-09](https://www.sec.gov/Archives/edgar/data/24238/000003540225002136/QTLY_22_20250930.htm) · [2026-03](https://www.sec.gov/Archives/edgar/data/24238/000003540226003312/QTLY_22_20260331.htm). HTML 32/32 일치, XML 24/32 일치. XML−HTML은 2025-03 NVDA +132,100, MSFT +76,500, AAPL +133,000, GOOGL +140,800, GOOG +139,200, AVGO +171,300주, 2025-09 GOOGL −24,037, AVGO +53,600주다. 차이의 원인은 미확인이다. 주 분석은 일관된 XML이다. 해당 수량만 HTML로 교체한 12개월 P2 변화는 각각 −6.07bp와 +0.27bp다.
- 알려진 7종목 배당·비용 제외 검산은 2025-05-28 진입 구·신 20.44/20.42%, SPY/QQQ 13.35/15.70%, 11-26 진입 −10.16/−10.30%, −4.32/−6.04%였다. 독립표본에 넣어 확증하지 않았다. 2016-12~2019-06의 N-CSR, N-CSRS, N-Q, NPORT-EX도 11개 분기를 확보했다. 앞선 보고서의 다른 펀드 구간을 피하려고 Contrafund 표제부터 해당 자산표만 찾았다. 사후 알려진 여섯 이름 중 5~6개를 공시 단가와 대조한 보조 검산에서 12개월 SPY 초과 9/11회였다. 표본선택·일부 종목 미관측·단위 환산 한계로 본 실험과 연결하지 않았다.
- 총 10,610행에서 Long EC, US, USD, NS, 비제한, 공정가치 레벨 1로 6,098행을 남겼다. [기존 지도](../us_rank_independent_check_v1/inputs/openfigi-cusip-map.json)와 발행인 기준 보충 후보(extra.json)를 적용했다. Yahoo Finance chart의 USD 일별 close(분할환산)와 adjclose(분배금 포함), split 이벤트를 사용했다. 분할환산 수량은 보고 수량 × 보고일 이후 분할 배수다. 공시 가치/환산수량과 종가 차이가 1%를 넘거나 대사 불가인 증권은 가짜 편출을 막기 위해 전기간 제외했다. FWONK, QRVO, TECH, AES가 걸렸다. **미래 식별 가능성에 조건부인 표본**이다. 390개 증권 4,678행, 순자산 평균 85.80%(77.02~89.17%)다. 공개 후 12개월 비교는 4,404개 전·현 보유 합집합 관측이며 채택 표본의 양 끝 가격 누락은 0이다. 28개 분기 NAV 총수익을 SEC 월별 클래스 수익 복리와 비교한 최대 차이는 0.10%p 미만이다.
- [기존 미국 상폐 진단](../../docs/us-delisted-prices-source.md)도 확인했다. Yahoo 양쪽 호스트에서 ATVI·PXD·COUP·HES·ALXN 이력이 없었다. Stooq·Nasdaq·StockAnalysis도 전기간을 복원하지 못했다. ATVI는 말기 50행, PXD·ALXN은 다른 심볼로 이동, HES·COUP은 페이지 부재였다. 5개는 평균 NAV 0.48%였다. SEC 보유 평가단가의 연속 분기 변화 50건에 하락 22건, 최저 −50.16%가 있었다. 이 부분은 배당·종결 미포함 별도 진단이다. 합병·교환 대가, 파산·상폐 말단과 전체 미매핑 이력을 포함한 총수익은 DATA_BLOCKED다. 승계회사 과거 가격으로 대체하거나 손익을 0으로 넣지 않았다. P3·신규·편출은 특히 생존편향에 취약하다.
- 전체 공시의 평균 순자산 대비 단기투자 2.10%, 별도 현금 0.0067%, 제한 레벨 3 자산 2.25%, 비미국 8.02%, DE 시장가치 약 −0.00002%다. 구분은 중복되고 자산과 순자산도 다르다. DE 평가액은 명목 노출이 아니다. 28개 분기말부터 다음 분기말까지 P1에서 매매비용 전 P2에 실제 포착 비중을 곱한 값을 빼면 분기 평균 +0.54%p다. 전액 정규화한 P2를 빼면 −0.19%p다. 미복제 자산·비용·거래가 섞여 현금·비상장별 독립 손익과 실제 파생 노출 귀속은 DATA_BLOCKED다.

## 계산과 한계

2019-09말에서 2026-09말까지 순자산은 1,147.73억에서 1,825.73억 달러로 늘었다. 월별 sales−redemption 합계 −959.71억, 차감 잔차 +1,637.71억 달러다. reinvestment는 외부 유입에서 제외한다. 잔차는 평가손익에 분배·보수 등도 섞인다. 흐름의 분기 내 시점이 없어 기초 순자산으로 나눈 근사치다. 시리즈 전체 외부 흐름을 모든 종목에 같은 비율로 적용했다. 실제 매수 단가와 체결일, 분기 내 왕복 매매는 복원하지 않았다.

- P2·P4는 각각 현재·전기 분할환산 수량에 **같은 진입일 가격**을 곱해 합계 1로 맞춘다. 장기 동결만 최초 수량을 계속 유지한다. 배당은 각 증권에 재투자한다. 고정 기간은 달력 월수 이후 해당일 이하 마지막 거래일로 끝낸다. 경로는 수익에 따라 이동한 직전 비중에서 순매수·순매도만 과금한다. [비용](../../pipeline/benchmark_alpha.py) 및 [왕복 계산식](../us_selection_value_v1/evaluate.py)을 사용한다. 장기 경로의 기업별 기여 합계와 ETF별 상대 기여 합계를 최종 자산 차이로 검산한다.
- 전기 0에서 양수로 바뀐 경우 재진입 포함 신규, 그 반대는 편출이다. 나머지는 수동 수량 대비 부호로 나눈다. 분기말에 [과거 S&P 500 업종 스냅샷](../../data/research/us-capital-allocation-alpha-v1/sp500-snapshot-sectors.json.gz) 내 같은 업종으로 제한하고, 253시점 총수익과 SPY 일별 베타를 표준화해 가장 가까운 다른 회사 하나를 복원 대응한다. 동일 펀드 내 대조다. 지수 밖·미확인 기업은 매칭에서 제외되며 정확한 시총·가치평가·이익 성장률 매칭은 하지 못했다. 회사 집계는 확인 가능한 복수 클래스(Alphabet·Berkshire 등)를 합산하고 회사 내 수량 가치 비율을 유지한다.
- 분기말·공개 시점, 가설·비용·대조는 사전 규약에 따랐다. 대사 허용폭, 종목 보충, 매칭 세부식, VUG·XLK, 재진입·기간 분할과 개별 이상치 제외는 구현·사후 진단이다. 기준 변경으로 채택한 신호는 없다.

## 선행연구에서 채택한 반증

논문별 공개 초록과 서지를 대조했고 Best Ideas는 LSE 본문까지 확인했다. 논문 수치를 이 표본의 기대수익으로 이전하지 않는다.

|논문과 확인 범위|실제 결과와 적용|
|---|---|
|Grinblatt & Titman (1993), [Performance Measurement without Benchmarks: An Examination of Mutual Fund Returns](https://doi.org/10.1086/296593), 1976~85 미국 펀드|공격적 성장형 등 보유 변화 기반 양의 위험조정 성과. 전기 보유를 자기 대조로 둔다.|
|Daniel, Grinblatt, Titman & Wermers (1997), [Measuring Mutual Fund Performance with Characteristic-Based Benchmarks](https://doi.org/10.1111/j.1540-6261.1997.tb02724.x), 1975~94 주식펀드 2,500개 이상|일부 선택 능력, 특성 타이밍 증거 부재. 유사 특성군과 비교하되 원 DGTW 포트폴리오 재현으로 부르지 않는다.|
|Cohen, Polk & Silli, [Best Ideas](https://eprints.lse.ac.uk/24471/1/Best%20ideas%28published%29.pdf), 2008년판 본문 1991~2005 미국 국내 주식형 20종목 이상·500만 달러 초과|사전 확신 최상위 종목의 상대성과가 대조에 따라 월 39~127bp였다. 단순 보유 비중은 확신과 다르므로 H3와 회사 제거로 확인한다.|
|Baker, Litov, Wachter & Wurgler (2010), [Can Mutual Fund Managers Pick Stocks? Evidence from Their Trades Prior to Earnings Announcements](https://doi.org/10.1017/S0022109010000426), 미국 펀드 거래와 다음 실적 발표|최근 매수가 매도보다 발표 주변 성과가 높고 이익 서프라이즈도 예측했다. 발표 후 공시되면 사라질 수 있어 두 시점을 분리한다.|
|Akepanidtaworn, Di Mascio, Imas & Schmidt (2023), [Selling Fast and Buying Slow: Heuristics and Trading Performance of Institutional Investors](https://doi.org/10.1111/jofi.13271), 평균 5.73억 달러 규모 기관 계좌|매수와 달리 매도는 무작위 매도보다도 부진했다. 여기서는 실제 거래일이 없어 남겨 둔 종목과 재투자 대안을 비교한다.|
|Kacperczyk, Sialm & Zheng, [Unobserved Actions of Mutual Funds](https://doi.org/10.1093/rfs/hhl041), [작업본](https://doi.org/10.3386/w11766) 1984~2003 미국 주식펀드 2,500개 이상|실제 펀드와 기존 보유의 수익 차이에 지속성과 예측력이 있었다. 당 연구의 불완전한 보유 복제 잔차에는 거래 외 효과가 크다.|
|Myers, Poterba & Shackelford (2004), [Copycat Funds: Information Disclosure Regulation and the Returns to Active Management in the Mutual Fund Industry](https://doi.org/10.1086/422982), 1990년대 고비용 펀드 제한 표본|비용 전 원본 우위가 비용 후 유의하지 않았다. 원본과 ETF 양쪽을 비교한다.|
|[Better than the original? The relative success of copycat funds](https://doi.org/10.1016/j.jbankfin.2013.04.024) 및 [‘Smart’ copycat mutual funds: on the performance of partial imitation strategies](https://doi.org/10.1186/s40854-022-00398-7) (2022)|이전 결과는 보유 대표성과 비용에 민감하다. 후자는 자체 정보와 모방을 병행하는 운용자의 초과성과를 보고했다. 개인의 무조건 추종과 구별한다.|

Baker·매도 논문 작업본 PDF는 NBER에서 403이어서 공개 초록을 넘어 세부 표본 수와 판본 차이를 확정하지 않았다. 후속 연구는 조건이 다른 비교이고 최신 동일 설계 독립 반복검증은 확인하지 못했다.

## 재현

이 폴더에서 저장소 Python 의존성, requests, beautifulsoup4, lxml을 사용한다. 계산 환경은 Python 3.12, pandas 2.2.3이다. SEC_AGENT에는 SEC 지침에 맞는 조직명과 연락처를 설정한다. FC_CACHE는 git 밖의 비공개 폴더이며 기본값은 /tmp/contrafund다. 네트워크가 필요한 것은 원문·시세 최초 수집과 과거 문서 캐시 생성뿐이다.

```sh
set -e
python collect.py
python older.py
python prices.py
python checks.py
python study.py
python wealth.py
python audit.py
python verify.py
```

- receipt.csv는 접수별 XML 해시와 실제 사용 세션이다. verify.py가 캐시에 새로 만드는 receipt.csv와 비교한다. SHA256SUMS, raw, matched, filings, overview, legacy, cohorts, events, wealth, publicparts, endparts, gaps 표 및 원문·가격은 공개 저장소에 포함하지 않는다. 집계 결론은 보고서에 보존한다.
- SEC·가격 서버가 갱신되면 원래 빈티지는 캐시에서만 재현할 수 있다. Yahoo 10년 이동창이 2016년 말을 벗어나면 구자료 보조 검산이 제한된다. SEC 과거 파일 분리·시세 유니버스 변경·기업행위 정정 시 검증 실패를 확인해야 한다. 입고 수, 원문 대사, 수익률 잔차, 귀속 항등식과 가격 양 끝을 검증한다. 운영·봉인 실행 명령은 없다.
