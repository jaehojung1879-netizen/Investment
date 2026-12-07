# S2 후속 1 · 허용된 공식 원천 경로 (KRX·KODEX·SEC N-PORT·GCAP)

상태: `SOURCE_AND_DESIGN_ONLY` · 확인일 2026-11-26. 차단을 우회하지 않았다. 로그인·챌린지·약관 제한 원천은 모두 "Owner 결정 필요"로 남긴다.

## 1. 결론

- **KRX 구성종목·투자자별 자료의 허용 경로는 Owner 본인의 KRX Data Marketplace 회원 로그인뿐이다.** 비로그인 자동 수집은 `LOGOUT`으로 차단된다. Open API 약관은 제3자 제공을 금지한다. 따라서 원자료는 #347의 GCAP처럼 **git 밖에 두고 해시만 커밋**하는 방식이 약관과 양립한다.
- **KODEX PDF는 공개 API이고 robots가 허용하지만, 발행사가 봇 차단(Cloudflare challenge)을 걸었다.** 챌린지를 푸는 자동화는 하지 않는다. 대안은 Owner 브라우저에서 기준일별 엑셀 PDF를 받는 것(54건)이나 발행사 문의다.
- **정기변경 발표일은 언론 보도로 날짜를 얻을 수 있다.** 아시아경제·헤럴드경제 영문판 기사가 이 환경에서 열린다. 기사 ID에 게재 시각이 들어 있다(예: `2024052417131048054` → 2024-05-24 17:13). 2차 원천이므로 KRX 공지와 대조 전까지 `SECONDARY_SOURCE_DATE`로 표시한다.
- **미국 펀드 흐름은 공식 SEC N-PORT 자료에 직접 보고된다.** `FUND_REPORTED_INFO`에 월별 판매·재투자·환매 금액(Item B.6)이 있다. 수익률로 흐름을 역산할 필요가 없다. 다만 sec.gov는 이 환경과 기존 Actions에서 403이다.
- **GCAP은 HTTP 범위 요청으로 재사용할 수 있다.** 7,402,820,315바이트로 #347 영수증과 같다. 그러나 흐름 필드가 없고 보유·순자산·제출일만 있다.

## 2. 한국

| 원천 | 허용 경로 | 확인 근거 | 판정 |
|---|---|---|---|
| KRX 정보데이터시스템(지수 구성 MDCSTAT00601, 투자자별 02302/02303, 공매도) | KRX Data Marketplace 회원 로그인 후 화면 다운로드 | 비로그인 `HTTP 400 LOGOUT`(3건). 홈페이지 약관이 회원제 서비스를 규정 | Owner 로그인·개인 연구 용도 확인 필요. 자동 수집기 금지 |
| KRX Open API | 승인된 키(저장소 보유) | 약관 [OPPINFO005](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO005.jsp): 제3자 제공 금지, 계약 종료 후 사용 금지. 구성종목·투자자별 서비스는 카탈로그에 없음(v2.25) | 지수 구성 경로 아님 |
| KRX 시세정보 이용정책 | 코스콤 정보이용 계약 | [Market Data Usage Policies](https://data.krx.co.kr/inc/datasale/Market%20Data%20Usage%20Polices_ko.pdf) sha256 `fc62cd6f…`. 실시간·분배·비조회형 이용을 다룸, 지수 산출용 이용은 사전 동의 | 과거 구성 이력 라이선스 조항 미발견. KRX 지수사업팀 문의 대상 |
| KRX 보도자료·KIND | 공개 웹 | 이 환경 AccessDenied/403. 일반 브라우저 접근 여부 미확인 | Owner 브라우저 확인 |
| 언론 보도(정기변경 결과) | 공개 웹 | asiae.co.kr, heraldcorp.com 200 | 발표일 2차 원천 |
| KODEX PDF | 공개 API, robots `allow: /` | 약 550회 후 `429`, `cf-mitigated: challenge` | 챌린지 해제 시 최소 54회, 또는 Owner 브라우저 |
| 다른 운용사 PDF | TIGER 403, ACE API 호스트 미확인 | — | 미해결 |

## 3. 미국

| 원천 | 내용 | 확인 근거 | 판정 |
|---|---|---|---|
| SEC Form N-PORT Data Sets | 분기 zip `<연도>q<n>_nport.zip`(2019Q4~2026Q3). `SUBMISSION`(FILING_DATE), `FUND_REPORTED_INFO`(NET_ASSETS B.1.c, SALES/REINVESTMENT/REDEMPTION_FLOW_MON1~3 B.6.a~c), `MONTHLY_TOTAL_RETURN`, 보유 종목 표 | readme 원문(sha256 `de57ff40…`). 공개 분 그대로(as filed)이며 정정 제출 포함, 분기 갱신 | **공식 흐름 원천.** 이 환경 403 → Owner 다운로드 또는 SEC 접근 가능한 실행 환경 필요 |
| GCAP N-PORT 정리본 | 분기 parquet 29개(2019Q3~2026Q3), 41열: 보유(수량 `balance`, 금액, CUSIP), `net_assets`, `filing_date`, `report_date` | 범위 요청으로 목차와 5개 분기(2025Q3~2026Q3) 읽음. 흐름·수익률 열 없음 | 보유·제출일 재사용 가능. 학술 용도, 원자료 git 밖 |
| 미국 일별 거래량(유동성 분모) | 저장소 `us_persistent_daily_collection` | Owner 승인 게이트 | 이 세션 미사용 |

### N-PORT 공개 시점 규칙(작성자 지식, 원문 재확인 필요)

- 공개 대상은 분기 셋째 달 보고서다. 그 보고서 안에 세 달 치 흐름(MON1~3)이 함께 들어 있다.
- GCAP 실측 제출 지연은 기준일 후 중앙 57일, 90백분위 60일, 최대 328일(정정)이다.
- 월별 공개로 바꾸는 2024년 개정안의 시행일은 유예된 것으로 알고 있으나, 원문을 확인하지 않았다.
