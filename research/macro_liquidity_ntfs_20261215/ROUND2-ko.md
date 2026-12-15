# 거시경제–주식수익률 연구 2차: 수준·충격·전이·국면의 분리

2026-12-15 KST | GPT 직접 계산·문헌 종합 | EXPLORATORY, NOT PRODUCTION

## 연구 목적 및 범위
사용자의 질문은 실제 투자에 재사용할 거시경제 정보의 발굴이다. #427의 REPORT-ko.md를 확장한다. #329/#331/#358/#361/#367의 기존 결과·승인 경계를 유지한다. 기존 모델 최적화, 봉인 재실행, 계좌 접근, 운영 원장, 실거래, main 병합 없음.

이번 직접 분석은 1962–2025년 미국 연간 자료, 1981–2025년 한국 지수 수준에서 시작한 연간 탐색이다. 공개 웹 표에서 수치 전사 후 Python pandas/numpy/scipy로 실행했다. 컨테이너에서 원천 CSV 직접 다운로드는 DNS 제약으로 실패했다. 전사 오류의 가능성이 있고 별도 독립 원자료 대사는 미완료다. 연평균 금리와 달력연도 수익률은 시간 집계가 다르다. 연간 실물지표는 수정치이며 발표 당시 이용 가능 자료가 아니다. 다중검정 보정은 하지 않았으며 분석 결과는 가설 생성용이다.

## 원천과 정의
- 미국 주식 및 10년 국채의 명목 연간 총수익률(%): Aswath Damodaran, https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/histretSP.html (연간 배당 포함 주식, 모델링된 국채 투자 수익률, 개인세금 제외; 2025 주식 17.78%, 국채 7.80%).
- 장기금리: https://fred.stlouisfed.org/data/RIFLGFCY10NA (연평균 10년 constant maturity, investment basis).
- 단기금리: https://fred.stlouisfed.org/data/RIFSGFSM03NA (연평균 3개월 T-bill, discount basis; 10년과 호가 기준이 다르므로 스프레드는 대용치).
- 실질 GDP 성장률: https://fred.stlouisfed.org/data/A191RL1A225NBEA (연간 % 변화, BEA 수정 자료).
- 물가: https://fred.stlouisfed.org/data/FPCPITOTLZGUSA (World Bank, 연간 CPI 상승률, 2024까지).
- KOSPI 연말 종가: https://en.wikipedia.org/wiki/KOSPI (연간 표, 1981–2025; 2차 출처라 원천 KRX 전체 대사 미완료; 2025 4214.17, 2024 2399.49). 배당 제외 가격수익률이며 KODEX 200 총수익률이 아니다.
- 원달러 환율: https://fred.stlouisfed.org/data/AEXKOUS (연평균 KRW/USD, 상승 = 원화 약세).
- 관측 시점: 2026-12-15, 2026년 미완료 수익률은 포함하지 않음.
- 금리와 성장률, 물가 변화는 전년 대비 %p. 환율은 전년 대비 % 변화. Pearson 상관계수. 다음 해 수익률은 r[t+1]. 원천 저작권/재배포 조건을 확인하지 못한 전체 원자료는 복제하지 않는다.

## 1. 미국 직접 계산
| 변수 | 당해 | 다음 해 | 2년 뒤 |
|---|---:|---:|---:|
| 10Y | .040 | .092 | .082 |
| 3M | .020 | .060 | .062 |
| 10Y−3M | .049 | .073 | .042 |
| GDP 성장 | −.009 | −.200 | .070 |
| CPI 상승률 | −.143 | .066 | .124 |
| Δ10Y | −.202 | .055 | .067 |
| Δ3M | −.110 | .007 | .156 |
| Δ스프레드 | −.029 | .040 | −.160 |
| ΔGDP 성장 | .181 | −.234 | .069 |
| ΔCPI 상승률 | −.354 | −.072 | .185 |

금리/성장률 수준: 당해 n64, 다음 n63; CPI 수준 n63, 다음 n63; 변화율: n63/62(물가 n62/62). ΔCPI 당해 raw p=.005, 다음 p=.576. 동시 관계는 예측력·인과를 뜻하지 않는다. 공개 발표 예상 대비 서프라이즈가 아닌 연간 실현치이다.

| Δ10Y | ΔCPI | n | 주식 평균 % | 국채 평균 % | 주식 음수 비율 % | 다음 주식 평균 % |
|---|---|---:|---:|---:|---:|---:|
| + | + | 25 | 6.33 | 2.28 | 32.0 | 10.17 |
| + | − | 9 | 19.43 | .01 | 11.1 | 15.51 |
| − | + | 9 | 11.65 | 9.95 | 22.2 | 15.06 |
| − | − | 19 | 15.99 | 11.59 | 10.5 | 10.93 |

