"""점수에 쓴 마지막 재무 공시 뒤에 나온 SEC 공시를 모은다. 점수는 바꾸지 않고 확인할 거리만 알린다.

공시 종류와 8-K 항목 번호만으로 표시하므로 내용의 좋고 나쁨은 판단하지 않는다.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect                                 # noqa: E402

ITEMS = {"1.01": "중요 계약 체결", "1.02": "중요 계약 종료", "1.03": "파산·법정관리", "1.05": "중대한 보안 사고", "2.01": "인수·자산처분 완료", "2.02": "실적 발표", "2.03": "대규모 차입", "2.04": "채무 조기상환 사유", "2.05": "구조조정", "2.06": "중대한 손상차손",
         "3.01": "상장 유지 요건 통지", "3.02": "미등록 주식 발행", "3.03": "주주 권리 변경", "4.01": "감사인 교체", "4.02": "과거 재무제표 신뢰 불가", "5.01": "지배권 변경", "5.02": "임원·이사 변동", "5.03": "정관·회계연도 변경", "5.07": "주주총회 결과", "7.01": "공정공시", "8.01": "기타 중요 사항"}
HIGH = {"1.03", "2.04", "2.06", "3.01", "4.01", "4.02", "5.01", "1.05"}
FORMS = {"10-K": "연간보고서", "10-Q": "분기보고서", "20-F": "연간보고서(외국기업)", "40-F": "연간보고서(캐나다)", "6-K": "수시공시(외국기업)", "NT 10-K": "연간보고서 지연 신고", "NT 10-Q": "분기보고서 지연 신고", "10-K/A": "연간보고서 정정", "10-Q/A": "분기보고서 정정", "20-F/A": "연간보고서 정정",
         "SC 13D": "5% 이상 보유(경영참여)", "SCHEDULE 13D": "5% 이상 보유(경영참여)", "DEFM14A": "합병 주총 자료", "PREM14A": "합병 주총 예비자료", "S-4": "합병 증권신고", "SC TO-T": "공개매수", "SC TO-I": "자기주식 공개매수", "25-NSE": "일부 증권 상장폐지 신고(채권일 수 있어 원문 확인)", "15-12G": "등록 말소"}
HIGH_FORMS = {"NT 10-K", "NT 10-Q", "10-K/A", "10-Q/A", "20-F/A", "DEFM14A", "PREM14A", "SC TO-T", "15-12G", "SC 13D", "SCHEDULE 13D"}


def parse(sub, used, asof, limit=12):
    """used: 점수에 들어간 마지막 재무 공시일. 그날 뒤의 공시만, 최신순으로"""
    r = sub["filings"]["recent"]; out = []
    for d, f, items, acc, doc, rep in zip(r["filingDate"], r["form"], r["items"], r["accessionNumber"], r["primaryDocument"], r["reportDate"]):
        if d <= used:
            continue
        codes = [x.strip() for x in (items or "").split(",") if x.strip() and x.strip() != "9.01"]
        if f in ("8-K", "8-K/A"):
            label = "·".join(ITEMS.get(c, f"항목 {c}") for c in codes) or "수시공시"; level = "HIGH" if set(codes) & HIGH else "RESULTS" if "2.02" in codes else "INFO"
        elif f in FORMS:
            label, level = FORMS[f], "HIGH" if f in HIGH_FORMS else "RESULTS" if f in ("10-K", "10-Q", "20-F", "40-F") else "INFO"
        else:
            continue
        out.append(dict(filed=d, form=f, items=codes, label=label, level=level, afterAsOf=d > asof, reportDate=rep or None, url=f"https://www.sec.gov/Archives/edgar/data/{int(sub['cik'])}/{acc.replace('-', '')}/{doc}"))
    out.sort(key=lambda x: x["filed"], reverse=True); keep = [x for x in out if x["level"] != "INFO"]; return dict(total=len(out), events=(keep + [x for x in out if x["level"] == "INFO"])[:limit])


def collect_events(lst):
    pace, out, failed = collect.Pace(.15), {}, {}
    for x in lst["lists"].get("top20", []) + lst.get("nextInLine", []):
        b, s = collect.fetch(f"https://data.sec.gov/submissions/{x['issuer']}.json", pace)
        if b is None:
            failed[x["ticker"]] = s; continue
        sub = json.loads(b); used = max(d for d in (x["annualFiled"], x["quarterFiled"]) if d); out[x["ticker"]] = dict(parse(sub, used, lst["asOf"]), lastFinancialFilingUsed=used, sicDescription=sub.get("sicDescription"))
    return dict(source="SEC EDGAR submissions", checkedAt=collect.time.strftime("%Y-%m-%dT%H:%M:%SZ", collect.time.gmtime()), companies=out, failed=failed)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--list", required=True); a.add_argument("--out", required=True); a = a.parse_args(argv)
    r = collect_events(json.loads(Path(a.list).read_text(encoding="utf-8"))); Path(a.out).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8"); print("확인", len(r["companies"]), "실패", r["failed"]); return 6 if r["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
