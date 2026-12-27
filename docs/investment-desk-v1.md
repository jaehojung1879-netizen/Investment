# 리포트·시장·연구실 화면 v2

기준은 #441 HEAD `78d624379027`이다. 화면은 읽기 전용이며 종목 선정, 비중 계산, 원장 기록, 주문을 하지 않는다.

## 주소

| 주소 | 내용 |
|---|---|
| `#/` | 리포트 한 장. 결론, 비중 표와 근거, 틀릴 수 있는 이유, 시장·산업 변화, 자료 기준 순서 |
| `#/quarter` | 산출 근거. 규칙, 두 묶음의 현재 명단, 직전·이번 비교, 기업별 근거, 지난 확정본과 지난 AI 검토, 성과와 과거 연구 |
| `#/market` | 변화 전체, 지수와 미국 산업 도표, 한국 섹터, 주요 지표. 싣지 못한 지표는 표 아래에 이유를 적는다 |
| `#/research`, `#/research?q=…&market=US&theme=…&sector=…&stage=…&adoption=…` | 연구 검색. 조건이 주소에 남아 공유할 수 있다 |
| `#/research/<id>`, `#/paper/<id>`, `#/investor/<id>` | 연구·논문·투자자 상세 |
| `#decision`, `#market`, `#performance`, `#institutional`, `#watchlist`, `#quant`, `#evidence` | 기존 구역 7개. 주소와 내용은 그대로이고 메뉴에서 빠졌다. 바닥글의 “보관된 기록”으로 연다 |

`pages.yml`은 바이트가 봉인돼 있고 `index.html`, `styles.css`, `app.js`, `data/site-data.json`만 화면용으로 복사한다. 그래서 별도 HTML 대신 해시 주소를 쓴다. 연구 색인은 `main`의 원본을 읽고 `app.js`의 SHA-256과 같을 때만 연다.

## 변경 파일

| 파일 | 내용 |
|---|---|
| `index.html`, `app.js`, `styles.css` | 새 화면, 분기 자료 검증기, 주소 처리. 기존 구역의 계산은 바꾸지 않았다 |
| `scripts/build_desk_feed.py`, `scripts/issuer_market_cap.py`, `scripts/publish_desk_briefing.py`, `docs/investment-desk-briefing.json`, `docs/investment-desk-shares.json` | 시총 상위 5개, 시세, 산업, 헤드라인을 만드는 일일 자료 |
| `scripts/update_ledger.py` | 마지막에 일일 자료와 분기 투자안을 차례로 만든다. 실패해도 기존 원장 갱신은 그대로 끝난다 |
| `scripts/build_research_index.py`, `docs/research-index/` | 연구 색인 생성기, 입력, 사람이 쓴 요약, 수집 보고 |
| `tests/investment_desk.test.cjs`, `tests/ai_review.test.cjs`, `tests/quarterly_plan_fixtures.cjs`, `tests/desk_feed_fixture.cjs`, `tests/test_investment_desk.py`, `tests/test_build_desk_feed.py`, `tests/test_quarterly_paper.py` | 합성 예제와 계약 시험 |
| `research/quarterly_paper_v1/` | 분기 투자안 계산, 영수증, 세 파일 게시 |
| `scripts/verify_investment_desk.cjs` | 브라우저 검사 |
| `scripts/verify_research_terminal_v3.cjs` | 시작 주소를 `#decision`으로 옮기고 #441에서 늘어난 구역 수(6→7)와 자료 요청을 반영 |

## AI 검토안

