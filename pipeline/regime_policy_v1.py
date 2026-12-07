"""regime-policy-v1 — regime-conditional exposure policy: post-break response, re-entry and the de-risked sleeve.

EXPLORATORY_POLICY_COMPARISON_ON_OUTCOME_EXPOSED_HISTORY. Every rule here was designed after the sealed C0/C1 results (KR and US) and the #289
design were read, so every historical number this module can produce is development evidence about a FIXED policy family, never validation,
never a production signal and never `liveValidated`.

Pure: no I/O, no network, no fit, no threshold search. It adds exactly four things to the sealed `kr_market_risk_model` state machine and changes
nothing in it (every layer, window, threshold, lag, multiplier and band is imported, never restated):

* #289's TWO FIXED OVERLAYS, unchanged from the closed design: HARD_EXIT (FAST == 2 -> 0% instead of 40%) and FAST_REENTRY (FAST == 1 and the
  decision-day close is above the maximum of the prior 20 closes -> 100%). FAST == 2 blocks the re-entry override; FAST == 0 is 100% as before; a
  multiplier the base cannot determine is held, exactly as the base holds it. Applied as a 2 x 2 on BOTH bases (C0 primary per #289 blocker B1, C1
  auxiliary), so the exit effect, the re-entry effect and their interaction are each identified against a base that differs in ONE thing.
* A MULTI-ASSET REPLAY. The de-risked share (1 - market target) goes to cash at an eligible rate, cash at zero (sensitivity only) or ONE pre-fixed
  defensive ETF, on the same clock and the same re-entry. With one asset and zero cash it is `kr_market_risk_model.replay_path` exactly (tested).
* A SATELLITE AXIS KEPT SEPARATE. A fixed core/satellite mix against a state-conditional mix at full equity exposure: style allocation inside the
  market, never confused with a change of market exposure.
* FROZEN METRICS AND A FROZEN CLASSIFICATION. Bands are the sealed market model's (0.50 pp, 90% / 110% of |MDD|). A result is NOT_TESTED,
  NOT_SUPPORTED, RISK_ONLY_TRADEOFF or INVESTABLE_CANDIDATE; the last is still exploratory and needs prospective receipts.
"""
from __future__ import annotations

import hashlib
import json
import math

import numpy as np
import pandas as pd

from . import kr_market_risk_anatomy as M
from . import kr_market_risk_model as K

STUDY = "regime-policy-v1"
SCIENTIFIC_STATUS = "EXPLORATORY_POLICY_COMPARISON_ON_OUTCOME_EXPOSED_HISTORY"
EVIDENCE_STATEMENT = ("Designed after the sealed C0/C1 results and the #289 design were read; every historical number is development evidence about a "
                      "fixed policy family, never validation, never a production signal, never liveValidated.")

# ---- the two fixed overlays (#289, unchanged; no other value is admissible) --------------------------------------------------------------
BREAKOUT_LOOKBACK = 20          # prior closes, excluding the decision day
HARD_EXIT_TARGET = 0.0
BASES = ("C0", "C1")            # C0 primary (#289 B1), C1 auxiliary
OVERLAYS = {"BASE": (False, False), "HARD_EXIT": (True, False), "FAST_REENTRY": (False, True), "COMBINED": (True, True)}
EXPOSURE_ARMS = tuple(f"{b}_{o}" for b in BASES for o in OVERLAYS)
PASSIVE = "PASSIVE"

# ---- sleeves and satellite ---------------------------------------------------------------------------------------------------------------
SLEEVE_CASH = "CASH_ELIGIBLE"
SLEEVE_ZERO = "CASH_ZERO_SENSITIVITY"
SATELLITE_WEIGHT = 0.20         # one pre-fixed design constant, never swept
SATELLITE_MODES = ("FIXED_MIX", "CONDITIONAL_MIX")

