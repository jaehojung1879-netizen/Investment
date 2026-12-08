# 연구 기억 조회 파일럿 (Graphify vs 일반 파일 검색)

2026-12-08 · 연구 효율 도구 시험. 투자 연구·production·봉인·원장·워크플로와 무관하다. 이 디렉터리는 설치·Hook 등록·CLAUDE.md/AGENTS.md 수정을 하지 않는다.

## 범위

- 대상: `corpus.txt`의 44개 문서(연구 기억 4, Evidence Registry, 연구 보고서, research-program 0x 문서). 약 0.84MB, 추정 20만~29만 토큰.
- 제외: `data/`, `ledger/`, 원천 자료, 개인 투자 정보, 비공개 Cloud 결과, 코드. `stage`는 저장소 밖 작업 폴더로만 복사하며 자격증명 형태 문자열이 있으면 복사 전체를 거부한다.
- 질문: `questions.json` 8문항. 정답 근거 파일(gold)과 필수 사실(facts)은 main `bd09026` 문서에서 문자열 검색으로 확인했고 `selfcheck`가 재검증한다.

## 실행 (승인 후)

```bash
S=$(mktemp -d)                                        # 저장소 밖
python3 -m venv $S/venv && $S/venv/bin/pip install "graphifyy==0.9.128"
python3 tools/context-pilot/run_pilot.py selfcheck
python3 tools/context-pilot/run_pilot.py stage --work $S
python3 tools/context-pilot/run_pilot.py build --work $S --graphify $S/venv/bin/graphify --model sonnet
python3 tools/context-pilot/run_pilot.py bench --work $S --graphify $S/venv/bin/graphify --model sonnet --repeat 3
python3 tools/context-pilot/run_pilot.py report --work $S
```

- `build`, `bench`만 LLM을 호출한다. 경로는 로컬 `claude -p`(구독) 하나다. 자식 프로세스 환경에서 Gemini·OpenAI·AWS(Bedrock)·DART 등 키를 제거하고 `GRAPHIFY_BACKEND=claude-cli`를 강제한다. Graphify의 기본 자동 선택은 Gemini를 우선하고 AWS 자격증명이 있으면 Bedrock을 쓴다.
- 질의 로그는 `~/.cache`가 아니라 작업 폴더에 남긴다. 결과 파일(`build.json`, `bench.jsonl`)도 작업 폴더에만 있다.

## 측정

| 지표 | 정의 |
|---|---|
| goldRecall | 답의 `SOURCES:` 줄에 정답 근거 파일이 포함된 비율 |
| factRecall | 필수 사실 문자열이 답에 포함된 비율 |
| 토큰·비용 | `claude -p` JSON의 `modelUsage` 합계(입력·캐시·출력)와 `total_cost_usd` |
| 시간 | 벽시계 초, 턴 수 |

같은 모델, 같은 질문, 같은 답변 규칙을 쓰고, grep 방식 실행 중에는 그래프 폴더를 숨긴다. 문항별 차이(graph − grep)를 3회 반복 평균으로 본다. 그래프 구축 비용은 별도 고정비로 보고 회수 질문 수를 계산한다.

## 채택 기준 (사전 고정)

- 정확성: graph의 goldRecall·factRecall 평균이 grep 이상, 어느 문항에서도 0.25 넘게 하락하지 않음.
- 효율: 질문당 비용 또는 시간이 20% 이상 감소.
- 둘 다 충족할 때만 프로젝트 단위 사용을 제안한다. 미충족이면 그래프를 폐기하고 문서 연결 정리만 유지한다.

## 예상 비용

| 단계 | 추정 | 근거 |
|---|---|---|
| build 1회 | Sonnet 기준 약 2~4달러 상당 | 입력 20만~29만 토큰, 출력 약 10만 토큰. 구독 사용량으로 차감 |
| bench 1회 | 16회 실행 × 약 0.1~0.4달러 | 헤드리스 1회 기본 오버헤드 약 2만 토큰(실측 0.055달러, Opus) |
| 3회 반복 | 약 5~20달러 상당 | 위 합계 |
