# SAT-01 · Claude 입력 안내

**미래 결과가 없는 정량 후보 묶음이다.** 연구 폴더는 research/qqq_satellite_quant_v1이다. 여기의 잠금과 SHA-256을 먼저 확인한다. 별도의 evidence 연구에서 동일 키를 사용한다. candidates.csv에는 신호 생성 당시의 관측값만 있고, slots.csv에는 기계적 판단 요청이 있다. 입력 해시는 계보 검사용이다. 모델에 여러 해의 원장 전체를 한꺼번에 제시하면 미래의 명단이 유출된다. 해당 판단일의 한 패킷만 읽히고 다른 분기의 자료와 평가 결과는 격리한다. ticker와 CIK를 보면 모형의 학습 기억이 작동할 수 있다. 별도 블라인드 검증 없이 전향 실험으로 해석하지 않는다.

1. 모든 CSV는 문자열로 읽는다. decision_date, issuer_id, security_id, universe_version 네 열을 모두 사용한다. CIK는 10자리다. security_id는 미국·CIK·당시 주식 기호를 조합한 연구용 ID다. 상호 변경 시에도 후보표와 슬롯 연결을 우선한다.
2. baseline_slot은 I 기준이다. 복수 전략 배정은 slots.csv에서 읽는다. 1~5위 incumbent, 6~50위 challenger, 기타 비교기업 또는 보유 전용 행은 control이다. eligible=1은 관측 순위가 있는 경우다. NO_12M_RANK가 있으면 C에서, NO_MOM이 있으면 P에서 제외한다. HOLD_ONLY_OUTSIDE_PROXY는 기존 종목 판단용이다. available_at은 뉴욕장 신호 시각이고 기업별 접수시각을 직접 보증하지 않는다. state_month는 직전 완료월이다.
3. schema.json의 slot_key와 decisions_extra 열만 사용해 decisions.csv를 만든다. arm은 X0 정량, X1 구조화 수치, X2 정성, X3 거시 추가다. X0는 baseline_action을 유지한다. entry는 KEEP 또는 VETO, hold는 HOLD 또는 EXIT_TO_QQQ다. 미검토는 행을 보내지 않고 판단 보류는 abstain=1과 기본 행동으로 표시한다. evidence_cutoff는 UTC 또는 오프셋을 포함하며 available_at보다 늦을 수 없다. 실제 정보 가시 시각을 확인하고 source_ids, packet_id, model_version, prompt_hash로 근거를 추적한다.
4. 보유 단독 효과는 전원 진입을 전제해 두 분기 후 딱 한 번 판단한다. entry와 hold 효과를 단순 합산하지 않는다. synthetic_decisions.csv는 SIM 가상 키의 형식 예시다. 실제 판단과 혼합하지 않는다. 다른 원장에는 쓰지 않는다.

실제 판단 파일은 생성하지 않았다. 출력은 별도 승인 로컬 경로에 유지한다. 후보만 있는 경우에도 미래 결과를 포함하는 분석 ZIP을 모델에 보내지 않는다.
