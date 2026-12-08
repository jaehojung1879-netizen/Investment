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


def _sell_pro_rata(holdings, basis, amount, costs, stress):
    """Sell every asset pro rata so the proceeds NET of each asset's sell cost equal `amount` (paying a tax bill the cash could not cover).
    Returns (realized gain of the sale, cost paid, gross notional sold). The sale is an ordinary taxable disposal at average cost."""
    if amount <= 0 or not holdings:
        return 0.0, 0.0, 0.0
    net_per_unit = sum(v * (1.0 - costs[a][1] * stress) for a, v in holdings.items())
    if net_per_unit <= 0:
        raise ValueError("TAX_BILL_EXCEEDS_LIQUIDATION_VALUE")
    f = amount / net_per_unit
    if f > 1.0 + 1e-12:
        raise ValueError("TAX_BILL_EXCEEDS_LIQUIDATION_VALUE")
    realized = cost = notional = 0.0
    for a in list(holdings):
        sold = holdings[a] * f
        c = costs[a][1] * stress * sold
        realized += (sold - c) - basis.get(a, 0.0) * f
        basis[a] = basis.get(a, 0.0) * (1.0 - f)
        holdings[a] -= sold
        cost += c
        notional += sold
    return realized, cost, notional


def replay(returns, cash_returns, schedule, weights, costs, market, stress=1.0, rebalance_every_execution=False, tax=None, income=None):
    """`returns`: daily total returns per asset (DataFrame, first row ignored). `weights`: one target dict per execution date (cash = 1 - sum).
    Starts at NAV 1 on the first execution close holding the first target (the initial build is not charged). Trades only when the target changes
    (or on every execution when `rebalance_every_execution`). The output's `target` column is the market target (the sealed metrics read it).

    Investor-tax accounting (`tax` = {"gains", "income", "cash"} flat rates; a SCENARIO, never a statement of any person's tax liability):
    * A distribution (`income`, same shape) is taxed at `income` when it is paid and the NET amount is reinvested in the same asset; that net amount
      is added to the asset's cost basis, so a later sale never taxes an already-taxed distribution a second time.
    * Cash interest is taxed at `cash` when earned.
    * A trade's cost is attributed to the asset traded: a buy's cost is added to its basis, a sell's cost is deducted from its proceeds.
    * Realized gains (average cost) are netted per calendar year, no loss carried forward, and the bill is paid at the first session of the next
      year: from cash first, the remainder by a pro rata sale that pays the sell cost and whose own realized gain belongs to the new year.
    * `afterTaxLiquidationValue` sells everything at the last close (sell costs paid) and pays the final year's gains tax."""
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
    realized, year = 0.0, first.year
    ledger = {"incomeTax": 0.0, "cashInterestTax": 0.0, "gainsTaxPaid": 0.0, "taxSaleCost": 0.0, "taxSaleRealized": 0.0, "taxSales": 0}
    rows = [{"date": first, "nav": 1.0, "weightStart": current.get(market, 0.0), "target": current.get(market, 0.0), "notional": 0.0, "cost": 0.0,
             "tax": 0.0, "dailyReturn": np.nan}]
    for day in r.index[1:]:
        nav_before = sum(holdings.values()) + cash
        weight_start = holdings.get(market, 0.0) / nav_before
        day_tax = notional = cost = 0.0
        if tax and day.year != year:
            due = tax["gains"] * max(0.0, realized)
            realized, year = 0.0, day.year
            if due > 0:
                from_cash = min(cash, due)
                cash -= from_cash
                gain, sale_cost, sold = _sell_pro_rata(holdings, basis, due - from_cash, costs, stress)
                realized += gain
                cost += sale_cost
                notional += sold
                day_tax += due
                ledger["gainsTaxPaid"] += due
                ledger["taxSaleCost"] += sale_cost
                ledger["taxSaleRealized"] += gain
                ledger["taxSales"] += int(sold > 0)
        for a in holdings:
            gross = holdings[a] * r.at[day, a]
            paid = holdings[a] * inc.at[day, a] if (inc is not None and a in inc.columns) else 0.0
            withheld = tax["income"] * paid if tax else 0.0
            holdings[a] += gross - withheld
            basis[a] = basis.get(a, 0.0) + (paid - withheld)
            day_tax += withheld
            ledger["incomeTax"] += withheld
        interest = cash * rc.at[day]
        cash_tax = tax["cash"] * max(0.0, interest) if tax else 0.0
        cash += interest - cash_tax
        day_tax += cash_tax
        ledger["cashInterestTax"] += cash_tax
        pre = sum(holdings.values()) + cash
        target = executions.get(day)
        if target is not None and (target != current or rebalance_every_execution):
            current = dict(target)
            n = _solve_post_cost(holdings, cash, current, costs, stress)
            for a in set(holdings) | set(current):
                old = holdings.get(a, 0.0)
                new = current.get(a, 0.0) * n
                delta = new - old
                c = (costs[a][0] if delta > 0 else costs[a][1]) * stress * abs(delta)
                notional += abs(delta)
                if delta < 0 and old > 0:
                    sold = old - new
                    realized += (sold - c) - basis.get(a, 0.0) * sold / old
                    basis[a] = basis.get(a, 0.0) * new / old
                elif delta > 0:
                    basis[a] = basis.get(a, 0.0) + delta + c
                holdings[a] = new
            holdings = {a: v for a, v in holdings.items() if v > 0 or a in current}
            basis = {a: v for a, v in basis.items() if a in holdings}
            cash = n * (1.0 - sum(current.values()))
            cost += pre - n
        nav = sum(holdings.values()) + cash
        rows.append({"date": day, "nav": nav, "weightStart": weight_start, "target": current.get(market, 0.0), "notional": notional / pre,
                     "cost": cost / pre, "tax": day_tax / pre, "dailyReturn": nav / nav_before - 1.0})
    path = pd.DataFrame(rows).set_index("date")
    liquidation_cost = sum(v * costs[a][1] * stress for a, v in holdings.items())
    final_realized = realized + sum(v - basis.get(a, 0.0) for a, v in holdings.items()) - liquidation_cost
    final_tax = tax["gains"] * max(0.0, final_realized) if tax else 0.0
    path.attrs["afterTaxLiquidationValue"] = float(path["nav"].iloc[-1] - liquidation_cost - final_tax)
    path.attrs["taxLedger"] = {**ledger, "liquidationCost": float(liquidation_cost), "finalYearGainsTax": float(final_tax)}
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


