# ETF Conditions · 재현 및 결합

[결론과 반증](REPORT-ko.md) · [사전 고정](LOCK-ko.md) · [파일별 원천 및 SHA-256](results/sources.csv) · [거래일 검산](results/coverage.csv)

## 고정 입력과 권한

기준 main bd0902687f806d2e9265f012118085d3f8d59235. #292와 docs/research-memory의 방향·철학·지적 여정·보존 색인, 증거 지도를 우선했다. #404 사후 국면, #406 업종·규모 대조, #415 승인 범위와 실패 보존, #425 통합 판단, #427·428 거시 자료 범위, #430 보유 대 재선정은 PR 요약 중심의 맥락이다. #403은 NAV와 시장가를 구별하는 데 참고했다. 논문 배경은 [Jegadeesh & Titman](https://doi.org/10.1111/j.1540-6261.1993.tb04702.x), [Daniel & Moskowitz](https://doi.org/10.1016/j.jfineco.2015.12.002), [Plyakha 등](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2724535)이다. 논문 규칙의 복제 실험은 아니다.

- [#431](https://github.com/jaehojung1879-netizen/Investment/tree/5c9a1eb663ca19bae3a94cb623693dcb00b2cd4d/research/us_index_attribution_v1) METHOD, REPORT, results/{signals,sensitivity,annual,etf,etf_check}. [#432](https://github.com/jaehojung1879-netizen/Investment/tree/41d404a4c6408657b0aed3f8de0c48f7b78e9295/research/us_431_history_v1) METHOD, REPORT, result/{tests,eras}. 원 가격·편성표·월별 구성 기여가 보존 트리에 없고 입력 영수증만으로는 경로가 정해지지 않는다. 월별 기여는 미제공이다. 원 월별 장부의 별도 승인 보존본이 필요하다. 봉인 재실행과 연간값 월별 배분은 하지 않았다.
- [#433](https://github.com/jaehojung1879-netizen/Investment/tree/e4c7f95ed117c77c2b97c91d9eb9b265a70e10c9/research/us_regime_attention_v1) LOCK, ledger, forecasts 및 io_raw/panel/model/evaluate. 보관 예측 재산술과 새 ETF·일별 대용 실험을 분리했다. 원 실행기는 호출하지 않는다.
- 직접 Yahoo 429, FRED 일부 403. 접근 제한 우회 없이 공개된 Total Real Returns 명목 재투자 차트의 날짜와 첫 데이터 열을 읽었다. SPY 거래일 기준. 가격·환율 원문은 미커밋이다. 2026-12-19 클라우드 Python 3.12.14, 일반 공개 HTTPS, GitHub 저장소 읽기 권한. 동적 HTML·원천 수정·차단 때문에 동일 바이트 재취득을 보장할 수 없다. 429 시 중지한다.
- B는 상장 후 실제 ETF의 사후 재구성, C는 단일 보조 아카이브다. TRR과 Jackson Crow의 2020-04-01까지 조정종가, 저장소 2011~2026 벤치마크를 같은 전일이 있는 날만 비교했다. 두 공급자가 원천을 공유할 수 있다. QQQ의 1999-11-22 일간 괴리 379bp는 미해결이므로 1999는 보조로 두었다. 저장소 대조 3,946일 중 QQQ 최대 14.61bp는 [누락 정정](../../docs/us-readiness/us-qqq-distribution-correction-v1.json)의 2020-09-21이다. TRR에 이미 들어 있어 더하지 않았다. [분할 6건](results/splits.csv)은 별도로 계수를 곱하지 않았다. [Digrin 분배](results/distributions.csv)는 세금 추정용이며 공급자별 이벤트 수가 다르다. SPY·QQQ·SPMO 외의 분배율 합은 과거 분할 단위 불일치 가능성이 있어 과세에 사용하지 않았다.
- coverage는 거래량 필터 전 원천 범위다. 보조 아카이브에 거래량 0이 관측되면 체결용 가격에서 제외했다. 특히 SPMO 373일 누락과 거래량 0인 374일은 중복될 수 있다. 상장일 양 끝 보유와 월별 연속 체결은 별개다. 거래일별 호가·체결 물량을 보증하지 않는다. 섹터·스타일은 아카이브까지만 사용했다. 2020년 4월 이후 보조 열은 결측이다.
- H.10 뉴욕 정오 원/달러, 휴일 직전 값 최대 5일. 저장소 3,908일 중 절대 괴리 중앙값 0bp, 최대 47.00bp. 신고 환율을 재현하지 않는다. DGS2·10은 저장소 FRED 표에 2026년 미 재무부 자료로 빈 날을 보강했다. CPI-U NSA는 BLS, 고용·이익은 필라델피아 연은 빈티지, BAA는 #433 월평균 대안이다. 과거 월말 당시 배포 시각과 개정 이력은 완전 검증하지 못했다. EMV는 1개월 지연이나 사후 재구성이다. French 역시 당시 즉시 사용 가능했다고 단정하지 않는다.

## 재현

격리된 연구 체크아웃 루트에서 실행한다. 기존 입력이 있으면 raw 경로를 그 디렉터리로 지정한다. sources.py는 없는 파일만 받는다. 외부 원천이 바뀌면 sources.csv부터 비교한다. 저장된 파생자료는 재수집 없이 읽을 수 있다.

```bash
set -eu
python -m venv /tmp/etfenv
. /tmp/etfenv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt openpyxl
export OPENBLAS_NUM_THREADS=1
refs=$(mktemp -d)
raw=$(mktemp -d)
for spec in 5c9a1eb663ca19bae3a94cb623693dcb00b2cd4d:us_index_attribution_v1 41d404a4c6408657b0aed3f8de0c48f7b78e9295:us_431_history_v1 e4c7f95ed117c77c2b97c91d9eb9b265a70e10c9:us_regime_attention_v1
do
  git fetch --no-tags --depth=1 origin "${spec%:*}"
  git archive "${spec%:*}" "research/${spec#*:}" | tar -x -C "$refs"
done
cd research/etf_conditions
export PYTHONPATH="$refs/research/us_regime_attention_v1"
python sources.py "$raw"
python analyze.py "$raw" "$PYTHONPATH"
python attribution.py "$refs/research"
python -m pytest -q checks.py
sha256sum --check RESULTS-SHA256
```

## Claude 결합 규약

- [monthly](results/monthly.csv), [states](results/states.csv), [forecasts](results/forecasts.csv)는 decision=YYYY-MM 한 행이다. 미국 월말까지 관측한 상태에 동일 decision의 국면을 붙인다. entry는 다음 달 첫 거래일 종가, exit는 그다음 달 첫 거래일 종가다. 수익은 소수 단위다. [calendar_entry_month](results/calendar_entry_month.csv)는 entry가 속한 달의 전월말→월말 별도 수익이다. entry/exit 열은 결합 키이며 해당 달력 수익의 양 끝이 아니다. 미래 라벨을 설명변수에 붙이지 않는다. states의 breadth는 전통 9섹터 ETF 중 상승 비중이다. 개별 종목 확산이 아니다. dispersion은 그 9개 수익의 표본 표준편차다.
- [relative](results/relative.csv)는 decision과 pair, spread는 산술 차이, log_ratio는 로그 차이, ratioN은 해당 exit까지 끊김 없는 N개월 누적 상대부 변화다. continuous가 참인 마지막 구간을 요약했다. [pairs](results/pairs.csv)의 참여율은 벤치마크 양·음 월 각각의 산술평균 비율, 집중도는 양의 로그 차이 합 대비 상위 기여다. [years](results/years.csv)는 entry 연도별 복리 차이와 시대별 연 로그 차이다. 상관·변동성은 월별, 변동성은 √12 배다.
- AB 예측은 공통 대용 학습, C는 실제 학습이다. 일별 French BusEq와 Mkt-RF+RF를 각각 복리로 묶어 차감했다. M3은 가격·거시·관심, M4는 물가·통화정책·성장 상호작용 3개 추가. 원 EQ 확장창 표준화 ridge와 5블록 CV를 쓰되 h 인수 2로 외부 t−2 및 내부 검증 첫 달 직전 한 행을 제외했다. 예측 대상은 여전히 한 달이다. last_allowed_exit는 학습 가능 경계다. 결측은 원 모형의 학습평균 처리다. R²=1−SSE4/SSE3. common은 양쪽 라벨과 예측이 모두 있는 기간, full은 가용 기간, archive는 원 보관값이다.
- [wealth](results/wealth.csv), [기본 거래 원장](results/ledger.csv.gz)의 키는 asset, window, scenario, strategy, funding, 원장의 decision이다. 청산행은 target이 비고 post_krw는 청산액이다. NM은 신규금만, RB는 전체 조정, fixed와 fixedNM은 각 방식의 사후 평균 목표 대조다. NM 보유 중 실제 비중은 표류하므로 actual_weight를 함께 쓴다. 일시금 NM은 최초 배분 후 보유다. delay는 납입일을 고정하고 신호를 한 달 늦추며 첫 달은 반반이다. double은 매매·환전 비용만 2배다. USD 배수는 달러 환산 납입 합계 대비 최종액, 순은 매매와 배당 원천세 반영, 한국 양도세와 환전 제외다. 일시금 xirr는 실제 일수/365.25의 원화 CAGR과 같다. MDD는 현금 흐름 조정 월별 원화 평가액 기준, recovery는 저점부터 전고점까지 개월 수, 미회복은 공란이다. sales_pa는 청산 제외 연 매도율이다.
- 원화 이동평균 장부는 거래 8bp·환전 10bp 편도, 분배 15%, 연 통산 250만원 공제 후 22%, 다음 5월 비례 매도와 종결 정산이다. 취득·매도 기준은 비용 제외 평가액이다. 분배락일 현금/종가를 재투자 후 비율로 바꿔 월말 대신 다음 체결일 평가액과 환율로 원천세와 순재투자 원가를 근사했다. SPMO 종가 결측 시 아카이브 또는 해당 월말 종가, QQQ는 저장소 종가를 사용했다. 원천세를 총수익에서 한 번만 뺀다. deferral_benefit_krw는 매년 계산한 세액을 종결일까지 무이자로 유보한 가상 청산액에서 기본액을 뺀 값이다. 과거 법령·종합과세·타 계좌는 미반영이다.

## 검증 기록

- checks.py 5건 통과. 미래 첫 종가 충격 전후 모형 비교, 60개 라벨 경계, 공백, 5월 매도와 종결세, 재투자 원가, 보관 검산과 월 원장 대사를 포함한다. 같은 입력 2회 [20개 산출물](RESULTS-SHA256) SHA-256 일치. ruff check ., compileall pipeline 및 연구 폴더, 격리 seed 생성과 allow-seed 검증 통과.
- 저장소 전체 pytest는 통과 판정 불가. 격리 환경 설치 중 최초 수집 오류 후 재시작했다. 얕은 체크아웃에서 HISTORICAL_CI_REGISTRATION_NOT_ANCESTOR, MAINTENANCE_HISTORICAL_GIT_OBJECT_REQUIRED 등 발생. 대형 외부 고정 객체를 받다가 디스크 여유가 줄어 추가 다운로드와 전체 검사를 중단했다. 약 45%에서 3,233 통과, 48 실패, 44 오류, 6 건너뜀, 3 예상 실패. 전체 실패 원인을 이력 부족으로 단정하지 않는다.