# ---- metrics -------------------------------------------------------------------------------------------------------------------------------
ROLLING_YEARS = (1, 3, 5)
RETURN_BAND = K.RETURN_BAND
MEANINGFUL_DRAWDOWN = K.MEANINGFUL_DRAWDOWN_IMPROVEMENT
NON_INFERIOR_DRAWDOWN = K.NON_INFERIORITY_DRAWDOWN_BAND
CLASSES = ("NOT_TESTED", "NOT_SUPPORTED", "RISK_ONLY_TRADEOFF", "INVESTABLE_CANDIDATE")
FORBIDDEN_OUTPUT_KEY_FRAGMENTS = K.FORBIDDEN_OUTPUT_KEY_FRAGMENTS


# =======================================================================================================================================
# Targets
# =======================================================================================================================================
def breakout(close):
    """True on a session whose close exceeds the max of the prior 20 closes (that session excluded); NaN while fewer than 20 prior closes exist."""
    c = pd.Series(close, dtype=float)
    prior = c.shift(1).rolling(BREAKOUT_LOOKBACK, min_periods=BREAKOUT_LOOKBACK).max()
    out = (c > prior).astype(float)
    return out.where(prior.notna() & c.notna())


def overlay_rule(base, hard_exit, fast_reentry, slow, transition, fast, is_breakout):
    """The frozen arm mapping. Returns the market target or None (undefined -> the caller holds, as the base does)."""
    m = K.multiplier(base, slow, transition, fast)
    if fast is None:
        return m
    if fast == 2:
        return HARD_EXIT_TARGET if hard_exit else m
    if fast == 1 and fast_reentry and is_breakout is not None and bool(is_breakout) and m is not None:
        return K.FULL
    return m


def arm_targets(states, close, schedule, arm):
    """Market targets on each decision date for one exposure arm. Undefined holds the previous target; undefined at the first date is refused."""
    if arm == PASSIVE:
        return pd.DataFrame({"decisionDate": schedule["decisionDate"], "target": K.FULL, "heldForMissingState": False})
    base, overlay = arm.split("_", 1)
    hard_exit, fast_reentry = OVERLAYS[overlay]
    flag = breakout(close)
    rows, previous = [], None
    for d in schedule["decisionDate"]:
        row = states.loc[d]
        b = flag.get(d, np.nan)
        m = overlay_rule(base, hard_exit, fast_reentry, K._cell(row["slow"]), K._cell(row["transition"]), K._cell(row["fast"]),
                         None if not math.isfinite(b) else bool(b))
        held = m is None
        if held:
            if previous is None:
                raise ValueError("STATE_UNAVAILABLE_AT_FIRST_DECISION: " + arm)
            m = previous
        rows.append({"decisionDate": d, "target": m, "heldForMissingState": held})
        previous = m
    return pd.DataFrame(rows)


def sleeve_weights(market_targets, market, sleeve):
    """Target weight vectors: market share m, the rest in `sleeve` (a defensive asset id) or in cash (SLEEVE_CASH / SLEEVE_ZERO)."""
    out = []
    for m in market_targets:
        w = {market: float(m)}
        if sleeve not in (SLEEVE_CASH, SLEEVE_ZERO) and m < 1.0:
            w[sleeve] = 1.0 - float(m)
        out.append(w)
    return out


def satellite_weights(states, schedule, market, satellite, mode):
    """FIXED_MIX: 80/20 always. CONDITIONAL_MIX: 80/20 only on a decision date whose FAST count is 0, otherwise 100% core (a missing FAST holds the
    previous mix). Equity exposure is 1.0 in both: style allocation, never market exposure."""
    out, previous = [], None
    for d in schedule["decisionDate"]:
        f = K._cell(states.loc[d, "fast"])
        if mode == "FIXED_MIX" or f == 0:
            w = {market: 1.0 - SATELLITE_WEIGHT, satellite: SATELLITE_WEIGHT}
        elif f is None:
            if previous is None:
                raise ValueError("STATE_UNAVAILABLE_AT_FIRST_DECISION: SATELLITE")
            w = previous
        else:
            w = {market: 1.0}
        out.append(w)
        previous = w
    return out


