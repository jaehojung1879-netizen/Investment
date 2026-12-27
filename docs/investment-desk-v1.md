# 투자 요약·분기 투자안·연구실 화면 v1

기준은 #441 HEAD `78d624379027`이다. 화면은 읽기 전용이며 종목 선정, 비중 계산, 원장 기록, 주문을 하지 않는다.

## 주소

| 주소 | 내용 |
|---|---|
| `#/` | 이번 분기, 직전 대비 변화, 다음 확인일, 자료 상태, 확인할 것 최대 3건, 운영 판단·시장 요약 |
| `#/quarter` | 직전·이번 비중 비교, 집중도, 기업별 근거, 지난 확정본, 기록 이후 성과, 과거 연구 |
| `#/market` | 시장·거시 지표와 섹터. 연동되지 않은 항목은 이유를 적는다 |
| `#/research`, `#/research?q=…&market=US&theme=…&sector=…&stage=…&adoption=…` | 연구 검색. 조건이 주소에 남아 공유할 수 있다 |
| `#/research/<id>`, `#/paper/<id>`, `#/investor/<id>` | 연구·논문·투자자 상세 |
| `#decision`, `#market`, `#performance`, `#institutional`, `#watchlist`, `#quant`, `#evidence` | 기존 구역 7개. 주소와 내용 유지 |

`pages.yml`은 바이트가 봉인돼 있고 `index.html`, `styles.css`, `app.js`, `data/site-data.json`만 화면용으로 복사한다. 그래서 별도 HTML 대신 해시 주소를 쓴다. 연구 색인은 `main`의 원본을 읽고 `app.js`의 SHA-256과 같을 때만 연다.

## 변경 파일

| 파일 | 내용 |
|---|---|
| `index.html`, `app.js`, `styles.css` | 새 화면, 분기 자료 검증기, 주소 처리. 기존 구역의 계산은 바꾸지 않았다 |
| `scripts/build_research_index.py`, `docs/research-index/` | 연구 색인 생성기, 입력, 사람이 쓴 요약, 수집 보고 |
| `tests/investment_desk.test.cjs`, `tests/quarterly_plan_fixtures.cjs`, `tests/test_investment_desk.py` | 합성 예제와 계약 시험 |
| `scripts/verify_investment_desk.cjs` | 브라우저 검사 |
| `scripts/verify_research_terminal_v3.cjs` | 시작 주소를 `#decision`으로 옮기고 #441에서 늘어난 구역 수(6→7)와 자료 요청을 반영 |

## 분기 자료를 읽는 규칙

경로는 `signal-history`의 `ledger/research-strategies/quarterly-paper-v1/`이다. GitHub API로 커밋 하나를 고정한 뒤 아래 네 파일을 읽는다.

| 파일 | 화면이 요구하는 것 |
|---|---|
| `site/latest.json` | 공통 규격의 `quarterly-paper-v1` |
| `site/publication-status.json` | `latestSha256`, `historySha256`, `ledgerSha256` |
| `site/history.json` | `{"quarters": [확정 기록…], "performance": {…}}`. 확정 기록은 `latest.json`과 같은 형식 |
| `ledger.jsonl` | `RECORDED`일 때 필수. SHA-256이 `ledgerSha256`과 같아야 한다 |

공통 규격에 세부 형식이 없어 정한 것은 네 가지다. 스키마가 다르게 확정되면 `parsePlan` 한 곳만 고친다.

1. `publication-status.json`의 해시 이름과 `ledger.jsonl` 위치는 `top5-free-data-v1`의 방식을 따랐다.
2. `history.json`은 확정 분기 배열 `quarters`를 둔다. 직전 분기가 여기에 없으면 비교하지 않는다.
3. 성과는 `performance: {start, asOf, paperPct, spyPct, qqqPct}`로 받는다. 세 값의 시작 시점이 같아야 한다.
4. 게시가 분기 마지막 거래일 종가에서 4일을 넘기면 `WAITING`과 `PREVIEW`를 기록 지연으로 표시한다.

다음은 비중을 보여 주지 않고 이유를 적는다: 해시 불일치, 합계가 10,000bp가 아님, 묶음당 5개가 아님, 14%·6% 외 비중, 발행사·증권 중복, 확정본의 종목 클래스 미확정, 분기 마지막 거래일이 아닌 확정, 종가 전 컷오프, 미래 시각, 컷오프 뒤 공시, 직전 확정본과 맞지 않는 변경 내역, USD·bp가 아닌 단위, 꺾쇠·제어문자·허용하지 않은 링크, 주문·계좌 항목.

## 실행

```sh
# 연구 색인: 재생성과 최신 여부 확인. 해시가 바뀌면 app.js의 INDEX_SHA256도 바꾼다
python scripts/build_research_index.py build
python scripts/build_research_index.py build --check

# 계약 시험
node --test tests/investment_desk.test.cjs
python -m pytest -q tests/test_investment_desk.py tests/test_research_terminal.py tests/test_research_terminal_v3.py tests/test_quant_candidates_site.py

# 브라우저 검사와 캡처. DESK_ONLY로 states, flow, pages를 나눠 실행할 수 있다
DESK_SITE_DATA=<site-data.json> DESK_OUTPUT=<폴더> node scripts/verify_investment_desk.cjs

# 내 컴퓨터에서 보기
python -m http.server 8000
```

## 아직 연동되지 않은 것

| 항목 | 현재 표시 | 필요한 자료 |
|---|---|---|
| 분기 원장 | 첫 기록 전 | `quarterly-paper-v1` 게시 |
| 시총 상위 5개사 | 미게시 | 발행사 단위 시총 후보군 |
| SPY·SPMO·KODEX 200 | 시세 미연동 | 종가와 기준일, 1주·1개월 변화 |
| QQQ, 미국 2년·10년 금리 | 현재값만 | 관측일과 시계열 |
| 이익 전망 수정 | 미연동 | 수정 이력과 공개 시각 |
| 산업·거시 뉴스 | 싣지 않음 | 원문 주소, 발생일, 공개 시각, 영향 종목 |
| 공시 시각 | 날짜만 | SEC 접수 시각 |
| 70/30 결합의 과거 성과 | 숫자 없음 | 재현 가능한 계산 코드와 원본 |

연구 색인에서 비어 있는 항목은 [수집 보고](research-index/COLLECTION-REPORT-ko.md)에 적었다.

## 되돌리기

세 화면 파일만 이전 커밋으로 돌리면 기존 화면이 그대로 나온다. 원장과 배포 설정은 바꾸지 않았으므로 따로 되돌릴 것이 없다.

```sh
git checkout 78d624379027c562a4e1eaf51667b47be0f4e274 -- index.html app.js styles.css scripts/verify_research_terminal_v3.cjs
git rm -r docs/research-index docs/investment-desk-v1.md scripts/build_research_index.py scripts/verify_investment_desk.cjs tests/investment_desk.test.cjs tests/quarterly_plan_fixtures.cjs tests/test_investment_desk.py
```
