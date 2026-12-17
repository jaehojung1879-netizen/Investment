# MELR1 · 시장 기대와 장기 수익

[한국어 종합보고서](REPORT-ko.md) · [사례와 가치평가](CASES-ko.md) · [문헌·투자자·과거 연구](EVIDENCE-ko.md) · [사전 설계](LOCK.md) · [PR 원본](prior_heads.csv)

**연구 전용.** 6c545be에서 가설·표본·비교·판정 규칙을 고정했다. 85cc152b에서 첫 태그의 관측 부족과 단위 교정을 기록했다. 이 두 커밋은 코드 동결이나 사전에 공개 심사를 받은 확증 계약이 아니다. 독립 개발 표본이고 기존 역사를 알고 있다. 합성·운영·봉인 실행과 어떤 데이터 입출력도 공유하지 않는다. 기존 연구의 별도 승인 대상 실행을 위한 명령이 없다.

## 최소 재현

Python 3.12, pandas 2.3.0, numpy 2.3.1, beautifulsoup4 4.15.0, lxml 6.2.1로 캐시 계산을 확인했다. 아래는 이 디렉터리에서 빈 외부 디렉터리를 사용한 예다. SEC 사용자 에이전트에는 실행자가 사용하는 식별 정보와 연락처를 설정한다. 원천의 접근·보관·이용 조건은 각 제공자를 따른다. 유료 호출은 없다.

```bash
set -eu
: "${SEC_USER_AGENT:?Set SEC_USER_AGENT for SEC fair access}"
workdir=$(mktemp -d)
raw="$workdir/raw"
python collect.py "$raw"
python study.py "$raw"
python releases.py "$raw"
python cases.py "$raw"
python earnings.py "$raw"
python audit.py "$raw"
python check.py "$raw"
python preserve.py "$raw" "$workdir/results"
diff -qr results "$workdir/results"
```

