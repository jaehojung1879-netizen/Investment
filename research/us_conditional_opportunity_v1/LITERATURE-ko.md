# 선행연구 검토와 가설 압축 (결과 계산 전 작성)

- 작성: 2026-12-19, 새 성과 계산 전.
- 원칙: 원논문, 후속 반증, 독립 재현, 실제 운용성과를 함께 본다. 구루 발언·사후 인터뷰는 인과 증거로 쓰지 않는다.
- 저장소 선행 결과를 같은 비중으로 취급한다. 이미 반증된 형태는 새 근거 없이 반복하지 않는다.

## A. 경제 국면과 잠재 상태

| 연구 | 주장 | 후속 반증·재현 | 이 연구에서 쓰는 방식 |
|---|---|---|---|
| Hamilton (1989, Econometrica) | 2상태 마르코프 전환이 경기 국면을 포착 | 실시간 smoothed 확률은 미래 정보를 포함. 국면 수 선택은 표본 의존 | 실시간 vintage마다 필터 확률만 사용, 국면 수는 BIC로 1~3 중 선택 |
| Ang–Bekaert (2002, RFS), Guidolin–Timmermann (2007, JEDC) | 국면별 평균·공분산이 다르면 배분이 달라진다 | 표본 외 이득은 작고 불안정(국면 추정오차) | H2의 국면 평균 모형(M3)으로만 사용 |
| Stock–Watson (2002), McCracken–Ng (2016, JBES) FRED-MD | 100개 이상 계열의 공통요인이 거시 예측에 유용 | 주식 수익 예측력은 약함(Ludvigson–Ng 2007은 일부 양성) | 실시간 vintage(1999-08~2026-11)에서 8개 영역별 첫 주성분 |
| Welch–Goyal (2008), Goyal–Welch–Zafirov (2024) | 대부분 거시 예측변수는 표본 외에서 과거평균을 못 넘는다 | 저장소 #428·#433도 BY 통과 0 | 시장 방향 예측은 다시 하지 않는다 |
| 저장소 #367 | 금융위험 조기경보: 모든 후보가 기저율보다 나쁨(사건 5건) | — | 사건 수가 적다는 제약을 H1에 그대로 적용 |

## B. 조건부 투자전략

