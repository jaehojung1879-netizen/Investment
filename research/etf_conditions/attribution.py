"""Derived diagnostics only. No holdings or portfolio paths rebuilt."""

import sys
from pathlib import Path
import pandas as pd
import numpy as np


def construction(root):
    old = root / "us_431_history_v1/result"
    new = root / "us_index_attribution_v1/results"
    s = pd.read_csv(new / "signals.csv").query("fund=='IVV'").set_index("rule").net
    s["eligible"] = pd.read_csv(new / "sensitivity.csv").query("fund=='IVV' and rule=='cap0'").iloc[0].eligible_all
    t = pd.read_csv(old / "tests.csv").query("book=='I' and scope=='history'")
    rows = []
    for l, r in [("cap0", "eligible"), ("cap1", "cap0"), ("score1", "cap1"), ("score1", "limit1")]:
        a = t[(t.left == l) & (t.right == r)].iloc[0]
        rows.append(
            [
                l,
                r,
                a.net_log_pa,
                a.lo,
                a.hi,
                s[l],
                s[r],
                np.log(s[l] / s[r]) * 365.25 / (pd.Timestamp("2026-11-30") - pd.Timestamp("2020-03-20")).days,
            ]
        )
    pd.DataFrame(
        rows, columns="left right history_pa history_lo history_hi recent_left recent_right recent_pa_exact".split()
    ).to_csv("results/construction.csv", index=False)


def fragility():
    rel = pd.read_csv("results/relative.csv")
    state = pd.read_csv("results/states.csv", index_col="decision")
    led = pd.read_csv("results/ledger.csv.gz").query("window=='primary' and funding=='lump'").dropna(subset=["target"])
    rows = []
    tops = []
    for asset in ["QQQ", "SPMO"]:
        z = rel[(rel.pair == asset + "-SPY") & rel.continuous].set_index("decision")
        x = z.loc["1999-12":]
        for tag, sel in [("primary", x), ("all", z)]:
            v = sel.log_ratio
            for yr in ["none", *sel.entry.str[:4].unique()]:
                a = v[sel.entry.str[:4] != yr]
                rows.append(
                    [
                        asset,
                        tag,
                        yr,
                        len(a),
                        a.sum(),
                        np.expm1(a.sum()),
                        np.expm1(a.sum() - a.nlargest(5).sum()),
                        np.expm1(a.sum() - a.nlargest(10).sum()),
                    ]
                )
        w = led[led.asset == asset].pivot(index="decision", columns="strategy", values="target")
        top = x.nlargest(10, "log_ratio").join(w.filter(regex="_RB$")).join(state[["spy_dd", "spy1", "spy_rv"]])
        tops.append(top)
    pd.concat(tops).to_csv("results/top.csv")
    pd.DataFrame(rows, columns="asset window excluded_year n log_total ratio without5 without10".split()).to_csv(
        "results/fragility.csv", index=False
    )


if __name__ == "__main__":
    construction(Path(sys.argv[1]))
    fragility()