| ΔGDP | ΔCPI | n | 당해 주식 % | 다음 주식 % |
|---|---|---:|---:|---:|
| + | + | 17 | 11.85 | 7.38 |
| + | − | 14 | 14.50 | 17.24 |
| − | + | 16 | 3.50 | 15.49 |
| − | − | 14 | 19.69 | 7.56 |

ΔGDP=0 한 해 제외. 성장 둔화/물가 가속 동시 주식 음수 비율 43.8%. 실현 환경의 조건부 설명이지 당시 알 수 있는 매매 규칙이 아니다.

주식·국채 Pearson: 1962–2025 .064(n64), 1962–1989 .289(n28), 1990–1999 .500(n10), 2000–2019 −.662(n20), 2020–2025 .678(n6). CPI 가속/둔화만 분리하면 .020/−.004로 이 차이를 설명하지 못한다. 2022 주식 −18.04%, 국채 −17.83%. 최근 6개 연도 표본은 작고, 사후 기간 선택이다. 채권의 분산 효과는 고정적이지 않지만 인플레이션 가속만으로 상관 체제를 판단할 수 없다.

## 2. 단순 연평균 역전 정책의 진단
전년도 연평균 10Y−3M<0이면 당해 주식 0%, 아니면 100%. 현금수익률은 당해 3M 연평균 할인수익률로 근사. 동일 평균 주식비중 고정 대조. 연말 기준만 평가, 거래비용/세금/실제 체결/공개 지연 없음. 신규 독립 투자 검증이나 NTFS 원형 재현이 아니다.

| 1963–2025 (n63) | CAGR % | 연말 MDD % |
|---|---:|---:|
| 주식 100% | 10.75 | −37.43 |
| 역전 전환 (평균 주식 90.48%) | 9.99 | −37.43 |
| 동일 비중 고정 | 10.27 | −33.55 |

2019–2025 (7년): 17.12/12.25/13.24% CAGR, 전환 평균 주식 71.43%. 연평균 역전 1973, 1974, 1979, 1981, 2023, 2024; 다음 해 5/6 상승. 1969 연평균 0. 연평균으로 월별 역전을 놓치는 사례가 많음. 따라서 이 정책 실패를 수익률곡선 정보 전체의 실패로 해석하지 않는다.

## 3. 한국 직접 계산 (KOSPI 가격수익률)
| 변수 | 1982–2025 당해 | 다음 해 | 1999–2025 당해 | 다음 해 |
|---|---:|---:|---:|---:|
| ΔUSD/KRW | −.151 | .435 | −.215 | .366 |
| 미국 주식 TR | .206 | −.077 | .479 | −.249 |
| Δ미국10Y | −.075 | −.328 | −.132 | −.098 |
| Δ미국3M | −.016 | −.199 | −.105 | −.064 |
| 미국 장단기차 | .059 | .084 | −.040 | −.013 |
| 미국 GDP 성장 | .058 | .056 | −.085 | −.196 |
| Δ미국 CPI | −.080 | −.117 | −.279 | −.103 |

전체 당해 n44/다음 n43, CPI 당해 n43. 1999 이후 n27/26, CPI 당해 n26. 환율 다음 해 Pearson .435(raw p=.004), Spearman .332; 1997–99의 신호 연도 제외 .184/.193(n40); 1997–99와 2008–09 제외 .105/.123(n38). 이는 위기/반등 의존성을 보여 주는 사후 민감도 진단이며 새로운 최적 표본 선정이 아니다. 미국 장기금리 변화의 다음해 관계 역시 1999 이후 약화. 환율 수준의 평균 시점과 지수 종가가 다르고, 가격의 동시 내생성 존재. 일반적인 환율 역발상 매수나 미국 금리 기반 KODEX 200 비중 신호 채택 근거 없음.

