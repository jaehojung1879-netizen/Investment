# 투자 요약·분기 투자안·연구실 화면 v1

기준은 #441 HEAD `78d624379027`이다. 화면은 읽기 전용이며 종목 선정, 비중 계산, 원장 기록, 주문을 하지 않는다.

## 주소

| 주소 | 내용 |
|---|---|
| `#/` | 투자 포트폴리오(확정 기록 또는 현재 후보)와 투자 헤드라인, 운영 판단·시장 요약, 자료 상태. 재무점수 경고는 접어 둔다 |
| `#/quarter` | 직전·이번 비중 비교, 집중도, 기업별 근거, 지난 확정본, 기록 이후 성과, 과거 연구 |
| `#/market` | 헤드라인, 시장·거시 지표, 미국 산업별 흐름, 섹터. 연동되지 않은 항목은 이유를 적는다 |
| `#/research`, `#/research?q=…&market=US&theme=…&sector=…&stage=…&adoption=…` | 연구 검색. 조건이 주소에 남아 공유할 수 있다 |
| `#/research/<id>`, `#/paper/<id>`, `#/investor/<id>` | 연구·논문·투자자 상세 |
| `#decision`, `#market`, `#performance`, `#institutional`, `#watchlist`, `#quant`, `#evidence` | 기존 구역 7개. 주소와 내용 유지 |

`pages.yml`은 바이트가 봉인돼 있고 `index.html`, `styles.css`, `app.js`, `data/site-data.json`만 화면용으로 복사한다. 그래서 별도 HTML 대신 해시 주소를 쓴다. 연구 색인은 `main`의 원본을 읽고 `app.js`의 SHA-256과 같을 때만 연다.

## 변경 파일

| 파일 | 내용 |
|---|---|
| `index.html`, `app.js`, `styles.css` | 새 화면, 분기 자료 검증기, 주소 처리. 기존 구역의 계산은 바꾸지 않았다 |
| `scripts/build_desk_feed.py`, `scripts/issuer_market_cap.py`, `docs/investment-desk-briefing.json`, `docs/investment-desk-shares.json` | 시총 상위 5개, 시세, 산업, 헤드라인을 만드는 일일 자료 |
| `scripts/update_ledger.py` | 마지막에 일일 자료 생성을 호출. 실패해도 기존 원장 갱신은 그대로 끝난다 |
| `scripts/build_research_index.py`, `docs/research-index/` | 연구 색인 생성기, 입력, 사람이 쓴 요약, 수집 보고 |
| `tests/investment_desk.test.cjs`, `tests/quarterly_plan_fixtures.cjs`, `tests/desk_feed_fixture.cjs`, `tests/test_investment_desk.py`, `tests/test_build_desk_feed.py` | 합성 예제와 계약 시험 |
| `scripts/verify_investment_desk.cjs` | 브라우저 검사 |
| `scripts/verify_research_terminal_v3.cjs` | 시작 주소를 `#decision`으로 옮기고 #441에서 늘어난 구역 수(6→7)와 자료 요청을 반영 |

## 시총 상위 5개와 일일 자료

`ledger.yml`은 매일 00:10 UTC에 `main`의 코드로 실행된다. 이 변경이 `main`에 병합되면 `update_ledger.py`가 끝날 때 아래 자료를 만들고, 기존 워크플로가 `signal-history`에 올린다. 워크플로 파일과 예약은 바꾸지 않았다.

경로는 `ledger/research-strategies/investment-desk-v1/`이다. `site/latest.json`과 해시(`site/publication-status.json`)를 화면이 읽고, `caps.jsonl`에 날짜별 명단이 덧붙는다. 원본 응답이 바뀌거나 막혀도 직전 정상본을 덮어쓰지 않는다.

| 단계 | 자료 | 처리 |
|---|---|---|
| 순위 | 매일 만드는 `site-data.json`의 S&P 500 발행사 시총 | 같은 발행사의 주식 종류를 하나로 묶는다. 알파벳은 GOOGL로 표시 |
| 검산 | SEC에 신고한 주식 수 × 같은 날 종가 | 5% 넘게 다르면 명단을 내지 않는다 |
| SEC 접속 실패 | 마지막으로 저장한 주식 수(`shares.json`), 첫 실행이면 `docs/investment-desk-shares.json` | 신고 기준일이 200일을 넘으면 쓰지 않고 `UNVERIFIED`로 표시 |
| 중단 조건 | 장중 자료, 오래된 자료, 종목 수 부족, 대형사 누락, 5위와 6위의 차이가 오차 안 | `BLOCKED`와 이유를 표시하고 비중을 만들지 않는다 |

