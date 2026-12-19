# 시점과 입력, 계산 및 재현

[종합 판정](REPORT-ko.md) · [설계](LOCK-ko.md) · [원천 선택](INPUT-LOCK-ko.md) · [설계 해시](DESIGN-SHA256) · [입력 해시](INPUTS-SHA256) · [결과 해시](RESULTS-SHA256)

## 연구 경계와 선행 표본

main bd0902687f806d2e9265f012118085d3f8d59235에서 분리했다. 저장소 및 연구 지침, [증거 지도](../next_alpha_program_v1/EVIDENCE-MAP-ko.md), [#292 연구 지시](https://github.com/jaehojung1879-netizen/Investment/issues/292#issuecomment-7672888569)를 따랐다. [설계 826b648c](https://github.com/jaehojung1879-netizen/Investment/commit/826b648c8eb4800cdb51f60db6c30aef14a1f777) 뒤 시세·공시를 확보해 결측과 식별을 점검하고 [입력 5f502d59](https://github.com/jaehojung1879-netizen/Investment/commit/5f502d59b79db80c533fb39c8c93ad84191f1581)에서 성과 전에 고정했다. 규칙·검정군·기준 기간 변경은 없었다. 성과 열람 뒤 추가한 이상 사건 제외, 세후 전손, 금액 장부와 중복 원천 대조는 진단이다. 공시 추출 순서를 SEC-ORDER로 보존하고 다운로드용 연락처는 환경변수로 분리했다.

| 기존 자료 | 이용 범위와 중복 |
|---|---|
| [#431 지정 커밋](https://github.com/jaehojung1879-netizen/Investment/tree/5c9a1eb663ca19bae3a94cb623693dcb00b2cd4d/research/us_index_attribution_v1) | SPEC·METHOD·REPORT, checks·run_local과 호출부, signals·annual·signal_paired·sensitivity·signal_check·coverage를 확인했다. 이후 발견 표본은 저장 판독만 사용했다. 미국 ETF 장기 비교에는 이미 RSP·SPY 2003~19, QQQE·QQQ 2012~19 및 SPMO 2015~19가 포함됐다. signal_lab·engine·metrics의 순수 계산 함수를 그대로 불러왔다. |
| [#425](https://github.com/jaehojung1879-netizen/Investment/pull/425) 12b3f14d | 미국 퇴출 324개 중 212개 가격 공백 기록이 있다. 당시 비공개 종결대가 전수 파일은 확인되지 않았다. 2010~19 DEXKOUS 2,490일을 FRED와 대조했다. |
| [#429](https://github.com/jaehojung1879-netizen/Investment/pull/429) f6e13a67 | 2019년 말부터 일부 겹친다. 접수 지연 처리와 기존 식별자 보정이 포함된 #431 명칭 자료를 썼다. 과거 N-Q 등은 별도 파싱했다. |
| [#430](https://github.com/jaehojung1879-netizen/Investment/pull/430) f9f5411a, [#403](https://github.com/jaehojung1879-netizen/Investment/pull/403), [#415](https://github.com/jaehojung1879-netizen/Investment/pull/415) | 2016년 이후 보유 대 재선정, 모멘텀 NAV·시세와 SPY 혼합 등 기존 열람이 있다. #430 시세의 2011~19 중복 종가를 대조했다. 새 전향 검증으로 등급을 올리지 않았다. |
| [#241의 원천 조사](../../docs/us-departed-public-price-recovery-v1-ko.md) | 기존 [URL 명세](../../docs/us-readiness/us-departed-public-price-recovery-v1.json)의 jcwill415 저장본 ace77714ab3ce825b77515693f8bd6ed729517df에서 F 60파일을 복구했다. |

이전 봉인·운영 원장·자동화·배포를 호출하지 않았다. 별도 연구 산출과 증거 지도에만 기록한다. 보존된 동일 표본에서 후보를 다시 고르거나 매매 승인으로 전환하지 않는다.

## 공시 시계와 가격

- EDGAR [iShares](https://data.sec.gov/submissions/CIK0001100663.json)와 [Vanguard](https://data.sec.gov/submissions/CIK0000036405.json)의 구형 N-30D, N-CSR, N-CSRS, N-Q 등을 조사했다. [N-PORT](https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets)는 #431의 IVV 최초 2019년 9월분이 11월 접수돼 마지막 정보 마감 8월 31일을 넘었다. 두 펀드의 자료를 이을 필요가 없었다. 신뢰할 수 있는 무상 시점별 유동시총·상폐정산 일괄 자료를 확인하지 못했다.
- [sources.csv](result/sources.csv)에는 후보 170건의 accession을 포함한 key, 원문 URL·원문 SHA-256, 보고일, 접수 시각, filingDate, 추출 범위와 단위가 있다. 같은 파일의 보통주 구간 중 475~535행, 펀드 이름·문서 순서 및 표 합계를 이용했다. IVV는 500 펀드 제목, Vanguard는 해당 명세 순서와 1998·1999년 6월 복수 후보 평가액을 기준으로 찾았다. 자동 식별 오차는 남는다. 수정본과 합계 불일치를 제외했다. 두 소액 묶음은 이름을 추정하지 않았다. 보통주 내부 상대평가액만 사용했다.
- [2008년 3월 Vanguard 표본](https://www.sec.gov/Archives/edgar/data/36405/000093247108001222/indexfundsfinal.htm)은 종목명·주식 수·평가액 509행의 합계 109,416,802천 달러로 차이 0이다. 접수 5월 30일, 사용 가능 6월 2일이다. 3월 20일 편성은 2월 29일 기준 공개된 2007년 9월 30일 명세를 사용했다.
- 공시 접수 시각은 원문 메타데이터 그대로 기록했다. 거래 가능일은 미국 filingDate 다음 SPY 거래일이다. 편성 직전 달력 월말까지 효력이 있고 365일 이내인 가장 최근 보고일을 선택한다. 같은 보고일이면 공개일이 늦은 쪽을 쓴다. 3·9월 셋째 금요일이 휴장일이면 직전 종가다. [coverage.csv](result/coverage.csv)의 ref는 마감, public은 효력일, age는 보고일에서 마감까지 일수, unpriced는 편성일 무시세, lost_price는 다음 편성이나 청산일에 가격이 소실된 초기 평가액 비중이다. 두 규칙의 unresolved는 같은 조건의 초기 포트폴리오 비중이다. 이미 편성일에 무시세인 score1_unpriced와 구분했다. 중간 결측과 정산 실패를 전수 식별한 수치는 아니다.
- 1993년부터 Yahoo Chart 분할조정 종가와 현금분배를 사용했다. #431의 후속 분할 정보는 공시 단가의 단위 복원에만 썼다. F는 차트가 없는 증권에 한해 Adj Close와 Close의 상대변화에서 양의 배당 대용값을 추출했다. [WIKI](https://www.kaggle.com/datasets/marketneutral/quandl-wiki-prices-us-equites)는 월말 3,196개 코드의 연결과 254개 코드 보완에 사용했다. 분할배수로 과거 종가와 배당을 같은 단위로 조정했다. 2018년 3월 자료 종료를 상폐 사건으로 단정하지 않았다. 신호에 배당을 넣지 않았고 보유수익에는 배당을 한 번만 넣었다.
- 명칭·클래스와 보고일 평가액/수량 단가의 오차를 대조했다. 일반 이름 매칭은 0.9% 미만, 명시 별칭은 4% 미만이다. 이름 단독 연결이 안 되면 IVV 0.015% 또는 Vanguard 천달러 반올림 허용치 안의 단가가 서로 다른 보고일 3개 이상, 이름 관찰일의 40% 이상에서 일치해야 한다. 동률 모호성 또는 중복 종목의 후순위 행은 미식별로 남겼다. 구 DuPont과 후대 DD는 구분했다. 79개 사용 명세 39,815행 중 이름·단가 29,956행, 반복 단가 2,612행, 미식별 7,247행이다. WIKI 8,339행과 F 1,440행은 원천별 부분집합이다. 복수 시점 정보를 사용한 식별은 후견 편향 위험이 있다. 현재 구성 목록은 명칭 사전과 사후 업종에만 썼다.
- [조정 검산](result/etf_audit.csv)에서 재투자 수익과 공급자 조정종가의 연 로그 차이는 절댓값 0.082bp 미만이다. [중복 대사](result/crosscheck.csv)는 구 시세 및 환율과 8,081건 일치했다. 같은 공급자의 일치는 독립적인 가격 정확성 증명이 아니다.
- [S&P 방법론](https://www.spglobal.com/spdji/en/documents/methodologies/methodology-sp-momentum-indices.pdf), [SPMO 상품](https://www.invesco.com/us/en/financial-products/etfs/invesco-sp-500-momentum-etf.html), [FRED 환율](https://fred.stlouisfed.org/data/DEXKOUS) 및 [다운로드 주소](intake.py)를 참조했다. S&P 달러 Gross Total Return 92024475와 ^SP500TR을 비교했다. 시작일 지정 내보내기와 구 대시보드, Yahoo의 ^SP500MUT 및 YCharts에서도 이전 연속 총수익 계열을 확보하지 못했다. 가격지수는 날짜 확인에만 사용했다.

## 계산 규칙

1. #431의 score는 편성 직전 월말에서 한 달을 더 거슬러 신호를 끝낸다. 예컨대 2001년 3월은 2000년 1월 말~2001년 1월 말이다. 양 끝에 10일 이내 종가를 허용한다. 12개월 가격 수익률을 일간 단순수익률 표준편차로 나누며, 결측 때만 9개월을 적용한다. 일간 유효 관측 150개 이상과 마감 10개월 전까지의 거래 이력이 필요하다. 단면 표준화 후 z를 ±3으로 자르고, 양수는 1+z, 나머지는 1/(1−z)다.
2. 코드 정렬 후 안정 내림차순, 채점 수의 20% 반올림이다. 처음에는 우선권이 없다. 목표 수의 80%까지 선취 후 120%까지의 경계에서 직전 잔류 종목이 먼저다. 편성일마다 limit은 선별 종목 내 평가액 비중의 3배와 증권별 9% 중 작은 한도로 비례 재분배한다. 2026년 기업 단위 변경은 쓰지 않았다. 과거 공식 규정의 복원과 구별한 가상 이식이다.
3. 공통 기간은 각 ETF 첫 유효 종가와 해당 장부의 첫 편성 중 늦은 날부터다. 이미 운용 중이면 직전 편성에서 표류한 비중으로 진입 비용을 새로 부과하고 기존 잔류 이력을 유지한다. 매매 단가는 주식 10bp, ETF 3bp로 편도마다 적용한다. 최초 전액 매입과 마지막 청산 포함, 회전율은 중간 거래 절대액 합의 절반을 연환산한다. 수수료 2배는 ETF에도 적용한다.
4. 결측 일간 배수는 1, 전손은 거래일·월말 사이 구간 양 끝 중 하나라도 가격이 누락된 증권의 구간 배수를 0으로 둔다. 다음 편성에서 다시 매입하면 재차 손실도 가능하다. 손실 인정을 입증할 수 없어 전손을 과세 표준에서 공제하지 않는다. 중간 일간 결측 뒤 가격이 재개되는 경우 실제 점프를 놓칠 수 있다. 하루 배수가 2.2 초과·0.4 미만이거나 조정종가 배수와 0.15 초과 차이면 이상 후보로 표시했다.
5. 순 CAGR은 달력일/365.25, 월말 MDD와 연 변동성은 초기 부분월 포함, 추적오차는 월별 단순수익률 차이 표준편차×√12다. 공식 지수 검산의 추적오차만 일별×√252다. 최장 상대부진은 두 장부의 상대 부가 고점을 밑돈 최장 연속 개월 수다. 상위 기여는 초기 원금 1에 대한 비용 전 금액 증가의 합이다. 클래스 결합은 run.group의 확인 가능 범위다. 상위 제외 때 양쪽 같은 종목을 빼고 남은 비중을 정규화했다. 신규 순위 보충·상한 재최적화는 없다.
6. 월별 대응 로그 차이 평균×12와 원형 12개월 블록 5,000회(시드 431) 백분위 95% 구간을 썼다. 중심화한 양측 p와 경로·시작일별 보조 네 건 Holm을 기록했다. 주 검정은 IVV 전체 score1 대 limit1 한 건이다. 표의 연 로그 차이는 달력일 CAGR의 차이와 다르다. 완전한 월만으로 36·60개월 창을 만들고 길이로 나눈 몫은 비중첩 최대 개수다. 식별 오차나 후보 사후 선택은 신뢰구간에 반영되지 않는다.
7. 원화는 DEXKOUS 당일 또는 직전 공표 관측값, 배당 15% 차감 후 재투자, 종목별 평균 원화 취득원가, 매도 손익 연내 통산 및 연 250만원 공제, 초과분 22%, 이월 없음이다. 배당 취득환율은 구간말 근사다. 매수·매도 비용 외 환전 편도 10bp, 두 배 때 20bp다. 납입은 첫날과 청산일 전 월말이다. #431 taxable은 연도마다 계산한 세액을 종결 때 뺀다. annual은 연도 경계에서 납부 재원을 비례 매도한다. 매매비용 차감 후 원화 시가 G, 잔여 취득원가 B, 환전율 비용 s, 기존 산출세액 T라면 매도 비율은 T / [G(1−s)−0.22(G−B)]다. 매도 자체의 추가 손익을 포함하고 마지막 해에는 전량 청산한다. 실제 납세 시차와 계좌별 비용은 다를 수 있다.

## 재현 절차

Python 3.12.14, numpy 2.3.1, pandas 2.3.0, scipy 1.16.0, xlrd 2.0.2, requests 2.34.2, pytest 8.4.1. 아래 첫 블록은 저장소 루트에서 실행한다. 원천 없이 가능한 검증이다. 고정 커밋이 로컬에 없을 때만 해당 PR을 fetch한다. 임시 경로에 #431 파일을 풀며 기존 실행 진입점은 호출하지 않는다.

```bash
set -eu
root=$(git rev-parse --show-toplevel)
study="$root/research/us_431_history_v1"
pin=5c9a1eb663ca19bae3a94cb623693dcb00b2cd4d
git cat-file -e "$pin^{commit}" || git fetch origin refs/pull/431/head
prev=$(mktemp -d)
git -C "$root" archive "$pin:research/us_index_attribution_v1" | tar -xf - -C "$prev"
cd "$study"
sha256sum -c DESIGN-SHA256
sha256sum -c RESULTS-SHA256
PYTHONPATH="$prev" python -m pytest -q checks.py
```

**계산 당시 명령과 입출력.** 아래는 승인된 원천 보관 환경의 독립 작업 디렉터리를 전제로 한다. 사용자·공급자 파일은 Git에 없다. 기존 원본을 덮어쓰지 않도록 복제한 사본에만 적용한다. 아래의 PRIVATE는 Investment, ix, raw, long이 나란히 있는 비공개 상위 경로다. ix에는 고정된 #431의 px, h.csv, gics, 1100663과 #425 대조용 dex가 있고, raw에는 #430의 SPY.px, QQQ.px, SPMO.px가 있다. 입력 매니페스트가 일치하는 신뢰된 로컬 파일만 사용한다. 종전 연구의 실험 실행 없이 코드와 저장 자료만 이용한다.

```bash
cd "$PRIVATE/long"
cp "$study"/*.py "$study"/{aliases.json,SEC-ORDER,INPUTS-SHA256,RESULTS-SHA256} .
mkdir -p previous result
cp "$prev"/*.py previous/
sha256sum -c INPUTS-SHA256 --quiet
python run.py
python verify.py
python event_check.py
python reconcile.py
sha256sum -c RESULTS-SHA256
```

아래는 원천이 없을 때 **별도 빈 작업 디렉터리**에서 사용한 수집·변환 순서다. 위와 동일한 형제 경로와 스크립트, 명세, previous가 필요하다. RESEARCH_USER_AGENT에는 SEC 접근용 기관명과 실제 연락처를 외부에서 제공한다. 수집 스크립트는 갱신될 수 있는 원문을 요청한다. 기존 SEC 두 건의 분할 문서 대신 전체 제출 파일을 받는 처리를 intake.other에 분리했다. WIKI ZIP은 첫 다운로드인 kag0가 기준이다.

```bash
set -eu
test -n "$RESEARCH_USER_AGENT"
python intake.py
python subs.py
python collect.py
python -c 'import intake; intake.other()'
python - <<'PY'
import gzip
from pathlib import Path
for key in Path("SEC-ORDER").read_text().splitlines():
    p = Path("sec", Path(key).name)
    Path(str(p)+".gz").write_bytes(gzip.compress(p.read_bytes(),compresslevel=1,mtime=0))
PY
python rows.py > rows.log
python readfund.py
python prices.py
python -c "from prices import download; download(['%5ESP500TR','%5ESP500MUT'])"
python wiki.py
python quotes.py
python wikidata.py
python mapids.py
python snapshot.py
sha256sum -c INPUTS-SHA256 --quiet
```

입력은 총 1,318개 해시다. 매니페스트에 개별 SEC 본문 대신 원문 해시가 들어 있는 rows.log를 고정했다. 공급자 정정·페이지 이동·라이브 시세 갱신·직렬화 버전 차이로 새 다운로드가 원본과 달라질 수 있다. 불일치하면 동일 결과 재현으로 인정하지 않는다. guards.py로 원본 해시를 교체하지 않는다. 교차 대조 전용 네 파일은 [crosscheck.csv](result/crosscheck.csv)에 별도 해시를 뒀다. 이 절차는 계산 계보의 보존이며 새 실험·봉인 재실행 권한을 부여하지 않는다.
