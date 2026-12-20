import numpy as np
import pandas as pd
from merge import D, K, csv, merge, schema, validate
from hashlib import sha256

c = csv(D / "candidates.csv")
s = csv(D / "slots.csv")
y = csv(D / "returns.csv")
a = validate(c, s)
assert len(c) == len(y) == len(c.merge(y, on=K, validate="one_to_one"))
assert (
    sha256((D / "LOCK-ko.md").read_bytes()).hexdigest()
    == (D / "LOCK.sha256").read_text().split()[0]
)
# Synthetic issuer, four arms, two independent tasks
b = a[
    (a.origin_date == "2018-03-29") & (a.slot_id == "1") & (a.baseline_rule == "I")
].copy()
b["issuer_id"] = "0000000001"
b["security_id"] = "SIM-1"
b["universe_version"] = "SYNTHETIC"
u = b.drop_duplicates(K)[K + ["available_at"]].copy()
for z in schema["fields"]:
    if z not in u:
        u[z] = ""
u["candidate_role"] = "incumbent"
u["ticker"] = "SIM"
u = u[schema["fields"]]
v = b[list(s)].copy()
l = v.copy()
l["packet_id"] = "SYN"
l["evidence_cutoff"] = b.available_at
l["reason_code"] = "SIM"
l["source_ids"] = "SIM"
l["model_version"] = "SIM"
l["prompt_hash"] = "f" * 64
l["abstain"] = (l.arm == "X3").astype(int).astype(str)
l["evidence_action"] = np.where(
    l.arm == "X1", np.where(l.task == "entry", "VETO", "EXIT_TO_QQQ"), l.baseline_action
)
z = u[K].copy()
z["net12"] = 0.20
z["QQQ12"] = 0.10
z["hold_to_qqq"] = 0.15
out, n = merge(u, v, l, z)
assert n == 0 and np.allclose(
    sorted(out.slot_increment.round(8)), [-0.004, -0.002] + [0] * 6
)
assert merge(u, v, l.iloc[:1], z)[1] == 7
for f, x in [
    ("abstain", "1"),
    ("evidence_cutoff", "2031-01-01T00:00:00Z"),
    ("issuer_id", "bad"),
]:
    bad = l.copy()
    bad.loc[bad.arm == "X1", f] = x
    try:
        merge(u, v, bad, z)
    except ValueError:
        pass
    else:
        raise AssertionError(f)
for bad in [l.iloc[:0], pd.concat([l, l]), l.assign(future=1)]:
    try:
        merge(u, v, bad, z)
    except ValueError:
        pass
    else:
        raise AssertionError("validation")
for label, t in [("candidates", u), ("slots", v), ("decisions", l), ("outcomes", z)]:
    t.to_csv(D / ("synthetic_" + label + ".csv"), index=False)
w = pd.read_csv(D / "wealth.csv").set_index("book")
logs = pd.read_csv(D / "ledger.csv")
assert np.allclose(logs.groupby("book").deposit.sum(), w.paid_in.sort_index())
assert np.allclose(logs.groupby("book").liquidation.sum(), w.final.sort_index())
assert (logs["mark"] > 0).all() and (logs.basis >= -1e-5).all()
assert (logs[(logs.cgt > 0) & logs.liquidation.isna()].date.str[5:7] == "05").all()
assert (
    logs[logs.book.str.startswith("QQQ/") & logs.liquidation.isna()].sales_usd.max()
    == 0
)
bridge = pd.read_csv(D / "rank_bridge.csv")
assert len(bridge) == 100 and np.allclose(bridge.implied_shares.dropna(), 89932185000)
assert (bridge.nav_rmse_bp < 0.01).all() and (bridge.next_rmse_bp > 0.5).all()
assert pd.read_csv(D / "long_434.csv")["diff"].abs().max() < 100
assert pd.read_csv(D / "paths.csv").missing.sum() == 0
assert pd.read_csv(D / "tests.csv").shape[0] == 14
print(
    "PASS",
    len(c),
    "candidates",
    len(s),
    "slots",
    len(w),
    "books",
    len(logs),
    "months. No unmatched keys.",
)
