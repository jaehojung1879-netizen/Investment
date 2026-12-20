"""SAT-01. Local validation only. No network calls."""

from pathlib import Path
import pandas as pd, numpy as np, json, argparse

D = Path(__file__).resolve().parent
schema = json.loads((D / "schema.json").read_text())
K = schema["key"]
J = schema["slot_key"]


def csv(f):
    return pd.read_csv(f, dtype=str, keep_default_na=False)


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def validate(c, s):
    check(
        list(c) == schema["fields"] and list(s) == J + ["baseline_action"],
        "unexpected input fields",
    )
    check(c.issuer_id.str.fullmatch("[0-9]{10}").all(), "CIK string required")
    check(not c.duplicated(K).any() and not s.duplicated(J).any(), "duplicate")
    check(c[K].ne("").all().all() and s[J].ne("").all().all(), "empty key")
    close = pd.to_datetime(c.available_at, utc=True).dt.tz_convert("America/New_York")
    check(
        (close.dt.strftime("%Y-%m-%d") == c.decision_date).all()
        and (close.dt.hour <= 16).all(),
        "signal cutoff",
    )
    check(c.candidate_role.isin(["incumbent", "challenger", "control"]).all(), "role")
    a = s.merge(c[K + ["available_at"]], on=K, validate="many_to_one", how="left")
    check(a.available_at.notna().all(), "unmatched candidate")
    check(
        (s.groupby([k for k in J if k != "arm"]).arm.nunique() == 4).all(), "arm count"
    )
    check(
        not s.duplicated(
            ["baseline_rule", "origin_date", "slot_id", "task", "arm"]
        ).any(),
        "slot reuse",
    )
    e = s[s.task == "entry"]
    h = s[s.task == "hold"]
    check((e.decision_date == e.origin_date).all(), "entry date")
    x = h.merge(
        e,
        on=[
            "origin_date",
            "issuer_id",
            "universe_version",
            "arm",
            "baseline_rule",
            "slot_id",
        ],
        validate="one_to_one",
    )
    check(len(x) == len(h), "hold identity")
    check(
        (
            (
                pd.to_datetime(h.decision_date).dt.to_period("Q").astype(int)
                - pd.to_datetime(h.origin_date).dt.to_period("Q").astype(int)
            )
            == 2
        ).all(),
        "hold date",
    )
    return a


def merge(c, s, d, y):
    a = validate(c, s)
    check(
        len(d) > 0 and set(d) == set(J + schema["decisions_extra"]),
        "decision fields or empty",
    )
    check(
        not d.duplicated(J).any() and d[J].ne("").all().all(),
        "duplicate or missing decision key",
    )
    check(d.abstain.isin(["0", "1"]).all(), "abstain flag")
    m = a.merge(
        d,
        on=J,
        how="outer",
        indicator=True,
        suffixes=("", "_sent"),
        validate="one_to_one",
    )
    check(not m._merge.eq("right_only").any(), "unmatched decision")
    v = m[m._merge == "both"].copy()
    check((v.baseline_action == v.baseline_action_sent).all(), "baseline")
    check(
        v[["packet_id", "reason_code", "model_version", "prompt_hash"]]
        .ne("")
        .all()
        .all(),
        "missing evidence metadata",
    )
    check(
        v.evidence_cutoff.str.contains(r"(?:Z|[+-]\d\d:?\d\d)$", regex=True).all(),
        "timezone",
    )
    check(
        (
            pd.to_datetime(v.evidence_cutoff, utc=True, format="mixed")
            <= pd.to_datetime(v.available_at, utc=True)
        ).all(),
        "future evidence",
    )
    check(
        (
            (v.task.eq("entry") & v.evidence_action.isin(["KEEP", "VETO"]))
            | (v.task.eq("hold") & v.evidence_action.isin(["HOLD", "EXIT_TO_QQQ"]))
        ).all(),
        "action",
    )
    check(
        (
            v.loc[(v.abstain == "1") | (v.arm == "X0"), "evidence_action"]
            == v.loc[(v.abstain == "1") | (v.arm == "X0"), "baseline_action"]
        ).all(),
        "abstention or X0",
    )
    check(not y.duplicated(K).any(), "duplicate outcome")
    v["decision_date_at_review"] = v.decision_date
    base = (
        s[s.task == "entry"][J]
        .drop(columns=["task"])
        .rename(
            columns={"security_id": "security_origin", "decision_date": "origin_signal"}
        )
    )
    v = v.merge(
        base,
        on=[
            "issuer_id",
            "universe_version",
            "origin_date",
            "arm",
            "baseline_rule",
            "slot_id",
        ],
        validate="many_to_one",
    )
    v = v.merge(
        y[K + ["net12", "QQQ12", "hold_to_qqq"]].rename(
            columns={"security_id": "security_origin", "decision_date": "origin_signal"}
        ),
        on=["issuer_id", "universe_version", "security_origin", "origin_signal"],
        how="left",
        validate="many_to_one",
        indicator="join",
    )
    check(v["join"].eq("both").all(), "unmatched outcome")
    v["changed"] = v.evidence_action != v.baseline_action
    v["slot_increment"] = (
        0.04
        * (
            pd.to_numeric(
                v.QQQ12.where(v.task == "entry", v.hold_to_qqq), errors="coerce"
            )
            - pd.to_numeric(v.net12, errors="coerce")
        )
        * v.changed.astype(int)
    )
    return v, len(m) - len(v)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("file")
    p.add_argument(
        "--mask-verified",
        action="store_true",
        help="Confirm independent packet masking review",
    )
    a = p.parse_args()
    check(a.mask_verified, "mask review required")
    v, n = merge(
        csv(D / "candidates.csv"),
        csv(D / "slots.csv"),
        csv(a.file),
        csv(D / "returns.csv"),
    )
    v.to_csv(D / "reviewed.csv", index=False)
    v[v.changed].to_csv(D / "changed.csv", index=False)
    print(
        dict(
            reviewed=len(v),
            unreviewed=n,
            abstain=sum(v.abstain == "1"),
            changed=sum(v.changed),
            immature=v.slot_increment.isna().sum(),
        )
    )
    if not n:
        z = v.groupby(
            ["arm", "task", "baseline_rule", "origin_date"]
        ).slot_increment.sum(min_count=5)
        z.to_csv(D / "reviewed_cohorts.csv")


if __name__ == "__main__":
    main()