| 연구 | 주장 | 후속 반증·재현 | 이 연구에서 쓰는 방식 |
|---|---|---|---|
| Moreira–Muir (2017, JF) 변동성 관리 | 변동성 역수 조정이 알파를 만든다 | [Cederburg 외 (2020, JFE)](https://www.lehigh.edu/~xuy219/research/COWY.pdf): 103개 전략 중 53 대 50, 실시간 결합은 원 포트폴리오를 못 넘음. [Liu–Tang–Zhou (2019, JPM)](https://profiles.wustl.edu/en/publications/volatility-managed-portfolio-does-it-really-work/): 전체표본 상수의 미래정보, 실시간 MDD 68~93%. [Barroso–Detzel (2021, JFE)](https://econpapers.repec.org/RePEc:eee:jfinec:v:140:y:2021:i:3:p:744-767): 비용 후 시장 외 요인은 0 | 저장소 #358 VM1T 타이밍 +0.034%p, #415 위험 전용. 시장 변동성 타이밍은 반복하지 않는다. H3은 위성(상대위험)에만 적용, 목표치는 실시간 중앙값 |
| [Daniel–Moskowitz (2016, JFE)](https://www.nber.org/papers/w20439) | 모멘텀 붕괴는 하락장 후 고변동성 반등에서 예측 가능 | 롱숏 기준. 롱온리 상위 10분위의 상대 붕괴는 작다 | H3 반증: 관리 효과가 하락장 상태 회피와 같은지 분해 |
| Barroso–Santa-Clara (2015, JFE) | 모멘텀 위험관리(목표 변동성)가 붕괴를 줄이고 샤프를 두 배로 | 위 Cederburg·Barroso–Detzel 비판 적용 | H3의 위성 크기 규칙 원형 |
| Moskowitz–Grinblatt (1999, JF) 산업 모멘텀 | 산업 12개월 수익이 다음 달을 예측 | [Ehsani–Linnainmaa (2022, JF)](https://www.nber.org/papers/w25551): 요인 모멘텀이 산업 모멘텀을 포괄 | H2의 가격 전용 비교 기준(M1) |
| [Stangl–Jacobsen–Visaltanachoti (2009)](https://mro.massey.ac.nz/items/ccadcb8d-2658-456b-9aab-4ba840fba845) 경기 순환 섹터 순환 | 완전한 국면 예지에도 연 +2.3%, 현실적 시점 오차·비용 후 유의성 소멸 | Molchanov–Stangl(2023) 재확인 | H2의 귀무 기대: 거시 조건 산업 선택은 실시간에서 약하다 |
| [Asness (2016) 요인 타이밍](https://www.aqr.com/Insights/Research/Journal-Article/The-Siren-Song-of-Factor-Timing), AQR "Factor Timing is Hard"(2017) | 가치 스프레드 타이밍은 약하다 | 저장소 #404 국면별 요인 지도(서술) | 요인 타이밍 상태표는 서술로만 |

## C. 기업이익과 거시

| 연구 | 주장 | 후속 반증·재현 | 이 연구에서 쓰는 방식 |
|---|---|---|---|
| Campbell–Vuolteenaho (2004, AER) | 할인율 뉴스 하락은 일시적, 현금흐름 뉴스 하락은 영구적 | 분해는 VAR 사양에 민감 | H1의 할인율(D) 대 손상(M) 분류 근거 |
| [Muir (2017, QJE)](https://ideas.repec.org/a/oup/qjecon/v132y2017i2p765-809..html) | 금융위기에는 위험 프리미엄이 크게 오르고 경기침체·전쟁에는 아니다 | [Baron–Laeven–Penasse–Usenko "Investing in Crises"](https://repec.cepr.org/repec/cpr/ceprdp/DP15858.pdf): 44개국, 위기 매수 장기수익은 소폭 높을 뿐, 배당이 줄어 P/D가 회복 | H1b: 신용 스트레스 하락 후 장기 수익이 더 높은가 |
| [Krishnamurthy–Muir (2025, JF)](https://nber.org/papers/w23850) | 스프레드 급등 크기와 사전 신용팽창이 위기 심도를 예측 | 국제 패널 결과 | H1a: 신용 스트레스 하락은 단기 추가 하락이 큰가 |
| Gilchrist–Zakrajšek (2012, AER) 초과채권프리미엄 | 신용 스프레드가 경기와 주식을 예측 | GZ 계열은 이번 원천에서 확보 불가 | BAA−GS10으로 대체(등급 A: 시장가격) |
| Weber (2018, JFE) 현금흐름 듀레이션 | 장기 듀레이션 주식은 금리 상승에 민감 | — | H2 금리 영역 요인 × 산업 금리 민감도에 반영 |
| 저장소 #428 | 거시→요인 52개 관계 BY 전부 탈락 | — | H2 귀무 기대 |
| 저장소 #430 | 실적 요구치 통과군이 오히려 낮은 수익 | — | 이익 개정 가설은 원천(I/B/E/S) 부재로 제외 |

## D. 실제 기관·투자자

| 대상 | 검증 가능한 규칙·성과 | 판단 |
|---|---|---|
| Invesco OMFL (FTSE 동적 다요인, 2017-11 상장) | 경기선행지수·위험선호로 4국면 판정 후 요인 교체. [공개 집계](https://portfolioslab.com/symbol/OMFL)는 S&P 500 대비 베타 0.93, 알파 연 1.75%로 제시하지만 날짜·기준 불명. 저장소 #415는 다요인 ETF 10년 성과가 시장과 비슷하다고 정리 | 국면 기반 요인 교체의 실상품. 시장 대비 우위 입증 안 됨 |
| AQR | 요인 타이밍에 회의적(Asness 2016). 2018~2020 스타일 프리미엄 장기 손실 | 정적 다요인 유지, 타이밍은 극단에서만 소량 |
| Research Affiliates | "How can smart beta go horribly wrong"(Arnott 외 2016): 밸류에이션 기반 요인 기대수익 | 요인 밸류에이션 원천 미확보로 제외 |
| Bridgewater All Weather | 위험 균형. [2022년 약 −22%](https://caia.org/node/7312), 2008년 −20%보다 나빴다 | 위험 예측(상관 안정 가정)이 실패한 실제 사례. H3 반증 관점에 반영 |
| Druckenmiller, Buffett, Marks | 유동성·공포 시 매수·사이클 관찰 발언 | 인과 증거로 쓰지 않음. Buffett의 2008 매수는 H1의 "금융위기 매수" 사례로만 언급 |

## 가설 압축 (최대 3개)

1. **H1 하락 원인 분류(사용자 가설 A, Muir 대 Krishnamurthy–Muir·Baron 외의 상충 예측을 시험).** 근거가 강하고 미국 장기 일별 자료로 실시간 분류가 가능하다. 사건 수가 적다는 것이 최대 약점이다.
2. **H2 실시간 공통요인 조건부 산업 선택(사용자 가설 B를 Stangl 외 반증과 산업 모멘텀 기준으로 재정의).** 저장소의 거시→요인 실패(#428)와 달리 산업 단면, 실시간 FRED-MD vintage 공통요인, 조건부 민감도를 쓴다.
3. **H3 상대위험 관리 위성(사용자 가설 C를 저장소 반증 후 남은 형태로 재정의).** 시장 변동성 타이밍은 #358·#415에서 수익 개선이 없었으므로 제외한다. #433에서 유일하게 확인된 상대위험 예측력(R² 58%)을 기존 정책 후보(80/20 위성)의 크기 조정에 쓴다.

제외한 후보와 사유:
- 이익 전망 수정·PEAD: 무료 실시간 원천(I/B/E/S) 없음.
- 할인율·현금흐름 분해의 직접 추정: VAR 사양 민감도가 커서 H1의 단순 분류로 대체.
- 요인 밸류에이션 타이밍: 요인 밸류에이션 원천 미확보, AQR 반증.
- 시장 변동성 관리: 저장소 반증(#358, #415).