REQUIRED_CHECKS = ("COST_X2", "LEAVE_ONE_EPISODE_OUT")    # every comparison family; the matched static is required where it is defined


def classify(arm, comparator, static=None, cost_stress=None, loeo=None, data_ready=True, static_required=True):
    """NOT_TESTED: inputs not ready, or the comparison met the frozen bar but a REQUIRED robustness check was not run (an unverified comparison is
    never a candidate). INVESTABLE_CANDIDATE: non-inferior on both axes and meaningful on one versus the comparator, the same versus the ex-post
    exposure-matched static control where one is defined (exposure arms), the comparison survives 2x costs on BOTH sides, and leave-one-episode-out
    keeps the sign of the annual log-growth difference. RISK_ONLY_TRADEOFF: meaningful protection with a return loss beyond the band. Otherwise
    NOT_SUPPORTED. The same rule serves exposure arms, the defensive sleeve and the satellite. A small sample is never read as proof of no effect:
    NOT_SUPPORTED says the frozen bar was not met on this history, nothing more."""
    if not data_ready:
        return {"class": "NOT_TESTED", "reasons": ["INPUT_NOT_READY"]}
    c = compare(arm, comparator)
    if c["returnNonInferior"] and c["drawdownNonInferior"] and (c["meaningfulReturn"] or c["meaningfulProtection"]):
        missing = [name for name, value in (("MATCHED_STATIC", static if static_required else True), ("COST_X2", cost_stress),
                                            ("LEAVE_ONE_EPISODE_OUT", loeo)) if value is None]
        if missing:
            return {"class": "NOT_TESTED", "comparison": c, "reasons": ["REQUIRED_CHECK_NOT_RUN:" + m for m in missing]}
        reasons = []
        if static_required:
            s = compare(arm, static)
            if not (s["returnNonInferior"] and s["drawdownNonInferior"] and (s["meaningfulReturn"] or s["meaningfulProtection"])):
                reasons.append("NOT_INCREMENTAL_TO_MATCHED_STATIC")
        s2 = compare(*cost_stress)
        if not (s2["returnNonInferior"] and s2["drawdownNonInferior"]):
            reasons.append("FAILS_AT_2X_COSTS")
        if not loeo["signStable"]:
            reasons.append("ONE_EPISODE_DECIDES_THE_SIGN" if loeo["removed"] else "NO_PRIMARY_EPISODE_IN_WINDOW")
        if not reasons:
            return {"class": "INVESTABLE_CANDIDATE", "comparison": c, "reasons": []}
        return {"class": "NOT_SUPPORTED", "comparison": c, "reasons": reasons}
    if c["meaningfulProtection"] and not c["returnNonInferior"]:
        return {"class": "RISK_ONLY_TRADEOFF", "comparison": c, "reasons": ["RETURN_LOSS_BEYOND_BAND"]}
    return {"class": "NOT_SUPPORTED", "comparison": c, "reasons": ["FROZEN_BAR_NOT_MET"]}