**과거 연구(#437)와의 차이.** 과거 연구는 분기 직전 주의 S&P 500 비중 근사치를 분기말 종가로 고쳐 썼고 2026년 8월에 자료가 끊겼다. 지금 경로는 발행사 전체 시총을 쓴다. 같은 규칙으로 다시 계산한 2024년 4분기부터 2026년 1분기까지 여섯 분기는 상위 5개와 순서가 같았다. 2026년 2분기 원본의 1위 워터스는 단위 오류였다. 정의가 다르므로 과거 성과를 지금 명단의 성과로 옮겨 쓰지 않는다.

**헤드라인.** 연준과 미국 경제분석국 발표, 대형사 실적 공시, 산업·금리·KODEX 200의 큰 변동은 매일 규칙으로 만든다. 법안, 수출 통계, 실적 해석은 `docs/investment-desk-briefing.json`에 사람이 원문을 확인해 적으며 항목마다 만료일이 있다. 갱신하지 않으면 만료일 뒤 화면에서 사라진다.

```sh
python scripts/build_desk_feed.py data/site-data.json <ledger 폴더>
```

## 분기 자료를 읽는 규칙

경로는 `signal-history`의 `ledger/research-strategies/quarterly-paper-v1/`이다. GitHub API로 커밋 하나를 고정한 뒤 아래 네 파일을 읽는다.

| 파일 | 화면이 요구하는 것 |
|---|---|
| `site/latest.json` | 공통 규격의 `quarterly-paper-v1` |
| `site/publication-status.json` | `latestSha256`, `historySha256`, `ledgerSha256` |
| `site/history.json` | `{"quarters": [확정 기록…], "performance": {…}}`. 확정 기록은 `latest.json`과 같은 형식 |
| `ledger.jsonl` | `RECORDED`일 때 필수. SHA-256이 `ledgerSha256`과 같아야 한다 |

아래 네 가지는 공통 규격에 세부 형식이 없어 가정한 것이다. Codex의 `Investment-quarterly.zip`은 업로드 폴더, 원격 브랜치, PR에서 찾지 못했다. `history.json`의 `receipts`와 3개 파일 구조는 아직 반영하지 않았고, 실제 fixture로 시험하지 않았다. 파일을 받으면 `parsePlan`과 `loadPlan`을 맞춘다.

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

## 시험 구분

| 대상 | 합성 자료 | 실제 자료 |
|---|---|---|
| 분기 원장 화면 | 대기→미리보기→확정→다음 분기, 오류 자료 거부 | 못 함. 게시된 원장이 없다 |
| Codex 산출물 규격 | 못 함 | 못 함. ZIP을 받지 못했다 |
| 시총 상위 5개 | 불일치, 장중, 누락, 경계 근접 때 중단 | 2026-12-24 종가로 산출. 5곳 모두 SEC 신고 주식 수와 일치 |
| 시세·산업·헤드라인 | 해시, 날짜, 링크, 금지 필드 거부 | 같은 날 실제 응답으로 생성해 화면에 표시 |
| 매일 자동 갱신 | 실패와 시간 초과가 기존 원장에 영향을 주지 않는지 | `update_ledger.py` 전체를 실제 `site-data.json`과 빈 원장 폴더로 실행해 게시 파일 생성을 확인. GitHub Actions에서는 아직 실행하지 않았다. SEC가 막힌 상황은 실제 시세와 저장한 주식 수로 확인했다 |

## 아직 연동되지 않은 것

| 항목 | 현재 표시 | 필요한 자료 |
|---|---|---|
| 분기 원장 | 첫 기록 전. 현재 후보만 표시 | `quarterly-paper-v1` 게시 |
| 이익 전망 수정 | 미연동 | 수정 이력과 공개 시각 |
| 공시 시각 | 날짜만 | SEC 접수 시각 |
| 70/30 결합의 과거 성과 | 숫자 없음 | 재현 가능한 계산 코드와 원본 |

연구 색인은 132건 모두 경제적 원리, 반례, 비교 기준을 채웠다. 원문이 이유를 따로 적지 않은 연구는 질문의 배경 논리를 풀어 쓴 것이며 화면에도 그렇게 적었다. 질문·표본·영향이 빈 항목은 [수집 보고](research-index/COLLECTION-REPORT-ko.md)에 있다.

## 되돌리기

아래를 실행하면 기존 화면과 원장 갱신으로 돌아간다. 이미 게시된 `investment-desk-v1/` 자료는 남아도 기존 화면이 읽지 않는다.

```sh
git checkout 78d624379027c562a4e1eaf51667b47be0f4e274 -- index.html app.js styles.css scripts/verify_research_terminal_v3.cjs scripts/update_ledger.py
git rm -r docs/research-index docs/investment-desk-v1.md docs/investment-desk-briefing.json docs/investment-desk-shares.json scripts/build_desk_feed.py scripts/issuer_market_cap.py tests/desk_feed_fixture.cjs tests/test_build_desk_feed.py scripts/build_research_index.py scripts/verify_investment_desk.cjs tests/investment_desk.test.cjs tests/quarterly_plan_fixtures.cjs tests/test_investment_desk.py
```
