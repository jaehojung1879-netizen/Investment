"""Synthetic-only checks. No archive is opened."""
import json
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import rights_sensitivity as rights
import run_pre2020_h126 as h126
from run_pre2020_h126 import base


class SyntheticChecks(unittest.TestCase):
    def test_rights_loading_and_joint_sensitivity(self):
        q = rights.continuous_rights_per_unit_cash(100, 1, .1)
        self.assertAlmostEqual(q * 100, .02 / 1.00031, places=12)
        a = rights.right_sale_loading(q * 10000, 0, 1, 10000)
        self.assertAlmostEqual(a, q, places=12)
        loadings = [[a, 0], [a, 0], [0, a]]

        def at(x, early=0):
            return rights.annualized_h504_sensitivity([1] * 3, [1] * 3, loadings, [x, early])

        wealth, estimate, gradient = at(10)
        self.assertAlmostEqual(wealth[0] - 1, .0019993802, places=9)
        self.assertEqual(wealth[0], wealth[1])
        self.assertEqual(wealth[2], 1)
        self.assertAlmostEqual(estimate, .06661273, places=7)
        dx = .01
        self.assertAlmostEqual(gradient[0], (at(10 + dx)[1] - at(10 - dx)[1]) / (2 * dx), places=9)
        self.assertGreater(gradient[1], 0)
        low, mid, high = at(0)[1], at(10)[1], at(20)[1]
        self.assertLess(low, mid)
        self.assertLess(mid, high)
        self.assertGreater(mid, (low + high) / 2)

    def test_whole_rights_and_cash_dates(self):
        self.assertEqual(rights.rights_to_sell_for_self_funded_exercise(10, 40, 60), 6)
        self.assertEqual(rights.rights_to_sell_for_self_funded_exercise(10, 0, 60), 10)
        self.assertEqual(rights.rights_to_sell_for_self_funded_exercise(7, 33, 50), 5)
        self.assertEqual(rights.rights_to_sell_for_self_funded_exercise(
            10, 40, 60, settles_by_subscription=False,
        ), 10)
        self.assertEqual(6 * 40 - 4 * 60, 0)
        self.assertEqual(4 * 105 - 4 * 60 - 4 * 40, 20)

    def test_h126_costs_and_annualization(self):
        sessions = [(date(2018, 1, 1) + timedelta(days=i)).isoformat() for i in range(127)]
        rows = [{"decision": "synthetic-d", "entry": sessions[0], "exit": sessions[-1], "ticker": "X"}]
        levels = {"X": dict.fromkeys(sessions, 1.0), base.ETF: dict.fromkeys(sessions, 1.0)}
        levels["X"][sessions[-1]] = 1.25
        result = h126.evaluate(rows, sessions, levels)
        cohort = result["cohorts"][0]
        mix = cohort["strategy"]
        benchmark = cohort["benchmark"]
        self.assertAlmostEqual(mix["gross_wealth"], 1.05)
        self.assertAlmostEqual(mix["net_wealth"], (.2 * 1.25 * .99645 + .8 * .99975) / 1.00031)
        self.assertAlmostEqual(benchmark["net_wealth"], .99975 / 1.00025)
        self.assertAlmostEqual(result["primary"]["mean_pp"],
                               100 * (mix["net_wealth"] ** 2 - benchmark["net_wealth"] ** 2))
        self.assertAlmostEqual(
            result["annualization_components_pp"]["squared_holding_period_returns"],
            100 * ((mix["net_wealth"] - 1) ** 2 - (benchmark["net_wealth"] - 1) ** 2),
        )
        self.assertEqual(base.stock_sell_bps("2019-05-31"), 35.5)
        self.assertEqual(base.stock_sell_bps("2019-06-03"), 30.5)

    def test_receipt_and_single_run_gate(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            review, approval = folder / "review.json", folder / "owner.json"
            study = {"owner": "Y", "preparer": "P", "state": "READY_FOR_OWNER_AUTHORIZATION",
                     "unresolved_material_events": []}
            review.write_text(json.dumps({"reviewer": "R", "record_url": "synthetic://review",
                                          "verdict": "ACCEPT", "packet_sha256": "packet"}))
            approval.write_text(json.dumps({"owner": "Y", "record_url": "synthetic://owner",
                                            "decision": "AUTHORIZE_ONE_HISTORICAL_EXECUTION",
                                            "packet_sha256": "packet", "review_sha256": "stale"}))
            with self.assertRaises(ValueError):
                base.authorizations(study, "packet", review, approval)
            failed = folder / "run"
            with self.assertRaises(ZeroDivisionError):
                base.run_once(failed, {}, lambda: 1 / 0)
            self.assertTrue((failed / "STARTED.json").is_file())
            self.assertTrue((failed / "FAILED.json").is_file())
            with self.assertRaises(FileExistsError):
                base.run_once(failed, {}, lambda: {})


if __name__ == "__main__":
    unittest.main()