`app.js`의 `AI_REVIEWS`에 날짜와 함께 덧붙이는 의견이다(#444). 규칙이 고른 기업과 묶음별 합(70/30)은 바꾸지 않고 비중만 조정한다. 분기 원장, 영수증, 계좌에는 들어가지 않는다.

- 확정 전: 검토한 10개 기업이 현재 후보와 모두 같고, 재무점수 기준일이 같고, 시총 검산이 `READY`이며, 분기말 종가 전일 때만 리포트의 결론이 된다. 가격 기준일은 검토일보다 늦어도 되며 그때는 “그 뒤 가격 변화는 반영하지 않았습니다”를 붙인다.
- 확정 후: 영수증 요약값, 기준일, 명단, 비중이 모두 같아야 한다. 이전 검토안을 이어 쓰지 않는다.
- 조건이 하나라도 어긋나면 규칙안만 보인다. 지난 검토는 산출 근거 아래에 보관한다.
- 항목마다 `title`(리포트 제목), `thesis`, `risk`, `theme`(함께 흔들리는 기업), `rows`를 적는다. `theme`의 합은 화면이 계산하므로 `risk`에 적은 숫자와 맞아야 하며 시험이 이를 확인한다.

## 시총 상위 5개와 일일 자료

`ledger.yml`은 매일 `main`의 코드로 실행된다. 예약은 00:10 UTC지만 2026년 12월의 실제 시작은 05:29~06:32 UTC(한국시간 14:29~15:32)였다. `update_ledger.py`가 끝날 때 아래 자료를 만들고, 기존 워크플로가 `signal-history`에 올린다. 워크플로 파일과 예약은 바꾸지 않았다.

경로는 `ledger/research-strategies/investment-desk-v1/`이다. `site/latest.json`과 해시(`site/publication-status.json`)를 화면이 읽고, `caps.jsonl`에 날짜별 명단이 덧붙는다. 원본 응답이 바뀌거나 막혀도 직전 정상본을 덮어쓰지 않는다.

| 단계 | 자료 | 처리 |
|---|---|---|
| 순위 | 매일 만드는 `site-data.json`의 S&P 500 발행사 시총 | 같은 발행사의 주식 종류를 하나로 묶는다. 알파벳은 GOOGL로 표시 |
| 검산 | SEC에 신고한 주식 수 × 같은 날 종가 | 5% 넘게 다르면 명단을 내지 않는다 |
| SEC 접속 실패 | 마지막으로 저장한 주식 수(`shares.json`), 첫 실행이면 `docs/investment-desk-shares.json` | 신고 기준일이 200일을 넘으면 쓰지 않고 `UNVERIFIED`로 표시 |
| 중단 조건 | 장중 자료, 오래된 자료, 종목 수 부족, 대형사 누락, 5위와 6위의 차이가 오차 안 | `BLOCKED`와 이유를 표시하고 비중을 만들지 않는다 |

**과거 연구(#437)와의 차이.** 과거 연구는 분기 직전 주의 S&P 500 비중 근사치를 분기말 종가로 고쳐 썼고 2026년 8월에 자료가 끊겼다. 지금 경로는 발행사 전체 시총을 쓴다. 같은 규칙으로 다시 계산한 2024년 4분기부터 2026년 1분기까지 여섯 분기는 상위 5개와 순서가 같았다. 2026년 2분기 원본의 1위 워터스는 단위 오류였다. 정의가 다르므로 과거 성과를 지금 명단의 성과로 옮겨 쓰지 않는다.

**헤드라인.** 연준과 미국 경제분석국 발표, 대형사 실적 공시, 산업·금리·KODEX 200의 큰 변동은 매일 규칙으로 만든다. 법안, 수출 통계, 실적 해석은 원문을 확인해 쓴 글이며 항목마다 만료일이 있다. `docs/investment-desk-briefing.json`은 초기본이고, 매주 일요일 07:00 KST 예약 작업이 새 글을 `signal-history`의 `investment-desk-v1/briefing.json`에 올린다. 갱신하지 않으면 만료일 뒤 화면에서 사라진다. 주간 작업은 SEC가 응답하는 환경에서 돌아 시총 검산용 주식 수(`shares.json`)도 함께 새로 받는다.

```sh
python scripts/build_desk_feed.py data/site-data.json <ledger 폴더>
python scripts/publish_desk_briefing.py <briefing.json>          # 올리지 않고 확인
python scripts/publish_desk_briefing.py <briefing.json> --push   # signal-history에 올림
```

## 분기 투자안

계산과 기록은 `research/quarterly_paper_v1/`이 맡는다. 매일 도는 `ledger.yml` 안에서 일일 자료 다음에 실행되며 새 예약이나 워크플로는 없다. 기록 시한, 확정 조건, 과거 백테스트와 다른 점은 [엔진 설명](../research/quarterly_paper_v1/README-ko.md)에 있다.

화면은 GitHub API로 `signal-history`의 커밋 하나를 고정한 뒤 `ledger/research-strategies/quarterly-paper-v1/site/`의 세 파일을 읽는다.

| 파일 | 화면이 요구하는 것 |
|---|---|
| `publication-status.json` | `PUBLISHED`, `synthetic: false`, 두 파일의 SHA-256, 기록 수, 마지막 요약값과 분기, 마지막 시도 |
| `history.json` | `receipts`의 요약값을 게시된 원문 그대로 다시 계산한 값, 앞 기록과의 연결, 분기 순서 |
| `latest.json` | 확정 상태면 마지막 영수증과 글자 단위로 같은 내용(게시 시각만 다름), 아니면 비중이 없는 상태 |

확정 기록마다 엔진과 같은 규칙을 화면에서도 다시 검사한다. 묶음당 5개, 14%·6%, 합계 100%, 발행사 중복 없음, 분기 마지막 거래일과 기록 시한, 기준일 전 공시, 직전 영수증과 맞는 변경 내역, 규칙 버전 `cap70-e30-ops-v1`과 시총 기준 `SP500-ISSUER-CAP-ops-v1`이다. 모르는 항목이나 주문·계좌 항목이 있으면 전체를 거부한다. 하나라도 어긋나면 비중을 보여 주지 않고 이유를 적는다.

기록 이후 수익률은 표시하지 않는다. 진입 가격과 SPY·QQQ를 같은 시점에 맞추는 규칙이 아직 없다.

## 실행

```sh
# 연구 색인: 재생성과 최신 여부 확인. 해시가 바뀌면 app.js의 INDEX_SHA256도 바꾼다
python scripts/build_research_index.py build
python scripts/build_research_index.py build --check

# 계약 시험
node --test tests/investment_desk.test.cjs
python -m pytest -q tests/test_investment_desk.py tests/test_research_terminal.py tests/test_research_terminal_v3.py tests/test_quant_candidates_site.py

# 브라우저 검사와 캡처. DESK_ONLY=states|flow|pages|use, DESK_WIDTH=1280|390|360으로 나눠 동시에 실행할 수 있다
DESK_SITE_DATA=<site-data.json> DESK_OUTPUT=<폴더> node scripts/verify_investment_desk.cjs

# 내 컴퓨터에서 보기
python -m http.server 8000
```

## 시험 구분

| 대상 | 합성 자료 | 실제 자료 |
|---|---|---|
| 분기 엔진 | 대기→확정→다음 분기, 놓친 분기, 늦은 기록, 원장·시총 오류, 변조 거부. 실제 #441 영수증 코드를 쓰되 기업은 지어냈다 | 현재 원장과 12월 24일 시총으로 `update_ledger.py` 전체를 실행해 대기 상태를 게시. 임시 폴더의 9월 말 연습에서 SEC·가격 실제 자료로 #441 월말 기록을 만들고 분기 확정까지 통과(시총 행과 가격 날짜는 9월 30일로 옮김, 원장에 저장하지 않음) |
| 분기 화면 | 엔진이 만든 7가지 예제와 추가 예제 13가지, 오류 자료 거부 | 대기 상태만 확인. 첫 확정 기록은 2026-12-31 종가 뒤에 생긴다 |
| 시총 상위 5개 | 불일치, 장중, 누락, 경계 근접 때 중단 | 2026-12-24 종가로 산출. 5곳 모두 SEC 신고 주식 수와 일치 |
| 시세·산업·헤드라인 | 해시, 날짜, 링크, 금지 필드 거부 | 같은 날 실제 응답으로 생성해 화면에 표시 |
| 매일 자동 갱신 | 실패와 시간 초과가 기존 원장에 영향을 주지 않는지 | `update_ledger.py` 전체를 실제 `site-data.json`과 빈 원장 폴더로 실행해 게시 파일 생성을 확인. GitHub Actions에서는 아직 실행하지 않았다. SEC가 막힌 상황은 실제 시세와 저장한 주식 수로 확인했다 |

## 아직 연동되지 않은 것

| 항목 | 현재 표시 | 필요한 자료 |
|---|---|---|
| 분기 기록 이후 수익률 | 계산하지 않는다고 표시 | 진입 가격 규칙과 같은 시점의 SPY·QQQ |
| 이익 전망 수정 | 미연동 | 수정 이력과 공개 시각 |
| 공시 시각 | 날짜만 | SEC 접수 시각 |
| 70/30 결합의 과거 성과 | 숫자 없음 | 재현 가능한 계산 코드와 원본 |

연구 색인은 132건 모두 경제적 원리, 반례, 비교 기준을 채웠다. 원문이 이유를 따로 적지 않은 연구는 질문의 배경 논리를 풀어 쓴 것이며 화면에도 그렇게 적었다. 질문·표본·영향이 빈 항목은 [수집 보고](research-index/COLLECTION-REPORT-ko.md)에 있다.

## 되돌리기

분기 투자안만 멈추려면 `scripts/update_ledger.py`의 `quarterly-paper-v1` 호출을 지운다. 이미 게시된 기록은 남고, 화면은 분기 말이 지나면 기록 지연으로 표시한다. 화면 전체를 되돌리려면 병합 커밋을 `git revert -m 1`로 되돌린다. `signal-history`의 기록은 지우지 않는다.