# =======================================================================================================================================
# Multi-asset replay (exact post-cost targeting; drift between trades; optional investor taxes)
# =======================================================================================================================================
def _solve_post_cost(holdings, cash, target, costs, stress):
    """Post-cost NAV N' with N' = N - sum_i c_i |T_i N' - H_i| (c_i = buy or sell cost by the trade's sign). Fixed point; the map is a contraction
    because costs are far below one. With one asset it is `kr_market_risk_model.trade_to_target` exactly."""
    nav = sum(holdings.values()) + cash
    n = nav
    for _ in range(200):
        cost = 0.0
        for a in set(holdings) | set(target):
            delta = target.get(a, 0.0) * n - holdings.get(a, 0.0)
            buy, sell = costs[a]
            cost += (buy if delta > 0 else sell) * stress * abs(delta)
        new = nav - cost
        if abs(new - n) < 1e-15:
            break
        n = new
    return n


def replay(returns, cash_returns, schedule, weights, costs, market, stress=1.0, rebalance_every_execution=False, tax=None, income=None):
    """`returns`: daily total returns per asset (DataFrame, first row ignored). `weights`: one target dict per execution date (cash = 1 - sum).
    Starts at NAV 1 on the first execution close holding the first target (the initial build is not charged). Trades only when the target changes
    (or on every execution when `rebalance_every_execution`). `tax` = {"gains", "income", "cash"} rates: income tax is withheld from the income part
    of the asset return (`income`, same shape) and from cash interest when earned; realized gains (average cost) are netted per calendar year and paid
    pro rata at the first session of the next year. The output's `target` column is the market target (the sealed metrics read it)."""
    first = pd.Timestamp(schedule["executionDate"].iloc[0])
    r = returns[returns.index >= first]
    if not np.isfinite(r.iloc[1:].to_numpy()).all():
        raise ValueError("ASSET_RETURN_MISSING_ON_AN_EVALUATION_SESSION")
    rc = pd.Series(cash_returns, dtype=float).reindex(r.index).fillna(0.0) if cash_returns is not None else pd.Series(0.0, index=r.index)
    inc = income.reindex(r.index).fillna(0.0) if income is not None else None
    for w in weights:
        if any(v < -1e-12 for v in w.values()) or sum(w.values()) > 1.0 + 1e-12:
            raise ValueError("NO_LEVERAGE_OR_SHORT_WEIGHT")
    executions = dict(zip(pd.DatetimeIndex(schedule["executionDate"]), weights))
    current = dict(weights[0])
    holdings = {a: v for a, v in current.items()}
    cash = 1.0 - sum(current.values())
    basis = dict(holdings)
    realized, year, taxes_paid = 0.0, first.year, 0.0
    rows = [{"date": first, "nav": 1.0, "weightStart": current.get(market, 0.0), "target": current.get(market, 0.0), "notional": 0.0, "cost": 0.0,
             "tax": 0.0, "dailyReturn": np.nan}]
    for day in r.index[1:]:
        nav_before = sum(holdings.values()) + cash
        weight_start = holdings.get(market, 0.0) / nav_before
        day_tax = 0.0
        if tax and day.year != year:
            due = tax["gains"] * max(0.0, realized)
            if due > 0:
                total = sum(holdings.values()) + cash
                scale = 1.0 - due / total
                holdings = {a: v * scale for a, v in holdings.items()}
                basis = {a: v * scale for a, v in basis.items()}
                cash *= scale
                day_tax += due
            realized, year = 0.0, day.year
        for a in holdings:
            gross = holdings[a] * r.at[day, a]
            withheld = tax["income"] * holdings[a] * inc.at[day, a] if (tax and inc is not None and a in inc.columns) else 0.0
            holdings[a] += gross - withheld
            day_tax += withheld
        interest = cash * rc.at[day]
        cash += interest - (tax["cash"] * max(0.0, interest) if tax else 0.0)
        day_tax += tax["cash"] * max(0.0, interest) if tax else 0.0
        notional = cost = 0.0
        pre = sum(holdings.values()) + cash
        target = executions.get(day)
        if target is not None and (target != current or rebalance_every_execution):
            current = dict(target)
            n = _solve_post_cost(holdings, cash, current, costs, stress)
            for a in set(holdings) | set(current):
                old = holdings.get(a, 0.0)
                new = current.get(a, 0.0) * n
                notional += abs(new - old)
                if new < old and old > 0:
                    sold = old - new
                    realized += sold - basis.get(a, 0.0) * sold / old
                    basis[a] = basis.get(a, 0.0) * new / old
                elif new > old:
                    basis[a] = basis.get(a, 0.0) + (new - old)
                holdings[a] = new
            holdings = {a: v for a, v in holdings.items() if v > 0 or a in current}
            cash = n * (1.0 - sum(current.values()))
            cost = pre - n
        nav = sum(holdings.values()) + cash
        rows.append({"date": day, "nav": nav, "weightStart": weight_start, "target": current.get(market, 0.0), "notional": notional / pre,
                     "cost": cost / pre, "tax": day_tax / pre, "dailyReturn": nav / nav_before - 1.0})
        taxes_paid += day_tax
    path = pd.DataFrame(rows).set_index("date")
    unrealized = sum(holdings.values()) - sum(basis.get(a, 0.0) for a in holdings)
    path.attrs["afterTaxLiquidationValue"] = (float(path["nav"].iloc[-1] - (tax["gains"] * max(0.0, realized + unrealized) if tax else 0.0)))
    return path


