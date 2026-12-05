# Global Alpha & Buffett v1 실행 워크플로

운영 정의는 전용 관리 브랜치 `infra/global-alpha-buffett-v1-run`의
`.github/workflows/global-alpha-buffett-v1.yaml`에 있다. 같은 파일의 검토용 사본은 이 문서 옆에 있다.
관리 브랜치의 `request.json` 변경을 GitHub Actions의 `push` 이벤트로 처리한다. GitHub의 수동 dispatch는
기본 브랜치에 정의가 있어야 한다. 봉인된 워크플로 목록은 `main`의 YAML 파일 집합을 고정하므로 그 목록을 바꾸지 않는다.

[PR #400의 최종 감사](https://github.com/jaehojung1879-netizen/Investment/pull/400#pullrequestreview-6205438695)와
[KR discovery tournament의 실행 작업](https://github.com/jaehojung1879-netizen/Investment/actions/runs/37535814142/job/112519474120)을
근거로 각각의 승인 SHA와 원격 잠금을 사용한다. KR 워크플로의 사양, 입력 아티팩트, 잠금, 결과 경로는 해당 연구에 고정돼 있다.
그 실행에서 후속 seal은 실패했으므로, 이번 워크플로는 결과 아티팩트를 먼저 저장하고 결과 브랜치를 생성한다.

| 연구 | 검토 커밋 | GitHub 서명 검증된 소유자 승인 커밋 |
| --- | --- | --- |
| E1 | `b582e9a99d780ec4f2c48a47ea54a494d74a673e` | `a78e5c68925e522b687a80c1897822aa02843177` |
| E1B | `b582e9a99d780ec4f2c48a47ea54a494d74a673e` | `872b4416ff0368598b3f388413254a7f88838ab7` |
| E2 | `0b1dc9ca73a0583cfe29150494395e39a42319fd` | `4cbe64dc9a399661cd429dd424244421a149ba5d` |

워크플로 정의와 실행 보조 스크립트는 관리 브랜치에서 읽는다. 실행 작업 트리는 해당 승인 SHA를 별도로 체크아웃한다.
승인 커밋은 검토 커밋의 직접 자식이며 승인 JSON 한 개만 추가한다. 공식 진입점은 승인된 `python -I … --execute --study …`다.
GitHub-hosted Ubuntu 24.04에서 Python 3.13.18과 NumPy 2.3.1을 설치한다.
게이트가 동일한 승인, 코드, 사양, 입력 해시 및 원격 잠금 접두사를 검증한 뒤 승인된 태그의 부재 조건부 푸시를 수행한다.

## 소유자 조치

1. 최초 한 번, GitHub **Settings → Rules → Rulesets**에서 `infra/global-alpha-buffett-v1-run`만 대상으로
   업데이트와 강제 푸시·삭제를 제한한다. 저장소 소유자만 정상 업데이트할 수 있는지 확인한다. 저장소 관리자 역할을
   예외 주체로 쓸 경우 해당 역할을 소유자만 갖는지 확인한다.
2. **Settings → Environments**에서 `global-alpha-buffett-execution`을 설정한다. 배포 브랜치를
   `infra/global-alpha-buffett-v1-run`으로 한정하고, 필수 검토자를 소유자로 설정한다. 소유자가 직접 요청하고 직접 승인할
   수 있도록 **Prevent self-review**를 끈다. 설정이 끝난 뒤 해당 환경의 변수
   `GLOBAL_ALPHA_BUFFETT_EXECUTION_ENABLED`를 `true`로 설정한다.
3. 관리 브랜치에서 GitHub 웹 편집기로 `request.json`만 편집한다. 연구별로 한 번씩, 해당 연구의 비상업적 집계 결과
   공개가 허용될 때 `{"mode":"execute","study":"E1","allow_public_aggregate":true}` 형식으로 직접 커밋한다.
   `study` 값은 `E1`, `E1B`, `E2` 중 하나다. GitHub는 검증된 소유자 서명과 요청 파일 단독 변경을 확인한다.
   Actions에서 대기 중인 환경을 승인하면 실행과 저장이 자동으로 진행된다. `mode: synthetic`은 읽기 전용 합성 검증이다.
4. 실행 작업만 `GITHUB_TOKEN`에 `contents: write`를 요청한다. 저장소 또는 조직 정책이 태그 생성이나 결과 브랜치 생성을
   거부하면 설정 권한자가 해당 정책상 이 실행을 허용하는지 확인한다. 별도 PAT, 앱, 비밀, 전역 쓰기 기본값 또는 자동 PR 생성 권한은 필요하지 않다.

French·JKP 원본은 등록된 공급자 URL에서 러너의 임시 실행 작업 트리로 내려받는다. 각각의 승인 해시와 E2의 방향 확인용
파일 해시까지 검증한다. 공급자 빈티지가 바뀌면 태그 생성 전에 중단된다. 원본은 Git, 캐시, 로그, 아티팩트에 게시하지 않는다.
공개 저장 대상은 승인된 집계 JSON과 출처 표기뿐이다. E2의 JKP 자료에는 CC BY-NC 4.0과 출처 표기를 적용한다.
공개 또는 비상업적 이용 조건을 충족할 수 없으면 해당 연구를 공개 저장소에서 실행하기 전에 허용되는 저장 경로가 필요하다.

## 완료와 복구

성공 시 실행 페이지의 아티팩트와 `results/global-alpha-buffett-v1-{e1,e1b,e2}`의 해당 브랜치에 같은 결과 바이트가 남는다.
결과 브랜치에는 승인 커밋을 부모로 하는 결과·출처 커밋만 추가한다. 실행 브랜치에는 기록하지 않는다.
소진 여부는 원격 잠금 태그로 판단한다. 잠금 후 결과 브랜치 저장이 실패하면 이미 저장된 아티팩트의 해시를 확인해
같은 바이트만 보존한다. 잠금 후 계산이나 아티팩트 저장이 실패해 결과 바이트를 확보할 수 없다면 해당 시도를 소진으로 기록한다.
