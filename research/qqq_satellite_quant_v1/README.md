# SAT-01 정량 연구 재현

REPORT-ko.md부터 읽는다. 입력만 필요한 검토자에게는 별도 Claude ZIP을 사용한다. 코드와 연구물의 루트는 research/qqq_satellite_quant_v1이다. 연구용 로컬 분석이며 GitHub 게시나 주문은 포함하지 않는다. 원형 입력의 변경을 피하려면 재실행은 복사본에서 한다.

## 결과 검증

Python 3.12, pandas 2.2.3, NumPy 2.3.5, SciPy 1.17.0, requests를 썼다. 연구 폴더 안에서 다음을 실행한다.

```bash
sha256sum -c LOCK.sha256
python verify.py
```

합성 데이터 파일은 시험 때 다시 작성된다. verify.py는 공통 키, 발행사와 편입일, 슬롯·시각, 진입 및 보유 대안, 미검토, 보류, 중복·미래시각·예상 외 열 거부, 최종 장부와 납입금, 대사 오차를 검사한다. 검토자의 입력 마스킹·출처 일치 점검은 별도다.

## Claude 자료를 나중에 합칠 때

패킷별 미래 내용·마스킹과 X0~X3 정보집합을 실제 검토한 뒤 한 명령으로 실행한다. 검토 전에는 플래그를 사용하지 않는다.

```bash
python merge.py /local/path/decisions.csv --mask-verified
```

reviewed.csv는 검토 행, changed.csv는 기본 행동과 달라진 행이다. 미검토 건수와 미성숙 건수를 따로 표시한다. 전체 키가 채워진 경우만 reviewed_cohorts.csv를 내고 5슬롯이 모두 성숙한 출발일만 집계한다. 행별 slot_increment는 최초 4% 배분 기준 개인세 전 달러 차이다. VETO는 12개월 QQQ, EXIT는 두 분기 보유 후 나머지 QQQ와 원래 보유를 비교한다. 불완전한 AI 결과를 전체 장부나 세후 효과로 확대하지 않는다. 원문 내용이나 모형의 학습 기억까지 코드가 검증할 수는 없다.

## 깨끗한 작업 폴더에서 재산출

Git 객체가 있는 Investment 로컬 저장소와 공용 원천 접근이 필요하다. 아래 명령은 별도 빈 작업 폴더에서 연구 디렉터리의 복사본을 가리키도록 사용한다. 미병합 PR의 객체가 없다면 revisions.txt 각 행의 SHA를 해당 저장소에서 읽을 수 있게 확보한다. 웹 원천은 수정될 수 있다. 원시 공급자 파일은 재배포하지 않았다. input.sha256은 후보 입력, supplement.sha256은 원천 대조와 평가를 위한 추가 파일 목록이다. 다른 빈티지로 실행하면 먼저 별도 사본의 해시와 비교한다.

```bash
python -m pip install pandas==2.2.3 numpy==2.3.5 scipy==1.17.0 requests
bash /path/to/copy/research/qqq_satellite_quant_v1/run.sh /path/to/Investment
```

prepare.py가 git show로 지정 객체만 읽는다. fetch.py는 Yahoo 시세, SEC Companyfacts를, qqq.py는 SEC QQQ N-PORT를 수집한다. 이후 panel.py가 후보와 키를 만들고 별도 평가 단계가 이어진다. daily.pkl과 G.pkl은 로컬에서 생성한 중간 파일 전용이다. 외부 pickle은 사용하지 않는다. 원 공시 비교용 check_more.py는 실행 폴더의 원문 캐시가 필요하다. 첨부 Astra 코드 원본은 변경하지 않았다. 원 저장소 전체 테스트와 seed 생성은 수행하지 않았다. 운영 소스가 바뀌지 않았으며 로컬 연구물만 검증했다.

## 표 읽는 법

* astra.txt, bridge.txt, rank_bridge.csv에 주별 대사와 가정별 기여가 있다. fit344는 제한 후보의 일별 NAV 복원이다. base, fixed_swap, common352, class_only, common_swap, common_class_selection, common_cost344는 각각 원 #352, PKG만 변경, 공통 시세, 클래스만 변경, PKG만 변경한 공통 시세, 복원 명단, #344 비용까지 반영한 결과다.
* coverage.csv, membership.csv, gaps.csv, lineage_audit.csv, paths.csv는 모집단과 기업행동의 관측 범위다. rank_changes.csv, leaders.csv, events.csv, fundamentals.csv는 사후 진단이다. matched_pairs.csv의 symbol은 가격 연결용 심볼이다. 병합에는 네 공통 키를 사용한다.
* returns.csv는 후보별 성숙 시점 달러 순수익이다. cohorts.csv의 I·C·P·M·swap·reset은 위성 자체 수익이다. effects.csv, horizons.csv, tests.csv는 20%를 반영한 전체 계좌 기준이다. states.csv, walkforward.csv, periods.csv, sensitivity.csv, boundary.csv, exits.csv, I_diagnostic.csv에 상세 비교가 있다. 수익과 가중치는 1이 100%인 소수다.
* wealth.csv, ledger.csv, compounding.csv, exposure.csv는 각각 최종 계좌 비교, 월별 현금흐름, 산술·로그 차이, 과거 공시 기준 노출이다. 최종 mark는 청산 직전 금액, liquidation은 청산·납세 후 금액이다. long_434.csv는 기존 #434 장기 QQQ 검산이다. book은 규칙 / 관리 방식 / 납입 / 시나리오 순이다. no3은 세 기업 제외 후 충원, QQQ3은 해당 자리만 QQQ로 대체한다. common은 2018년부터다.
* #292와 증거 지침은 연구 맥락으로 읽었다. 이 작업은 의뢰된 별도 재분석이다. #344·351·352 집계는 재현이고 분기 실험 역시 노출된 역사의 탐색이다. 승격이나 봉인 해제 기록이 아니다.

HTML은 고정 보고서의 보기용 파일이다. markdown과 beautifulsoup4를 설치하고 python render.py로 편집한 보고서와 wealth.csv를 함께 표시할 수 있다. 새 빈티지로 바꾸면 본문 수치도 다시 검토한다.
