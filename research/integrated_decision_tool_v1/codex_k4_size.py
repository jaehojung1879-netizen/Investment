"""Current K4 whole-share sizing and exposure comparison; the input is a single snapshot."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_matrix, hstack, vstack

from .portfolio import cost_rates


LEGS = ("ocf_me", "ret_12_1", "ope_be")


def exposures(rows):
    # Same cross-section for all methods. The leg exposures carry each name's
    # share of the original three sleeve allocations, including mixed names.
    caps = np.array([row["marketCap"] for row in rows])
    lower, upper = np.quantile(caps, [1 / 3, 2 / 3])
    size = np.digitize(caps, [lower, upper])
    industry = [row["industry"] for row in rows]
    groups = sorted(set(industry))
    sector = np.array([[item == group for item in industry] for group in groups], dtype=float)
    size_rows = (np.arange(3)[:, None] == size).astype(float)
    factors = np.array([[row["legWeights"].get(leg, 0) / row["weight"] for row in rows] for leg in LEGS])
    return {"industry": sector, "size": size_rows, "factor": factors}, list(zip(industry, size, strict=True))


def representative_map(weights, cells, lot, fee):
    """Map each industry–size cell to its largest original feasible holding."""
    reps = {}
    for i, cell in enumerate(cells):
        if lot[i] * (1 + fee) <= 1 and (cell not in reps or weights[i] > weights[reps[cell]]):
            reps[cell] = i
    target = np.zeros(len(weights))
    for i, cell in enumerate(cells):
        if cell in reps:
            target[reps[cell]] += weights[i]
    return target, np.array([i in reps.values() for i in range(len(weights))])


def solve(method, target, original, lot, family, mask, fee, time_limit, *, name_cap=None):
    n = len(original)
    tracking = np.eye(n)
    weights = np.full(n, 0.5)
    limit = np.floor(1 / (lot * (1 + fee)))
    if method == "exposure_sparse":
        tracking = np.vstack((tracking, *family.values()))
        weights = np.r_[np.full(n, 0.125), np.full(len(tracking) - n, 1 / 6)]
        # Allow a selected representative to absorb nearby omitted weights,
        # but only up to the largest original weight plus its indivisible lot.
        # The two-times allowance is a stated sizing sensitivity, not fitted.
        exposure_cap = np.minimum(2 * original + lot, original.max() + lot)
        limit = np.minimum(limit, np.floor(exposure_cap / lot))
    limit = np.where(mask, limit, 0)
    m = len(tracking)
    block = csr_matrix(tracking * lot)
    negatives = -csr_matrix(np.eye(m))
    spend = csr_matrix(lot[np.newaxis, :] * (1 + fee))
    matrix = vstack((hstack((block, negatives)), hstack((-block, negatives)),
                     hstack((spend, csr_matrix((1, m))))), format="csr")
    exposure_target = tracking @ target
    right = np.r_[exposure_target, -exposure_target, 1]
    objective = np.r_[-lot * 0.5, weights]
    integer = np.r_[np.ones(n), np.zeros(m)]
    maximum = np.r_[limit, np.full(m, np.inf)]
    if method == "exposure_sparse":
        active = csr_matrix(np.eye(n))
        linked = hstack((active, csr_matrix((n, m)), -csr_matrix(np.diag(limit))))
        count = hstack((csr_matrix((1, n + m)), csr_matrix(np.ones((1, n)))))
        matrix = vstack((hstack((matrix, csr_matrix((len(right), n)))), linked, count), format="csr")
        # One binary position flag per name. Fixed only for this comparison.
        right = np.r_[right, np.zeros(n), name_cap]
        integer = np.r_[integer, np.ones(n)]
        maximum = np.r_[maximum, np.ones(n)]
    result = milp(objective if method != "exposure_sparse" else np.r_[objective, np.zeros(n)],
                  integrality=integer, bounds=Bounds(np.zeros(len(maximum)), maximum),
                  constraints=LinearConstraint(matrix, -np.inf, right),
                  options={"time_limit": time_limit, "mip_rel_gap": 0.0001})
    if result.x is None:
        return None, {"status": int(result.status), "message": result.message}
    shares = np.rint(result.x[:n]).astype(int)
    if np.dot(shares, lot) * (1 + fee) > 1 + 1e-9:
        raise ValueError("Solver exceeded the available cash")
    return shares, {"status": int(result.status), "optimal": bool(result.success),
                    "objective": float(result.fun), "objectiveLowerBound": float(result.mip_dual_bound)}


def current_comparison(rows, prices, capital, fee, time_limit=10):
    original = np.array([r["weight"] for r in rows])
    lot = np.array([prices[r["ticker"]] / capital for r in rows])
    family, cells = exposures(rows)
    rep, rep_mask = representative_map(original, cells, lot, fee)
    results = {}
    for method in ("full", "representatives", "exposure_sparse"):
        mask = rep_mask if method == "representatives" else np.ones(len(rows), dtype=bool)
        shares, diag = solve(method, rep if method == "representatives" else original, original,
                             lot, family, mask, fee, time_limit, name_cap=int(rep_mask.sum()))
        if shares is None:
            results[method] = {"solver": diag}
            continue
        weights = lot * shares
        gross = float(weights.sum())
        cost = gross * capital * fee
        cash = capital * (1 - gross) - cost
        risk = {key: float((np.abs(e @ (weights - original)).sum() + 1 - gross) / 2)
                for key, e in family.items()}
        results[method] = {
            "names": int((shares > 0).sum()), "cash": cash, "buyCost": cost,
            "securityDeviation": float((np.abs(weights - original).sum() + 1 - gross) / 2),
            "exposureDeviation": risk,
            "top5Weight": float(sum(sorted(weights, reverse=True)[:5])),
            "effectiveNames": float(gross**2 / np.dot(weights, weights)) if gross else None,
            "orders": {row["ticker"]: int(qty) for row, qty in zip(rows, shares, strict=True) if qty},
            "solver": diag,
        }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    manifest = json.loads(args.manifest.read_text())
    rows = json.loads((root / manifest["inputs"]["krGroupBook"]).read_text())["holdings"]
    quotes = json.loads((root / manifest["inputs"]["prices"]).read_text())["closes"]
    prices = {k: v["close"] for k, v in quotes.items()}
    fee = cost_rates("KR", manifest["asOf"], False)["buy"]
    result = {str(capital): current_comparison(rows, prices, capital, fee)
              for capital in (10_000_000, 50_000_000, 100_000_000)}
    with args.out.open("x", encoding="utf-8") as file:
        file.write(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