## 4. 선행연구: 예측 대상별 증거 분리
1. Bernanke & Kuttner (2005), 예상 밖 통화정책과 주식 반응: https://www.federalreserve.gov/econres/feds/what-explains-the-stock-markets-reaction-to-federal-reserve-policy.htm . 25bp 예상 밖 인하와 약 1% 시장 상승의 평균 관계. 정책 발표의 반응이지 지속 수익률 예측이 아님.
2. Modugno & Palazzo (2025), https://www.federalreserve.gov/econres/feds/decoding-equity-market-reactions-to-macroeconomic-news.htm : 활동·물가 발표 서프라이즈 지수로 분기 주가 변동의 약 34% 설명. 동기간 설명력이지 다음 분기 R² 아님. **실제 발표−발표 직전 기대**와 시장 반응을 기록해야 하는 근거.
3. Pike & Vazquez-Grande (2019), https://www.federalreserve.gov/econres/notes/feds-notes/out-of-sample-performance-of-recession-probability-models-20191213.html : 1978.03–2018.08 월별 표본외 AUROC(표1·2). 침체 시작과 진행 분리.
| 변수 | 다음 12개월 중 침체 | 다음 12개월 중 침체 진입 |
|---|---:|---:|
| 10Y−3M | .70 | .93 |
| NTFS | .73 | .92 |
| EBP | .78 | .59 |
| 10Y−3M + EBP | .88 | .93 |
| NTFS + EBP | .88 | .92 |
AUROC는 침체 구별력이지 주가 예측력, 확률 정확도 또는 수익률이 아니다. 기존 침체 월 제외 여부에 따라 예측 문제와 평가 표본이 달라진다. EBP 단독은 침체 진입보다 진행 상태에 정보가 있으며, 두 신호는 역할이 다르다.
4. Moench & Stein (2026, 온라인 2025-09-02), https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/abs/equity-premium-predictability-over-the-business-cycle/2DB91AB43900E18630D84C78F7FE85A8 : 침체 시작 전 수익 하락, 시작 후 회복(V자형), 수익률곡선 기반 침체확률로 표본외 주식 위험프리미엄 예측 개선, 1982 구조변화 보정. 저널 초록 검토; 워킹페이퍼 전문 접근 실패, 수익률·구현 검증은 미완료. 중요한 연결 후보이지 채택 아님.
5. Engstrom & Sharpe (2019), https://www.federalreserve.gov/econres/feds/files/2018055r1pap.pdf : 1차 REPORT-ko.md 표3/4 원문 분석 참조. NTFS 역사적 전환의 평균 수익 개선은 비유의, 변동성 및 최악 4분기 손실 개선 유의. 발표 이후 독립 검증 미완료.
6. Ozdagli & Weber (2026, 온라인 2025-12-02), https://academic.oup.com/rfs/article/39/5/1411/8362879 : 통화충격에 대한 주가 반응 중 55–85%를 생산 네트워크의 간접 효과로 추정. 모형 기반 귀속이며 미래 초과수익 예측 아님. #408–411의 수요·공급·이익 전달을 거시 충격과 결합할 경제적 근거.
7. Brooks (2017), https://www.aqr.com/Insights/Research/White-Papers/A-Half-Century-of-Macro-Momentum : 1970–2016 국제 멀티자산 매크로 모멘텀 가상 포트폴리오. Exhibit 3 연간 총 초과수익 주가지수 8.2%, 통화 6.8%, 채권 5.6%, 단기금리 8.8%, 복합 13.0%; 복합 Sharpe 1.2. 롱숏/위험 조정, 거래비용 전 모의 성과, 현금 초과이지 SPY 초과가 아님. 발표 후 실운용 검증 별개. 직접 적용 불가.
8. #427 1차: Anbil et al. (2026), https://www.federalreserve.gov/econres/notes/feds-notes/repo-markets-and-the-feds-balance-sheet-implications-for-monetary-policy-implementation-20260826.html : 준비금+RRP/GDP 상태에 따라 국채 결제의 레포 반응 비선형. 주식 전망에 대한 직접 근거가 아님.

## 5. 재사용 가능한 정보: 매매 신호 대신 질문/증거와 반증
- **경기침체 시작 위험**: 10Y−3M, NTFS, 공개 경기선행지표. 역전 후 정상화도 단기/장기 중 어느 금리가 움직이는지 구분. 이미 침체 진행인지 구별. 전환 위험 판단과 주식 보유 판단은 분리.
- **신용 충격 진행**: EBP/HY OAS, 은행 대출태도(SLOOS), 실제 기업 차환. 경기진입 분류가 아니라 자금조달/이익 경로를 평가한다. EBP 변화 자체로 시장 전면 철수하지 않는다.
- **유동성 취약성 vs 실현 스트레스**: 준비금/RRP, TGCR−IORB, SOFR−IORB, 국채 결제, TGA. 국채발행과 월말 일시 효과를 지속 경색과 구분. 1차 스냅숏 유동성/GDP 약 9.05%, SOFR−IORB −2bp(서로 다른 날짜); 취약성 증가 가능성과 당장 경색 부재가 공존.
- **할인율/현금흐름**: 실질금리, 기대인플레이션, 기간프리미엄, 정책 기대 대비 발표, 성장·물가 서프라이즈. 동일 금리 변화라도 원인이 다르면 주식과 채권 반응이 다름. 시장 기대 변화→기업 매출/원가/조달비용/투자→현금흐름, 가치평가 순서로 점검. 금리 변화만으로 종목 점수를 일괄 변경하지 않는다.
- **기업 연결**: AI 투자 주체의 조달 비용과 CAPEX 변경→메모리/전력/장비 주문·가격/마진·가동률→현금 회수; 같은 충격을 받는 여러 종목을 분산으로 오인하지 않는다. #408–411의 경로를 재사용.
- **한국**: 달러 및 원화, 한국은행 정책, 국내·외 신용, 수출 물량/단가, 글로벌 AI 수요. 이번 연간 환율 결과는 위기 사례에 민감하고 KOSPI 총수익률 아님. 외국인 수급과 한국 금리 원천은 이번에 직접 분석하지 않음.