# =======================================================================================================================================
# One market, end to end (pure; the runner supplies validated series)
# =======================================================================================================================================
def _after_tax(path):
    years = (len(path) - 1) / K.ANNUALISATION
    value = path.attrs["afterTaxLiquidationValue"]
    return {"terminalWealth": float(path["nav"].iloc[-1]), "afterTaxLiquidationValue": value,
            "afterTaxLiquidationCagr": float(value ** (1.0 / years) - 1.0) if years > 0 and value > 0 else None, "taxLedger": path.attrs["taxLedger"]}


def _live_schedule(series, schedule):
    live = series.dropna().index
    if len(live) < K.ANNUALISATION:
        raise ValueError("INSTRUMENT_HISTORY_SHORTER_THAN_ONE_YEAR")
    sched = schedule[(schedule["executionDate"] > live[0]) & (schedule["executionDate"] <= live[-1])].reset_index(drop=True)
    if len(sched) < 2:
        raise ValueError("NO_DECISION_IN_LIVE_WINDOW")
    window = series[(series.index > sched["executionDate"].iloc[0]) & (series.index <= live[-1])]
    if window.isna().any():
        raise ValueError("MISSING_SESSION_IN_LIVE_WINDOW")
    return sched


def _window(sched):
    return [str(sched["executionDate"].iloc[0].date()), str(sched["executionDate"].iloc[-1].date())]


def _defense_one(d, ret, inputs, states, schedule, market, run):
    sched = _live_schedule(ret[d], schedule)
    ref = inputs["ref_close"][inputs["ref_close"].index >= sched["executionDate"].iloc[0]]
    ep = primary_episodes(ref)
    row = {}
    for a in ("C0_BASE", "C0_COMBINED", "C1_BASE", "C1_COMBINED"):
        tg = arm_targets(states, inputs["signal_close"], sched, a)["target"].tolist()
        w_cash, w_def, w_hold = sleeve_weights(tg, market, SLEEVE_CASH), sleeve_weights(tg, market, d), sleeve_weights([1.0] * len(tg), market, SLEEVE_CASH)
        p_cash, p_def, p_hold = (run(w_cash, sched, inputs["cash_returns"]), run(w_def, sched, inputs["cash_returns"], cols=[market, d]),
                                 run(w_hold, sched, inputs["cash_returns"]))
        p_cash2, p_def2 = run(w_cash, sched, inputs["cash_returns"], 2.0), run(w_def, sched, inputs["cash_returns"], 2.0, cols=[market, d])
        mc, md, mh = (policy_metrics(p, p_hold, ref, ep, inputs["forward_worst"]) for p in (p_cash, p_def, p_hold))
        mc2, md2 = (policy_metrics(p, p_hold, ref, ep, inputs["forward_worst"]) for p in (p_cash2, p_def2))
        loeo = leave_one_episode_out(p_def, p_cash, ep)
        row[a] = {"window": _window(sched), "episodesInWindow": len(ep), "hold": mh, "cash": mc, "defensive": md,
                  "costX2": {"cash": mc2, "defensive": md2}, "leaveOneEpisodeOut": loeo,
                  "defensiveVersusCash": classify(md, mc, None, (md2, mc2), loeo, static_required=False),
                  "defensiveVersusHold": compare(md, mh), "cashVersusHold": compare(mc, mh)}
    return row


