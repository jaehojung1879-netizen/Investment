"""Print compact tables from the Track A JSON (no new statistic)."""
import json
import sys

d = json.load(open(sys.argv[1]))
which = sys.argv[2] if len(sys.argv) > 2 else "primary"


def f(c, k="annExcessPct"):
    return "  n/a" if not c or c.get("months", 0) == 0 else f"{c[k]:+6.1f}"


for m in ("US", "KR"):
    print(f"== {m}  ({which})  ann. log excess %/yr by regime; [episode beat %]")
    hdr = ["STRONG_UP", "MODERATE_UP", "SIDEWAYS", "CORRECTION", "GRINDING_BEAR", "CRASH", "EARLY_REBOUND", "RECOVERY"]
    print(f"{'leg':22s} {'full':>6s} " + " ".join(f"{h[:8]:>14s}" for h in hdr) + "  top3  exBB")
    legs = {**d[m]["legsLongOnly"], **d[m].get("longShort", {})}
    for name, r in legs.items():
        ex = r["expost"] if which == "primary" else r["expostRolling36"]
        cells = " ".join(f"{f(ex[h])}[{ex[h].get('episodeBeatRatePct', 0):3.0f}]{ex[h].get('episodes', 0):>2d}".rjust(14) for h in hdr)
        print(f"{name:22s} {r['annExcessPct']:+6.1f} {cells}  {r['top3RunShare']}  {r['annExcessExBigBearCyclesPct']:+.1f}")