def static_weight(arm_path, passive_path, kind):
    """Ex-post matched constant market weight (NOT TRADABLE: it uses the arm's whole realized history). EXPOSURE: the arm's mean market weight;
    RISK: arm volatility / passive volatility, capped at 1."""
    if kind == "EXPOSURE":
        return float(arm_path["weightStart"].iloc[1:].mean())
    vol = arm_path["dailyReturn"].std(ddof=1) / passive_path["dailyReturn"].std(ddof=1)
    return float(min(1.0, vol))


def primary_episodes(ref_close):
    """Reference drawdown episodes at least as deep as the sealed primary threshold (the US C1 report's 15% episodes)."""
    return M.episodes_at_least(K.episodes_in_window(ref_close), K.PRIMARY_EPISODE_THRESHOLD)


# =======================================================================================================================================
# Metrics (frozen before any outcome)
# =======================================================================================================================================
def _log_growth(path):
    return float(math.log(path["nav"].iloc[-1] / path["nav"].iloc[0]) / ((len(path) - 1) / K.ANNUALISATION))


def rolling_horizons(path, passive):
    out = {}
    nav, ref = path["nav"].to_numpy(), passive["nav"].reindex(path.index).to_numpy()
    for y in ROLLING_YEARS:
        h = int(K.ANNUALISATION * y)
        if len(nav) <= h:
            out[f"{y}y"] = None
            continue
        a = (nav[h:] / nav[:-h]) ** (1.0 / y) - 1.0
        b = (ref[h:] / ref[:-h]) ** (1.0 / y) - 1.0
        out[f"{y}y"] = {"windows": int(len(a)), "worst": float(a.min()), "p10": float(np.quantile(a, 0.1)), "median": float(np.median(a)),
                        "shareTrailingPassive": float((a < b - 1e-12).mean())}
    return out


def relative_drawdown(path, passive):
    ratio = path["nav"] / passive["nav"].reindex(path.index)
    return K.max_drawdown(ratio)["maxDrawdown"]


def false_exit_forgone(path, passive, forward_worst):
    """Per matured false-alarm activation (sealed definition): passive minus policy return from the activation to the first session the market target
    is back at 1.0 (to the end when it never is). Sum and mean over activations."""
    target, nav, ref = path["target"].to_numpy(), path["nav"].to_numpy(), passive["nav"].reindex(path.index).to_numpy()
    worst = pd.Series(forward_worst, dtype=float).reindex(path.index).to_numpy()
    reduced = target < K.FULL
    onset = np.flatnonzero(reduced & np.concatenate(([True], ~reduced[:-1])))
    gaps = []
    for i in onset:
        if not math.isfinite(worst[i]) or worst[i] <= K.FALSE_ALARM_LOSS_CUT:
            continue
        back = np.flatnonzero(target[i:] >= K.FULL)
        j = i + int(back[0]) if len(back) else len(nav) - 1
        gaps.append((ref[j] / ref[i] - 1.0) - (nav[j] / nav[i] - 1.0))
    return {"falseExits": len(gaps), "forgoneSum": float(sum(gaps)), "forgoneMean": float(np.mean(gaps)) if gaps else None}