def _satellite(sat, ret, inputs, states, schedule, market, run):
    sched = _live_schedule(ret[sat], schedule)
    ref = inputs["ref_close"][inputs["ref_close"].index >= sched["executionDate"].iloc[0]]
    ep = primary_episodes(ref)
    p_hold = run([{market: 1.0}] * len(sched), sched, inputs["cash_returns"])
    res = {"window": _window(sched), "episodesInWindow": len(ep), "hold": policy_metrics(p_hold, p_hold, ref, ep, inputs["forward_worst"]), "costX2": {}}
    paths = {}
    for mode in SATELLITE_MODES:
        w = satellite_weights(states, sched, market, sat, mode)
        paths[mode] = run(w, sched, inputs["cash_returns"], rebalance=True, cols=[market, sat])
        res[mode] = policy_metrics(paths[mode], p_hold, ref, ep, inputs["forward_worst"])
        res["costX2"][mode] = policy_metrics(run(w, sched, inputs["cash_returns"], 2.0, rebalance=True, cols=[market, sat]), p_hold, ref, ep,
                                             inputs["forward_worst"])
    loeo = leave_one_episode_out(paths["CONDITIONAL_MIX"], paths["FIXED_MIX"], ep)
    res["leaveOneEpisodeOut"] = loeo
    res["conditionalVersusFixed"] = classify(res["CONDITIONAL_MIX"], res["FIXED_MIX"], None,
                                             (res["costX2"]["CONDITIONAL_MIX"], res["costX2"]["FIXED_MIX"]), loeo, static_required=False)
    res["fixedVersusHold"] = compare(res["FIXED_MIX"], res["hold"])
    return res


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
        metrics[a]["afterTax"] = {name: _after_tax(run(w, schedule, inputs["cash_returns"], tax=rates)) for name, rates in config["taxScenarios"].items()}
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
    # Defensive sleeve: same clock, same re-entry, each pre-fixed instrument on its own live window. One instrument failing (no data, a gap, a
    # too-short history) is NOT_TESTED for that instrument alone and never stops another instrument, the satellite or the exposure arms.
    out["defense"] = {}
    for d in config.get("defensive", ()):
        try:
            out["defense"][d] = _defense_one(d, ret, inputs, states, schedule, market, run)
        except (ValueError, KeyError, IndexError) as error:
            out["defense"][d] = {"class": "NOT_TESTED", "reason": "INSTRUMENT_FAILED_IN_ISOLATION: " + str(error)[:160]}
    # Satellite: fixed versus conditional mix at full equity exposure, the same economic bar (2x costs, leave-one-episode-out).
    sat = config.get("satellite")
    if sat is not None:
        try:
            out["satellite"] = _satellite(sat, ret, inputs, states, schedule, market, run)
        except (ValueError, KeyError, IndexError) as error:
            out["satellite"] = {"class": "NOT_TESTED", "reason": "INSTRUMENT_FAILED_IN_ISOLATION: " + str(error)[:160]}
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
            "classes": list(CLASSES), "rollingYears": list(ROLLING_YEARS), "costStress": [1.0, 2.0],
            "classificationRequirements": {"candidateNeeds": ["NON_INFERIOR_BOTH_AXES_AND_MEANINGFUL_ON_ONE", *REQUIRED_CHECKS],
                                           "matchedStatic": "required for exposure arms; not defined for the defensive sleeve or the satellite",
                                           "missingCheck": "NOT_TESTED, never INVESTABLE_CANDIDATE", "sameRuleFor": ["exposure", "defensive", "satellite"]},
            "taxAccounting": {"distributions": "taxed when paid; the net amount is reinvested and added to cost basis",
                              "tradeCosts": "buy cost added to basis; sell cost deducted from proceeds",
                              "gains": "average cost, netted per calendar year, no loss carry-forward, paid at the next year's first session",
                              "payment": "from cash first, the remainder by a pro rata sale paying sell costs; that sale's realized gain belongs to the new year",
                              "liquidation": "sell everything at the last close, sell costs paid, final-year gains tax paid",
                              "nature": "flat-rate scenario in the measurement currency; never a statement of a person's tax liability"},
            "isolation": "a defensive instrument or the satellite that fails (no data, a gap, under one year) is NOT_TESTED alone; nothing else stops"}


def canonical_sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


# =======================================================================================================================================
# Korean performance tables (pure rendering of a result document; no number is computed here that the result does not hold)
# =======================================================================================================================================
def _pct(x, digits=2):
    return "—" if x is None else f"{100 * x:.{digits}f}%"


def _num(x, digits=2):
    return "—" if x is None else f"{x:.{digits}f}"


def _cls(c):
    return c["class"] + ("" if not c.get("reasons") else " (" + ", ".join(c["reasons"]) + ")")


