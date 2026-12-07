"""Render the result JSON into compact Markdown tables (used for TABLES-ko.md and the report).

  python tables.py <result.json> > TABLES-ko.md
"""
from __future__ import annotations

import json
import sys

L, Z = "TERMINAL_AT_LAST_PRICE", "TERMINAL_TOTAL_LOSS"


def pp(x, d=1):
    return "n/a" if x is None else f"{100 * x:+.{d}f}"


def num(x, d=2):
    return "n/a" if x is None else f"{x:.{d}f}"


def row(name, r, ex=None):
    a, z = r[L], r[Z]
    sp = a.get("split") or {}
    pre, post = sp.get("pre2025") or {}, sp.get("from2025") or {}
    cs = r.get("costStress") or {}
    exs = (ex or {}).get(name)
    exv = pp(exs[L]["excessCagrVsRef"]) if exs else "-"
    bt = a.get("bootstrapAnnExcessVsUniverseCW")
    ci = f"[{pp(bt[0])}, {pp(bt[1])}]" if bt else "n/a"
    return (f"| {name} | {num(r.get('avgNames'), 0)} | {pp(a['cagr'])} | {pp(a['excessCagr'])} | {pp(z['excessCagr'])} | {pp(a.get('excessCagrVsRef'))} {ci} | "
            f"{num(a.get('irVsRef'))} | {pp(a['mdd'], 0)} | {pp(a['trackingError'], 0)} | {num(a.get('annualTurnover'))} | "
            f"{pp(a.get('grossCagr') - a['cagr'] if a.get('grossCagr') is not None else None)} | {num(cs.get('breakEvenMultipleVsUniverseCW'), 1)} | "
            f"{pp(pre.get('excessCagrVsRef'))} | {pp(post.get('excessCagrVsRef'))} | {exv} |")


HEAD = ("| 전략 | 평균 종목 | CAGR | vs KODEX (종가 경계) | vs KODEX (전손 경계) | vs 모집단 CW [95%] | IR vs CW | MDD | TE | 회전율/년 | 비용 차감 | "
        "손익분기 비용배수(vs CW) | 2025 이전 vs CW | 2025 이후 vs CW | 반도체 제외 vs CW |\n|" + "---|" * 15)


def main(path):
    r = json.loads(open(path).read())
    w = r["withSemis"]
    ex = r["exSemis"]["studyA"]
    print(f"# kr-investable-alpha-construction-v1 — 표\n\n증거 등급: `{r['evidenceClass']}`. 평가 전략 수(경계·비용 스트레스 제외): {r['strategiesEvaluated']}.\n")
    print(f"주 기간: {w['window'][0]} ~ {w['window'][1]} (결정일 기준, 다음 세션 종가 체결). 단위: 연율 %p, 회전율은 편도 연 배수.\n")
    print("## 실증 A\n")
    print(HEAD)
    for name, v in w["studyA"].items():
        if "_PHASE" in name:
            continue
        print(row(name, v, ex))
    print("\n### A3 투자 폭 선택 기록\n")
    for c in r["choices"]:
        print(f"- {json.dumps(c, ensure_ascii=False)}")
    print("\n### 리밸런싱 위상 민감도 (vs KODEX, 종가 경계)\n")
    for name, v in w["studyA"].items():
        if "phaseSensitivityExcessCagr" in v:
            print(f"- {name}: " + ", ".join(pp(x) for x in v["phaseSensitivityExcessCagr"]))
    print("\n## 실증 B (공통 투자 폭 20%)\n")
    print(HEAD)
    exb = r["exSemis"].get("studyB", {})
    for name, v in r["studyB"].items():
        print(row(name, v, exb))
    print("\n## 실증 C (보유기간·갱신 분리)\n")
    print("| 전략 | CAGR | vs KODEX | vs 모집단 CW | IR vs CW | MDD | 회전율/년 | 비용 차감 |\n|---|---|---|---|---|---|---|---|")
    for name, v in r["studyC"].items():
        a = v[L]
        print(f"| {name} | {pp(a['cagr'])} | {pp(a['excessCagr'])} | {pp(a.get('excessCagrVsRef'))} | {num(a.get('irVsRef'))} | {pp(a['mdd'], 0)} | "
              f"{num(a.get('annualTurnover'))} | {pp(a['grossCagr'] - a['cagr'] if a.get('grossCagr') is not None else None)} |")
    print("\n## 시장 국면별 (vs KODEX, 연율 %p / 승률)\n")
    keys = [k for k in w["studyA"] if k.startswith(("A1", "A3")) and "PHASE" not in k] + list(r["studyB"])
    allr = {**w["studyA"], **r["studyB"]}
    print("| 전략 | 사후 UP | 사후 DOWN | 사후 RECOVERY | 실시간 SMA10 위 | 실시간 SMA10 아래 |\n|---|---|---|---|---|---|")
    for k in keys:
        e, t = allr[k].get("expostPhase", {}), allr[k].get("realtimeState", {})

        def c(d, s):
            x = d.get(s)
            return "n/a" if not x else f"{x['annExcessPct']:+.1f} / {x['beatRate']:.2f} ({x['months']})"
        print(f"| {k} | {c(e, 'UP')} | {c(e, 'DOWN')} | {c(e, 'RECOVERY')} | {c(t, 'RT_ABOVE_SMA10')} | {c(t, 'RT_BELOW_SMA10')} |")
    print("\n## 롤링 초과수익 (vs KODEX, 종가 경계)\n")
    print("| 전략 | 6m 승률 | 12m 승률 | 12m 평균 승 | 12m 평균 패 | 최악 12m | 최장 상대 수중(년) | Sharpe | Sortino |\n|---|---|---|---|---|---|---|---|---|")
    for k in keys:
        a = allr[k][L]
        r6, r12 = a["rolling6m"], a["rolling12m"]
        print(f"| {k} | {num(r6['beatRate'])} | {num(r12['beatRate'])} | {pp(r12['meanWin'])} | {pp(r12['meanLoss'])} | {pp(r12['worst'])} | "
              f"{num(a['longestRelUnderwaterYears'], 1)} | {num(a['sharpe'])} | {num(a['sortino'])} |")
    print("\n## 업종 노출 (선택 투자 폭 EW − 모집단 CW, 평균 비중)\n")
    for s, d in r["industryExposure"].items():
        print(f"- {s}: " + ", ".join(f"{k} {v:+.2f}" for k, v in d.items()))
    m = r["momentumWindow"]
    print(f"\n## 가격 신호 장기 창 ({m['window'][0]} ~)\n")
    print(HEAD)
    for name, v in m["results"].items():
        print(row(name, v))


if __name__ == "__main__":
    main(sys.argv[1])
