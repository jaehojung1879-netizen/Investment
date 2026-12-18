# 미국 ETF 하락 후 재진입과 순복리

[한국어 결과](REPORT-ko.md) · [실험 전 고정한 설계](DESIGN-ko.md) · [원천·문헌](SOURCES-ko.md) · [후속 연구용 요약](MEMORY-ko.md) · [집계표](results)

US-REENTRY-NET-01은 별도의 공개자료 탐색이다. 최초 설계 커밋은 4a378df, 기존 연구 기준은 bd090268이다. 봉인 실행기, 과거 정책 실행 함수, 운영 장부를 호출하지 않는다. 이 폴더에서만 작업한다.

## 재현

Python 3.12.14 Linux 환경에서 다음을 실행했다. 저장소에 있는 읽기 전용 JSON 두 개가 필요하다. 중간 자료와 일별 원장은 Git이 추적하지 않는 local/에 남는다.

```bash
cd research/us_reentry_net_v1
python -m venv local/venv
source local/venv/bin/activate
python -m pip install -r requirements.txt
export OPENBLAS_NUM_THREADS=1
python test_synthetic.py
python run.py
python verify.py
```

첫 실행은 공개 일봉·FRED를 내려받는다. 기존 캐시는 덮어쓰지 않는다. 저장 위치는 REENTRY_CACHE, REENTRY_OUT으로 정한다. 원천이 바뀌면 results/sources.csv의 SHA-256과 대조한다. 특히 최신 FRED CSV는 계속 늘어나고 ICE 시계열은 시작일도 이동한다. 검증은 입력 버전 차이와 통계표 차이를 구분한다. 원본 캐시 없는 미래 재수집의 바이트 동일성을 보장하지 않는다. 테스트와 원장 검산에 assert를 사용하므로 python -O 실행은 금한다.

## 파일을 읽는 법

* inputs.py는 가격과 배당, 거래소 일정, 지연 금리, 주간 C1 및 월말 D를 구성한다. test_synthetic.py는 실제 수익 분석 전 합성 경계 검사를 수행한다.
* books.py는 현금·주식·취득원가를 따로 보존한다. 분배금을 재투자하고 비용·세후 목표 비중 방정식을 푼다. signals.py는 월말 검정, 위약 실험, 이동평균 진단, 시기별 위험을 계산한다. events.py는 매도분 단위 비교와 무작위화, extra.py는 귀속·직접 검산·추가 민감도를 담당한다. paired_check.py는 현금에서 시작한 세후 수익과 대조군을 추가로 짝지어 비교한다. 이 추가 검정은 별도 15개 가족으로 보정했다.
* [books](results/books.csv)는 3상품 × 12방식 × 5조건이다. gross는 비용 0, net은 편도 8/8.3bp, double은 2배, tax와 tax2는 각각 기본·2배 비용에 예시 세율과 마지막 매각을 추가한다. end·paid·fees·tax·liquidation·interest·distributions는 USD, growth는 now/wait만 XIRR이고 나머지는 CAGR이다. tax 열은 기간 중 세금, liquidation은 최종 비용과 실현세다. mdd와 cvar는 청산 직전까지 납입금을 분리한 일 수익 지수와 월 하위 5% 평균이다. turnover는 일별 거래절대액/NAV 합계의 연간 절반이다. missed는 일별 기초 현금×(주식−현금 수익률) 합, positive_gap은 양의 부분만 합한 금액으로 복리 자산 차이와 구별한다. 기회 수는 적립은 납입월, 거치는 해당 상품 기간의 기본 매도 수다. buys/sells는 실제 모의 체결 수다.
* [event_summary](results/event_summary.csv)의 delta, lo, hi는 동일 매도분 BASE 대비 63일 차이와 군집 재표집 95% 구간이다. draw는 거래비용을 포함한 사건 내 최대낙폭의 평균이다. full과 first는 기간 안에 해당 단계에 도달한 건만 평균한다. repeat_base는 사건 중 후속 기본 감축 횟수다. hold의 full=0은 무매도다. [permutation](results/permutation.csv)은 초기 1당 말 자산, [cash_tax](results/cash_tax.csv)는 이미 생긴 현금 1당 세후 청산 수익률이다.
* [regression](results/regression.csv)의 slope는 양수 부분의 기울기다. relative 행은 B−S 단위다. cond는 표준화한 설계행렬 조건수다. [secondary](results/secondary.csv)의 상호작용은 월말과 앞선 창 기울기의 차이다. [cross_match](results/cross_match.csv)의 작은 표본은 쌍별 부호검정을 사용한다. asymptotic_p는 작은 표본에서 왜곡될 수 있어 판단에서 제외했다.
* [sensitivity](results/sensitivity.csv)의 log_gap은 거치식에서 월별 로그수익 차 ×12의 평균이다. wait는 매월 새 돈으로 산 주식과 재투자한 분배금의 월말 가치 로그비다. 단위는 월당이고 XIRR 차이와 다르다. 제외 구간은 해당 월의 기여만 제거하며 이후 경로를 다시 만들지 않는다. 출판일 비교는 이 표에서 월말, 회귀에서 신호일 기준이다. 구간 경계가 포함된 달은 실시간 표본이 아니다.
* 모든 비율은 소수다. 공란은 관측 불가·미적용이다. 사건의 선후 비교와 도달일은 새 자료의 경로이며 #415의 원체결 기록으로 해석할 수 없다.

## 로컬 산출물

raw와 행 단위 원자료·가격 재구성 가능 표는 공개 저장소에 올리지 않는다. run.py가 local/results 아래에 생성한다. windows.csv는 월말·위약 창, sales.csv와 paired.csv는 매도 수량과 신호·복귀일, fills.csv는 연속 거래, events.csv와 event_daily.csv.gz는 매도분별 63일 추적이다. fills의 decision은 직전 주간 결정일이고 D_prev는 전일 신호다. 실제 월말 결정은 체결일 직전 세션이다. sales의 signal은 창 안에서 기본 노출 축소와 D 양수가 겹친 날이다. 실제로 앞당긴 여부는 paired 또는 events에서 확인한다. pre_AGG.csv는 AGG 이전 독립 참고표다. cash_cases.csv는 세후 현금 사건, crossings.csv는 이동평균 교차다. 상품_방식_조건.csv.gz는 일별 NAV·보유액·거래·분배·이자·미보유 손익 원장이다.
