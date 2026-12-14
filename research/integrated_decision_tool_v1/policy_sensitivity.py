"""How much the allocation hypotheses decide the book (one axis at a time, every variant reported, none selected).

Each variant changes ONE policy-v2 number and rebuilds the KR 1억 and US $30k targets from the same theses and
prices. The output answers "does the decision depend on this assumption?", not "which assumption is best": no
return is read and nothing is ranked.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("allocate_for_sensitivity", HERE / "allocate.py")
AL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(AL)

AXES = {
    "etfReference": [("agentAnalysis", None), ("fixed5", 0.05), ("fixed7", 0.07), ("fixed9", 0.09)],
    "evidenceMargin": [("0pp", 0.0), ("2pp", 0.02)],
    "activeNameMax": [("3%", 0.03), ("5%", 0.05), ("8%", 0.08)],
    "conditionalSizing": [("0", 0.0), ("0.5", 0.5), ("1.0", 1.0)],
    "activeBudget": [("10%", 0.10), ("20%", 0.20), ("30%", 0.30)],
}
CAPITAL = {"KR": 100_000_000, "US": 30_000}


def apply(alloc: dict, axis: str, value) -> dict:
    a = copy.deepcopy(alloc)
    if axis == "etfReference":
        if value is not None:
            a["etfReference"] = {"source": "FIXED", "fallback": {"KR": value, "US": value}, "forceFixed": True}
    elif axis == "conditionalSizing":
        a["sizing"]["CONDITIONAL_FUTURE_EVENTS_ONLY"] = value
    else:
        a[axis] = value
    return a


def summarise(tg: dict) -> dict:
    return {"direct": {t: round(w, 4) for t, w in sorted(tg["direct"].items())},
            "directTotal": round(sum(tg["direct"].values()), 4), "coreWeight": round(tg["coreWeight"], 4),
            "strategyWeight": tg["strategyWeight"]}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(HERE / "manifest-20261209.json"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    ctx = AL.context(Path(a.manifest).resolve())
    base_alloc = ctx["alloc"]
    out = {"rule": __doc__.strip(), "asOf": ctx["asOf"], "capital": CAPITAL, "axes": {}}
    for axis, values in AXES.items():
        out["axes"][axis] = {}
        for label, v in values:
            c = dict(ctx, alloc=apply(base_alloc, axis, v))
            out["axes"][axis][label] = {r: summarise(AL.build_targets(r, CAPITAL[r], c, {})) for r in CAPITAL}
    base = {r: set(AL.build_targets(r, CAPITAL[r], ctx, {})["direct"]) for r in CAPITAL}
    out["decisionDependence"] = {
        axis: {r: sorted({t for v in res.values() for t in v[r]["direct"]} ^ base[r]
                         | {t for v in res.values() for t in base[r] - set(v[r]["direct"])})
               for r in CAPITAL} for axis, res in out["axes"].items()}
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
