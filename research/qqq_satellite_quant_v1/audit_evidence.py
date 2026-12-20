"""Read frozen Claude exports, compare keys and reconcile its own rule books.

No Claude strategy is run. Issuer-only overlaps are diagnostic counts and are
never used to attach outside actions to the local book.
"""

import hashlib
import json
import subprocess
from io import BytesIO

import numpy as np
import pandas as pd

from merge import D, J, K, check, csv

REV = "3361f36f39cd81b37b7290b0234bf06ffc34e36c"
ROOT = "research/qqq_satellite_evidence_v1"
HASHES = {}


def blob(filename):
    value = subprocess.check_output(["git", "-C", str(D), "show", f"{REV}:{ROOT}/{filename}"])
    HASHES[filename] = hashlib.sha256(value).hexdigest()
    return value


def table(name):
    return pd.read_csv(BytesIO(blob("results/" + name + ".csv")), dtype=str, keep_default_na=False)


def overlap(a, b, cols):
    return len(a[cols].drop_duplicates().merge(b[cols].drop_duplicates(), on=cols, validate="one_to_one"))


def reconcile(d):
    # Only self-contained machine decisions, never the case/control reviews.
    y = table("outcomes")
    ref = table("tables/verdicts")
    keys = ["origin_date", "baseline_rule", "slot_id", "issuer_id", "security_id", "universe_version"]
    assert not y.duplicated(keys).any() and len(y) == 630
    out = []
    for task in ["entry", "hold"]:
        z = d[(d.task == task) & d.arm.isin(["X0", "X1", "X3m"])].copy()
        assert len(z) == 1890 and z.judgment_type.eq("RULE").all()
        assert z.abstain.eq("0").all() and z.baseline_action.eq("KEEP" if task == "entry" else "HOLD").all()
        assert z[z.arm == "X0"].evidence_action.eq(z[z.arm == "X0"].baseline_action).all()
        cols = keys + ["decision_date"]
        a = z.pivot(index=cols, columns="arm", values="evidence_action").reset_index()
        assert len(a) == 630 and not a.isna().any().any()
        assert a.groupby(["origin_date", "baseline_rule"]).size().eq(5).all()
        # Unresolved IDs cannot be joined. The sole such slot has identical
        # actions in all compared arms, hence zero difference by construction.
        known = a.issuer_id.str.fullmatch("[0-9]{10}")
        assert (a.loc[~known, ["X0", "X1", "X3m"]].nunique(axis=1) == 1).all()
        a["delta"] = 0.0
        q = y.copy()
        q["decision_date"] = q.origin_date if task == "entry" else q.reeval_date
        m = a[known].assign(row=a.index[known]).merge(q[q.issuer_id != "NO_CIK"], on=cols, validate="one_to_one")
        assert len(m) == known.sum()
        f = (1 - 0.0008) ** 2
        if task == "entry":
            gap = 0.04 * f * (m.R_Q12.astype(float) - m.R_12.astype(float))
        else:
            gap = 0.04 * f * (1 + m.R_h1.astype(float)) * (f * (1 + m.R_Qh2.astype(float)) - (1 + m.R_h2.astype(float)))
        assert np.isfinite(gap).all()
        a.loc[m.row, "delta"] = gap.to_numpy()
        for arm in ["X1", "X3m"]:
            for rule, g in a.groupby("baseline_rule"):
                diff = g[arm] != g.X0
                v = (g.delta * diff).groupby(g.origin_date).sum()
                assert len(v) == 42 and len(g) == 210
                label = ("X3" if arm == "X3m" else arm) + "-" + task + "-" + rule
                refrow = ref.loc[ref.test == label].iloc[0]
                assert int(refrow.changed) == diff.sum() and np.isclose(
                    v.mean() * 100, float(refrow.meanPerOriginPp), atol=1e-10, rtol=0
                )
                out.append(
                    dict(
                        scope="CLAUDE_PILOT_ONLY",
                        arm=arm,
                        task=task,
                        baseline_rule=rule,
                        origins=len(v),
                        slots=len(g),
                        changed=int(diff.sum()),
                        vs_X0_pp=v.mean() * 100,
                        published_verdict=refrow.verdict,
                    )
                )
    return pd.DataFrame(out)


def main():
    lock = blob("LOCK-ko.md").decode()
    assert HASHES["LOCK-ko.md"] == blob("LOCK-SHA256").decode().splitlines()[-1].split()[1]
    for name in ["decisions_rule", "decisions_judgment", "contamination_audit", "candidates"]:
        filename = f"results/{name}.csv"
        blob(filename)
        assert HASHES[filename][:8] in lock
    external = table("candidates")
    slots = table("candidate_slots")
    dec = table("decisions")
    c = csv(D / "candidates.csv")
    s = csv(D / "slots.csv")
    assert not external.duplicated(K).any() and not dec.duplicated(J).any()
    good = external.issuer_id.str.fullmatch("[0-9]{10}")
    ids = ["decision_date", "issuer_id"]
    cap = c[(pd.to_numeric(c.cap_rank, errors="coerce") <= 50) & c.decision_date.isin(external.decision_date)]
    ext = external[good]
    matched = cap.merge(ext, on=ids, validate="one_to_one")
    strict = overlap(c, ext, K)
    strict_slots = overlap(s, dec[dec.issuer_id != "NO_CIK"], J)
    check(strict == strict_slots == 0, "unexpected version or key change")
    counts = dict(
        claude_revision=REV,
        hashes=HASHES,
        local_version=c.universe_version.unique().tolist(),
        external_version=external.universe_version.unique().tolist(),
        local_candidates=len(c),
        external_candidates=len(external),
        external_NO_CIK=int((~good).sum()),
        local_slots=len(s),
        external_candidate_slots=len(slots),
        external_decisions=len(dec),
        external_decision_NO_CIK=int(dec.issuer_id.eq("NO_CIK").sum()),
        exact_candidate_keys=strict,
        exact_decision_keys=strict_slots,
        common_dates=cap.decision_date.nunique(),
        local_top50_common_dates=len(cap),
        issuer_date_overlap_only=len(matched),
        same_rank=int((matched.cap_rank_x == matched.cap_rank_y).sum()),
        same_state_month=int((matched.state_month_x == matched.state_month_y).sum()),
        diagnostic_slot_overlap={},
        integrated_effect=None,
    )
    for r in "ICP":
        e = dec[(dec.arm == "X0") & (dec.task == "entry") & (dec.baseline_rule == r)]
        a = s[(s.arm == "X0") & (s.task == "entry") & (s.baseline_rule == r) & s.origin_date.isin(e.origin_date)]
        e = e[e.issuer_id != "NO_CIK"].copy()
        a = a.assign(position=a.slot_id)
        e = e.assign(position=e.slot_id.str[1:])
        counts["diagnostic_slot_overlap"][r] = dict(
            local=len(a),
            resolved_external=len(e),
            issuer_date_only=overlap(a, e, ids),
            same_position=overlap(a, e, ids + ["position"]),
        )
    h = dec[dec.judgment_type == "SINGLE_SESSION_CONTAMINATED"]
    counts["qualitative_review"] = {"packets": h.packet_id.nunique(), "rows": len(h), "portfolio_effect": None}
    results = reconcile(dec)
    (D / "evidence_alignment.json").write_text(json.dumps(counts, indent=2) + "\n")
    results.to_csv(D / "evidence_pilot_check.csv", index=False, float_format="%.10f")
    print("Cross-study join unavailable. Claude-only rule reconciliation passed.")


if __name__ == "__main__":
    main()