- [collect.py](collect.py)가 [SEC Companyfacts](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)와 Yahoo Chart의 일별 종가·수정종가·거래량·분할·분배 이벤트를 수집한다. CIK·티커, UTC 시작과 종료 파라미터는 소스에 있다. [미국 지수 변동표](https://en.wikipedia.org/wiki/Historical_components_of_the_Dow_Jones_Industrial_Average)의 2015-03-19 구성과 2017-09-01, 2018-06-26, 2019-04-02, 2020-04-06, 2020-08-31, 2024-02-26, 2024-11-08 변동을 반영했다. UTX는 같은 CIK의 RTX 기호로 관리한다. DD의 현재 티커와 구 DuPont은 연속 연결하지 않았다.
- [panel.py](panel.py)는 연간 원 공시 매출·현금·희석수량을 추출한다. 10-K/A와 다른 해의 비교 열을 배제하고 공시일 전후 간격을 확인한다. FY 기간 350~380일, 종료 후 180일 미만의 원 공시만 허용한다. 연간 신호는 전날까지 접수된 365일 이내 공시를 읽는다. 공시 당시 SEC 파일 자체의 빈티지가 재현된다고 보장하지 않는다. Companyfacts의 현재 색인, 태그 표현과 나중 분할 조정 위험이 있다.
- P&G는 2014년 Revenues 294억이 전사 순매출 830.62억과 달라 SalesRevenueNet 우선으로 처리했다. Mastercard는 리베이트 차감 뒤 Revenues를 사용했다. McDonald's 2023~25년 주식 수는 순익/EPS 대사로 백만 단위를 바로잡았다. 엄격 태그는 OCF·유형자산 취득을 본래 태그로 읽고 상품 매출 대체가 없는 두 해다. 확장판은 계속영업 OCF·생산자산 취득·상품 매출을 후순위로 허용한다. 기업별 세부 분류와 연결 범위 변화는 남아 있다. FCF는 기업 발표 조정 FCF와 다를 수 있다.
- [study.py](study.py)는 H1~4를 계산한다. 과거 분할을 적용한 종가와 동일 기준 희석수량으로 근사 시총과 주당 지표를 맞춘다. 분사 조정은 경제적 정산을 보장하지 않는다. 12−1은 직전 5월 말부터 당해 4월 말까지 총수익, 업종 ETF 대응표는 panel.py의 sector다. 미출시 XLC는 비운다. SPY 거래일 기준 5월 신호 뒤와 만기월 말 뒤 첫 종가로 사고판다. 전량 투입·소수점·종가 체결, 가격 충격은 편도 비용으로 근사한다. 단일 거래는 양쪽에 (1−비용률)을 곱하고 연속 경로는 이전 비중과 새 비중의 절대 차이에 비용을 적용한다. 일간 낙폭은 가장 깊은 저점과 선행 고점 및 그 회복을 측정한다. 월간 시장 노출은 마지막 불완전 월을 제외했다.
- 가격에 연결되지 않은 DD 2건과 WBA 5건은 [분모](results/coverage.csv)에 남겼다. 이 중 WBA의 2019·2021년은 A다. 합병·분사 및 인수 대가 전수 대사는 미완료다. 연속 경로는 **가격을 구할 수 있었던 부분집합**에서만 유효하다. 임의로 0이나 최종 종가에 청산하지 않았다. 전체 적격 모집단의 실현 가능한 성과는 DATA_BLOCKED다.
- 36개월 재선정은 첫 진입과 최종 청산을 고정하고 중간 거래만 순변동액으로 계산했다. 중도 매도 실험은 원래 기업이 지수에서 빠져도 후속 공시가 있으면 검토한다. 신호를 산출할 수 없으면 유지한다. 사후 대조인 audit.py의 all은 구성에 남은 경우만의 별도 진단이다. pure는 처음의 현금흐름·배수를 고정한다. 알려진 사례의 산술 예시는 표의 반올림 입력과 약간 다를 수 있다.
- [releases.py](releases.py)와 [cases.py](cases.py)는 별도 사례를 처리한다. [earnings.py](earnings.py)가 SEC submissions와 EDGAR 원문에서 8-K 후보를 수집한다. [audit.py](audit.py)는 본문·제목을 검토해 식별한 네 파일을 제외한 뒤 공시 연결의 유일성을 검사한다. 이는 과거 자료에 한정한 진단이다. 새 자료 자동 분류기가 아니다. 8-K 반응은 접수 직전 종가부터 다음 거래일 종가까지로, 장전에는 하루 이상을 포함할 수 있다. 발표일과 SEC 접수일은 같지 않을 수 있다. 주요 공시가 이미 다른 경로로 전달됐을 가능성이 있다.
- [check.py](check.py)는 가정·연복리 항등식과 귀속의 곱을 대사한다. 추가 매칭은 같은 해·같은 업종 안에서 시총 및 가격/FCF 로그 차이와 과거 추세 및 FCF 마진 차이의 절댓값 합이 가장 작은 상대를 찾는다. 사후 설명용이며 선정 규칙에 넣지 않는다. [preserve.py](preserve.py)는 집계·식별자만 저장한다. 원시 문서, 일별 시세, 기업별 결합 수익표와 NAV는 별도 작업 폴더에서만 생성한다.
- [SHA-256 목록](results/sources.sha256)은 사용한 응답의 식별자다. SEC·Yahoo 응답은 다시 받으면 과거 조정, 메타데이터나 최신 공시 추가로 해시가 달라질 수 있다. 동일 스냅숏에서 집계 재현을 확인했다. 재다운로드로 동일 바이트가 보장되지는 않는다. 실패·누락된 원천은 먼저 확인하고 결과가 달라지면 기존 수치를 덮어쓰지 않는다.

## 결과 읽기

CSV의 수익률은 1=100%, 차이 0.01=1%p다. 비어 있는 값은 미측정이다.

|파일|판독|
|---|---|
|[paths](results/paths.csv)|10개 연도를 모두 채운 연속 경로. win은 승리 연도 수, replace와 trim은 매도 회전율, tax는 말기 이득 과세 후 연복리|
|[summary](results/summary.csv) · [subsets](results/subsets.csv)|사건별 평균, 중앙, 낙폭, 승률과 기간·업종. balanced는 연도 동일가중, sector는 해당 ETF 차이|
|[comparisons](results/comparisons.csv)|n1·n0와 m1·m0는 각 군의 가용 건수·평균, avg는 두 군이 동시에 관측된 해의 차이 평균. H2 비교군 P−F, H3 긍정−기타|
|[exits](results/exits.csv) · [replacement](results/replacement.csv)|가격·논거 하락 전환과 시작연도별 3년 재선정. avoided·missed는 원표본 전체를 분모로 한 기여|
|[기업 원문](results/filings.csv) · [실적 시각 검토](results/timing_sources.csv)|접수 UTC와 원문. T0~T6 및 관측 수준은 사례 부록과 함께 판독|

연도쌍 10,000회 재표집(시드 292) 구간은 연도 안의 기업 동조를 일부 반영하는 서술값이다. 반복 종목, 산업, 중첩 기간과 연도 간 자기상관은 완전히 제거하지 못한다. 다중검정 보정이나 독립적 재현이 없어 유의한 발견으로 선언하지 않는다. 시간순으로 나눠도 노출된 역사가 미사용 표본이 되지 않는다. H2의 실적 충족은 세 회계연도 뒤 10-K가 규칙에 맞게 연결된 경우이며 주가 만기와 회계연도 말은 다르다.

저장소 검증에서 최초 전체 pytest는 얕은 복제의 과거 객체 누락으로 40건이 실패했다(7,297 통과·4 건너뜀·6 예상 실패). 이력을 확보한 뒤 실패했던 40건 범위를 다시 실행해 40건 통과했다. 전체를 한 번에 재실행해 통과한 것으로 표시하지 않는다. 별도 디렉터리에서 seed 생성·검증을 수행했다. 기존 운영/봉인 파일은 변경하지 않았다.