def report_markdown(result, codex_link=None):
    """The result as Korean tables. Every row is labelled with its comparator; nothing here ranks arms or picks a best one."""
    m, arms = result["metrics"], result.get("arms") or {}
    lines = [f"# regime-policy-v1 성과표 — {result['market']}", "",
             f"- 상태: `{result['scientificStatus']}` — 결과를 본 뒤 설계한 정책군의 개발 증거이며 검증·운용 신호·liveValidated가 아니다.",
             f"- 프로토콜 `{result.get('protocolSha256', '')[:16]}…`, 실행 커밋 `{str(result.get('head', ''))[:12]}`, 잠금 `{result.get('lockRef', '')}`", "",
             "## 1. 노출 정책 (적격 현금, 기준 비용)", "",
             "| 정책 | 비교 대상 | 순CAGR | MDD | 월 CVaR 5% | 상대 MDD | 평균 노출 | 연 편도 회전 | 1년 최악 | 3년 최악 | 5년 최악 | 분류 |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for a in (PASSIVE,) + EXPOSURE_ARMS:
        x = m[a]
        roll = x["rolling"]
        cls = _cls(arms[a]["classification"]) if a in arms else "기준선"
        lines.append(f"| {a} | {arms[a]['versus'] if a in arms else '—'} | {_pct(x['netAnnualizedReturn'])} | {_pct(x['maxDrawdown'])} | "
                     f"{_pct((x['monthlyCvar5'] or {}).get('cvar'))} | {_pct(x['relativeMaxDrawdown'])} | {_pct(x['averageMarketWeight'], 1)} | "
                     f"{_num(x['turnover']['annualizedOneWayTurnover'])} | " + " | ".join(_pct((roll.get(f'{y}y') or {}).get('worst')) for y in ROLLING_YEARS)
                     + f" | {cls} |")
    lines += ["", "## 2. 하락 대응과 재진입 (≥15% 기준 하락 구간)", "",
              "| 정책 | 거짓 경보 | 거짓 이탈 평균 기회손실 | 평균 회피 손실 | 반등 놓침 H63 평균 | 정상 노출까지 중위 세션 | 이탈 효과 Δ연로그성장 | 재진입 효과 | 상호작용 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    dec = result["decomposition"]
    for a in EXPOSURE_ARMS:
        x, base = m[a], a.split("_", 1)[0]
        d = dec[base]["annualLogGrowth"] if a.endswith("COMBINED") else None
        lines.append(f"| {a} | {x['falseAlarms']['falseAlarms']}/{x['falseAlarms']['maturedActivations']} | {_pct(x['falseExitForgone']['forgoneMean'])} | "
                     f"{_pct(x['avoidedLoss']['mean'])} | {_pct(x['reboundMissedH63']['mean'])} | {_num(x['sessionsUntilFullExposure']['median'], 0)} | "
                     + (" | ".join(_pct(d[k]) for k in ("exit", "reentry", "interaction")) if d else "— | — | —") + " |")
    lines += ["", "## 3. 위험 증분: 사후 정적 대조(거래 불가) · 2배 비용 · 구간 제외", "",
              "| 정책 | 노출 일치 정적 CAGR / MDD | 위험 일치 정적 CAGR / MDD | 2배 비용 CAGR / MDD | 구간 제외 부호 유지 | 전체 Δ연로그성장 |",
              "|---|---|---|---|---|---:|"]
    for a in EXPOSURE_ARMS:
        x, st = m[a], m[a]["staticMatched"]
        lo = arms[a]["leaveOneEpisodeOut"]
        lines.append(f"| {a} | {_pct(st['EXPOSURE']['netAnnualizedReturn'])} / {_pct(st['EXPOSURE']['maxDrawdown'])} (w={_num(st['EXPOSURE']['weight'])}) | "
                     f"{_pct(st['RISK']['netAnnualizedReturn'])} / {_pct(st['RISK']['maxDrawdown'])} (w={_num(st['RISK']['weight'])}) | "
                     f"{_pct(x['costX2']['netAnnualizedReturn'])} / {_pct(x['costX2']['maxDrawdown'])} | {'예' if lo['signStable'] else '아니오'} | {_pct(lo['fullSample'])} |")
    lines += ["", "## 4. 세후 시나리오 (측정 통화 기준 정률; 개인의 실제 세액 아님)", "",
              f"- {result.get('taxScenarioNature', '')}", "",
              "| 정책 | 시나리오 | 세전 최종 부 | 세후 청산가치 | 세후 청산 CAGR | 분배세 | 이자세 | 양도세 납부 | 납세 매도 비용 | 청산 비용 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for a in (PASSIVE,) + EXPOSURE_ARMS:
        for name, t in m[a]["afterTax"].items():
            led = t["taxLedger"]
            lines.append(f"| {a} | {name} | {_num(t['terminalWealth'], 3)} | {_num(t['afterTaxLiquidationValue'], 3)} | {_pct(t['afterTaxLiquidationCagr'])} | "
                         f"{_num(led['incomeTax'], 4)} | {_num(led['cashInterestTax'], 4)} | {_num(led['gainsTaxPaid'], 4)} | {_num(led['taxSaleCost'], 5)} | "
                         f"{_num(led['liquidationCost'], 5)} |")
    lines += ["", "## 5. 방어 ETF (같은 시계·같은 재진입, 상품별 실제 상장 기간)", ""]
    if not result.get("defense"):
        lines.append("- 시험 대상 없음 (NOT_TESTED).")
    for d, row in (result.get("defense") or {}).items():
        if "class" in row:
            lines.append(f"- {d}: {row['class']} — {row.get('reason', '')}")
            continue
        lines += [f"### {d}", "", "| 정책 | 기간 | 하락 구간 수 | 보유 CAGR / MDD | 현금 CAGR / MDD | 방어 CAGR / MDD | 2배 비용 방어 / 현금 CAGR | 방어 vs 현금 분류 |",
                  "|---|---|---:|---|---|---|---|---|"]
        for a, r in row.items():
            lines.append(f"| {a} | {r['window'][0]}~{r['window'][1]} | {r['episodesInWindow']} | {_pct(r['hold']['netAnnualizedReturn'])} / {_pct(r['hold']['maxDrawdown'])} | "
                         f"{_pct(r['cash']['netAnnualizedReturn'])} / {_pct(r['cash']['maxDrawdown'])} | {_pct(r['defensive']['netAnnualizedReturn'])} / "
                         f"{_pct(r['defensive']['maxDrawdown'])} | {_pct(r['costX2']['defensive']['netAnnualizedReturn'])} / "
                         f"{_pct(r['costX2']['cash']['netAnnualizedReturn'])} | {_cls(r['defensiveVersusCash'])} |")
        lines.append("")
    lines += ["", "## 6. 모멘텀 위성 (전체 주식 노출 1.0, 노출과 분리)", ""]
    sat = result.get("satellite")
    if not sat:
        lines.append("- 시험 대상 없음 (NOT_TESTED).")
    elif "class" in sat:
        lines.append(f"- {sat['class']} — {sat.get('reason', '')}")
    else:
        lines += [f"- 기간 {sat['window'][0]}~{sat['window'][1]}, 하락 구간 {sat['episodesInWindow']}개", "",
                  "| 혼합 | 순CAGR | MDD | 2배 비용 CAGR | 연 편도 회전 |", "|---|---:|---:|---:|---:|",
                  f"| 보유(코어 100) | {_pct(sat['hold']['netAnnualizedReturn'])} | {_pct(sat['hold']['maxDrawdown'])} | — | — |"]
        for mode in SATELLITE_MODES:
            lines.append(f"| {mode} | {_pct(sat[mode]['netAnnualizedReturn'])} | {_pct(sat[mode]['maxDrawdown'])} | "
                         f"{_pct(sat['costX2'][mode]['netAnnualizedReturn'])} | {_num(sat[mode]['turnover']['annualizedOneWayTurnover'])} |")
        lines += ["", f"- 조건부 vs 고정: {_cls(sat['conditionalVersusFixed'])}"]
    if codex_link:
        lines += ["", "## 7. Codex 기존 국면별 결과와의 연결 (서술 대조, 판정에 쓰지 않음)", "", "| 이 연구의 상품 | 대응 Codex·기존 결과 | 그 결과의 서술 |", "|---|---|---|"]
        for row in codex_link:
            lines.append(f"| {row['instrument']} | {row['source']} | {row['prior']} |")
    lines += ["", "## 해석 한계", "",
              "- 결과가 공개된 역사 위에서 고정 규칙을 한 번 적용한 개발 증거다. INVESTABLE_CANDIDATE도 전향 기록 전까지 운용 변경 근거가 아니다.",
              "- NOT_SUPPORTED는 고정 기준을 이 표본에서 넘지 못했다는 뜻이며 효과가 없다는 증명이 아니다. 하락 구간 수가 적다.",
              "- 정적 대조는 사후에 맞춘 비교선이라 거래할 수 없다."]
    return "\n".join(lines) + "\n"