def episode_pnl(path, passive, episodes):
    """Per reference episode: policy minus passive return from the peak to the recovery (to the end when censored)."""
    nav, ref = path["nav"].to_numpy(), passive["nav"].reindex(path.index).to_numpy()
    out = []
    for e in episodes:
        p = e["peakPos"]
        end = e["recoveryPos"] if e["recoveryPos"] is not None else len(nav) - 1
        out.append({"peakDate": str(path.index[p].date()), "endDate": str(path.index[end].date()), "censored": e["recoveryPos"] is None,
                    "policyMinusPassive": float((nav[end] / nav[p]) - (ref[end] / ref[p]))})
    return out


def leave_one_episode_out(path, comparator, episodes):
    """Annual log-growth difference (policy - comparator) after removing each episode's sessions (peak..recovery or end) from both daily return
    series. Reports the full-sample difference, each removal and whether every removal keeps the full-sample sign."""
    a, b = np.log1p(path["dailyReturn"].iloc[1:]), np.log1p(comparator["dailyReturn"].reindex(path.index).iloc[1:])
    full = float((a - b).mean() * K.ANNUALISATION)
    rows = []
    for e in episodes:
        end = e["recoveryPos"] if e["recoveryPos"] is not None else len(path) - 1
        keep = np.ones(len(a), dtype=bool)
        keep[max(0, e["peakPos"]):end] = False
        rows.append({"peakDate": str(path.index[e["peakPos"]].date()), "difference": float((a[keep] - b[keep]).mean() * K.ANNUALISATION)})
    stable = all((r["difference"] > 0) == (full > 0) for r in rows) if rows and full != 0 else False
    return {"fullSample": full, "removed": rows, "signStable": stable}


def policy_metrics(path, passive, ref_close, episodes, forward_worst):
    summary = K.path_summary(path, passive)
    cvar = None
    if len(path) > 2:
        month = path["nav"].groupby(path.index.to_period("M")).last()
        r = np.sort((month / month.shift(1).fillna(path["nav"].iloc[0]) - 1.0).to_numpy())
        k = max(1, int(math.ceil(0.05 * len(r))))
        cvar = {"months": int(len(r)), "cvar": float(r[:k].mean()), "worstMonth": float(r[0])}
    capture = K.episode_capture(path, ref_close, episodes)
    rebound = K.rebound_cost(path, ref_close, episodes)
    return {"netAnnualizedReturn": summary["annualizedReturn"], "annualLogGrowth": _log_growth(path), "maxDrawdown": summary["maxDrawdown"],
            "monthlyCvar5": cvar, "relativeMaxDrawdown": relative_drawdown(path, passive), "rolling": rolling_horizons(path, passive),
            "averageMarketWeight": summary["averageEquityWeight"], "reducedSessionShare": summary["reducedSessionShare"],
            "turnover": K.implementation_cost(path), "falseAlarms": K.false_alarm_profile(path, forward_worst),
            "falseExitForgone": false_exit_forgone(path, passive, forward_worst),
            "avoidedLoss": K.summarise_episodes(capture, "avoidedLoss"), "reboundMissedH63": K.summarise_episodes(rebound, "reboundMissedH63"),
            "sessionsUntilFullExposure": K.summarise_episodes(rebound, "sessionsUntilFullExposure"),
            "episodes": [{**c, **{k: v for k, v in b.items() if k != "troughDate"}} for c, b in zip(capture, rebound)],
            "episodePnl": episode_pnl(path, passive, episodes), "taxPaidFractionSum": float(path["tax"].sum()),
            "afterTaxLiquidationValue": path.attrs.get("afterTaxLiquidationValue"), "terminalWealth": float(path["nav"].iloc[-1])}


