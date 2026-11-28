"""Live-only candidate entry point: source -> features -> fit -> calibrate -> infer -> publish. INACTIVE.

Not imported by any production path, workflow or scheduler. Merging it activates nothing. The positive status is never writer authorization.

What this adds over `gate.assess` (which only inspects caller-supplied frames):
  * the exact fetched objects are receipt-hashed by VALUE and re-verified before features, before fit and after inference;
  * the model-slot census is derived from configuration and must equal an owner-registered digest, never the run's own results;
  * VIX / benchmark / macro neutral substitution is refused rather than inherited from features.py's defaults;
  * labels are recomputed from sealed closes (horizon and maturity), and the arrays reaching fit / calibration / inference are compared with
    an independent expectation;
  * a HOLD suppresses publication of exactly the affected slots (global reasons: all), and the independent ETF path is invoked regardless.
"""
from __future__ import annotations

from datetime import datetime, timezone

from pipeline import fred_resilience as fr
from pipeline import model as M

from . import boundary, census, gate, receipt, verify


def fetch_live_inputs(cfg, prices, vix, now=None, **fetch_kwargs):
    """Fetch FRED ONCE and seal every object the model may read. `prices`/`vix` come from the caller's own (production) fetchers."""
    macro, availability = gate.fetch_once(cfg, **fetch_kwargs)
    inputs = receipt.LiveInputs(prices=dict(prices), vix=vix, macro=macro, benchmarks=dict(cfg.benchmarks), availability=availability)
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    return inputs, receipt.seal(inputs, stamp)




