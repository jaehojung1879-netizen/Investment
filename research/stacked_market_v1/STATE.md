# STATE

- 상태: 완료(2026-12-25). 판정 **ADOPT_CANDIDATE**, 일곱 조건 모두 통과.
- 주의: 3번 조건은 +0.04%p로 통과했다. 2010~2019년 폐쇄 펀드 자료가 생기면 뒤집힐 수 있다.
- 브랜치: `codex/stacked-market-v1`. PR과 main 병합 없음.
- 고정 순서: 펀드 명단 `2ae50b5` → 규약 `cb57588` → A·B `829819e` → C → D·E `4a04462` → F·판정·보고서.
- 규약 SHA-256: `d728334429213f02178f20c45ee2753167a74413d55ba8e5cbec00ff4b086280`.

## 남은 일

1. 2010~2019년 폐쇄 추세 펀드의 월수익 확보. 새 자료로 3번을 다시 판정하려면 새 규약(v2)으로 등록한다.
2. 증권사에서 RSST·GDE 매수 가능 여부와 사전교육 대상 여부 확인.

## 다시 실행

```
python -m venv v && v/bin/pip install pandas numpy scipy openpyxl xlrd pyarrow requests pytest
cd research/stacked_market_v1
v/bin/python code/fetch.py        # 원자료. 받은 날에 따라 값이 달라질 수 있다
for s in a b c d e f verdict; do v/bin/python code/run_$s.py; done
v/bin/python -m pytest -q tests
```

`run_a`가 먼저, `run_c`가 `run_d`·`run_e`·`run_f`보다 먼저, `run_verdict`가 마지막이어야 한다.
원자료의 고정 해시는 `data/manifest.json`에 있다.

## 하지 말 것

- 결과를 본 뒤 비중, 추세 규칙, 판정 기준을 바꾸는 일.
- 규약 밖 참고 계산으로 판정을 바꾸는 일.