# =======================================================================================================================================
# Decomposition and classification (frozen; bands inherited from the sealed market model)
# =======================================================================================================================================
def decompose(m):
    """Exit, re-entry and interaction effects on annual log growth and MDD for one base: each against the base that differs in ONE thing."""
    def d(key, a, b):
        return m[a][key] - m[b][key]
    out = {}
    for base in BASES:
        b, h, f, c = (f"{base}_{o}" for o in OVERLAYS)
        out[base] = {key: {"exit": d(key, h, b), "reentry": d(key, f, b), "interaction": m[c][key] - m[h][key] - m[f][key] + m[b][key]}
                     for key in ("annualLogGrowth", "maxDrawdown")}
    return out


def compare(arm, comparator):
    """The sealed bands: non-inferior on return (>= comparator - 0.50 pp/yr) and drawdown (|MDD| <= 110%); meaningful by return (+0.50 pp) or by
    protection (|MDD| <= 90%)."""
    dr = arm["netAnnualizedReturn"] - comparator["netAnnualizedReturn"]
    ratio = abs(arm["maxDrawdown"]) / abs(comparator["maxDrawdown"]) if comparator["maxDrawdown"] else None
    eps = K.BAND_EPSILON
    return {"returnDifference": dr, "drawdownRatio": ratio,
            "returnNonInferior": dr >= -RETURN_BAND - eps, "drawdownNonInferior": ratio is not None and ratio <= 1 + NON_INFERIOR_DRAWDOWN + eps,
            "meaningfulReturn": dr >= RETURN_BAND - eps, "meaningfulProtection": ratio is not None and ratio <= 1 - MEANINGFUL_DRAWDOWN + eps}


def classify(arm, comparator, static=None, cost_stress=None, loeo=None, data_ready=True):
    """NOT_TESTED: inputs not ready. INVESTABLE_CANDIDATE: non-inferior on both axes and meaningful on one versus the comparator, the same versus the
    ex-post static control (incremental beyond a constant exposure), the comparison survives 2x costs, and leave-one-episode-out keeps the sign of
    the annual log-growth difference. RISK_ONLY_TRADEOFF: meaningful protection with a return loss beyond the band. Otherwise NOT_SUPPORTED. A small
    sample is never read as proof of no effect: NOT_SUPPORTED says the frozen bar was not met on this history, nothing more."""
    if not data_ready:
        return {"class": "NOT_TESTED", "reasons": ["INPUT_NOT_READY"]}
    c = compare(arm, comparator)
    if c["returnNonInferior"] and c["drawdownNonInferior"] and (c["meaningfulReturn"] or c["meaningfulProtection"]):
        reasons = []
        if static is not None:
            s = compare(arm, static)
            if not (s["returnNonInferior"] and s["drawdownNonInferior"] and (s["meaningfulReturn"] or s["meaningfulProtection"])):
                reasons.append("NOT_INCREMENTAL_TO_MATCHED_STATIC")
        if cost_stress is not None:
            s2 = compare(*cost_stress)
            if not (s2["returnNonInferior"] and s2["drawdownNonInferior"]):
                reasons.append("FAILS_AT_2X_COSTS")
        if loeo is not None and not loeo["signStable"]:
            reasons.append("ONE_EPISODE_DECIDES_THE_SIGN")
        if not reasons:
            return {"class": "INVESTABLE_CANDIDATE", "comparison": c, "reasons": []}
        return {"class": "NOT_SUPPORTED", "comparison": c, "reasons": reasons}
    if c["meaningfulProtection"] and not c["returnNonInferior"]:
        return {"class": "RISK_ONLY_TRADEOFF", "comparison": c, "reasons": ["RETURN_LOSS_BEYOND_BAND"]}
    return {"class": "NOT_SUPPORTED", "comparison": c, "reasons": ["FROZEN_BAR_NOT_MET"]}


