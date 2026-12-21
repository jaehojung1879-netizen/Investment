# 교차검증 안내 · kr-structural-edge-v1

다른 모델이나 사람이 이 연구를 독립적으로 반박할 수 있도록 적는다. 보고서 결론을 전제로 삼지 말고 아래 순서로 확인한다.

## 1. 원자료 없이 되는 검산 (1초)

```bash
python research/kr_structural_edge_v1/verify.py
```

표준 라이브러리만 쓰고 엔진 코드를 불러오지 않는다. `results/*.csv`에서 A1(전체·연도별·미측정 대안), A2, B1·B2(세 표본)를 다시 계산하고 LOCK 판정표를 적용한 뒤 커밋된 `results/decisions.json`과 대조한다. 18개 항목이 맞고 종료코드가 0이어야 한다. 파일은 고치지 않는다.

```bash
(cd research/kr_structural_edge_v1 && sha256sum -c SHA256SUMS)
```

## 2. 원자료부터 다시 만들기

필요한 것: `DART_API_KEY`(환경변수), 인터넷, `signal-history` 브랜치 커밋 `7e73b030c4627c82cbf1837520654f4ceae0ab07`, pandas 2.2.3.

1. `fetch.py`의 `dart-list` → `dart-docs`로 DART 원문을 받는다.
2. `python -m research.kr_structural_edge_v1.ipo_data <DART 폴더> inputs/ipo_facts.csv`로 공모주 표를 만든다.
3. `fetch.py yahoo`로 시세를 받는다. Yahoo 값은 받은 날에 따라 조정계수가 달라질 수 있다.
4. `python -m research.kr_structural_edge_v1.run --work <작업 폴더> --out <출력 폴더> --part all`

같은 캐시와 같은 파이썬(3.13, pandas 2.2.3)으로 두 번 돌린 결과 6개 파일은 바이트 단위로 같았다. 파이썬 3.11과 3.12 이상은 `sum`의 부동소수 처리가 달라 끝자리가 다를 수 있다. 원 시세는 재배포하지 않으므로 새로 받은 값과는 작은 차이가 날 수 있다.

`run.py`는 `LOCK 대비 바뀐 입력: ['inputs/ipo_facts.csv', 'code']`를 출력한다. 정상이다. 바뀐 내용은 `CORRECTIONS-ko.md`와 `git diff af95e84 737009b`에 있다.

## 3. 먼저 의심할 곳

| # | 의심 지점 | 확인 방법 |
|---|---|---|
| 1 | 자료 수정(CORRECTIONS 1~5)이 첫 결과를 본 뒤에 이뤄졌다 | `results/before_data_fix/ipo.json`과 비교. 수정 전에도 A1은 CANDIDATE, A2는 NOT_SUPPORTED다 |
| 2 | 미측정 117건이 나쁜 종목에 몰렸을 가능성 | KRX 정보데이터시스템이나 증권사 자료로 `state`가 LAG·NONE·OFFTICK인 종목의 상장일 시가를 채워 다시 계산한다. **가장 값진 검증이다** |
| 3 | 기대 배정 = 균등 수량 ÷ 청약 건수 | 공동주관 공모주에서 증권사별 균등 수량과 건수로 바꿔 계산. 청약 건수가 많은 곳에 넣었다면 배정이 준다 |
| 4 | `basis()`의 단절 판정(앞 15세션, 로그 오차 0.35) | 수정된 상장일 가격을 보도와 대조한다. 4건을 웹 검색 요약으로 찾아 [한싹](https://m.boannews.com/html/detail.html?idx=122375) 시가 37,350원과 [케이엔에스](https://news.tf.co.kr/read/ogmeta/2060296.htm) 시가 71,000원·종가 92,000원은 일치했다. 싸이버원(18,000원)·노브랜드(31,000원)는 기사를 찾지 못했다. 바이오다인(40,000원)·인스웨이브(36,100원)·스튜디오미르(39,000원)도 남아 있다 |
| 5 | A2의 1인 한도 5% 가정, 마감일별 균등 분할 | 실제 한도로 바꾸면 핀텔 손익이 얼마나 줄어드는지 |
| 6 | B의 50:50 기준과 월말 신호·다음 날 종가 체결 | `pair_months_*.csv`의 `w`, `rp`, `rc`, `cost`로 직접 재계산 |
| 7 | 공모주 결과의 부호는 문헌으로 이미 알려져 있었다 | LOCK 2절. 새로운 주장은 배정과 비용을 넣은 원화 금액이다 |

## 4. 판정을 바꿔야 하는 발견

- A1: 빠진 상장일 시가를 채웠을 때 연 50만원에 못 미치거나, 어느 해가 0 이하가 되거나, 98.75% 하한이 0 이하가 되면 후보에서 내린다.
- A2·B1·B2: LOCK 규칙 그대로에서 계산 오류가 발견돼 조건을 모두 채우는 경우에만 바꾼다. 창·문턱·표본을 바꿔 통과시키는 것은 동일 역사 재튜닝이므로 인정하지 않는다.

## 5. 검증 결과를 남기는 법

이 폴더의 파일은 고치지 않는다. 새 폴더에 검증 보고서를 두고 [Evidence Registry](../next_alpha_program_v1/EVIDENCE-MAP-ko.md)의 이 연구 행에 링크를 더한다.
