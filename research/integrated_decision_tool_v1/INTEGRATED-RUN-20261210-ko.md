# 공동 투자 판단 실행

2026-12-10 판단일에 미국 S&P 500·Nasdaq-100 합집합과 한국 Top300의 보존 스냅샷, Claude v5 분석, Codex의 공시 대사와 비교 경로를 같은 실행에서 사용했다. 한국 종가 12월 10일과 미국 종가 12월 9일을 기준으로 한다. 모집단 장부 818행 중 적격은 한국 282개와 미국 518개이며, 독립 검토와 ETF를 합친 결정 장부는 823행이다. 이 기록은 현재 정보에 대한 연구용 의사결정 실행이다.

```sh
python -I research/integrated_decision_tool_v1/decide.py \
  --manifest research/integrated_decision_tool_v1/manifest-integrated-20261210.json --complete
```

저장소의 `requirements.txt` 환경과 보존 원천에 접근할 수 있는 Cloud 작업공간에서 실행한다. manifest의 경로는 저장소 루트 기준이다. `../outputs/codex-discovery-v4/snapshot.json`, `../outputs/codex-selection-v5/`의 비교 경로와 수정 논거, `../outputs/integrated-selection-final/`의 가격과 사실 대사가 필요하다. 원천 또는 전체 모집단이 누락되면 실패한다. 다른 환경은 권한이 있는 동일 스냅샷을 사용하고 `decisions.json`의 입력 해시 및 개인 Cloud의 `verification.json`에 기록된 출력 해시를 비교한다.

- `decisions.json`은 발견 경로와 수치, 공개일, 저비용 검토, 기존 논거와 확인·미확인 조건을 보존한다. 공시 대사의 ID가 동일 경제 변수를 가리킨다. 기존 조건의 해시는 수정 대상으로 지목한 기록의 버전을 잠근다.
- `peer-comparison.json`의 `matched`를 배분에 사용한다. 보유기간이 다른 진단용 수익률은 기존 `groups`에 함께 있다. 12개월 가격 경로를 24개월로 평탄 연장한 경우 신규 편입의 비교 기준에서 제외한다.
- `selection-ledger.json`은 종목별 경제 분석·비교·정수주·보류·매매 근거를 연결한다. `model-portfolios.json`에는 같은 주 분석에서 5%/20%와 10%/40% 상한 두 민감도 및 기존 v5 장부 대비 연구용 리밸런싱이 있다.
- `shadow-paths-20261210.json`에는 시장, 전략 ETF, 기존 정량 구성, 보존된 일반 AI, 통합 정책의 시작 장부를 생성한다. 일반 AI 비교는 12월 9일 판단의 재가격이다. 지식의 효과는 사실 경로가 동일한 별도 쌍 비교에서 본다. 전향 총수익은 실제 배당·기업행동·FX가 필요한 단계다.

삼성전기는 3분기 주당이익 분모를 수정하고 설비투자와 약세 경로를 재평가하여 관찰로 판단했다. Charter는 교환 가능한 보통유닛과 별도 우선 청구권의 중복을 제거한 뒤 현재 가격이 요구하는 현금 상환 조건이 기준 경로를 넘는다고 판단했다. [삼성전기 공시](https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261116001915) · [Charter 공시](https://www.sec.gov/Archives/edgar/data/1091667/000109166726000073/chtr-20260930.htm)

업데이트는 먼저 바뀐 공시·가격·사업 전제 또는 반증을 검토하고, 새 manifest에 날짜와 버전을 고정한 뒤 같은 경로를 사용한다. 기저 기업 분석 갱신은 공통 사실 패킷과 별도 분석 기록을 남긴다. 현재 시나리오는 예측 확률을 반영한 기대수익률로 해석할 수 없다. 실자본·주문·운영 원장·신규 역사 실행·전향 개시는 각 승인 범위를 따른다.