# =======================================================================================================================================
# One market, end to end (pure; the runner supplies validated series)
# =======================================================================================================================================
def run_market(inputs, config):
    """`inputs`: states (layer table on the session grid), signal_close (price index the states read), schedule, returns (daily total returns:
    market, defensive ids, satellite), income (optional), cash_returns (eligible rate), ref_close (market TR level for episodes), forward_worst.
    `config`: market id, defensive ids, satellite id or None, costs {asset: (buy, sell)}, tax scenarios {name: rates}. Every comparison is on the
    window where all of its assets are live; an asset with no data there is NOT_TESTED, never filled."""
    market, schedule, states = config["market"], inputs["schedule"], inputs["states"]
    costs, ret = config["costs"], inputs["returns"]
    episodes = primary_episodes(inputs["ref_close"])
    out = {"study": STUDY, "scientificStatus": SCIENTIFIC_STATUS, "evidenceStatement": EVIDENCE_STATEMENT, "market": market, "arms": {}}

    def run(weights, sched, cash, stress=1.0, rebalance=False, tax=None, cols=None):
        cols = cols or [market]
        return replay(ret[cols], cash, sched, weights, costs, market, stress, rebalance, tax, inputs.get("income"))

    targets = {a: arm_targets(states, inputs["signal_close"], schedule, a)["target"].tolist() for a in (PASSIVE,) + EXPOSURE_ARMS}
    passive = run(sleeve_weights(targets[PASSIVE], market, SLEEVE_CASH), schedule, inputs["cash_returns"])
    paths, metrics = {}, {}
    for a in (PASSIVE,) + EXPOSURE_ARMS:
        w = sleeve_weights(targets[a], market, SLEEVE_CASH)
        paths[a] = run(w, schedule, inputs["cash_returns"])
        metrics[a] = policy_metrics(paths[a], passive, inputs["ref_close"], episodes, inputs["forward_worst"])
        metrics[a]["zeroCash"] = policy_metrics(run(w, schedule, None), passive, inputs["ref_close"], episodes, inputs["forward_worst"])
        metrics[a]["costX2"] = policy_metrics(run(w, schedule, inputs["cash_returns"], 2.0), passive, inputs["ref_close"], episodes, inputs["forward_worst"])
        metrics[a]["afterTax"] = {name: (lambda p: {"terminalWealth": float(p["nav"].iloc[-1]), "afterTaxLiquidationValue": p.attrs["afterTaxLiquidationValue"]})(
            run(w, schedule, inputs["cash_returns"], tax=rates)) for name, rates in config["taxScenarios"].items()}
    passive_x2 = metrics[PASSIVE]["costX2"]
    for a in EXPOSURE_ARMS:
        base = a.split("_", 1)[0] + "_BASE"
        statics = {}
        for kind in ("EXPOSURE", "RISK"):
            w = static_weight(paths[a], passive, kind)
            p = run([{market: w}] * len(schedule), schedule, inputs["cash_returns"], rebalance=True)
            statics[kind] = {"weight": w, "tradable": False, **policy_metrics(p, passive, inputs["ref_close"], episodes, inputs["forward_worst"])}
        metrics[a]["staticMatched"] = statics
        loeo = leave_one_episode_out(paths[a], paths[base] if a != base else passive, episodes)
        comparator = metrics[base] if a != base else metrics[PASSIVE]
        comparator_x2 = metrics[base]["costX2"] if a != base else passive_x2
        out["arms"][a] = {"versus": base if a != base else PASSIVE, "leaveOneEpisodeOut": loeo,
                          "classification": classify(metrics[a], comparator, statics["EXPOSURE"], (metrics[a]["costX2"], comparator_x2), loeo),
                          "versusPassive": compare(metrics[a], metrics[PASSIVE])}
    out["metrics"] = metrics
    out["decomposition"] = decompose(metrics)
    # Defensive sleeve: same clock, same re-entry, each pre-fixed instrument on its own live window.
    out["defense"] = {}
    for d in config.get("defensive", ()):
        live = ret[d].dropna().index
        if len(live) < K.ANNUALISATION:
            out["defense"][d] = {"class": "NOT_TESTED", "reason": "INSTRUMENT_HISTORY_SHORTER_THAN_ONE_YEAR"}
            continue
        sched = schedule[(schedule["executionDate"] > live[0]) & (schedule["executionDate"] <= live[-1])].reset_index(drop=True)
        row = {}
        for a in ("C0_BASE", "C0_COMBINED", "C1_BASE", "C1_COMBINED"):
            tg = arm_targets(states, inputs["signal_close"], sched, a)["target"].tolist()
            p_cash = run(sleeve_weights(tg, market, SLEEVE_CASH), sched, inputs["cash_returns"])
            p_def = run(sleeve_weights(tg, market, d), sched, inputs["cash_returns"], cols=[market, d])
            p_hold = run(sleeve_weights([1.0] * len(tg), market, SLEEVE_CASH), sched, inputs["cash_returns"])
            ref = inputs["ref_close"][inputs["ref_close"].index >= sched["executionDate"].iloc[0]]
            ep = primary_episodes(ref)
            mc = policy_metrics(p_cash, p_hold, ref, ep, inputs["forward_worst"])
            md = policy_metrics(p_def, p_hold, ref, ep, inputs["forward_worst"])
            mh = policy_metrics(p_hold, p_hold, ref, ep, inputs["forward_worst"])
            row[a] = {"window": [str(sched["executionDate"].iloc[0].date()), str(sched["executionDate"].iloc[-1].date())],
                      "hold": mh, "cash": mc, "defensive": md, "defensiveVersusCash": classify(md, mc),
                      "defensiveVersusHold": compare(md, mh), "cashVersusHold": compare(mc, mh)}
        out["defense"][d] = row
    # Satellite: fixed versus conditional mix at full equity exposure.
    sat = config.get("satellite")
    if sat is not None:
        live = ret[sat].dropna().index
        sched = schedule[(schedule["executionDate"] > live[0]) & (schedule["executionDate"] <= live[-1])].reset_index(drop=True)
        ref = inputs["ref_close"][inputs["ref_close"].index >= sched["executionDate"].iloc[0]]
        ep = primary_episodes(ref)
        p_hold = run([{market: 1.0}] * len(sched), sched, inputs["cash_returns"])
        res = {"window": [str(sched["executionDate"].iloc[0].date()), str(sched["executionDate"].iloc[-1].date())],
               "hold": policy_metrics(p_hold, p_hold, ref, ep, inputs["forward_worst"])}
        for mode in SATELLITE_MODES:
            p = run(satellite_weights(states, sched, market, sat, mode), sched, inputs["cash_returns"], rebalance=True, cols=[market, sat])
            res[mode] = policy_metrics(p, p_hold, ref, ep, inputs["forward_worst"])
        res["conditionalVersusFixed"] = classify(res["CONDITIONAL_MIX"], res["FIXED_MIX"])
        out["satellite"] = res
    K.assert_no_forbidden_keys(out)
    return out