def run_live(*, inputs, input_receipt, slots, derived_slots, registered_plan_digest, model_version, now_utc, core, horizons, trade_horizon,
             model_cfg, fred_series, coverage_policy, exogenous_dates, region_of, completed_session_fn=None, signal_fn=M.current_signal,
             etf_path=None, supplied_frames=None):
    """Return the publication decision. `slots`/`derived_slots` are census dicts; `exogenous_dates` is {ticker: {vixLastDate, benchmarkLastDate}}
    registered outside this module. `supplied_frames` ({ticker: frame}), when given, are the frames a production caller built and must equal the rebuild. Nothing is published for a held slot and no model is fitted when a global reason exists."""
    from pipeline.weekly_decision import last_completed_session
    completed_fn = completed_session_fn or last_completed_session
    global_reasons, slot_reasons = [], {s: [] for s in slots}

    global_reasons += [f"INPUT:{r}" for r in receipt.verify(inputs, input_receipt)]
    global_reasons += census.verify_plan(slots, derived=derived_slots, registered_digest=registered_plan_digest)
    target_horizons = sorted(set(horizons) | {trade_horizon})
    reference_columns = fr.reference_feature_columns(fred_series)
    macro, avail = inputs.macro, inputs.availability
    completed = {}
    for region in {v["region"] for v in slots.values()}:
        try:
            completed[region] = completed_fn(region, now_utc)
        except (ValueError, KeyError, TypeError, ImportError, LookupError):
            global_reasons.append(f"{region}:COMPLETED_SESSION_UNRESOLVED")

    frames, plan, observed = {}, {}, {}
    if not global_reasons:
        for slot, spec in slots.items():
            ticker, region, h = spec["ticker"], spec["region"], spec["horizon"]
            price = inputs.prices.get(ticker)
            if price is None:
                slot_reasons[slot].append("PRICE_MISSING")
                continue
            is_bench = ticker == inputs.benchmarks.get(region)
            bench_ticker = inputs.benchmarks.get(region)
            bench = None if is_bench else (inputs.prices[bench_ticker]["Close"] if bench_ticker in inputs.prices else None)
            slot_reasons[slot] += [r.split(":", 1)[1] if r.startswith(f"{slot}:") else r for r in verify.exogenous_reasons(
                slot, is_bench, price, bench, inputs.vix, exogenous_dates.get(ticker, {}))]
            if ticker not in frames:
                frames[ticker] = verify.rebuild_frame(price, bench, inputs.vix, macro, target_horizons)
            frame = frames[ticker]
            if supplied_frames is not None:      # a production-built frame must equal the independent rebuild, value for value
                slot_reasons[slot] += (["SUPPLIED_FRAME_MISSING"] if ticker not in supplied_frames else
                                       verify.frame_mismatch(supplied_frames[ticker], frame, reference_columns + [spec["target"]]))
            if price.index[-1].date().isoformat() > completed.get(region, "9999"):
                slot_reasons[slot].append("PRICE_AFTER_COMPLETED_SESSION")
            slot_reasons[slot] += [r.split(":", 1)[1] for r in verify.label_reasons(
                slot, frame, price, h, spec["target"], target_horizons)]
            plan[slot] = {"columns": reference_columns, "target": spec["target"], "coveragePolicy": coverage_policy,
                          "minTrainingRows": model_cfg.min_train_days + model_cfg.calibration_window + h + 1,
                          "latestFeatureDate": completed[region]}
            observed[slot] = (frame, reference_columns)
        expected_series = dict(fred_series)
        report = gate.assess(model_version=model_version, as_of=max(completed.values()), macro=macro, availability=avail,
                             expected_series=expected_series, plan=plan, observed=observed)
        for reason in sorted(report["reasons"], key=lambda r: not any(r.startswith(f"{s}:") for s in slots)):
            owner = next((s for s in slots if reason.startswith(f"{s}:")), None)
            if owner:
                slot_reasons[owner].append(reason[len(owner) + 1:])
            elif reason == "MODEL_IDENTITY_CENSUS_INCOMPLETE" and all(
                    s in report["identities"] or slot_reasons[s] for s in slots):
                continue        # every missing identity is already explained by its own slot-scoped reason
            else:
                global_reasons.append(reason)
    else:
        report = None

    records = {}
    if not global_reasons:
        for slot, spec in slots.items():
            if slot_reasons[slot]:
                continue
            frame, ticker, h = frames[spec["ticker"]], spec["ticker"], spec["horizon"]
            expected = verify.expected_boundary(frame, reference_columns, spec["target"], h, model_cfg)
            with boundary.record() as captured:
                signal = signal_fn(frame, reference_columns, spec["target"], model_cfg)
            if signal is None:
                slot_reasons[slot].append("SIGNAL_NOT_PRODUCED")
                continue
            reasons = verify.boundary_reasons(slot, captured, expected, inputs.prices[ticker].index)
            slot_reasons[slot] += [r[len(slot) + 1:] for r in reasons]
            if signal.get("asOf") != completed[spec["region"]]:
                slot_reasons[slot].append("SIGNAL_AS_OF_NOT_REGION_COMPLETED_SESSION")
            if not slot_reasons[slot]:
                records[slot] = {"slot": slot, "ticker": ticker, "horizon": h, "path": spec["path"], "asOf": signal["asOf"],
                                 "probUp": signal["probUp"], "modelId": model_version}
        post = receipt.verify(inputs, input_receipt)       # values must also be unchanged AFTER inference
        if post:
            global_reasons += [f"INPUT_AFTER_INFERENCE:{r}" for r in post]
            records = {}

    return publish(slots=slots, records=records, global_reasons=global_reasons, slot_reasons=slot_reasons, report=report,
                   etf_result=etf_path() if etf_path else None)


def publish(*, slots, records, global_reasons, slot_reasons, report, etf_result):
    """A held slot carries reasons and no probability, direction, rank or model id. The ETF result is independent of every reason here."""
    held = {}
    for slot in slots:
        reasons = sorted(set(global_reasons) | set(slot_reasons.get(slot, [])))
        if reasons or slot not in records:
            held[slot] = {"slot": slot, "status": "HELD", "reasons": reasons or ["SIGNAL_NOT_PRODUCED"]}
    published = {s: r for s, r in records.items() if s not in held}
    status = ("HOLD_ALL" if global_reasons or not published else
              "REGISTERED_INPUTS_OBSERVED" if not held else "PARTIAL_HOLD")
    return {"schema": "FRED_LIVE_PUBLICATION_V1", "status": status, "plannedSlots": len(slots), "publishedSlots": len(published),
            "records": list(published.values()), "held": list(held.values()), "globalReasons": sorted(set(global_reasons)),
            "preflight": report, "independentEtfPath": etf_result, "writerAuthorized": False, "productionEffect": "NONE"}