### 결론
연간 상관계수만으로 투자 수익 예측이 가능하다는 증거는 없음. 인플레이션 가속의 동시 주가 관계, 금리-물가 결합 시 상이한 실현 성과, 주식-채권 상관의 시간 변화는 관측. 그러나 예측과 체결에는 적용 불가. 단순 역전 철수 전략은 동일 노출 대조에도 뒤짐. 경기침체 진입 vs 진행의 분리와 네트워크 기반 현금흐름 해석은 문헌 근거가 강한 추가 정보이며, NTFS/침체확률 기반 위험프리미엄 예측이 가장 직접적인 추가 연구 후보. 검증 없이 종합 점수나 투자 비중을 만들지 않는다. 이번 회차로 종료하고, 투자정책 채택은 별도 사용자 승인 및 발표 후 독립·시점 정합 성과 증거 필요.

## 재현 방법
실제 계산은 Python으로 수행. 아래는 동일 계산의 핵심 식(입력 CSV를 위 원천에서 전사하여 생성; 자동 원천 다운로드 코드는 실행하지 않음). US 열: year,stock,bond,y10,y3m,gdp,cpi. 금리와 수익률은 2.5%를 2.5로 입력. 2025 CPI 공란. KR 열: year,kospi,fx. year 오름차순 및 연속 연도 확인. 전체 원자료 파일은 이번 PR에 포함하지 않음. 표본·수치 원천 재확인 전에는 확증으로 인용 금지.

```python
import pandas as pd
from scipy.stats import pearsonr
d = pd.read_csv("us_annual.csv").set_index("year").sort_index().loc[1962:2025]
assert list(d.index) == list(range(1962, 2026))
d["spread"] = d.y10 - d.y3m
cols = ["y10","y3m","spread","gdp","cpi"]
for v in cols:
    d["d_"+v] = d[v].diff()
d["next"] = d.stock.shift(-1)
d["next2"] = d.stock.shift(-2)
for v in cols + ["d_"+v for v in cols]:
    for h in ["stock","next","next2"]:
        z = d[[v,h]].dropna()
        print(v,h,len(z),pearsonr(z[v],z[h]))
for v in ["d_y10","d_gdp"]:
    for a in [1,-1]:
        for b in [1,-1]:
            z=d[(d[v]*a>0)&(d.d_cpi*b>0)]
            print(v,a,b,len(z),z[["stock","bond","next"]].mean(),(z.stock<0).mean())
for s,e in [(1962,2025),(1962,1989),(1990,1999),(2000,2019),(2020,2025)]:
    z=d.loc[s:e]
    print(s,e,z.stock.corr(z.bond))
for s,e in [(1963,2025),(2019,2025)]:
    z=d.assign(w=(d.spread.shift(1)>=0).astype(float)).loc[s:e]
    w=z.w.mean()
    for r in [z.stock,z.w*z.stock+(1-z.w)*z.y3m,w*z.stock+(1-w)*z.y3m]:
        equity=(1+r/100).cumprod()
        peaks=pd.concat([pd.Series([1],index=[s-1]),equity]).cummax().loc[equity.index]
        print(w,100*(equity.iloc[-1]**(1/len(r))-1),100*(equity/peaks-1).min())
kr=pd.read_csv("kr_annual.csv").set_index("year").sort_index().loc[1981:2025]
assert list(kr.index)==list(range(1981,2026))
kr["kr_ret"]=kr.kospi.pct_change()*100
kr["fx_change"]=kr.fx.pct_change()*100
kr["kr_next"]=kr.kr_ret.shift(-1)
kr=kr.join(d)
for s in [1982,1999,2010]:
    for v in ["fx_change","stock","d_y10","d_y3m","spread","gdp","d_cpi"]:
        for h in ["kr_ret","kr_next"]:
            z=kr.loc[s:,[v,h]].dropna()
            print(s,v,h,len(z),pearsonr(z[v],z[h]))
for years in [[],[1997,1998,1999],[1997,1998,1999,2008,2009]]:
    z=kr.drop(index=years)[["fx_change","kr_next"]].dropna()
    print(years,len(z),z.fx_change.corr(z.kr_next),z.fx_change.corr(z.kr_next,method="spearman"))
```