# =======================================================================================================================================
# Frozen protocol identity
# =======================================================================================================================================
def protocol():
    """Everything a result depends on that is not data. The committed spec must equal this (tested), so a code change that moves a rule changes the
    spec and its digest."""
    return {"studyId": STUDY, "scientificStatus": SCIENTIFIC_STATUS, "evidenceStatement": EVIDENCE_STATEMENT,
            "overlays": {"source": "#289 C1c design (closed, unmerged, head 92d78cd5), values unchanged", "breakoutLookbackPriorCloses": BREAKOUT_LOOKBACK,
                         "hardExitTargetAtFast2": HARD_EXIT_TARGET, "fast2BlocksReentry": True, "arms": list(OVERLAYS)},
            "bases": {"primary": "C0", "auxiliary": "C1", "mappingTables": {b: K.mapping_table(b) for b in BASES}},
            "exposureArms": list(EXPOSURE_ARMS), "sleeves": [SLEEVE_CASH, SLEEVE_ZERO, "ONE_PRE_FIXED_DEFENSIVE_ETF"],
            "satellite": {"weight": SATELLITE_WEIGHT, "modes": list(SATELLITE_MODES), "conditionalRule": "satellite only when FAST == 0"},
            "staticControls": {"EXPOSURE": "arm mean market weight", "RISK": "arm vol / passive vol, capped at 1", "tradable": False,
                               "rebalance": "every weekly execution"},
            "bands": {"return": RETURN_BAND, "meaningfulDrawdown": MEANINGFUL_DRAWDOWN, "nonInferiorDrawdown": NON_INFERIOR_DRAWDOWN,
                      "source": "kr_market_risk_model (sealed)"},
            "classes": list(CLASSES), "rollingYears": list(ROLLING_YEARS), "costStress": [1.0, 2.0]}


def canonical_sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
