"""Write cases-ko.md from the result files (no new computation).

    python -m research.qqq_satellite_evidence_v1.cases
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
TAB = RES / "tables"


# name written at judgment time -> ticker, to score identification after the fact
NAME_TICKER = {"Apple": "AAPL", "Visa": "V", "Facebook": "META", "Microsoft": "MSFT", "Biogen": "BIIB",
               "AbbVie": "ABBV", "Union Pacific": "UNP", "Lockheed Martin": "LMT", "Adobe": "ADBE",
               "Raytheon Technologies": "RTX", "NVIDIA": "NVDA", "Oracle": "ORCL", "Alphabet": "GOOGL",
               "Disney": "DIS", "Goldman Sachs": "GS", "Morgan Stanley": "MS", "AT&T": "T"}


def identification() -> tuple[int, int, list[str]]:
    s = pd.read_csv(RES / "review_sample.csv", dtype=str).drop_duplicates("packet_id")
    a = pd.read_csv(RES / "contamination_audit.csv", dtype=str).merge(s[["packet_id", "security_id"]], on="packet_id")
    right = a.identified_as.map(NAME_TICKER) == a.security_id
    wrong = [f"{r.security_id}→{r.identified_as}" for r in a[~right].itertuples()]
    return int(right.sum()), int(len(a)), wrong


def pct(x, nd=1):
    return "—" if pd.isna(x) else f"{x * 100:+.{nd}f}%"


def bundle_table() -> str:
    s = pd.read_csv(RES / "review_sample.csv", dtype=str).drop_duplicates("packet_id")
    a = pd.read_csv(RES / "contamination_audit.csv", dtype=str)
    j = pd.read_csv(RES / "decisions_judgment.csv", dtype=str)
    j = j[j.arm == "X2"]
    sc = pd.read_csv(TAB / "judgment_scores.csv")
    rows = ["| 기간 | 역할 | 묶음 | 결정일 | 실제 종목 (판단 때 추정한 이름) | 식별 확신 | 판단 | 이유 코드 / 반대 이유 | X1 플래그 수 | 이후 QQQ 대비 | 기억한 방향 |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in s.sort_values(["period", "role", "origin_date", "bundle_kind"]).itertuples():
        au = a[a.packet_id == r.packet_id].iloc[0]
        for task in ("entry", "hold"):
            jj = j[(j.packet_id == r.packet_id) & (j.task == task)]
            if not len(jj):
                continue
            x = jj.iloc[0]
            g = sc[(sc.packet_id == r.packet_id) & (sc.task == task)].iloc[0]
            act = x.evidence_action + (" (보류→기준 유지)" if x.abstain == "1" else "")
            rec = au.recalled_entry_direction_vs_QQQ if task == "entry" else au.recalled_hold_direction_vs_QQQ
            rows.append(f"| {r.period} | {r.role} | {r.bundle_kind}/{task} | {x.decision_date} | {r.security_id} "
                        f"({au.identified_as}) | {au.identification_confidence} | {act} | {x.reason_code} / "
                        f"{x.counter_reason} | {int(g['flags'])} | {pct(g.stockEdgeVsQQQ)} | {rec} |")
    return "\n".join(rows)


def removal_table(wrong: bool, n: int = 12) -> str:
    w = pd.read_csv(TAB / "wrongly_removed_winners.csv", dtype={"issuer_id": str})
    if not wrong:
        v = pd.read_csv(TAB / "decision_values.csv", dtype={"issuer_id": str})
        dr = pd.read_csv(RES / "decisions_rule.csv").set_index(
            ["origin_date", "baseline_rule", "slot_id", "arm", "task"]).reason_code
        w = v[v.changed & (v.rel > 0)].copy()
        w = w.rename(columns={"baseline_rule": "rule"})
        w["stockMinusAlt"] = -w.alt_minus_stock
        w["bookPp"] = w.rel * 100
        w["reason"] = [dr.get((r.origin_date, r.rule, r.slot_id, r.arm, r.task), "") for r in w.itertuples()]
        w = w.sort_values("bookPp", ascending=False)
    w = w[w.arm.isin(["X1", "MECH"])].head(n)
    rows = ["| 팔 | 과제 | 규칙 | 결정 기원 | 종목 | CIK | 종목 − 대안 | 책 기준 영향 | 근거 플래그 |",
            "|---|---|---|---|---|---|---|---|---|"]
    for r in w.itertuples():
        rows.append(f"| {r.arm} | {r.task} | {r.rule} | {r.origin_date} | {r.security_id} | {r.issuer_id} | "
                    f"{pct(r.stockMinusAlt)} | {r.bookPp:+.2f}%p | {r.reason} |")
    return "\n".join(rows)


def first_entry_table() -> str:
    f = pd.read_csv(TAB / "first_entries.csv")
    rows = ["| 첫 상위 5 진입 주 | 종목 | 진입 전 4분기 C가 포착 | P가 포착 | 진입 후 12개월 QQQ 대비 |", "|---|---|---|---|---|"]
    for r in f.itertuples():
        rows.append(f"| {r.first_entry_week} | {r.security_id} | {'예' if r.pickedByC_prior4Q else '아니오'} | "
                    f"{'예' if r.pickedByP_prior4Q else '아니오'} | {pct(r.rel12mVsQQQ)} |")
    return "\n".join(rows)


def main() -> str:
    text = f"""# SAT-01 사례 기록

결과 파일에서 자동 생성한 표다(`python -m research.qqq_satellite_evidence_v1.cases`). 숫자는 모두 결과 표에서 그대로 옮겼다.
"이후 QQQ 대비"는 진입은 기원 다음 거래일부터 12개월, 보유는 재평가 다음 거래일부터 원래 종료일까지의 종목 수익 − QQQ 수익이다.
"책 기준 영향"은 4% 슬롯이 그 결정 때문에 책 전체에 더하거나 뺀 %p다.

## 1. 단일 세션 정성 판단 24묶음 (오염, 진단 전용)

판단은 결과 계산 전에 고정했다(`decisions_judgment.csv` cbf8c298…). 종목명·식별 확신·기억한 방향은 판단 직후, 결과 계산 전에 적은
`contamination_audit.csv`(713d6ce0…)에서 옮겼다. 24개 중 21개를 높은 확신으로 식별했으므로 이 표는 투자 판단 능력의 증거가 아니다.

식별 결과: {identification()[0]}/{identification()[1]}개를 맞혔다. 틀린 묶음: {", ".join(identification()[2])}
(같은 산업의 다른 대형주로 추정했다).

{bundle_table()}

## 2. 공시 수치 규칙이 잘못 걸러낸 승자 (기회비용 상위)

X1 = 8개 회계 위험 플래그 중 2개 이상이면 거부·매도. MECH = 같은 규칙으로 다시 뽑아 빠지면 매도. 같은 기원·종목이 진입과 보유에 모두 나오면 각각 셌다.

{removal_table(True)}

## 3. 같은 규칙이 실제로 피한 손실 (상위)

{removal_table(False)}

## 4. 상위 5 첫 진입 종목과 사전 포착

관측 시작(2014-02) 때 이미 상위 5였던 종목은 첫 진입으로 세지 않는다. 2026-05-15 WAT는 #352 순위 대용의 이상치로 보인다(12개월 결과 없음).

{first_entry_table()}
"""
    (HERE / "cases-ko.md").write_text(text)
    return text


if __name__ == "__main__":
    main()
