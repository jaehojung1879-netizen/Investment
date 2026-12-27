"""Quarterly targets only. No account, trade or production data."""

from .sources import CAP, paper, period, require, symbol, issuer, utc, re


RULE = "cap70-e30-ops-v1"  # 70/30 as designed, with CAP instead of the back-test's cap source


def quarter(m):
    return f"{m // 100}Q{m % 100 // 3}"


def targets(cap, receipt):
    e = {x["issuer"]: t for t in receipt["holdings"]["top5"] for x in [receipt["evidence"][t]]}
    require(len(cap) == len(e) == 5, "DUPLICATE_ISSUER")
    # The two lists spell share classes differently (BRK-B, BRK.B). Different classes stay refused.
    require(all(cap[k] == e[k].replace(".", "-") for k in cap.keys() & e.keys()), "CLASS_AMBIGUOUS")
    out = []
    for k, t in {**cap, **{k: t for k, t in e.items() if k not in cap}}.items():
        x = receipt["evidence"][e[k]] if k in e else {}
        a, b = 1400 * int(k in cap), 600 * int(k in e)
        out.append(
            dict(
                issuerId=issuer(k),
                securityId=f"US-{k[3:]}-{symbol(t)}",
                label=t,
                capRank=list(cap).index(k) + 1 if a else None,
                eRank=list(e).index(k) + 1 if b else None,
                capBps=a,
                eBps=b,
                targetBps=a + b,
                signals=x.get("signals"),
                score=x.get("score"),
                filingDate=max(filter(None, [x.get("annualFiled"), x.get("quarterFiled")]), default=None),
                reason="BOTH" if a and b else "CAP" if a else "E",
                sourceRefs=(["CAP"] if a else []) + (["E"] if b else []),
            )
        )
    return out


def changes(before, after):
    def weights(rows):
        return {p["issuerId"]: p["targetBps"] for p in rows}

    old, new = weights(before), weights(after)
    out = []
    for k in sorted(old.keys() | new.keys()):
        a, b = old.get(k, 0), new.get(k, 0)
        action = "ADD" if not a else "REMOVE" if not b else "INCREASE" if b > a else "DECREASE" if a > b else "KEEP"
        out.append(dict(issuerId=k, beforeBps=a, afterBps=b, deltaBps=b - a, action=action, reason="QUARTERLY_TARGET"))
    return out


def build(m, now, state, history, warning=None, positions=None, refs=None, asof=None):
    day, cut, entry = period(m)
    recorded = state == "RECORDED"
    prev = history[-1] if history and history[-1]["quarter"] == quarter(paper._add(m, -3)) else None
    warnings = [warning] if warning else []
    if recorded and not prev:
        warnings.append("PREVIOUS_MISSING" if history else "FIRST_RECORD")
    data = dict(
        schema="quarterly-paper-v1",
        mode="PAPER",
        state=state,
        quarter=quarter(m),
        asOf=day if recorded else asof,
        cutoffAt=cut if recorded else None,
        generatedAt=paper.stamp(now),
        publishedAt=None,
        executionSession=entry if recorded else None,
        nextReview=period(paper._add(m, 3))[0] if recorded or state == "MISSED" else day,
        previousQuarter=prev["quarter"] if prev else None,
        ruleVersion=RULE,
        capUniverse=CAP if positions else None,
        basis="REPLICA",
        approximate=True,
        sourceRefs=refs or [],
        warnings=warnings,
        positions=positions or [],
        changes=changes(prev["positions"], positions) if recorded and prev else [],
    )
    validate(data, history)
    return data


def validate(p, history):
    require(
        p["schema"] == "quarterly-paper-v1"
        and p["mode"] == "PAPER"
        and p["basis"] == "REPLICA"
        and p["ruleVersion"] == RULE
        and p["approximate"] is True,
        "MODEL",
    )
    q = p["quarter"]
    require(re.fullmatch(r"20\d\dQ[1-4]", q), "QUARTER")
    m = int(q[:4]) * 100 + int(q[-1]) * 3
    prev = history[-1] if history and history[-1]["quarter"] == quarter(paper._add(m, -3)) else None
    require(p["previousQuarter"] == (prev["quarter"] if prev else None), "PREVIOUS")
    rows = p["positions"]
    if p["state"] != "RECORDED":
        require(
            p["state"] in ("WAITING", "PREVIEW", "BLOCKED", "STALE", "MISSED") and not rows and not p["changes"],
            "UNCONFIRMED",
        )
        return
    require(not history or q > history[-1]["quarter"], "CONFLICT")
    a, b = paper.window(m)
    require(
        a <= utc(p["generatedAt"]) < b
        and (p["asOf"], p["cutoffAt"], p["executionSession"]) == period(m)
        and p["capUniverse"] == CAP,
        "PERIOD",
    )
    require(
        [r["id"] for r in p["sourceRefs"]] == ["CAP", "E"]
        and all(re.fullmatch("[a-f0-9]{64}", r["sha256"]) and r["asOf"] == p["asOf"] for r in p["sourceRefs"]),
        "REF",
    )
    require(
        5 <= len(rows) <= 10
        and len({issuer(x["issuerId"]) for x in rows}) == len({symbol(x["label"]) for x in rows}) == len(rows),
        "IDENTITY",
    )
    for side, bps in (("cap", 1400), ("e", 600)):
        ranks = []
        for x in rows:
            rank = x[side + "Rank"]
            if rank is not None:
                require(type(rank) is int, "RANK")
                ranks.append(rank)
            require(x[side + "Bps"] == (bps if rank else 0), "SLEEVE")
        require(sorted(ranks) == [1, 2, 3, 4, 5], "RANKS")
    for x in rows:
        require(
            x["securityId"] == "US-" + x["issuerId"][3:] + "-" + x["label"]
            and x["targetBps"] == x["capBps"] + x["eBps"] > 0,
            "POSITION",
        )
        refs = (["CAP"] if x["capRank"] else []) + (["E"] if x["eRank"] else [])
        require(x["sourceRefs"] == refs and x["reason"] == ("BOTH" if len(refs) == 2 else refs[0]), "CONTRIBUTION")
        if x["eRank"]:
            require(x["score"] is not None, "E_SCORE")
            require(8 <= x["signals"] <= 13 and x["filingDate"] < p["asOf"], "E_DATA")
        else:
            require(x["signals"] is x["score"] is x["filingDate"] is None, "E_DATA")
    require(
        sum(x["targetBps"] for x in rows) == 10000
        and p["changes"] == (changes(prev["positions"], rows) if prev else []),
        "TARGETS",
    )
