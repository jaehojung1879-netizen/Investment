# 입력 감사와 계산 방법

[최종 보고서](REPORT-ko.md) · [명세](SPEC-ko.md) · [설계 고정 105b5a3](https://github.com/jaehojung1879-netizen/Investment/commit/105b5a3) · [성과 전 입력 고정 fb11208](SHA256SUMS)

## 권한과 계보

기준 main `bd0902687f806d2e9265f012118085d3f8d59235`. 루트·research의 AGENTS, [연구 방향](../../docs/research-memory/CURRENT-DIRECTION.md), [철학](../../docs/research-memory/RESEARCH-PHILOSOPHY.md), [지적 여정](../../docs/research-memory/INTELLECTUAL-JOURNAL.md), [증거 지도](../next_alpha_program_v1/EVIDENCE-MAP-ko.md), [#292의 승인 경계](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7672888569)와 [#425](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7687697179)·[#430 판독](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7822685138)을 대조했다. 이번 별도 미국 탐색 한 건으로 한정했다. 과거 전략 실행·문턱 조정·한국 K4·운영 데이터·승인·실거래 원장 변경은 없다.

|연구와 실제 접근 경로|재사용 또는 제외 판단|
|---|---|
|[#403](https://github.com/jaehojung1879-netizen/Investment/pull/403) 4c860bec, research/iar_etf_v1 및 iar_etf_v1_sources|미국 모멘텀 NAV·가격 구현 격차와 원천 명세 확인. 봉인된 계산을 호출하지 않았다. 이번 표는 시장종가 기반이다.|
|[#404](https://github.com/jaehojung1879-netizen/Investment/pull/404) e3403cf3, research/regime_conditional_alpha_v1/results|사후 국면과 당시 관측의 차이를 참고해 공시 두 시계를 분리했다. 국면 스위칭 없음.|
|[#406](https://github.com/jaehojung1879-netizen/Investment/pull/406), research/kr_alpha_attribution_v1|한국 OCF/P의 업종·규모 등 노출 통제 후 −0.20%p 판독. 선별 대조 방법만 참고했다.|
|[#415](../grand_synthesis_v1/REPORT-B1-ko.md), [US-result](../../docs/research-program/results/regime-policy-v1/US-result.json)|기존 SPY·SPMO 고정 혼합 15.65% 대 SPY 14.77%는 당시 별도 판독이다. 보유 정책을 재검정하거나 변경하지 않았다.|
|[#425](https://github.com/jaehojung1879-netizen/Investment/pull/425) 12b3f14d, research/integrated_decision_tool_v1/{research-role-map.json,build_role_map.py,BACKTEST-PREREG-ko.md,bt-inputs}|미국 퇴출 324개 중 212개 가격 공백과 signal-history 가격 장부 부재. 연말당시 실제 미국 편성표와 종결대가를 재구성할 수 없어 #425 A/B는 미계산. DEXKOUS는 환율 대조에 사용했다.|
|[#429](https://github.com/jaehojung1879-netizen/Investment/pull/429) f6e13a67, research/active_manager_decision_attribution_v1|공개 지연·분기 수량 대조법과 extra.json을 사용했다. [기존 OpenFIGI 매핑](../us_rank_independent_check_v1/inputs/openfigi-cusip-map.json)과 별도 보정표를 결합했다. 잔류 기업의 사후 기여도를 매매 신호로 쓰지 않았다.|
|[#430](https://github.com/jaehojung1879-netizen/Investment/pull/430) f9f5411a, research/market_expectations_long_return_v1|저장된 36개월 보유 40.12%, 재선정 45.42%, SPY 50.46%는 별도 표본이다. 회전과 원복을 분리했고 이전 공개가격 캐시와 중복 종가 10,802건이 일치했다.|

[실제 대조 건수](results/reuse.csv)와 [추가 대조 파일 해시](CROSSCHECK-SHA256)를 남겼다. #425 환율과 3,709일의 절대 차이 중앙값은 18.06bp, 최대 375.78bp다. 뉴욕 정오와 공급자 종가의 시차가 있어 원화 결과는 근사다. 보조 대조 자료는 성과 계산 입력으로 교체하지 않았다.

## 문헌·공식 문서

- [Plyakha, Uppal, Vilkov](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2724535)는 동일가중의 노출과 월별 복원의 효과를 나눈다. 여기서는 최초 배분을 고정하고 분기 복원을 비교했다. [Novy-Marx와 Velikov](https://doi.org/10.1093/rfs/hhv063)는 신규 진입보다 계속 보유 문턱을 낮추는 비용 절감 효과를 다뤘다. 완충 전후의 총수익과 비용을 모두 보존했다. [Farago와 Hjalmarsson](https://academic.oup.com/raps/article/13/2/307/6874022)은 소수 종목이라도 반복적으로 분산을 복원하면 장기 시장가중 보유를 이길 수 있음을 보인다. 큰 승자가 집중된 짧은 표본에서의 원복 열세와 양립한다.
- [Nasdaq p.2](https://indexes.nasdaq.com/docs/NDXE%20Performance%20Update_Dec%202025.pdf) 누적 총수익으로 구간 복리를 역산하고 [S&P p.10](https://www.spglobal.com/spdji/en/documents/performance-reports/dashboard-sp-500-factor-2025-12.pdf) 모멘텀의 반올림된 연율을 사용했다. 대시보드 설명의 역변동성 가중은 [공식 방법론](https://www.spglobal.com/spdji/en/documents/methodologies/methodology-sp-momentum-indices.pdf) 2026년 11월판 pp.6–11, 18–19, 21 및 [투자설명서](https://www.sec.gov/Archives/edgar/data/1378872/000119312526502868/d883237d497k.htm)의 시총×점수 설명과 다르다. 변동성은 점수 산출에 들어간다. 설명서의 업종 제약 문구만으로 임의의 업종 한도를 설정하지 않았다. S&P 500 Momentum 출시일은 2014-11-18이며 그 이전 소급분을 ETF 기록으로 쓰지 않았다.
- [NDXDWA](https://indexes.nasdaq.com/docs/methodology_NDXDWA.pdf)는 1·4·7·10월 두 번째 금요일 자료, 세 번째 금요일 뒤 거래일 개장 효력, Point & Figure 상대강도 순위 50 미만의 기존 종목 우선, 21개 동일가중이다. QQQA 신호는 역추정하지 않았다. [NDX](https://indexes.nasdaq.com/docs/methodology_NDX.pdf) 및 [2026년 7월 변경 FAQ p.3](https://indexes.nasdaq.com/docs/2026_NDX_Changes_FAQ.pdf)에 따르면 5월 1일부터 상위 40위 신규 대기업의 15거래일 신속 편입과 유통주식 3배 한도가 도입됐고 10bp 퇴출·분기 중 TSO 조정은 종료됐다. 6월 22일 기존 종목 저유동주 조정, 비상장분 포함 순위, 125위 밖 분기 심사가 적용됐다. 이를 과거에 적용하지 않았다.
- [SEC N-PORT 안내](https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets)와 [EDGAR](https://www.sec.gov/edgar/search/) 원문을 썼다. 분기 ZIP 게시일 대신 개별 NPORT-P 제출일을 사용했다. [공시·결측표](results/coverage.csv)에 원문 accession이 있다. [수집 코드](filings.py)에 시리즈 ID와 XML 경로가 있다. 가격·배당·분할·원달러는 [Yahoo Chart 요청](fetch.py)이다.

## 원천 경계

공개 XML 160건에서 IVV 2025-09-30 중복 보고기간은 가장 먼저 접수된 한 건을 택해 159개 펀드·보고일을 사용했다. 시리즈와 repPdDate를 확인하고 양의 평가액을 가진 보통주 계열 EC·NS 37,246행을 정규화했다. 파생·대여 담보·펀드 현금은 제외했으므로 순자산과 완전히 같지 않다. CUSIP이 비면 ISIN 안의 식별자를 사용하고 종목명과 기존 매핑으로 보완했다. 복수 주식종류는 따로 거래하고 Alphabet 기여도는 합산했다.

|펀드|보고일 범위|관측 수|주식 행|가격 없는 행|평균 누락 평가액|최대|
|---|---|---:|---:|---:|---:|---:|
|IVV|2019-09~2026-09|29|14,613|829|1.59%|3.69%|
|QQQM|2020-11~2026-08|24|2,435|123|1.30%|2.85%|
|SPMO|2019-11~2026-08|28|2,780|104|1.31%|3.25%|
|QQQA|2021-05~2026-08|22|464|10|2.05%|6.47%|
|RSP|2019-10~2026-07|28|14,106|804|5.67%|10.49%|
|QQQE|2019-10~2026-07|28|2,848|170|6.03%|11.08%|

- [수량 대조](results/valuation_check.csv)는 평가액÷보유 주식 수를 보고일 직전 5일 이내 종가와 비교했다. 이후 분할계수를 되돌린 35,211건 중 35,205건이 1% 이내였다. CCI 1건은 약 2.06%로 남겼다. 옛 Arconic의 HWM 연결 5건은 약 30.4% 차이로 2020년 3월까지 가격을 차단했다. 펀드 보유수량은 발행주식수 또는 IWF가 아니다.
- [ETF 검산](results/etf_check.csv)은 일별 (종가+분배금)÷전일 종가와 조정종가 비율 대조다. ETF별 연환산 로그 차이 절댓값은 0.29bp 이하, 단일 일자 최대는 약 4.99bp다. 동일 공급자 내부 대사이며 외부 공식 NAV 확인 범위는 아니다. 분할조정 종가에 분할을 다시 곱하지 않았다. 공급자가 기록한 배당·특별분배를 권리락일 종가에서 해당 증권에 재투자했다. A의 수량 유지는 이 재투자와 분할 이외의 자발적 매매가 없다는 뜻이다.
- 상폐·현금인수·교환합병·분사 최종 대가, 종목코드 재사용, 세금 원가 배분은 완전하지 않다. 사라진 종목을 명단에서 소급 제거하지 않았다. 연속 가격을 만들 수 없는 날은 0%로 놓고 관측이 다시 연결된 구간부터 수익을 반영했다. 매 평가 구간 양끝 중 가격이 없는 자금은 그때마다 전손으로 보는 별도 스트레스도 계산했다. 재배분하면 다시 손실을 볼 수 있어 실제 하한의 추정치로 쓰면 안 된다. max_unpriced는 구간 양끝 기준이며 장중·중간 결측 전부를 포착하지 못한다. IVV 공시액 36개월 A의 평균 만기 배수는 1.440에서 1.414, B는 1.428에서 1.061로 바뀐다. 이 민감도 때문에 작은 교체 효과의 부호도 확정하지 않는다.

## 규칙과 추정량

1. clock 0은 보고일 직전 또는 당일 마지막 종가, 1은 제출일 다음 미국 거래일 종가다. 시차 54~64일, 평균 60.1일이다. [공시별 비교](results/flash.csv)는 그 종가부터 다음 동종 시계까지 거래비용 전이다. [연말 실험](results/cohorts.csv)은 2019~2025년 각 연말과 분기 말에 당시 해당 시계에서 도달한 최신 명세를 쓴다. 공시 직후 비교와 분기 말 복원은 다른 실험이다. 252개 후보 창에서 과거 공시 없음 24개, 미성숙 108개를 [분리](results/incomplete.csv)했다. 120개 창별 12개 경로를 계산했다. 2026년 12월은 사용하지 않았다.
2. A 무매매, B 원복, C 최초 명단 중 관측이 남은 부분만 최신 공시액 비율로 재배분하고 이탈분은 그대로 둔다. 가격만 움직인 고정 주식수 시총에서는 C=A임을 합성 검산했다. D는 최초 배분을 유지하며 명세에서 사라진 보유분만 팔고 그 돈을 신규에 목표비율대로 나눈다. 새 종목만 있으면 매수 재원 0, 퇴출만 있으면 잔류분에 비례 배분한다. E는 새 명세의 동일 또는 공시액 목표로 전면 조정한다. E−D−B+A는 교체와 비중 변경의 결합 효과이고 공시액 E에는 잔류 기업의 목표 갱신도 섞인다. 실제 지수사의 편입 효과는 미식별이다.
3. 거래 직전 금액×다음 수익으로 원금 1당 종목 손익을 누적했다. 신규는 직전 보유 0에서 양수가 된 첫 편성 구간, 기존은 최초 포함 나머지, 퇴출은 다음 조정에서 0이 되기 직전 구간이다. ETF 자체의 HHI 1은 한 상품 보유를 뜻하므로 기초자산 집중도 비교에 쓰지 않는다. top10은 최초 평가액 상위 10개만 고정한 A/B다. [기업별 상위 기여](results/leaders.csv)와 drop1·drop3은 승자를 사후 제외해 남은 목표를 다시 정규화하며 차순위 보충은 없다.
4. 모멘텀은 효력월 M인 3·9월 세 번째 금요일 종가에 거래하고 휴장일은 직전 거래일을 썼다. 2·8월 말까지 공개된 최신 공시를 사용했다. M−14에서 M−2 월말까지 12개월 가격 변화율을 같은 기간 일별 단순 가격수익률 표준편차로 나눴다. 예를 들어 3월 편성은 전년 1월 말부터 당년 1월 말까지다. 끝점은 앞선 10일 이내 가격, 불가 시 M−11~M−2의 9개월 대용, 150개 일수익과 기준월 10개월 전 거래 흔적이 없으면 채점하지 않았다. 모집단 안에서 표준화 후 ±3 제한, 양수 1+z, 음수 1/(1−z), 0이면 1이다. 채점 수의 20% 반올림, 동점은 코드 순서다. 완충은 정원의 80% 자동 선발, 120% 안의 잔류자를 순서대로 우선하고 빈자리를 채운다. 첫 회 이전 지수 보유자는 가정하지 않았다.
5. cap은 최신 공시 주식 평가액, score는 여기에 점수를 곱한 값이다. limit은 선별 내 공시액 비중 3배와 9% 중 작은 한도로 비례 재배분한 근사다. 방법론 부록 D대로 2026-09-18 장 마감 전까지 증권 단위, 이후 9%는 기업 단위로 GOOG/GOOGL·FOX/FOXA·NWS/NWSA를 묶었다. [공시 대조](results/signal_check.csv)는 다음 편성 전 최초 SPMO 공시일까지 표류시킨 모형을 공시와 비교했다. 효력일별 규정 원본 전체, 공식 편입·상장폐지 장부, IWF·지수주식수·공식 가중기준 가격과 모든 전환 공지를 확보하지 못했다. 규정 확인과 실증 대용을 구별한다.
6. 초기 전체는 결측 좌석까지 유지한다. 선별은 채점 불가 종목이 빠져 사후 생존 편향이 남는다. IVV 평균 504개 중 채점 475개, QQQM 102개 중 96개다. [동일 채점 가능 표본 대조](results/sensitivity.csv)를 병기했다. [업종표](https://github.com/datasets/s-and-p-500-companies/blob/main/data/constituents.csv)는 현재 분류를 보조 진단에만 붙였다. 미확인도 별도 층으로 유지했고 각 층 안에서 비복원 무작위 추출했다. 당시 구성은 공시에서만 왔다.

## 비용·세금과 통계

- #430의 개별주 편도 10bp, ETF 3bp를 적용했다. 매수·매도 금액 양쪽에 부과하며 최초 진입과 마지막 청산도 포함한다. 펀드 보수는 재차 차감하지 않는다. 중간 거래 비용은 거래 직전 비중과 목표 차이의 절댓값 합×편도 요율로 근사했다. 단방향 회전은 절댓값 합의 절반을 연환산하며 진입·청산은 제외한다. 거래·환전비용 2배는 세율을 바꾸지 않는다.
- #425의 양도세 22%와 ETF 내부 과세 이연 구분을 참고했다. 한국 거주자의 별도 계좌를 가정해 원화 이동평균 원가, 연간 실현손익 통산 후 250만원 공제, 배당 원천징수 15%, 환전 편도 10bp를 놓았다. 공제·원천징수·스프레드는 이번 모형 가정이다. 국세청 [양도소득세 안내](https://www.nts.go.kr/nts/main.do)와 [한미 조세조약 제12조](https://www.irs.gov/pub/irs-trty/korea.pdf)를 참고할 수 있다. 실제 신고액이나 개인별 세율을 확인하지 않았다. 배당은 세후 재투자하고 원가에 구간 말 환율로 반영했다. 세금은 연도별 계산 뒤 최종 자산에서 일괄 차감해 중간 납부의 기회비용은 빠진다. 종합과세, 외국납부세액 조정, 다른 손익, 소수점 집행 제한, 시장충격은 별도로 추정하지 않았다.
- 시작일 1억원 일시금 또는 시작일과 이후 각 월말에 다음 달용 100만원을 납입해 마지막 종가에 전량 판다. 첫 달이 짧으면 두 번의 납입 간격도 짧다. 적립은 기존 비중대로 추가하고 조정일에만 목표를 적용한다. XIRR은 실제 일수/365.25이다. 환율은 같은 날짜까지의 마지막 원달러 종가다. SPY·RSP 최장 구간은 2003년 5월 환율 부재로 원화 미계산이며 별도로 12월 말부터 비교했다. 비공개 시계·상위 10개 보조경로도 원화 미계산이다.
- ETF의 cagr_exact는 경과일 연율, cagr는 월 관측 수 연율이다. 직접 경로·대응 비교는 첫 부분 월 포함 월 관측 수 연율이다. 월말 표본표준편차×√12, 고점 대비 가장 깊은 월말 손실, 저점부터 이전 고점 회복 월수(미회복 공란), 고점 아래 최장 기간, 상대 부의 고점 아래 최장 월수, 월 차이 표준편차×√12를 기록했다. 이동 창은 온전한 월만 썼다. 수익률·기여·회전은 소수, gross/net/double은 청산 배수, krw는 원이다. coverage의 equity_pct는 %다.
- 쌍별 동일 월의 수익률 차이에 길이 12개월 원형 블록을 5,000회 복원 추출했다. 연환산 산술 차이의 2.5·97.5백분위와 중심화한 양측 p값을 사용했다. 24개월 미만은 구간·검정 미계산이다. ETF 50개, 선별 60개, 공개 후 연말 대조의 계산 가능한 비교를 각각 Holm 보정했다. 2021~2022의 일부 ETF 차이는 보정 후에도 작게 나오지만 독립 블록 2개뿐이고 이미 알려진 구간이다. 81·69개월 선별 실험도 비중첩 12개월은 6·5개다. 36·60개월 중첩 창이나 동시 시작 묶음을 독립 시행으로 세지 않았다. [직접 보유 대응표](results/direct_paired.csv)

## 실행 기록과 검증 범위

Python 3.12, pandas 2.3.0, NumPy 2.3.1, SciPy 1.16.0. 원천 XML·가격 배열·편성표는 커밋하지 않았다. 입력 파일의 전체 경로와 SHA-256은 [원천 영수증](SHA256SUMS)에 있다. 해시가 바뀌는 온라인 재수집은 원본 재현이 아니다. 원문이 없는 별도 환경에서도 아래 검산은 네트워크나 봉인 입력 없이 실행할 수 있다.

```bash
cd research/us_index_attribution_v1
python index_attribution.py | diff - index-check.txt
python -m pytest -q checks.py
sha256sum -c RESULTS-SHA256
```

아래는 이번 실행을 정리한 기록이다. 저장된 동일 역사 재실험이나 별도 후속 실행 승인을 부여하지 않는다. 비공개 작업 디렉터리에서 이 폴더의 스크립트·fix.json·입력 해시 파일과 기존 식별자 openfigi.json, #429 extra.json, #425 dex, #430 old/{SPY,QQQ,SPMO}.px를 사용했다. 보조 대조 파일은 별도 해시를 확인한다. 입력 해시에는 변동 가능한 검색 응답 메타데이터까지 들어 있어 엄격 대사는 당시 캐시에 한정된다.

```bash
python refs.py
python filings.py
python parse.py
python fetch.py SPY RSP QQQ QQQE SPMO QQQA KRW=X IVV QQQM
python -c "import pandas as pd, fetch; fetch.run(pd.read_csv('h.csv').ticker.dropna().unique())"
sha256sum -c SHA256SUMS
sha256sum -c CROSSCHECK-SHA256
python data_io.py
OPENBLAS_NUM_THREADS=1 python run_local.py
```

규칙과 입력을 먼저 고정한 뒤 같은 실험의 코드 검산 과정에서 C의 동일 출발 경로가 이후 공시액으로 전환되는지 수정했다. 전손 스트레스는 재매수한 미가격 자금에도 적용했고 퇴출 기여는 직전 편성 구간 전체로 집계했다. 12개월 경로의 블록 검정을 비웠다. 동일 채점 명단에서 같은 기여기업을 제외한 표는 사후 민감도다. 조합·주기·상한은 변경하지 않았다. 사용한 실행 코드는 최종 검산 흐름으로 정리했다.
